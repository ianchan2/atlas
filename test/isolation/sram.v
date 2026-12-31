// SPDX-License-Identifier: Apache-2.0
// Only port declarations. The miter checks the neighbor SRAM protocol at this cut.
(* blackbox *) module RM_IHPSG13_1P_512x16_c2_bm_bist (
 input A_CLK, A_MEN, A_REN, A_WEN, A_DLY,
 input [8:0] A_ADDR, A_BIST_ADDR,
 input [15:0] A_DIN, A_BM, A_BIST_DIN, A_BIST_BM,
 input A_BIST_CLK, A_BIST_EN, A_BIST_MEN, A_BIST_WEN, A_BIST_REN,
 output [15:0] A_DOUT);
endmodule
(* blackbox *) module RM_IHPSG13_1P_64x16_c2 (
 input A_CLK, A_MEN, A_REN, A_WEN, A_DLY,
 input [5:0] A_ADDR, input [15:0] A_DIN, output [15:0] A_DOUT);
endmodule
