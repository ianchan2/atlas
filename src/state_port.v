// SPDX-License-Identifier: Apache-2.0
`default_nettype none
module state_port(
    input wire clk, clear,
    input wire [15:0] word_a,
    input wire [7:0] x_a,
    input wire done_a,
    input wire busy_b, allow_b, fault_b,
    output reg [15:0] issue_a,
    output wire launch_b,
    output reg [7:0] payload_b
);
    reg [7:0] slots [0:3];
    reg full, rejected, failed;
    wire [1:0] addr = word_a[1:0];
    wire local_end = word_a[15:2] == 14'h3144;
    wire dispatch_end = word_a[15:2] == 14'h3148;
    wire room = !full || launch_b;
    wire accept = done_a && dispatch_end && room;
    assign launch_b = !clear && full && allow_b && !busy_b;

    always @* begin
        issue_a = word_a;
        if (!clear) begin
            if (word_a[15:2] == 14'h3140) issue_a = {8'hc1,slots[addr]};
            if (local_end || dispatch_end || word_a == 16'hc531) issue_a = 16'h0000;
            if (word_a == 16'hc530) issue_a = {12'hc10, failed, rejected, busy_b, full};
        end
    end
    always @(posedge clk) begin
        if (clear) begin
            slots[0] <= 0;
            slots[1] <= 0;
            slots[2] <= 0;
            slots[3] <= 0;
            full <= 0;
            payload_b <= 0;
            rejected <= 0;
            failed <= 0;
        end else begin
            if (done_a && word_a == 16'hc531) begin
                rejected <= 0;
                failed <= 0;
            end
            if (fault_b) failed <= 1;
            if (done_a && dispatch_end && !room) rejected <= 1;
            if ((done_a && local_end) || accept) slots[addr] <= x_a;
            if (accept) begin
                full <= 1;
                payload_b <= x_a;
            end else if (launch_b) begin
                full <= 0;
                payload_b <= 0;
            end
        end
    end
endmodule
`default_nettype wire
