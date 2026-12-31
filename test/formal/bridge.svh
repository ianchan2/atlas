// SPDX-License-Identifier: Apache-2.0
// Independent two-entry FIFO and slot specification. Observe all bytes,
// including a tail which cannot yet be read at the output.
reg [1:0] f_n;
reg [7:0] f_first, f_second, f_slot [0:3];
reg f_reject, f_fail;
wire f_take = !clear && f_n != 0 && !busy_b && allow_b && !f_fail;
wire f_send = done_a && (word_a & 16'hfffc) == 16'hc520;
wire f_store = done_a && (word_a & 16'hfffc) == 16'hc510;
wire f_reset_status = done_a && word_a == 16'hc531;
wire [1:0] f_left = f_n - {1'b0,f_take};
wire f_admit = f_send && f_left < 2;

always @(posedge clk) begin
    if (clear) begin
        f_n <= 0;
        f_reject <= 0;
        f_fail <= 0;
    end else begin
        f_n <= f_left + {1'b0,f_admit};
        if (f_take) f_first <= f_second;
        if (f_admit) begin
            if (f_left == 0) f_first <= x_a;
            else f_second <= x_a;
        end
        f_reject <= (f_send && !f_admit) || (f_reject && !f_reset_status);
        f_fail <= fault_b || (f_fail && !f_reset_status);
    end
end

wire [3:0] f_slots_ok;
genvar j;
generate for (j=0; j<4; j=j+1) begin : monitor_slot
    always @(posedge clk)
        if (clear) f_slot[j] <= 0;
        else if ((f_store || f_admit) && word_a[1:0] == j) f_slot[j] <= x_a;
    assign f_slots_ok[j] = slots[j] == f_slot[j];
end endgenerate

(* keep *) wire f_ok = f_n <= 2 && full == (f_n > 0) && tail_valid == (f_n == 2)
    && (f_n == 0 || payload_b == f_first) && (f_n != 2 || tail == f_second)
    && (&f_slots_ok) && rejected == f_reject && failed == f_fail
    && launch_b == f_take
    && slot_value == (word_a[5] ? {3'b0,f_n == 2,f_fail,f_reject,busy_b,f_n > 0}
                                 : f_slot[word_a[1:0]]);
(* keep *) wire f_pre = clear || f_ok;

// After clear, enqueue 11 and 22, refuse 33, launch 11 and take 44.
// The identical schedule is also used on a deliberately broken copy.
(* keep *) wire f_goal = f_ok && f_n == 2 && rejected && payload_b == 8'h22
    && tail == 8'h44 && slots[0] == 8'h44;
(* keep *) wire f_lost = f_n == 2 && f_second == 8'h44 && tail == 8'h22
    && tail_valid && payload_b == 8'h22 && slots[0] == 8'h44;
