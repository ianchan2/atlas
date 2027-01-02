// SPDX-License-Identifier: Apache-2.0
// Read-only simulation probe. "done" is sampled before the rising edge.
module observe (
    input wire [7:0] ui_in, uio_in,
    input wire clk, ena, rst_n,
    output wire [7:0] uo_out, uio_out, uio_oe,
    output wire [5:0] finished
);
    tt_um_ianchan2_proto chip(.*);
    assign finished = {chip.bank[5].done, chip.bank[4].done, chip.bank[3].done,
                       chip.bank[2].done, chip.bank[1].done, chip.bank[0].done};
endmodule
