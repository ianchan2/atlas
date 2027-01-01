// SPDX-License-Identifier: Apache-2.0
// Policy at the queue interface after a fault. One action per active edge.
// Remaining actions = each RX pop, optional TX discard, and one recovery.
wire [3:0] cost = rx_used + (tx_used != 0) + stopped;
wire needs_pop = rx_used != 0;
wire needs_drop = !needs_pop && tx_used != 0;
wire needs_recover = !needs_pop && tx_used == 0;
wire request = pop == needs_pop && purge == needs_drop && recover == needs_recover;
wire quiet = !clear && !busy && !push && !stage && !done && fault == 0;
(* keep *) wire p_pre = quiet && stopped && tx_used <= 8 && rx_used <= 8 && request;
reg [3:0] next_cost, want_rx, want_tx;
reg admissible;
always @(posedge clk) begin
    next_cost <= cost - 1'b1;
    want_rx <= needs_pop ? rx_used - 1'b1 : 0;
    want_tx <= needs_drop ? 0 : tx_used;
    admissible <= !start && (!purge || purgeable) && (!recover || recoverable);
end
(* keep *) wire p_ok = admissible && cost == next_cost && tx_used == want_tx && rx_used == want_rx &&
    (next_cost != 0 ? stopped : (!stopped && tx_used == 0 && rx_used == 0));
