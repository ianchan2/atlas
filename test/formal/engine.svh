// SPDX-License-Identifier: Apache-2.0
// Quantify over arbitrary instruction, sample, control and data streams.
// Only the launch count is constrained. Inputs may change during a job.
wire f_inv = ((od & pp) == 0) && ((od & u_data) == 0)
    && ((u_oe & ~(od | pp)) == 0)
    && (((od | pp | u_data | u_oe) & ~U_MASK) == 0)
    && ((dout & ~OUT_MASK) == 0)
    && (busy ? (bytes_left >= 1 && bytes_left <= 8) :
               (u_oe == 0 && dout == IDLE));
(* keep *) wire f_pre = clear || (f_inv && (busy || !start || (count >= 1 && count <= 8)));
reg [3:0] f_data, f_oe, f_left;
reg f_check, f_release, f_run, f_contract;
always @(posedge clk) begin
    f_data <= u_data;
    f_oe <= u_oe;
    f_check <= !clear;
    f_release <= clear || !busy || done || fault != 0;
    f_run <= !clear && (busy ? (!done && fault == 0) : start);
    f_left <= busy ? bytes_left - stage : count;
    f_contract <= (!stage || (busy && !clear && !done && !fault && bytes_left > 1))
        && (!done || (busy && !clear && !fault && bytes_left == 1))
        && (!fault || (busy && !clear && !execute))
        && (!(busy && !clear && deadline_due && age != 16'hffff) || fault == 5)
        && (!(busy && !clear && age == 16'hffff) || fault == 3);
end

// Engine clear, including listener abort, may scrub data. Other OE changes
// (including a local stop) must keep the corresponding data bit stable.
(* keep *) wire f_ok = f_inv && f_contract && busy == f_run
    && (!busy || bytes_left == f_left)
    && (!f_release || (u_oe == 0 && dout == IDLE))
    && (!f_check || (((u_data ^ f_data) & (u_oe ^ f_oe)) == 0));

(* keep *) wire f_driving = u_oe == 1 && fault == 4 && busy;
(* keep *) wire f_goal = f_ok && !busy && u_oe == 0 && dout == IDLE;
