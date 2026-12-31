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
    wire clear = !rst_n || !ena;

    // Continuous history across jobs. Never restart the input pipeline on
    // START. The engine sees raw D at t-2 and raw U at t-3 on issue tick t.
    (* async_reg = "true" *) reg [7:0] ui_meta, ui_sync, u_meta, u_sync;
    reg [7:0] ui_prev, u_sample, u_prev;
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
            u_sample <= u_sync;
            u_prev <= u_sample;
        end
    end

    wire live, reply, we, commit, push, pop;
    wire [5:0] permit;
    wire cfg_write;
    wire [8:0] cfg_value;
    wire [23:0] counts;
    wire [8:0] addr;
    wire [7:0] data;
    wire [15:0] wdata;
    wire [2:0] lane;
    wire [15:0] inst [0:5];
    wire [11:0] status [0:5];
    wire sample_due;
    wire [11:0] captured [0:5];

    // Use all three selector bits. Neither invalid code aliases a bank.
    wire [15:0] rdata =
        ({16{addr[8:6] == 3'd0}} & inst[0]) |
        ({16{addr[8:6] == 3'd1}} & inst[1]) |
        ({16{addr[8:6] == 3'd2}} & inst[2]) |
        ({16{addr[8:6] == 3'd3}} & inst[3]) |
        ({16{addr[8:6] == 3'd4}} & inst[4]) |
        ({16{addr[8:6] == 3'd5}} & inst[5]);
    wire [11:0] snapshot =
        ({12{lane == 3'd0}} & captured[0]) |
        ({12{lane == 3'd1}} & captured[1]) |
        ({12{lane == 3'd2}} & captured[2]) |
        ({12{lane == 3'd3}} & captured[3]) |
        ({12{lane == 3'd4}} & captured[4]) |
        ({12{lane == 3'd5}} & captured[5]);

    // ARM is sticky until reset or deselection. Both queues must be empty.
    wire arm_a;
    reg armed_a;
    wire can_arm_a = permit[1] && !status[1][10] && counts[19:16] == 1 &&
                     permit[0] && !status[0][10] && counts[23:20] == 1 &&
                     ui_prev[3] && ui_sync[3];
    always @(posedge clk) begin
        if (clear || !live) armed_a <= 0;
        else if (arm_a) armed_a <= 1;
    end

    wire [12:0] diag_status, diag_lo, diag_hi;
    wire [1:0] diag_op;
    wire [2:0] diag_fault;
    wire diag_abort;
    // Legacy C pinout until the first SWITCH. The initial C push
    // or SWITCH binds the connector orientation until park.
    reg c_selected, c_uart, c_flipped, c_fixed;
    wire c_switch, c_idle;
    proto_link #(.LANES(6)) link (
        .diag_status(diag_status), .diag_lo(diag_lo), .diag_hi(diag_hi),
        .diag_op(diag_op),
        .clk(clk), .clear(clear), .stb(ui_prev[0]), .din(ui_prev[1]),
        .cs_n(ui_prev[2]), .dout(reply), .live(live), .counts(counts),
        .addr(addr), .we(we), .wdata(wdata), .rdata(rdata),
        .c_idle(c_idle), .c_fixed(c_fixed), .c_flipped(c_flipped),
        .c_switch(c_switch),
        .can_arm_a(can_arm_a), .armed_a(armed_a), .arm_a(arm_a),
        .permit(permit), .cfg_write(cfg_write), .cfg_value(cfg_value),
        .lane(lane), .snapshot(snapshot), .sample_due(sample_due), .commit(commit), .push(push),
        .pop(pop), .data(data)
    );

    // Only C can exchange its two pads. Exchange both histories too.
    wire [1:0] c_now = c_flipped ? {u_sample[6],u_sample[7]} : u_sample[7:6];
    wire [1:0] c_prev = c_flipped ? {u_prev[6],u_prev[7]} : u_prev[7:6];
    // Local U0 and U1 are engine selectors 3 and 4. F uses UIO3/5.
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
    assign c_idle = permit[2] && !status[2][10] && counts[15:12] == 1 &&
                    enable[2] == 0 && dedicated[2][0];
    always @(posedge clk) begin
        if (park) begin
            c_selected <= 0;
            c_uart <= 0;
            c_flipped <= 0;
            c_fixed <= 0;
        end else begin
            if (c_switch || (push && lane == 3'd2)) c_fixed <= 1;
            if (c_switch) begin
                c_selected <= 1;
                c_uart <= data[0];
                c_flipped <= data[1];
            end
        end
    end
    wire [7:0] slot_value;
    wire [7:0] a_x, b_payload;
    wire a_commit, b_active, b_launch, b_error;
    state_port bridge (
        .clk(clk), .clear(park || !armed_a), .word_a(inst[0]),
        .x_a(a_x), .done_a(a_commit), .busy_b(b_active),
        .allow_b(ui_sync[5]), .fault_b(b_error), .slot_value(slot_value),
        .launch_b(b_launch), .payload_b(b_payload));
    // Bank-local taps, independent of the external pin assignment.
    diag_trace trace (
        .clk(clk), .clear(park || !armed_a), .op(diag_op), .index(data[5:0]),
        .sample({pins[0][0],pins[0][1],pins[0][3],dedicated[0][0]}),
        .abort_frame(diag_abort), .fault(diag_fault),
        .status(diag_status), .lo(diag_lo), .hi(diag_hi)
    );
    genvar i;
    generate for (i=0; i<6; i=i+1) begin : bank
        localparam [2:0] BANK_ID = i[2:0];
        wire selected = lane == BANK_ID;
        reg [11:0] captured_status;
        assign captured[i] = captured_status;
        always @(posedge clk) begin
            if (clear) captured_status <= 0;
            else if (sample_due && selected) captured_status <= status[i];
        end
        wire [3:0] count = counts[23-4*i -: 4];
        wire [5:0] pc;
        wire [7:0] tx_head, result;
        wire host_start, busy, stage, done;
        wire receive_b = i == 1 && armed_a;
        wire listen = i == 0 && armed_a;
        wire trigger = prev[i][0] && !pins[i][0];
        wire start = receive_b ? b_launch : listen ? (!park && !busy && trigger) : host_start;
        wire abort_frame = listen && busy && pins[i][0];
        wire [7:0] working_x;
        wire [2:0] fault;
        if (i == 0) begin : source
            assign a_x = working_x;
            assign a_commit = done;
            assign diag_fault = fault;
            assign diag_abort = abort_frame;
        end
        if (i == 1) begin : sink
            assign b_active = busy;
            assign b_error = |fault;
        end

        wire [5:0] next_row;
        wire request;
        wire addressed = !live && addr[8:6] == BANK_ID;
        wire wr = !clear && addressed && we;
        wire rd = !clear && (live ? request : addressed && !we);
`ifdef LAG_ONE
        wire [5:0] row = live ? pc : addr[5:0];
`else
        wire [5:0] row = live ? next_row : addr[5:0];
`endif
        RM_IHPSG13_1P_64x16_c2 program_store (
            .A_CLK(clk), .A_MEN(wr || rd), .A_REN(rd), .A_WEN(wr),
            .A_ADDR(row), .A_DIN(wdata), .A_DOUT(inst[i]), .A_DLY(1'b1)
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

        proto_queue fifo (
            .permit(permit[i]),
            .clk(clk), .clear(park || listen || receive_b), .count(count),
            .commit(commit && selected), .push(push && selected),
            .pop(pop && selected), .data(data), .snapshot(status[i]),
            .start(host_start), .tx_head(tx_head), .busy(busy), .stage(stage),
            .done(done), .fault(fault), .result(result)
        );
        proto_engine #(
            .IN_MASK(i == 0 ? 3'b011 : i < 4 ? 3'b001 : 3'b000),
            .OUT_MASK(i == 0 ? 3'b111 : i < 5 ? 3'b001 : 3'b000),
            .U_MASK((i == 2 || i == 5) ? 4'h3 : 4'h1),
            .IDLE(i == 5 ? 3'b000 : 3'b001)
        ) engine (
            .cfg(cfg), .cfg_valid(cfg_valid),
            .clk(clk), .clear(park || abort_frame), .start(start), .count(count),
            .seed_x(i == 2 ? {7'b0,c_uart} : 8'h00), .working_x(working_x),
            .tx_head(receive_b ? b_payload : listen ? 8'h00 : tx_head), .pc(pc), .next_row(next_row), .read_next(request), .instruction(inst[i]),
            .port_live(listen && !park), .slot_value(i==0 ? slot_value : 8'b0),
            .pins(pins[i]), .prev_pins(prev[i]), .dout(dedicated[i]),
            .u_data(drive[i]), .u_oe(enable[i]), .busy(busy), .stage(stage),
            .done(done), .fault(fault), .result(result)
        );
    end endgenerate

    // A selected UART cannot select the SPI peer. Mask the unused
    // physical enable even if a loaded program addresses that output.
    wire [1:0] c_oe = enable[2][1:0] &
                      (!c_selected ? 2'b11 : c_uart ? 2'b10 : 2'b01);
    wire [1:0] c_pad_oe = c_flipped ? {c_oe[0],c_oe[1]} : c_oe;
    wire [1:0] c_data = c_flipped ? {drive[2][0],drive[2][1]} : drive[2][1:0];
    wire c_cs = c_uart || dedicated[2][0];
    // Low to high, UO is HAAABECD and UIO is AEDFBFCC.
    assign uo_out = {park ? 7'b1111001 :
                     {dedicated[3][0], c_cs, dedicated[4][0],
                      dedicated[1][0], dedicated[0]}, !clear && reply};
    assign uio_out = park ? 8'b0 :
                     {c_data, drive[5][1], drive[1][0], drive[5][0],
                      drive[3][0], drive[4][0], drive[0][0]};
    assign uio_oe = park ? 8'b0 :
                    {c_pad_oe, enable[5][1], enable[1][0], enable[5][0],
                     enable[3][0], enable[4][0], enable[0][0]};
endmodule
`default_nettype wire
