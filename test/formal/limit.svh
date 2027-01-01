// SPDX-License-Identifier: Apache-2.0
// Count down from an independent launch budget. Deadline configuration must
// remain stable until completion. The watchdog does not need a responsive peer.
reg [16:0] credit;
reg [6:0] code;
function [16:0] budget;
    input [6:0] c;
    begin budget = c == 127 ? 17'd65536 : (17'd1 + c)*8 + 1; end
endfunction
wire final_tick = credit == 1;
wire relation = !busy || (credit != 0 && credit <= budget(code) && credit + {1'b0,age} == budget(code)
    && deadline_due == (code != 127 && final_tick));
(* keep *) wire p_pre = clear || (relation && (!busy || deadline_code == code));

reg p_busy, p_stop, p_boundary;
always @(posedge clk) begin
    if (!busy) begin
        code <= deadline_code;
        credit <= budget(deadline_code);
    end else credit <= credit - 1'b1;
    p_busy <= !clear && (busy ? !(done || fault != 0) : start);
    p_stop <= clear || (busy && (done || fault != 0));
    p_boundary <= clear || !busy || !final_tick ||
        (fault == (code == 127 ? 3 : 5) && !done && !execute && !stage);
end
(* keep *) wire p_ok = relation && p_boundary && busy == p_busy &&
    (!p_stop || (u_oe == 0 && dout == IDLE));
