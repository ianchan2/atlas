// SPDX-License-Identifier: Apache-2.0
`timescale 1ns/1ps
`default_nettype none
module fifo;
    `include "checks.svh"
    reg clear = 1, push = 0, pop = 0, paused = 1, step = 0;
    reg busy = 0, stage = 0, done = 0, purge = 0, recover = 0;
    reg [2:0] fault = 0;
    reg [7:0] data = 0, result = 0;
    wire [11:0] snapshot;
    wire recoverable, purgeable, start, launchable, drained;
    wire [7:0] tx_head;
    proto_queue dut (
        .clk(clk), .clear(clear), .count(4'd2), .commit(push || pop || step),
        .push(push), .pop(pop), .data(data), .snapshot(snapshot),
        .paused(paused), .step(step), .recover(recover), .purge(purge),
        .recoverable(recoverable), .purgeable(purgeable), .start(start),
        .drained(drained), .launchable(launchable), .tx_head(tx_head),
        .busy(busy), .stage(stage), .done(done), .fault(fault), .result(result)
    );

    task enqueue;
        input [7:0] value;
        begin
            data = value;
            push = 1;
            tick;
            push = 0;
            #1;
        end
    endtask
    task dequeue;
        input [8:0] value;
        begin
            check("pop_in_order", snapshot[10:1], {1'b1,value});
            pop = 1;
            tick;
            pop = 0;
            #1;
        end
    endtask
    task begin_pair;
        input [7:0] first;
        begin
            check("paused", start, 0);
            check("ready", launchable, 1);
            check("payload_one", tx_head, first);
            step = 1;
            #1;
            check("manual_step", start, 1);
            tick;
            step = 0;
            busy = 1;
            #1;
            check("payload_two", tx_head, first + 1);
            result = first;
            stage = 1;
            tick;
            stage = 0;
            #1;
        end
    endtask
    task publish_pair;
        input [7:0] first;
        begin
            enqueue(first);
            enqueue(first+1);
            begin_pair(first);
            if (first == 8'h30) check("stage_private", snapshot[10], 0);
            result = first + 1;
            done = 1;
            #1;
            // During HALT an empty RX exposes the staged byte, not final RX.
            if (first == 8'h30) check("publish_head", snapshot[10:1], 10'h230);
            else check("preserve_head", snapshot[10:1], 10'h230);
            tick;
            busy = 0;
            done = 0;
            #1;
        end
    endtask

    initial begin
        tick;
        clear = 0;
        publish_pair(8'h30);
        publish_pair(8'h32);
        publish_pair(8'h34);
        check("before_last_pair", launchable, 0);
        enqueue(8'h36);
        check("partial_input", launchable, 0);
        enqueue(8'h37);
        check("exact_room", launchable, 1);
        begin_pair(8'h36);
        done = 1;
        result = 8'h37;
        tick;
        done = 0;
        busy = 0;

        // The RX ring is full. One POP is insufficient for two records.
        enqueue(8'h38);
        enqueue(8'h39);
        check("full", launchable, 0);
        dequeue(8'h30);
        check("one_free", launchable, 0);
        dequeue(8'h31);
        check("two_free", launchable, 1);
        dequeue(8'h32);
        dequeue(8'h33);
        dequeue(8'h34);
        dequeue(8'h35);

        // Leave 36,37 unread. Stage 38 then fault with 3A,3B queued.
        enqueue(8'h3a);
        enqueue(8'h3b);
        begin_pair(8'h38);
        fault = 2;
        tick;
        fault = 0;
        busy = 0;
        #1;
        check("stopped", {snapshot[11],purgeable,recoverable}, 0);
        dequeue(8'h36);
        dequeue(8'h37);
        check("before_error_pop", purgeable, 0);
        dequeue(9'h102);
        check("one_error", snapshot[10], 0);
        check("retain_next_job", {purgeable,recoverable}, 2'b10);
        purge = 1;
        tick;
        purge = 0;
        check("purged", {purgeable,recoverable}, 2'b11);
        recover = 1;
        tick;
        recover = 0;
        check("recovered", drained, 1);
        $display("PASS");
        $finish(0);
    end
endmodule
`default_nettype wire
