// SPDX-License-Identifier: Apache-2.0
`default_nettype none
module proto_queue (
    input wire clk, clear,
    input wire [3:0] count,
    input wire commit, push, pop,
    input wire [7:0] data,
    output wire [11:0] snapshot,
    input wire paused, step, recover, purge,
    output wire recoverable, purgeable,
    output wire start, permit, drained, room, available, failed_head, launchable,
    output wire [7:0] forward_data,
    output wire [7:0] tx_head,
    input wire busy, stage, done,
    input wire [2:0] fault,
    input wire [7:0] result
);
    reg [7:0] tx [0:7];
    reg [8:0] rx [0:7];
    reg [2:0] tx_rd, tx_wr, rx_rd, rx_wr;
    reg [3:0] tx_used, rx_used;
    reg [2:0] staged;
    reg stopped;
    wire failed = |fault;
    wire [3:0] space = 4'd8 - rx_used;
    assign purgeable = stopped && !busy && rx_used == 0;
    assign recoverable = purgeable && tx_used == 0;
    assign permit = !clear && !busy && !stopped && tx_used == 0;
    assign drained = permit && rx_used == 0;
    assign room = !stopped && tx_used < 8;
    assign available = rx_used != 0 && !rx[rx_rd][8];
    assign failed_head = rx_used != 0 && rx[rx_rd][8];
    assign forward_data = rx[rx_rd][7:0];
    assign start = launchable && ((!paused && !commit) || step);
    assign launchable = !clear && !busy && !stopped &&
                   count != 0 && tx_used >= count && space >= count;
    assign tx_head = tx[tx_rd];

    wire [3:0] discard = count - 4'd1 - {1'b0,staged};
    wire [3:0] consume = failed ? discard : {3'b0, start || stage};
    wire [3:0] publish = failed ? 4'd1 : (done ? count : 4'd0);
    wire [8:0] entry = failed ? {1'b1,5'b0,fault} : {1'b0,result};
    wire [2:0] write_pos = failed ? rx_wr : rx_wr + staged;

    wire ready = !stopped && !failed && (tx_used < 8 || start || stage);
    wire valid = rx_used != 0 || done || failed;
    wire bypass = rx_used == 0 && (failed || (done && staged == 0));
    wire [8:0] head = bypass ? entry : rx[rx_rd];
    assign snapshot = {ready, valid, valid ? head : 9'b0, 1'b0};

    always @(posedge clk) begin
        if (clear) begin
            tx_rd <= 0;
            tx_wr <= 0;
            rx_rd <= 0;
            rx_wr <= 0;
            tx_used <= 0;
            rx_used <= 0;
            staged <= 0;
            stopped <= 0;
        end else begin
            if (push) begin
                tx[tx_wr] <= data;
                tx_wr <= tx_wr + 1'b1;
            end
            tx_rd <= tx_rd + consume[2:0];
            tx_used <= tx_used + {3'b0,push} - consume;
            // Stopped, no publication outstanding, host has drained
            // the fault. Only the explicit purge may drop queued TX.
            if (purge && purgeable) begin
                tx_rd <= tx_wr;
                tx_used <= 0;
            end
            if (pop) rx_rd <= rx_rd + 1'b1;
            if (stage || done || failed) rx[write_pos] <= entry;
            if (stage) staged <= staged + 1'b1;
            if (done || failed) staged <= 0;
            if (failed) stopped <= 1;
            else if (recover && recoverable) stopped <= 0;
            rx_wr <= rx_wr + publish[2:0];
            rx_used <= rx_used + publish - {3'b0,pop};
        end
    end
`ifdef FORMAL
    reg history = 0;
    always @(posedge clk) begin
        history <= 1;
        if (!history) assume(clear);
        if (history && !$past(clear)) begin
            assume(count == $past(count));
            assume(busy == $past(start || (busy && !failed && !done)));
        end else assume(!busy);
        if (!clear) begin
            assume(count >= 1 && count <= 8);
            if (push) assume(tx_used < 8);
            if (pop) assume(rx_used != 0);
            if (stage) assume(busy && !done && !failed && {1'b0,staged}+1 < count);
            if (done) assume(busy && !failed && {1'b0,staged}+1 == count);
            if (failed) assume(busy);
        end
        if (history) begin
            if (step) assume(paused && commit);
            if (permit) assert(!start && !stopped && !busy && !clear && tx_used == 0);
            assert(tx_used <= 8 && rx_used <= 8);
            assert(tx_wr == tx_rd + tx_used[2:0]);
            assert(rx_wr == rx_rd + rx_used[2:0]);
            assert(!start || ((!commit || step) && !busy && !stopped && tx_used >= count && space >= count));
            if ($past(clear)) assert(!stopped && staged == 0 && tx_used == 0 && rx_used == 0);
            if (busy) begin
                assert(!stopped && {1'b0,staged} < count);
                assert(discard <= tx_used && count <= space);
            end else assert(staged == 0);
            if ($past(failed && !clear)) assert(stopped && !start);
            if ($past(stage && !clear)) assert(rx_used == $past(rx_used) - $past(pop));
            cover(busy && staged == 2 && failed && !clear && push);
            cover(rx_used == 8 && tx_used != 0);
            cover(step && start);
            cover(push && !commit && pop);
            assert(!paused || !start || step);
        end
    end
`endif
endmodule
`default_nettype wire
