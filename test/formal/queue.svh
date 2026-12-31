// SPDX-License-Identifier: Apache-2.0
// The external engine may stall forever. Its busy interval is tracked here.
// Occupancy, pointer distances and outstanding reservations form the invariant.
reg f_running;
reg [3:0] f_size;
wire [3:0] f_left = f_size - 1'b1 - {1'b0,staged};
wire f_inv = tx_used <= 8 && rx_used <= 8
    && tx_wr == tx_rd + tx_used[2:0] && rx_wr == rx_rd + rx_used[2:0]
    && (f_running ? (!stopped && f_size >= 1 && f_size <= 8 &&
                     {1'b0,staged} < f_size && tx_used >= f_left &&
                     {1'b0,rx_used} + {1'b0,f_size} <= 5'd8) : staged == 0);
wire f_err = fault != 0;
wire f_fit = !clear && !f_running && !stopped && tx_used >= count
             && {1'b0,rx_used} + {1'b0,count} <= 5'd8;
wire f_go = f_fit && (step || !(paused || commit));
(* keep *) wire f_env = clear || (
    count >= 1 && count <= 8 && busy == f_running && (!busy || count == f_size)
    && (!push || tx_used < 8 || f_go || stage) && (!pop || rx_used > 0)
    && !(push && purge && stopped && rx_used == 0)
    && (!stage || (busy && !done && !f_err && f_left > 0))
    && (!done || (busy && !f_err && f_left == 0)) && (!f_err || busy));
(* keep *) wire f_pre = clear || (f_inv && f_env);

// Predict both queues from logical distances, independently of their write
// pointers. Check every cell, including unpublished results and older jobs.
wire f_purge = purge && stopped && rx_used == 0;
wire [3:0] f_drop = f_err ? f_left : {3'b0,f_go || stage};
wire [3:0] f_add = f_err ? 4'd1 : done ? f_size : 4'd0;
wire [2:0] f_end_tx = tx_rd + tx_used[2:0];
wire [2:0] f_end_rx = rx_rd + rx_used[2:0];
wire [2:0] f_dest = f_err ? f_end_rx : f_end_rx + staged;
wire [8:0] f_entry = f_err ? (9'h100 | {6'b0,fault}) : {1'b0,result};
reg [4:0] f_tx_count, f_rx_count;
reg [2:0] f_tx_front, f_rx_front, f_stage;
reg f_stop, f_check_cells, f_iface;
wire [7:0] f_cells;
genvar j;
generate for (j=0; j<8; j=j+1) begin : monitor_cell
    reg [7:0] tx_next;
    reg [8:0] rx_next;
    always @(posedge clk) begin
        tx_next <= push && f_end_tx == j ? data : tx[j];
        rx_next <= (stage || done || f_err) && f_dest == j ? f_entry : rx[j];
    end
    assign f_cells[j] = tx[j] == tx_next && rx[j] == rx_next;
end endgenerate

wire f_can_write = !stopped && !f_err && (tx_used != 8 || f_go || stage);
wire f_valid = rx_used > 0 || f_add != 0;
wire [8:0] f_value = rx_used > 0 || (done && f_size > 1) ? rx[rx_rd] :
                     f_valid ? f_entry : 9'd0;
always @(posedge clk) begin
    f_check_cells <= !clear;
    f_iface <= clear || (start == f_go && launchable == f_fit
        && room == (!stopped && tx_used < 8)
        && available == (rx_used > 0 && !rx[rx_rd][8])
        && failed_head == (rx_used > 0 && rx[rx_rd][8])
        && (rx_used == 0 || forward_data == rx[rx_rd][7:0])
        && (tx_used == 0 || tx_head == tx[tx_rd])
        && snapshot == {f_can_write,f_valid,f_value,1'b0});
    if (clear) begin
        f_running <= 0;
        f_tx_count <= 0;
        f_rx_count <= 0;
        f_tx_front <= 0;
        f_rx_front <= 0;
        f_stage <= 0;
        f_stop <= 0;
    end else begin
        f_running <= f_go || (f_running && !done && !f_err);
        if (f_go) f_size <= count;
        f_tx_count <= f_purge ? 0 : {1'b0,tx_used} + push - f_drop;
        f_rx_count <= {1'b0,rx_used} + f_add - pop;
        f_tx_front <= f_purge ? f_end_tx : tx_rd + f_drop[2:0];
        f_rx_front <= rx_rd + pop;
        f_stage <= done || f_err ? 0 : staged + stage;
        f_stop <= f_err || (stopped && !(recover && rx_used == 0 && tx_used == 0));
    end
end
(* keep *) wire f_ok = f_inv && f_iface && (!f_check_cells || (&f_cells))
    && tx_used == f_tx_count && rx_used == f_rx_count
    && tx_rd == f_tx_front && rx_rd == f_rx_front && staged == f_stage && stopped == f_stop;

(* keep *) wire f_fault_goal = f_ok && stopped && tx_used == 1 && rx_used == 1
    && failed_head && forward_data == 5 && tx_head == 8'ha5;
(* keep *) wire f_full_goal = f_ok && !stopped && tx_used == 4 && rx_used == 8
    && !busy && !launchable && available && forward_data == 8'h11;
