// SPDX-License-Identifier: Apache-2.0
// Uninitialized synchronous storage for the two wrapper configurations only.
// No device timing, partial writes or BIST. Only the serial loader fills code.
module RM_IHPSG13_1P_512x16_c2_bm_bist (
    input A_CLK, A_MEN, A_REN, A_WEN, A_DLY,
    input [8:0] A_ADDR, A_BIST_ADDR,
    input [15:0] A_DIN, A_BM, A_BIST_DIN, A_BIST_BM,
    input A_BIST_CLK, A_BIST_EN, A_BIST_MEN, A_BIST_WEN, A_BIST_REN,
    output reg [15:0] A_DOUT);
    reg [15:0] words [0:511];
    always @(posedge A_CLK) begin
        if (A_BIST_EN !== 0 || A_BM !== 16'hffff) $fatal(1, "unsupported SRAM mode");
        if (A_MEN && A_WEN && A_REN) $fatal(1, "simultaneous read and write");
        if (A_MEN && A_WEN) words[A_ADDR] <= A_DIN;
        if (A_MEN && A_REN) A_DOUT <= words[A_ADDR];
    end
endmodule

module RM_IHPSG13_1P_64x16_c2 (
    input A_CLK, A_MEN, A_REN, A_WEN, A_DLY,
    input [5:0] A_ADDR, input [15:0] A_DIN,
    output reg [15:0] A_DOUT);
    reg [15:0] words [0:63];
    always @(posedge A_CLK) begin
        if (A_MEN && A_WEN && A_REN) $fatal(1, "simultaneous read and write");
        if (A_MEN && A_WEN) words[A_ADDR] <= A_DIN;
        if (A_MEN && A_REN) A_DOUT <= words[A_ADDR];
    end
endmodule
