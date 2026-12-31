// SPDX-License-Identifier: Apache-2.0
// Based on integrate/revised/diag_trace.v. One read-only observer, one
// 64x16 single-port ring. Hold lane and trigger settings stable while running.
`default_nettype none
module diag_trace (
    input wire clk, clear,
    input wire [3:0] sample,
    input wire abort_frame,
    input wire [2:0] fault,
    input wire [7:0] pc,
    input wire busy,
    input wire [7:0] trigger_pc,
    input wire [1:0] trigger_mode,
    input wire [1:0] op,   // accepted only: 0 idle, 1 arm, 2 halt, 3 fetch
    input wire [5:0] index,
    output reg [11:0] observed,
    output wire [12:0] status, lo, hi
);
    // Keep lane combinational logic off the capture SRAM's enable/data cone.
    // If ARM closes at edge a, anchor at a-1 and observe [a, HALT).
    reg [3:0] tap;
    reg aborted;
    // A separate live snapshot, updated even while the ring is halted.
    // The link freezes this word on its reply sampling edge.
    wire [2:0] error = observed[11:9];
    always @(posedge clk) begin
        tap <= sample;
        aborted <= abort_frame;
        observed <= clear ? 12'b0 : {fault,busy,pc};
    end

    reg running, triggered;
    reg [2:0] cause;
    reg [6:0] count;
    reg [5:0] head;
    reg [3:0] previous, after;
    reg [10:0] elapsed;
    wire arm = op == 2'd1;
    wire halt = op == 2'd2;
    // Only the selected condition can trigger. All capture inputs refer to
    // the same sampled edge. A PC match is a busy level, not an issue pulse.
    wire changed = tap != previous;
    wire hit = !triggered && (
        (trigger_mode == 2'd0 && (aborted || (|error))) ||
        (trigger_mode == 2'd1 && observed[8] && observed[7:0] == trigger_pc) ||
        (trigger_mode == 2'd2 && changed) ||
        (trigger_mode == 2'd3 && previous[0] && !tap[0]));
    wire [10:0] dt = elapsed + 11'd1;
    wire record = changed || hit || (&dt);
    wire write = !clear && (arm || (running && record));
    wire read = !clear && op == 2'd3 && !running && {1'b0,index} < count;
    wire [5:0] oldest = count[6] ? head : 6'b0;
    // Address selection need not wait for the event detector.
    wire [5:0] row = arm ? 6'b0 : running ? head : oldest + index;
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
