// Synchronized, MSB-first link. STB is sampled data, never a clock.
`default_nettype none
module proto_link (
    input  wire        clk, clear, stb, din, cs_n,
    output reg         dout, live,
    output reg  [11:0] counts,
    output wire [7:0]  addr,
    output wire        we,
    output wire [15:0] wdata,
    input  wire [15:0] rdata,
    output reg  [1:0]  lane,
    input  wire [11:0] snapshot,
    input  wire [2:0]  permit,
    output wire        cfg_write,
    output wire [8:0]  cfg_value,
    output wire        commit, push, pop,
    output wire [7:0]  data
);
    localparam [15:0] PROFILE = 16'ha636, GO_WORD = 16'h5ad0;
    localparam [2:0] IDLE = 0, LOAD = 1, VERIFY = 2, GO = 3, FRAME = 4, PENDING = 5;

    reg [2:0] state;
    reg prev_cs, prev_stb;
    reg [15:0] shift;
    reg [3:0] bit_index;
    reg [7:0] word_index;
    reg [5:0] age;
    reg mismatch;
    reg phase, sample_due;
    reg [11:0] frozen, cache;

    wire rise = stb && !prev_stb;
    wire clean_close = !clear && !prev_cs && cs_n && !prev_stb && !stb;
    wire last_bit = bit_index == 15;
    wire expired = !live && age == 63; // tick 64 wins even over a rise or close

    // FE and FF are header slots. Increment wraps into bank A, then B and C.
    wire header = word_index[7:6] == 2'b11;
    wire [15:0] stored = !header ? rdata : (word_index[0] ? {counts,4'b0} : PROFILE);
    wire [3:0] position = 4'd15 - bit_index;
    assign addr = header ? 8'b0 : word_index;
    assign wdata = {shift[14:0],din};
    assign we = !clear && state == LOAD && !cs_n && rise && !expired && !header && last_bit;

    function valid_count;
        input [3:0] n;
        begin
            valid_count = n != 0 && n <= 8;
        end
    endfunction
    wire counts_ok = valid_count(wdata[15:12]) && valid_count(wdata[11:8]) &&
                     valid_count(wdata[7:4]) && wdata[3:0] == 0;
    wire boot_ok = clean_close && !live && state == PENDING && !expired && !mismatch;

    // Capture at rise 3 + 1. On rise 4 the preceding PUSH and current POP
    // distinguish a mutation from a probe. Both use the current phase.
    wire [11:0] reply = (shift[0] || din) ? frozen : cache;
    wire protected_close = clean_close && live && state == PENDING &&
                           shift[0] && !(^shift);
    wire frame_ok = protected_close && shift[11:10] == 0;
    // The queue decides at the synchronized close. A simultaneous HALT
    // still counts as busy. Only a successful change toggles phase.
    assign cfg_value = {shift[10],shift[8:1]};
    assign cfg_write = protected_close && shift[13:11] == 3'b001 && permit[lane];
    assign commit = cfg_write || (frame_ok && (shift[13] || shift[12]));
    assign push = commit && shift[13] && frozen[11];
    assign pop = commit && shift[12] && frozen[10];
    assign data = shift[8:1];

    always @(posedge clk) begin
        if (clear) begin
            // A low CS during reset must never count as a fresh selection.
            prev_cs <= 0;
            prev_stb <= 0;
            state <= IDLE;
            dout <= 0;
            live <= 0;
            counts <= 0;
            shift <= 0;
            bit_index <= 0;
            word_index <= 0;
            age <= 0;
            mismatch <= 0;
            lane <= 0;
            phase <= 0;
            sample_due <= 0;
            frozen <= 0;
            cache <= 0;
        end else begin
            prev_cs <= cs_n;
            prev_stb <= stb;
            sample_due <= 0;
            if (sample_due) frozen <= snapshot;

            if (prev_cs && !cs_n) begin
                // Keep the previous tail receipt on DOUT until rise 1.
                if (stb || prev_stb) begin
                    state <= IDLE;
                    dout <= 0;
                end else begin
                    state <= live ? FRAME : LOAD;
                    bit_index <= 0;
                    word_index <= 8'hfe;
                    age <= 0;
                    mismatch <= 0;
                end
            end else if (!prev_cs && cs_n) begin
                state <= IDLE;
                dout <= boot_ok || frame_ok || cfg_write;
                if (boot_ok) live <= 1;
                else if (!live) counts <= 0;
                if (commit) begin
                    phase <= !phase;
                    // Probe bit 0 tags a rate echo. Normal snapshots end in 0.
                    cache <= cfg_write ? {lane,cfg_value,1'b1} : frozen;
                end
            end else if (!cs_n && state != IDLE) begin
                if (expired) begin
                    state <= IDLE;
                    counts <= 0;
                    dout <= 0;
                end else if (rise) begin
                    age <= 0;
                    bit_index <= bit_index + 1'b1;
                    shift <= wdata;
                    dout <= 0;
                    case (state)
                        LOAD, VERIFY: begin
                            if (state == VERIFY) begin
                                dout <= stored[position];
                                // DIN must be the complement of actual readback.
                                if (din == stored[position]) mismatch <= 1;
                            end
                            if (last_bit) begin
                                word_index <= word_index + 1'b1;
                                if (state == LOAD && header) begin
                                    if (!word_index[0]) begin
                                        if (wdata != PROFILE) state <= IDLE;
                                    end else if (counts_ok) counts <= wdata[15:4];
                                    else state <= IDLE;
                                end else if (word_index == 191) begin
                                    word_index <= 8'hfe;
                                    state <= state == LOAD ? VERIFY : GO;
                                end
                            end
                        end
                        GO: if (last_bit) begin
                            state <= wdata == GO_WORD ? PENDING : IDLE;
                        end
                        FRAME: begin
                            case (bit_index)
                                0, 1: dout <= 0;
                                2: if (shift[1:0] == 3) state <= IDLE;
                                   else begin
                                       lane <= shift[1:0];
                                       sample_due <= 1;
                                       dout <= phase;
                                   end
                                3: begin
                                    frozen <= reply;
                                    dout <= ^{phase,reply};
                                end
                                default: dout <= frozen[position];
                            endcase
                            if (last_bit) state <= PENDING;
                        end
                        default: state <= IDLE; // extra rise invalidates either tail
                    endcase
                end else if (!live) age <= age + 1'b1;
            end
        end
    end
endmodule
`default_nettype wire
