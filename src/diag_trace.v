// SPDX-License-Identifier: Apache-2.0
// Based on listener-round/trace/event_ring.v. One extra 64x16 single-port
// macro, fixed fault/abort trigger, read only when stopped. No lane outputs.
`default_nettype none
module diag_trace (
    input wire clk, clear,
    input wire [3:0] sample,
    input wire abort_frame,
    input wire [2:0] fault,
    input wire [1:0] op,   // accepted only: 0 idle, 1 arm, 2 halt, 3 fetch
    input wire [5:0] index,
    output wire [12:0] status, lo, hi
);
    // Keep lane combinational logic off the capture SRAM's enable/data cone.
    // If ARM closes at edge a, anchor at a-1 and observe [a, HALT).
    reg [3:0] tap;
    reg aborted;
    reg [2:0] error;
    always @(posedge clk) begin
        tap <= sample;
        aborted <= abort_frame;
        error <= fault;
    end

    reg running, triggered;
    reg [2:0] cause;
    reg [6:0] count;
    reg [5:0] head;
    reg [3:0] previous, after;
    reg [10:0] elapsed;
    wire arm = op == 2'd1;
    wire halt = op == 2'd2;
    wire hit = !triggered && (aborted || (|error));
    wire [10:0] dt = elapsed + 11'd1;
    wire record = tap != previous || hit || (&dt);
    wire write = !clear && (arm || (running && record));
    wire read = !clear && op == 2'd3 && !running && {1'b0,index} < count;
    wire [5:0] oldest = count[6] ? head : 6'b0;
    wire [5:0] row = write ? (arm ? 6'b0 : head) : oldest + index;
    wire [15:0] entry = {arm ? 11'b0 : dt, !arm && hit, tap};
    wire [15:0] raw;
    RM_IHPSG13_1P_64x16_c2 events (
        .A_CLK(clk), .A_MEN(read || write), .A_REN(read), .A_WEN(write),
        .A_DIN(entry), .A_DOUT(raw), .A_ADDR(row), .A_DLY(1'b1)
    );
    always @(posedge clk) begin
        if (clear) begin
            running <= 0;
            triggered <= 0;
            cause <= 0;
            count <= 0;
            head <= 0;
            previous <= 0;
            elapsed <= 0;
            after <= 0;
        end else if (arm) begin
            running <= 1;
            triggered <= 0;
            cause <= 0;
            count <= 1;
            head <= 1;
            previous <= tap;
            elapsed <= 0;
            after <= 0;
        end else if (running) begin
            previous <= tap;
            elapsed <= record ? 11'b0 : dt;
            if (halt) running <= 0;
            if (record) begin
                head <= head + 1'b1;
                if (!count[6]) count <= count + 1'b1;
                if (hit) begin
                    triggered <= 1;
                    cause <= error;
                    after <= 8;
                end else if (triggered) begin
                    after <= after - 1'b1;
                    if (after == 1) running <= 0;
                end
            end
        end
    end

    // Register a whole SRAM word before serializing either byte.
    reg pending, valid;
    reg [5:0] tag;
    reg [15:0] result;
    always @(posedge clk) begin
        if (clear || arm) begin
            pending <= 0;
            valid <= 0;
            tag <= 0;
            result <= 0;
        end else begin
            pending <= read;
            if (read) begin
                valid <= 0;
                tag <= index;
            end else if (pending) begin
                valid <= 1;
                result <= raw;
            end
        end
    end
    assign status = {cause,valid,triggered,running,count};
    assign lo = valid ? {tag[5:3],2'b01,result[7:0]} : 13'b0;
    assign hi = valid ? {tag[2:0],2'b11,result[15:8]} : 13'b0;
endmodule
`default_nettype wire
