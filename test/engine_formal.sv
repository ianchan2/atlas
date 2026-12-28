// SPDX-License-Identifier: Apache-2.0
// Port-only safety properties for the narrowest map (lane C). All inputs,
// including instruction, count and both pin samples, can vary every tick.
// No assumption about a valid program, stable fetch, or queue cooperation.
`default_nettype none
module engine_formal (
    input wire clk, clear, start,
    input wire [3:0] count,
    input wire [7:0] tx_head,
    input wire [8:0] cfg,
    input wire cfg_valid,
    input wire [15:0] instruction,
    input wire [6:0] pins, prev_pins
);
    wire [5:0] pc;
    wire [2:0] dout, fault;
    wire [3:0] u_data, u_oe;
    wire busy, stage, done;
    wire [7:0] result;
    proto_engine #(
        .IN_MASK(3'b001), .OUT_MASK(3'b001), .IDLE(3'b001), .U_MASK(4'b0011)
    ) dut (.*);

    wire launch = !clear && !busy && start;
    wire failed = fault != 0;
    wire parked = !busy && dout == 3'b001 && u_oe == 0;
    reg history = 0;

    always @(posedge clk) begin
        if (!history) assume(clear);
        history <= 1;

        // Events are sampled by the queue on this edge.
        assert(!(stage && done));
        assert(!(failed && (stage || done)));
        if (clear || !busy) assert(!(stage || done || failed));
        if (stage) assert(instruction == 16'hc001);
        if (done) assert(instruction == 16'h0000);

        if (history) begin
            // Observe the registered consequences one edge later.
            if ($past(clear)) assert(parked && u_data == 0 && pc == 0 && result == 0);
            if ($past(launch)) begin
                assert(busy && pc == 0 && result == 0);
                assert(dout == 3'b001 && u_oe == 0 && u_data == 0);
                if (!clear && instruction == 16'hc0d0)
                    assert(fault == (cfg_valid ? 3'd0 : 3'd4));
            end
            if ($past(done || failed)) assert(parked && u_data == $past(u_data));
            if (!busy) assert(parked);
            assert(dout[2:1] == 0 && u_data[3:2] == 0 && u_oe[3:2] == 0);

            // Every disabled-to-enabled transition preserves the preset.
            assert((u_oe & ~$past(u_oe) & (u_data ^ $past(u_data))) == 0);

            // Exercise actual transfer, push-pull enable and a fault while
            // driving. Selector 5 names U2, outside lane C's ownership.
            cover($past(stage && result != 0) && done && u_oe[0]);
            cover(u_oe[0] && !$past(u_oe[0]) && u_data[0]);
            cover(u_oe[0] && instruction == 16'h1a00 && fault == 4);
            cover($past(launch) && instruction == 16'hc0d0 && !cfg_valid && fault == 4);
            cover($past(launch) && instruction == 16'hc0d0 && !clear &&
                  cfg_valid && cfg == 511 && !failed);
        end
    end
endmodule
`default_nettype wire
