// SPDX-License-Identifier: Apache-2.0
`default_nettype none
module proto_link #(
    parameter integer LANES = 5
) (
    input  wire        clk, clear, stb, din, cs_n,
    output reg         dout, live,
    output reg  [23:0] counts,
    output reg  [2:0] pinmap,
    output wire [10:0] addr,
    output wire        we,
    output wire [15:0] wdata,
    input  wire [15:0] rdata,
    output reg  [2:0]  lane,
    input  wire [11:0] snapshot,
    output reg         sample_due,
    input  wire [LANES-1:0] permit,
    input  wire [5:0]  host_tx, host_rx, route_fault, switch_ok,
    input  wire        route_ok, run_ok,
    input  wire [5:0]  update_ok, service_ok,
    input  wire [12:0] report,
    output wire        updating, service_write,
    output reg [5:0]   image, backup,
    input  wire [11:0] observed,
    output wire        page_write, route_write, run_write, trace_sel, trace_pc,
    input  wire        can_arm_a, armed_a,
    input  wire [12:0] diag_status, diag_lo, diag_hi,
    output wire [1:0]  diag_op,
    input  wire        c_idle, c_fixed, c_flipped,
    output wire        c_switch,
    output wire        arm_a,
    output wire        cfg_write,
    output wire [8:0]  cfg_value,
    output wire        commit, push, pop,
    output wire [5:0]  xfer_q, run_q, step_q, stop_q,
    output wire [7:0]  data
);
    localparam [15:0] PROFILE = 16'h6ad8;
    localparam [15:0] GO_WORD = 16'h5ad0;
    localparam [10:0] LAST = 11'd1535;
    localparam [2:0] LIMIT = 3'd6;
    localparam [2:0] IDLE = 0, LOAD = 1, VERIFY = 2, GO = 3, FRAME = 4, PENDING = 5, UPEND = 6;

    reg [2:0] state;
    reg prev_cs, prev_stb;
    reg [17:0] shift;
    reg [4:0] bit_index;
    reg [10:0] word_index;
    reg [5:0] age;
    reg mismatch;
    reg phase, check_due;
    reg [12:0] frozen, cache;

    wire rise = stb && !prev_stb;
    wire clean_close = !clear && !prev_cs && cs_n && !prev_stb && !stb;
    wire last_bit = bit_index == (state == FRAME ? 5'd17 : 5'd15);
    assign updating = live && (state == LOAD || state == VERIFY || state == GO || state == UPEND);
    wire watched = !live || updating;
    wire expired = watched && age == 63;
    // The final marker bit is still on DIN at this edge. Ineligible
    // markers go to PENDING and cannot issue any memory access.
    wire [17:0] incoming = {shift[16:0],din};
    wire [7:0] writable = {2'b0,update_ok & ~backup};
    wire [7:0] reversible = {2'b0,update_ok & backup};
    wire [7:0] svc_allow = {2'b0,service_ok};
    wire marker = incoming[17:10] == 8'he6 && incoming[8:4] == 5'b10100 &&
                  din && !(^incoming) && writable[incoming[3:1]];
    wire [2:0] target = word_index[10:8];
    wire flip = clean_close && live && state == UPEND && !expired && !mismatch &&
                writable[target];

    wire header = word_index >= 11'h7fd;
    wire [15:0] stored = !header ? rdata :
        word_index == 11'h7fd ? PROFILE :
        word_index == 11'h7fe ? counts[23:8] : {counts[7:0],5'b0,pinmap};
    wire [3:0] position = 4'd15 - bit_index[3:0];
    wire [3:0] reply_position = 4'd1 - bit_index[3:0];
    assign addr = ((live && !updating) || header) ? 11'b0 :
                  word_index <= LAST ? word_index : 11'h7ff;
    assign wdata = {shift[14:0],din};
    assign we = !clear && state == LOAD && !cs_n && rise &&
                !expired && word_index <= LAST && last_bit;

    function valid_count;
        input [3:0] n;
        begin
            valid_count = n != 0 && n <= 8;
        end
    endfunction
    wire counts_ok = valid_count(wdata[15:12]) && valid_count(wdata[11:8]) &&
                     valid_count(wdata[7:4]) && valid_count(wdata[3:0]);
    wire tail_ok = valid_count(wdata[15:12]) && wdata[7:3] == 0 &&
                   valid_count(wdata[11:8]);
    // Independent readback check. Fold the bit actually returned on
    // each verification edge, one cycle later. GO still has 16 bits.
    reg [15:0] read_crc;
    always @(posedge clk) begin
        if (clear || cs_n) read_crc <= 16'hffff;
        else if (check_due)
            read_crc <= {read_crc[14:0],1'b0} ^ ({16{read_crc[15] ^ dout}} & 16'h1021);
    end
    wire [15:0] tag = read_crc ^ (live ? {13'hb56,target} : GO_WORD);
    wire boot_ok = clean_close && !live && state == PENDING && !expired && !mismatch;

    wire [12:0] trace_reply =
                             !shift[0] ? (din ? diag_lo : diag_status) :
                                          (din ? {1'b0,observed} : diag_hi);
    wire [12:0] reply = lane == 3'd6 ? trace_reply :
                        (shift[0] || din) ? {1'b0,snapshot} : cache;
    wire lane_valid = lane < LIMIT;
    wire [7:0] permissions = {{(8-LANES){1'b0}},permit};
    wire protected_close = clean_close && live && state == PENDING &&
                           lane_valid && !shift[12] && shift[0] && !(^shift);
    wire trace_prefix = clean_close && live && state == PENDING &&
                        lane == 3'd6 && shift[12] && shift[0] && !(^shift);
    wire trace_query = shift[11:10] == 0 && shift[8:1] == 0 &&
                       (shift[14:13] == 0 || shift[14:13] == 3 || diag_status[9]);
    wire trace_control = shift[14:13] == 0 && (
        (shift[11:10] == 1 && !diag_status[7] && shift[8:1] == 0) ||
        (shift[11:10] == 2 &&  diag_status[7] && shift[8:1] == 0) ||
        (shift[11:10] == 3 && !diag_status[7] && shift[8:7] == 0 &&
         {1'b0,shift[6:1]} < diag_status[6:0]));
    wire trace_ack = trace_prefix && (trace_query || trace_control);
    assign diag_op = trace_ack ? shift[11:10] : 2'b00;

    assign arm_a = protected_close && shift == 18'h0054b && can_arm_a && !armed_a;
    assign c_switch = protected_close && lane == 3'd2 &&
                      shift[14:10] == 5'b00001 && shift[8:3] == 6'b110100 &&
                      c_idle && (!c_fixed || shift[2] == c_flipped);
    wire ext = clean_close && live && state == PENDING && shift[0] && !(^shift) &&
               shift[14:12] == 3'b001;
    wire local_ctl = ext && lane_valid && !(armed_a && lane < 2);
    wire [7:0] page_allow = {2'b0, switch_ok};
    wire [7:0] tx_allow = {2'b0, host_tx};
    wire confirmed_fault = frozen[10] && frozen[9];
    wire [7:0] rx_allow = {2'b0, host_rx | (route_fault & {6{confirmed_fault}})};
    assign page_write = local_ctl && shift[11:10] == 0 && (shift[8:3] == 0) && page_allow[lane];
    assign route_write = local_ctl && shift[11:10] == 1 && (shift[8:4] == 0) && route_ok;
    assign run_write = local_ctl && shift[11:10] == 2 && run_ok;
    wire trace_cfg = ext && lane == 7 && !diag_status[7];
    assign trace_sel = trace_cfg && shift[11:10] == 0 && (shift[8:6] == 0) && shift[3:1] < 6;
    assign trace_pc = trace_cfg && shift[11:10] == 1;
    assign service_write = local_ctl && shift[11:10] == 3 && svc_allow[lane];
    wire management = ext && lane == 7 && shift[11:10] == 3;
    wire rollback = management && data[7:3] == 5'b10110 && reversible[data[2:0]];
    wire retire = management && data[7:3] == 5'b11000 && reversible[data[2:0]];
    wire query = management && data[7:3] == 5'b11010 && data[2:0] < 6;
    wire ext_ack = flip || rollback || retire || query || service_write || page_write || route_write || run_write || trace_sel || trace_pc;
    wire frame_ok = protected_close && !(armed_a && lane < 2) && shift[11:10] == 0 &&
                    (!shift[14] || tx_allow[lane]) && (!shift[13] || rx_allow[lane]);
    assign cfg_value = {shift[10],shift[8:1]};
    assign cfg_write = protected_close && shift[14:13] == 0 && shift[11] && permissions[lane];
    assign commit = ext_ack || c_switch || arm_a || cfg_write || (frame_ok && (shift[14] || shift[13]));
    assign push = frame_ok && shift[14] && frozen[11];
    assign pop = frame_ok && shift[13] && frozen[10];
    assign data = shift[8:1];

    // Only a live FRAME reaching PENDING can affect queued work. Record
    // static intent on the final rising edge. The effective edge is still
    // the clean close, never the last bit. Ownership, pause, route faults
    // and active sources are checked then. Reset dominates queue launch.
    reg [5:0] pending_lane;
    reg transfer_op, pause_op, step_op, stop_op;
    always @(posedge clk) begin
        if (clear) begin
            pending_lane <= 0;
            transfer_op <= 0;
            pause_op <= 0;
            step_op <= 0;
            stop_op <= 0;
        end else if (!prev_cs && !cs_n && state == FRAME && rise && last_bit) begin
            pending_lane <= din && !(^incoming) ? (6'b1 << lane) : 6'b0;
            transfer_op <= |incoming[14:13] && incoming[12:10] == 0;
            pause_op <= incoming[14:10] == 5'b00110 && incoming[8:1] < 2;
            step_op <= incoming[14:10] == 5'b00110 && incoming[8:1] == 2;
            stop_op <= incoming[14:10] == 5'b00111 && incoming[8:1] == 8;
        end
    end
    wire queue_close = !prev_cs && cs_n && !prev_stb && !stb && state == PENDING && live;
    wire [5:0] local_q = pending_lane & {6{queue_close}} & {4'hf, ~armed_a, ~armed_a};
    assign xfer_q = local_q & {6{transfer_op}} &
                    ({6{!shift[14]}} | host_tx) &
                    ({6{!shift[13]}} | host_rx | (route_fault & {6{confirmed_fault}}));
    assign run_q = local_q & {6{pause_op}};
    assign step_q = local_q & {6{step_op}};
    assign stop_q = local_q & {6{stop_op}};

    // Each successful replacement pins the former active half until
    // explicit retirement or rollback. Both leave execution paused.
    wire [5:0] update_mask = 6'b1 << target;
    wire [5:0] old_mask = 6'b1 << data[2:0];
    always @(posedge clk) begin
        if (clear || !live) begin
            image <= 0;
            backup <= 0;
        end else if (flip) begin
            image <= image ^ update_mask;
            backup <= backup | update_mask;
        end else if (rollback || retire) begin
            if (rollback) image <= image ^ old_mask;
            backup <= backup & ~old_mask;
        end
    end

    always @(posedge clk) begin
        if (clear) begin
            prev_cs <= 0;
            prev_stb <= 0;
            state <= IDLE;
            dout <= 0;
            live <= 0;
            counts <= 0;
            pinmap <= 0;
            shift <= 0;
            bit_index <= 0;
            word_index <= 0;
            age <= 0;
            mismatch <= 0;
            lane <= 0;
            check_due <= 0;
            phase <= 0;
            sample_due <= 0;
            frozen <= 0;
            cache <= 0;
        end else begin
            prev_cs <= cs_n;
            prev_stb <= stb;
            sample_due <= 0;
            check_due <= 0;
            if (check_due && shift[0] == dout) mismatch <= 1;
            if (prev_cs && !cs_n) begin
                if (stb || prev_stb) begin
                    state <= IDLE;
                    dout <= 0;
                end else begin
                    state <= live ? FRAME : LOAD;
                    bit_index <= 0;
                    word_index <= 11'h7fd;
                    age <= 0;
                    mismatch <= 0;
                end
            end else if (!prev_cs && cs_n) begin
                state <= IDLE;
                dout <= c_switch || boot_ok || frame_ok || cfg_write || arm_a || trace_ack || ext_ack;
                if (boot_ok) live <= 1;
                else if (!live) counts <= 0;
                if (commit) begin
                    phase <= !phase;
                    cache <= query ? report : flip ? {10'h35a,target} :
                             ext_ack ? {lane,shift[11:10],data} :
                             c_switch ? {11'h708,shift[2:1]} :
                             arm_a ? 13'h14b : cfg_write ? {lane,cfg_value,1'b1} : frozen;
                end
            end else if (!cs_n && state != IDLE) begin
                if (expired) begin
                    state <= IDLE;
                    if (!live) counts <= 0;
                    dout <= 0;
                end else if (rise) begin
                    age <= 0;
                    bit_index <= last_bit ? 5'd0 : bit_index + 1'b1;
                    shift <= {shift[16:0],din};
                    dout <= 0;
                    case (state)
                        LOAD, VERIFY: begin
                            if (state == VERIFY) begin
                                // First rising edge must allow the synchronous
                                // macro read and the local echo register.
                                if (!header && bit_index == 0 && age < 3) mismatch <= 1;
                                dout <= stored[position];
                                check_due <= 1;
                            end
                            if (last_bit) begin
                                word_index <= word_index + 1'b1;
                                if (state == LOAD && header) begin
                                    if (word_index == 11'h7fd) begin
                                        if ((LANES != 6) || wdata != PROFILE)
                                            state <= IDLE;
                                    end else if (word_index == 11'h7fe) begin
                                        if (counts_ok) counts[23:8] <= wdata;
                                        else state <= IDLE;
                                    end else if (tail_ok) begin
                                        counts[7:0] <= wdata[15:8];
                                        pinmap <= wdata[2:0];
                                    end
                                    else state <= IDLE;
                                end else if (live && word_index[7:0] == 8'hff) begin
                                    word_index <= {target,8'b0};
                                    state <= state == LOAD ? VERIFY : GO;
                                end else if (word_index == LAST) begin
                                    word_index <= 11'h7fd;
                                    state <= state == LOAD ? VERIFY : GO;
                                end
                            end
                        end
                        GO: if (last_bit) begin
                            if (live) state <= wdata == tag ? UPEND : IDLE;
                            else state <= wdata == tag ? PENDING : IDLE;
                        end
                        FRAME: begin
                            case (bit_index)
                                0, 1, 2: dout <= 0;
                                3: begin
                                    lane <= shift[2:0];
                                    sample_due <= 1;
                                    dout <= phase;
                                end
                                4: begin
                                    frozen <= reply;
                                    dout <= ^{phase,reply};
                                end
                                default: dout <= frozen[reply_position];
                            endcase
                            if (last_bit && marker) begin
                                word_index <= {incoming[3:1],8'b0};
                                state <= LOAD;
                            end else if (last_bit) state <= PENDING;
                        end
                        default: state <= IDLE;
                    endcase
                end else if (watched) age <= age + 1'b1;
            end
        end
    end
endmodule
`default_nettype wire
