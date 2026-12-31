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

    // Use all three selector bits. Neither invalid code aliases a bank.
    wire [15:0] rdata = addr[8:6] == 3'd0 ? inst[0] :
                        addr[8:6] == 3'd1 ? inst[1] :
                        addr[8:6] == 3'd2 ? inst[2] :
                        addr[8:6] == 3'd3 ? inst[3] :
                        addr[8:6] == 3'd4 ? inst[4] :
                        addr[8:6] == 3'd5 ? inst[5] : 16'b0;
    wire [11:0] snapshot = lane == 3'd0 ? status[0] :
                           lane == 3'd1 ? status[1] :
                           lane == 3'd2 ? status[2] :
                           lane == 3'd3 ? status[3] :
                           lane == 3'd4 ? status[4] :
                           lane == 3'd5 ? status[5] : 12'b0;

    proto_link #(.LANES(6)) link (
        .clk(clk), .clear(clear), .stb(ui_prev[0]), .din(ui_prev[1]),
        .cs_n(ui_prev[2]), .dout(reply), .live(live), .counts(counts),
        .addr(addr), .we(we), .wdata(wdata), .rdata(rdata),
        .permit(permit), .cfg_write(cfg_write), .cfg_value(cfg_value),
        .lane(lane), .snapshot(snapshot), .commit(commit), .push(push),
        .pop(pop), .data(data)
    );

    // All pin positions are physical constants. No run-time crossbar.
    // Local U0 and U1 are engine selectors 3 and 4. F uses UIO3/5.
    wire [6:0] pins [0:5];
    wire [6:0] prev [0:5];
    assign pins[0] = {3'b0, u_sample[0], 1'b0, ui_sync[4:3]};
    assign pins[1] = {3'b0, u_sample[4], 2'b0, ui_sync[5]};
    assign pins[2] = {2'b0, u_sample[7:6], 2'b0, ui_sync[7]};
    assign pins[3] = {3'b0, u_sample[2], 2'b0, ui_sync[6]};
    assign pins[4] = {3'b0, u_sample[1], 3'b0};
    assign pins[5] = {2'b0, u_sample[5], u_sample[3], 3'b0};
    assign prev[0] = {3'b0, u_prev[0], 1'b0, ui_prev[4:3]};
    assign prev[1] = {3'b0, u_prev[4], 2'b0, ui_prev[5]};
    assign prev[2] = {2'b0, u_prev[7:6], 2'b0, ui_prev[7]};
    assign prev[3] = {3'b0, u_prev[2], 2'b0, ui_prev[6]};
    assign prev[4] = {3'b0, u_prev[1], 3'b0};
    assign prev[5] = {2'b0, u_prev[5], u_prev[3], 3'b0};

    wire [2:0] dedicated [0:5];
    wire [3:0] drive [0:5];
    wire [3:0] enable [0:5];
    wire park = clear || !live;
    genvar i;
    generate for (i=0; i<6; i=i+1) begin : bank
        localparam [2:0] BANK_ID = i[2:0];
        wire selected = lane == BANK_ID;
        wire [3:0] count = counts[23-4*i -: 4];
        wire [5:0] pc;
        wire [7:0] tx_head, result;
        wire start, busy, stage, done;
        wire [2:0] fault;

        // Preserve the full six-bit PC. Reject aliasing after a branch,
        // return or fallthrough. The first out-of-range issue faults.
        localparam integer ROW_BITS = (i == 2) ? 6 : (i == 0 || i == 5) ? 5 : 4;
        wire valid_pc = ROW_BITS == 6 || (ROW_BITS == 5 ? !pc[5] : ~|pc[5:4]);
        wire valid_row = ROW_BITS == 6 || (ROW_BITS == 5 ? !addr[5] : ~|addr[5:4]);
        reg [15:0] words [0:(1 << ROW_BITS)-1];
        always @(posedge clk)
            if (we && !live && !clear && addr[8:6] == BANK_ID && valid_row)
                words[addr[ROW_BITS-1:0]] <= wdata;

        // VERIFY consumes data on a sampled STB rise. The preceding low
        // captures the current row here. LOAD still writes directly above.
        // GO and PENDING have a masked header address before live rises.
        reg [ROW_BITS-1:0] loader_row;
        always @(posedge clk) begin
            if (clear || live || addr[8:6] != BANK_ID || !valid_row)
                loader_row <= {ROW_BITS{1'b0}};
            else
                loader_row <= addr[ROW_BITS-1:0];
        end
        wire [ROW_BITS-1:0] fetch = pc[ROW_BITS-1:0] | loader_row;
        assign inst[i] = valid_pc ? words[fetch] : 16'hffff;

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
            .clk(clk), .clear(park), .count(count),
            .commit(commit && selected), .push(push && selected),
            .pop(pop && selected), .data(data), .snapshot(status[i]),
            .start(start), .tx_head(tx_head), .busy(busy), .stage(stage),
            .done(done), .fault(fault), .result(result)
        );
        proto_engine #(
            .IN_MASK(i == 0 ? 3'b011 : i < 4 ? 3'b001 : 3'b000),
            .OUT_MASK(i == 0 ? 3'b111 : i < 5 ? 3'b001 : 3'b000),
            .U_MASK((i == 2 || i == 5) ? 4'h3 : 4'h1),
            .IDLE(i == 5 ? 3'b000 : 3'b001)
        ) engine (
            .cfg(cfg), .cfg_valid(cfg_valid),
            .clk(clk), .clear(park), .start(start), .count(count),
            .tx_head(tx_head), .pc(pc), .instruction(inst[i]),
            .pins(pins[i]), .prev_pins(prev[i]), .dout(dedicated[i]),
            .u_data(drive[i]), .u_oe(enable[i]), .busy(busy), .stage(stage),
            .done(done), .fault(fault), .result(result)
        );
    end endgenerate

    // Low to high, UO is HAAABECD and UIO is AEDFBFCC.
    assign uo_out = {park ? 7'b1111001 :
                     {dedicated[3][0], dedicated[2][0], dedicated[4][0],
                      dedicated[1][0], dedicated[0]}, !clear && reply};
    assign uio_out = park ? 8'b0 :
                     {drive[2][1:0], drive[5][1], drive[1][0], drive[5][0],
                      drive[3][0], drive[4][0], drive[0][0]};
    assign uio_oe = park ? 8'b0 :
                    {enable[2][1:0], enable[5][1], enable[1][0], enable[5][0],
                     enable[3][0], enable[4][0], enable[0][0]};
endmodule
`default_nettype wire
