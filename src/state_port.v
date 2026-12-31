// SPDX-License-Identifier: Apache-2.0
`default_nettype none
module state_port(
    input wire clk, clear,
    input wire [15:0] word_a,
    input wire [7:0] x_a,
    input wire done_a,
    input wire busy_b, allow_b, fault_b,
    output wire [7:0] slot_value,
    output wire launch_b,
    output reg [7:0] payload_b
);
    reg [7:0] slots [0:3];
    reg full, tail_valid, rejected, failed;
    reg [7:0] tail;
    wire [1:0] addr = word_a[1:0];
    wire local_end = word_a[15:2] == 14'h3144;
    wire dispatch_end = word_a[15:2] == 14'h3148;
    wire room = !tail_valid || launch_b;
    wire accept = done_a && dispatch_end && room;
    assign launch_b = !clear && full && allow_b && !busy_b && !failed;

    assign slot_value = word_a[5] ? {3'b0,tail_valid,failed,rejected,busy_b,full} : slots[addr];
    always @(posedge clk) begin
        if (clear) begin
            slots[0] <= 0;
            slots[1] <= 0;
            slots[2] <= 0;
            slots[3] <= 0;
            full <= 0;
            tail_valid <= 0;
            tail <= 0;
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
            if (launch_b) begin
                full <= tail_valid || accept;
                payload_b <= tail_valid ? tail : x_a;
                tail_valid <= tail_valid && accept;
                if (accept) tail <= x_a;
            end else if (accept) begin
                full <= 1;
                if (!full) payload_b <= x_a;
                else begin
                    tail_valid <= 1;
                    tail <= x_a;
                end
            end
        end
    end
endmodule
`default_nettype wire
