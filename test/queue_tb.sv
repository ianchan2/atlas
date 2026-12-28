// SPDX-License-Identifier: Apache-2.0
// Mimic a host with one outstanding transaction. Result visibility must
// depend on HALT even if the external peer has already changed a pin.
`timescale 1ns/1ps
module queue_tb;
    reg clk=0, clear=1, commit=0, push=0, pop=0, busy=0, stage=0, done=0;
    reg [2:0] fault=0;
    reg [7:0] data=0, result=0;
    reg [3:0] count=3;
    wire start, permit;
    wire [7:0] tx_head;
    wire [11:0] snapshot;
    proto_queue q(.*);
    task tick;
        begin #2; clk=1; #2; clk=0; #1; end
    endtask
    task send(input [7:0] value);
        begin
            push=1; commit=1; data=value; #1;
            if (start !== 0) $fatal(1, "launch collided with push");
            tick; commit=0; push=0; #1;
        end
    endtask
    task launch(input [7:0] first);
        begin
            #1;
            if (start !== 1 || tx_head !== first) $fatal(1, "launch %h expected %h",tx_head,first);
            tick; busy=1;
        end
    endtask
    task advance(input [7:0] value, input [7:0] expected);
        begin
            stage=1; result=value; #1;
            if (tx_head !== expected) $fatal(1,"lost reserved byte");
            tick; stage=0; #1;
        end
    endtask
    task take(input [8:0] value);
        begin
            #1;
            if (snapshot[10:1] !== {1'b1,value}) $fatal(1,"bad result %h expected %h",snapshot,value);
            pop=1; commit=1; tick; pop=0; commit=0; #1;
        end
    endtask
    integer i;
    initial begin
        tick; clear=0;
        #1; if (permit !== 1) $fatal(1,"fresh queue not eligible");
        for(i=0;i<6;i=i+1) send(i);
        if (permit !== 0) $fatal(1,"queued change");
        commit=1; #1;
        if (start !== 0) $fatal(1,"launch on refused mutation");
        tick; commit=0;
        launch(0);
        advance(8'h11,1); advance(8'h22,2);
        if (snapshot !== 12'h800) $fatal(1,"NEXT leaked data");
        done=1; result=8'h33; #1;
        if (snapshot[10:1] !== 10'h211) $fatal(1,"HALT bypass");
        tick; done=0; busy=0;
        launch(3); advance(8'h44,4);
        // One old result pops on the fault edge. An already granted push
        // commits too. Neither can restore the killed suffix.
        commit=1; pop=1; push=1; data=8'h84; fault=4;
        tick; fault=0; busy=0; commit=0; pop=0; push=0;
        take(9'h022); take(9'h033); take(9'h104);
        if (start !== 0 || snapshot !== 0 || tx_head !== 8'h84)
            $fatal(1,"failed to isolate stopped job");
        if (permit !== 0) $fatal(1,"faulted change");
        clear=1; tick; clear=0; count=8;
        for(i=0;i<8;i=i+1) send(i);
        launch(0);
        for(i=1;i<8;i=i+1) advance(i-1,i);
        if (snapshot !== 12'h800) $fatal(1,"hidden group became visible");
        done=1; result=7; tick; done=0; busy=0;
        for(i=0;i<8;i=i+1) send(i+16);
        for(i=0;i<8;i=i+1) begin
            if(start !== 0) $fatal(1,"launched without result space");
            take(i);
        end
        launch(16); fault=1; tick; fault=0; busy=0; take(9'h101);
        clear=1; tick; clear=0; count=1;
        send(8'haa); launch(8'haa); done=1; result=8'hef; #1;
        if(snapshot[10:1] !== 10'h2ef) $fatal(1,"same edge single result");
        tick; done=0; busy=0; take(9'hef);
        $display("PASS queue reservations, deferred publication, wrap, failure and reset");
        $finish;
    end
endmodule
