// SPDX-License-Identifier: Apache-2.0
// The count contract starts as two groups, A-D and E-F, sent in order.
wire [5:0] good_counts;
genvar j;
generate for (j=0;j<6;j=j+1) begin : c
    wire [3:0] n = counts[j*4+:4];
    assign good_counts[j] = n >= 1 && n <= 8;
end endgenerate
wire p_valid = live ? &good_counts :
    state == IDLE ? 1'b1 :
    state == LOAD && (word_index == 2045 || word_index == 2046) ? 1'b1 :
    state == LOAD && word_index == 2047 ? &good_counts[5:2] :
    (state == LOAD || state == VERIFY || state == GO || state == PENDING) && &good_counts;
// Check necessity as well as exclusion. This proves the link interface only.
wire p_edge = !clear && !cs_n && stb && !prev_stb && state == LOAD &&
    bit_index == 15 && age < 63 && word_index < 1536;
reg p_write;
always @(posedge clk) p_write <= (we == p_edge)
    && (!p_edge || (addr == word_index && wdata == {shift[14:0],din}));
(* keep *) wire p_pre = clear || p_valid;
(* keep *) wire p_ok = p_valid && p_write;
