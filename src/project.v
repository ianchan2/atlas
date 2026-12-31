// SPDX-License-Identifier: Apache-2.0
`default_nettype none

module tt_um_ianchan2_proto (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);
    wire [2:0] pinmap;
    wire clear = !rst_n || !ena;

    (* async_reg = "true" *) reg [7:0] ui_meta, ui_sync, u_meta, u_sync;
    reg [7:0] ui_prev, u_sample, u_prev;
    // The verified cold map is constant while live. Apply the same
    // involution on input samples, output data and masked enables.
    function [7:0] map_pads;
        input [7:0] pads;
        input [2:0] sel;
        begin
            map_pads = pads;
            if (sel[0]) {map_pads[4],map_pads[0]} = {pads[0],pads[4]};
            if (sel[1]) {map_pads[2],map_pads[1]} = {pads[1],pads[2]};
            if (sel[2]) {map_pads[5],map_pads[3]} = {pads[3],pads[5]};
        end
    endfunction
    wire [7:0] sampled_pads;
    always @(posedge clk) begin
        if (clear) begin
            ui_meta <= 0;
            ui_sync <= 0;
            ui_prev <= 0;
            u_meta <= 0;
            u_sync <= 0;
            u_sample <= 0;
            u_prev <= 0;
        end else begin
            ui_meta <= ui_in;
            ui_sync <= ui_meta;
            ui_prev <= ui_sync;
            u_meta <= uio_in;
            u_sync <= u_meta;
            u_sample <= sampled_pads;
            u_prev <= u_sample;
        end
    end

    wire live, reply, we, commit, push, pop;
    wire [5:0] xfer_q, run_q, step_q, stop_q;
    wire [5:0] permit;
    wire cfg_write;
    wire [8:0] cfg_value;
    wire [23:0] counts;
    wire [10:0] addr;
    wire [7:0] data;
    wire [15:0] wdata;
    wire [2:0] lane;
    wire [15:0] inst [0:5];
    wire [11:0] status [0:5];
    wire sample_due;
    wire [11:0] captured [0:5];

    wire [15:0] echo [0:5];
    wire [15:0] rdata =
        ({16{addr[10:8] == 3'd0}} & echo[0]) |
        ({16{addr[10:8] == 3'd1}} & echo[1]) |
        ({16{addr[10:8] == 3'd2}} & echo[2]) |
        ({16{addr[10:8] == 3'd3}} & echo[3]) |
        ({16{addr[10:8] == 3'd4}} & echo[4]) |
        ({16{addr[10:8] == 3'd5}} & echo[5]);
    wire [11:0] snapshot =
        ({12{lane == 3'd0}} & captured[0]) |
        ({12{lane == 3'd1}} & captured[1]) |
        ({12{lane == 3'd2}} & captured[2]) |
        ({12{lane == 3'd3}} & captured[3]) |
        ({12{lane == 3'd4}} & captured[4]) |
        ({12{lane == 3'd5}} & captured[5]);

    wire [5:0] drained, room, available, failed_head, launchable;
    wire [5:0] routed_in, routed_out, stream_push, stream_pop;
    wire [7:0] forward_data [0:5];
    wire [7:0] routed_data [0:5];
    wire [7:0] lane_pc [0:5];
    wire [15:0] issued [0:5];
    wire [2:0] faults [0:5];
    wire [5:0] active;
    wire page_write, route_write, run_write, trace_sel, trace_pc;
    wire [5:0] event_admit, source_on, sink_on, owned, edge_input, pending, overflow;
    wire [5:0] image, backup, service_ok;
    wire service_write, updating;
    wire [12:0] report [0:5];
    reg [7:0] epoch;
    wire [5:0] host_tx = ~(routed_in | source_on);
    wire [5:0] host_rx = ~(routed_out | sink_on);
    wire [5:0] linked = routed_in | routed_out;
    wire path_idle = &(drained | ~linked);
    wire [5:0] safe_config = ~linked | {6{path_idle}};
    wire [5:0] safe_page = drained & safe_config & ~owned;
    wire [2:0] parked_fault [0:5];
    reg [2:0] fault_view;
    reg [5:0] paused;
    reg [1:0] page [0:5];
    reg [5:0] route [0:5];
    reg [2:0] trace_lane;
    reg [1:0] trigger_mode;
    reg [7:0] trigger_pc;
    wire [11:0] observed;
    wire [11:0] inspection = {observed[11:9] | fault_view,observed[8:0]};
    wire [7:0] reserved = {2'b0,routed_out};
    wire [7:0] can_step = {2'b0,paused & launchable & ~owned};
    wire run_ok = data < 2 || (data == 2 && can_step[lane]);
    wire arm_a;
    reg armed_a;
    wire [5:0] update_ok = paused & drained & ~linked & ~owned & ~{4'b0,armed_a,armed_a};
    wire no_ab = !(|((paused | owned | routed_in | routed_out) & 6'b11));
    wire route_idle = (&drained[5:2]) && (armed_a || (&drained[1:0]));
    wire route_ok = !(|owned) && route_idle && (data[2:0] == 7 ||
        (data[2:0] < 6 && data[2:0] != lane && !reserved[data[2:0]] &&
         (!armed_a || data[2:0] >= 2)));
    wire can_arm_a = no_ab && permit[1] && !status[1][10] && counts[19:16] == 1 &&
                     permit[0] && !status[0][10] && counts[23:20] == 1 &&
                     ui_prev[3] && ui_sync[3];
    always @(posedge clk) begin
        if (clear || !live) armed_a <= 0;
        else if (arm_a) armed_a <= 1;
    end

    wire [12:0] diag_status, diag_lo, diag_hi;
    wire [1:0] diag_op;

    wire diag_abort;
    reg c_selected, c_uart, c_flipped, c_fixed;
    wire c_switch, c_idle;
    proto_link #(.LANES(6)) link (
        .diag_status(diag_status), .diag_lo(diag_lo), .diag_hi(diag_hi),
        .diag_op(diag_op), .observed(inspection),
        .host_tx(host_tx), .host_rx(host_rx), .route_fault(failed_head), .switch_ok(safe_page),
        .update_ok(update_ok), .service_ok(service_ok), .report(report[data[2:0]]),
        .image(image), .backup(backup), .updating(updating), .service_write(service_write),
        .route_ok(route_ok), .run_ok(run_ok), .page_write(page_write),
        .route_write(route_write), .run_write(run_write),
        .trace_sel(trace_sel), .trace_pc(trace_pc),
        .clk(clk), .clear(clear), .stb(ui_prev[0]), .din(ui_prev[1]),
        .cs_n(ui_prev[2]), .dout(reply), .live(live), .counts(counts), .pinmap(pinmap),
        .addr(addr), .we(we), .wdata(wdata), .rdata(rdata),
        .c_idle(c_idle), .c_fixed(c_fixed), .c_flipped(c_flipped),
        .c_switch(c_switch),
        .can_arm_a(can_arm_a), .armed_a(armed_a), .arm_a(arm_a),
        .permit(permit & safe_config & ~owned), .cfg_write(cfg_write), .cfg_value(cfg_value),
        .xfer_q(xfer_q), .run_q(run_q), .step_q(step_q), .stop_q(stop_q),
        .lane(lane), .snapshot(snapshot), .sample_due(sample_due), .commit(commit), .push(push),
        .pop(pop), .data(data)
    );

    wire [1:0] c_now = c_flipped ? {u_sample[6],u_sample[7]} : u_sample[7:6];
    wire [1:0] c_prev = c_flipped ? {u_prev[6],u_prev[7]} : u_prev[7:6];
    wire [6:0] pins [0:5];
    wire [6:0] prev [0:5];
    assign pins[0] = {3'b0, u_sample[0], 1'b0, ui_sync[4:3]};
    assign pins[1] = {3'b0, u_sample[4], 2'b0, ui_sync[5]};
    assign pins[2] = {2'b0, c_now, 2'b0, ui_sync[7]};
    assign pins[3] = {3'b0, u_sample[2], 2'b0, ui_sync[6]};
    assign pins[4] = {3'b0, u_sample[1], 3'b0};
    assign pins[5] = {2'b0, u_sample[5], u_sample[3], 3'b0};
    assign prev[0] = {3'b0, u_prev[0], 1'b0, ui_prev[4:3]};
    assign prev[1] = {3'b0, u_prev[4], 2'b0, ui_prev[5]};
    assign prev[2] = {2'b0, c_prev, 2'b0, ui_prev[7]};
    assign prev[3] = {3'b0, u_prev[2], 2'b0, ui_prev[6]};
    assign prev[4] = {3'b0, u_prev[1], 3'b0};
    assign prev[5] = {2'b0, u_prev[5], u_prev[3], 3'b0};

    wire [2:0] dedicated [0:5];
    wire [3:0] drive [0:5];
    wire [3:0] enable [0:5];
    wire park = clear || !live;
    always @(posedge clk) epoch <= park ? 0 : epoch + 1'b1;
    assign c_idle = safe_page[2] && counts[15:12] == 1 &&
                    enable[2] == 0 && dedicated[2][0];
    always @(posedge clk) begin
        if (park) begin
            c_selected <= 0;
            c_uart <= 0;
            c_flipped <= 0;
            c_fixed <= 0;
        end else begin
            if (c_switch || event_admit[2] || stream_push[2] || (push && lane == 3'd2)) c_fixed <= 1;
            if (c_switch) begin
                c_selected <= 1;
                c_uart <= data[0];
                c_flipped <= data[1];
            end
        end
    end
    always @(posedge clk) begin
        if (park) begin
            trace_lane <= 0;
            trigger_mode <= 0;
            trigger_pc <= 0;
        end else begin
            if (trace_sel) begin
                trace_lane <= data[2:0];
                trigger_mode <= data[4:3];
            end
            if (trace_pc) trigger_pc <= data;
        end
    end
    wire [7:0] slot_value;
    wire [7:0] a_x, b_payload;
    wire a_commit, b_active, b_launch, b_error;
    state_port bridge (
        .clk(clk), .clear(park || !armed_a), .word_a(issued[0]),
        .x_a(a_x), .done_a(a_commit), .busy_b(b_active),
        .allow_b(ui_sync[5]), .fault_b(b_error), .slot_value(slot_value),
        .launch_b(b_launch), .payload_b(b_payload));
    always @(posedge clk)
        fault_view <= park ? 3'b0 : parked_fault[trace_lane];

    diag_trace trace (
        .clk(clk), .clear(park), .op(diag_op), .index(data[5:0]),
        .sample({pins[trace_lane][0], pins[trace_lane][1],
                 pins[trace_lane][3], dedicated[trace_lane][0]}),
        .pc(lane_pc[trace_lane]), .busy(active[trace_lane]),
        .abort_frame(diag_abort && trace_lane == 0), .fault(faults[trace_lane]),
        .trigger_mode(trigger_mode), .trigger_pc(trigger_pc), .observed(observed),
        .status(diag_status), .lo(diag_lo), .hi(diag_hi)
    );
    genvar i;
    generate for (i=0; i<6; i=i+1) begin : bank
        localparam [2:0] BANK_ID = i[2:0];
        wire selected = lane == BANK_ID;
        always @(posedge clk) begin
            if (park) begin
                page[i] <= 0;
                paused[i] <= 0;
                route[i] <= 0;
            end else if (selected) begin
                if (page_write) page[i] <= data[1:0];
                if (run_write && data < 2) paused[i] <= data[0];
                if (route_write) route[i] <= 6'b1 << data[2:0];
            end
        end
        wire [5:0] consumers = {route[5][i],route[4][i],route[3][i],
                                route[2][i],route[1][i],route[0][i]};
        assign routed_in[i] = |route[i];
        assign routed_out[i] = |consumers;
        assign stream_push[i] = room[i] && |(available & route[i]);
        assign stream_pop[i] = available[i] && |(room & consumers);
        assign routed_data[i] = ({8{route[i][0]}} & forward_data[0]) |
                                ({8{route[i][1]}} & forward_data[1]) |
                                ({8{route[i][2]}} & forward_data[2]) |
                                ({8{route[i][3]}} & forward_data[3]) |
                                ({8{route[i][4]}} & forward_data[4]) |
                                ({8{route[i][5]}} & forward_data[5]);
        reg [11:0] captured_status;
        assign captured[i] = captured_status;
        always @(posedge clk) begin
            if (clear) captured_status <= 0;
            else if (sample_due && selected) captured_status <= status[i];
        end
        wire [3:0] count = counts[23-4*i -: 4];
        wire [7:0] pc;
        wire [7:0] tx_head, result;
        wire host_start, busy, stage, done;
        wire receive_b = i == 1 && armed_a;
        wire listen = i == 0 && armed_a;
        wire trigger = prev[i][0] && !pins[i][0];
        wire start = receive_b ? b_launch : listen ? (!park && !busy && trigger) : host_start;
        wire abort_frame = listen && busy && pins[i][0];
        wire [7:0] working_x;
        wire [2:0] fault;
        assign active[i] = busy;
        assign faults[i] = fault;
        wire service_set = service_write && selected;
        // SERVICE 80..fe selects 8..1016 last-legal ticks. ff disables.
        // safe_page excludes ownership, pending work and a busy engine.
        reg [6:0] deadline_code;
        always @(posedge clk) begin
            if (park) deadline_code <= 7'h7f;
            else if (service_set && data[7]) deadline_code <= data[6:0];
        end
        wire recover = service_set && data == 9;
        reg [2:0] saved_fault;
        always @(posedge clk) begin
            if (park || listen || receive_b || recover) saved_fault <= 0;
            else if (|fault) saved_fault <= fault;
        end
        assign parked_fault[i] = saved_fault;
        assign lane_pc[i] = pc;
        if (i == 0) begin : source
            assign a_x = working_x;
            assign a_commit = done;

            assign diag_abort = abort_frame;
        end
        if (i == 1) begin : sink
            assign b_active = busy;
            assign b_error = |fault;
        end

        wire [7:0] next_row;
        wire request;
        reg [15:0] host_sample;
        always @(posedge clk) host_sample <= inst[i];
        assign echo[i] = host_sample;
        wire addressed = (!live || updating) && addr[10:8] == BANK_ID;
        wire wr = !clear && addressed && we;
        wire rd = !clear && (addressed ? !we : live && request);
        wire [7:0] row = addressed ? addr[7:0] : next_row;
        wire half_select = image[i] ^ (addressed && updating);
        RM_IHPSG13_1P_512x16_c2_bm_bist program_store (
            .A_CLK(clk), .A_MEN(wr || rd), .A_REN(rd), .A_WEN(wr),
            .A_ADDR({half_select,row}), .A_DIN(wdata), .A_DOUT(inst[i]),
            .A_DLY(1'b1), .A_BM(16'hffff), .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0),
            .A_BIST_MEN(1'b0), .A_BIST_WEN(1'b0), .A_BIST_REN(1'b0),
            .A_BIST_ADDR(9'b0), .A_BIST_DIN(16'b0), .A_BIST_BM(16'b0)
        );

        reg [8:0] cfg;
        reg cfg_valid;
        always @(posedge clk) begin
            if (park) begin
                cfg <= 0;
                cfg_valid <= 0;
            end else if (selected && cfg_write) begin
                cfg <= cfg_value;
                cfg_valid <= 1;
            end
        end

        // An event owns the PUSH port until explicitly released. A
        // successful local sink and the routed consumer are exclusive.
        reg [2:0] mode;
        reg halted, waiting, overrun;
        reg [8:0] remaining;
        reg [7:0] event_byte;
        wire purge = service_set && data == 10;
        wire purgeable, recoverable;
        wire active_source = source_on[i] && !halted;
        assign owned[i] = |mode;
        assign source_on[i] = |mode[1:0];
        assign sink_on[i] = mode[2];
        assign edge_input[i] = ^mode[1:0];
        assign pending[i] = waiting;
        assign overflow[i] = overrun;
        wire drained_here = drained[i] || recoverable;
        wire source_req = |data[1:0];
        wire mode_allowed = data[7:3] == 0 && data[2:0] != 0 && safe_page[i] &&
            (!source_req || (count == 1 && !routed_in[i])) &&
            (!data[2] || !routed_out[i]) && (data[1:0] != 3 || cfg_valid);
        assign service_ok[i] = mode_allowed || (data[7] && safe_page[i]) ||
            (data == 8 && active_source) ||
            (data == 0 && owned[i] && !active_source && !waiting && drained_here) ||
            (data == 9 && !owned[i] && !linked[i] && recoverable) ||
            (data == 10 && !active_source && !linked[i] && purgeable);
        wire stop_now = service_set && data == 8;
        wire pin_now = i < 4 ? pins[i][0] : pins[i][3];
        wire pin_old = i < 4 ? prev[i][0] : prev[i][3];
        wire match_event = mode[1:0] == 3 ? remaining == 0 :
                           pin_now != pin_old && pin_now == mode[1];
        wire event_tick = active_source && !stop_now && match_event;
        assign event_admit[i] = waiting && room[i];
        assign report[i] = {saved_fault,overrun,waiting,active_source,mode[2],
                            backup[i],image[i],busy,BANK_ID};
        always @(posedge clk) begin
            if (park || (service_set && !data[7] && data != 8)) begin
                mode <= (park || recover || purge) ? 0 : data[2:0];
                remaining <= cfg;
                halted <= 0;
                waiting <= 0;
                overrun <= 0;
                event_byte <= 0;
            end else begin
                if (stop_now) halted <= 1;
                if (active_source && mode[1:0] == 3)
                    remaining <= remaining == 0 ? cfg : remaining - 1'b1;
                if (event_admit[i]) waiting <= 0;
                if (event_tick) begin
                    if (waiting && !room[i]) overrun <= 1;
                    else begin
                        waiting <= 1;
                        event_byte <= epoch;
                    end
                end
            end
        end

        // Other ACKs address a non-lane or require stopped/empty TX.
        // A step still wins over the inhibit, exactly as in the original.
        wire queue_step = step_q[i] && paused[i] && !owned[i] && launchable[i];
        wire inhibit = xfer_q[i] || run_q[i] || queue_step || (stop_q[i] && active_source);
        proto_queue fifo (
            .purgeable(purgeable), .purge(purge), .recover(recover), .recoverable(recoverable),
            .permit(permit[i]), .drained(drained[i]), .paused(paused[i]),
            .step(queue_step), .room(room[i]),
            .available(available[i]), .failed_head(failed_head[i]),
            .launchable(launchable[i]), .forward_data(forward_data[i]),
            .clk(clk), .clear(park || listen || receive_b), .count(count),
            .commit(inhibit), .push((push && selected) || stream_push[i] || event_admit[i]),
            .pop((pop && selected) || stream_pop[i] || (sink_on[i] && available[i])),
            .data(routed_in[i] ? routed_data[i] : source_on[i] ? event_byte : data), .snapshot(status[i]),
            .start(host_start), .tx_head(tx_head), .busy(busy), .stage(stage),
            .done(done), .fault(fault), .result(result)
        );
        proto_engine #(
            .IN_MASK(i == 0 ? 3'b011 : i < 4 ? 3'b001 : 3'b000),
            .OUT_MASK(i == 0 ? 3'b111 : i < 5 ? 3'b001 : 3'b000),
            .U_MASK((i == 2 || i == 5) ? 4'h3 : 4'h1),
            .IDLE(i == 5 ? 3'b000 : 3'b001)
        ) engine (
            .deadline_code(deadline_code),
            .cfg(cfg), .cfg_valid(cfg_valid), .entry_pc({page[i],6'b0}), .issue_word(issued[i]),
            .clk(clk), .clear(park || abort_frame), .park_state(park), .start(start), .count(count),
            .seed_x(i == 2 ? {7'b0,c_uart} : 8'h00), .working_x(working_x),
            .tx_head(receive_b ? b_payload : listen ? 8'h00 : tx_head), .pc(pc), .next_row(next_row), .read_next(request), .instruction(inst[i]),
            .port_live(listen && !park), .slot_value(i==0 ? slot_value : 8'b0),
            .pins(pins[i]), .prev_pins(prev[i]), .dout(dedicated[i]),
            .u_data(drive[i]), .u_oe(enable[i]), .busy(busy), .stage(stage),
            .done(done), .fault(fault), .result(result)
        );
    end endgenerate

    wire [1:0] c_oe = enable[2][1:0] &
                      (!c_selected ? 2'b11 : c_uart ? 2'b10 : 2'b01);
    wire [1:0] c_pad_oe = c_flipped ? {c_oe[0],c_oe[1]} : c_oe;
    wire [1:0] c_data = c_flipped ? {drive[2][0],drive[2][1]} : drive[2][1:0];
    wire c_cs = c_uart || dedicated[2][0];
    assign uo_out = {park ? 7'b1111001 :
                     {dedicated[3][0], c_cs, dedicated[4][0],
                      dedicated[1][0], dedicated[0]}, !clear && reply};
    assign sampled_pads = map_pads(u_sync, pinmap);
    wire [7:0] lane_data = {c_data, drive[5][1], drive[1][0], drive[5][0],
                            drive[3][0], drive[4][0], drive[0][0]};
    wire [7:0] lane_oe = {c_pad_oe, enable[5][1], enable[1][0], enable[5][0] && !edge_input[5],
                          enable[3][0], enable[4][0] && !edge_input[4], enable[0][0]};
    assign uio_out = park ? 8'b0 : map_pads(lane_data, pinmap);
    assign uio_oe = park ? 8'b0 : map_pads(lane_oe, pinmap);
endmodule
`default_nettype wire
