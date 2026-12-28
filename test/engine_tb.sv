// SPDX-License-Identifier: Apache-2.0
// Unit boundary checks. Supply the fetched word explicitly and check PC, queue
// events before the rising edge and registered pad state after the edge.
`default_nettype none
module engine_tb;
    reg clk = 0, clear = 0, start = 0;
    reg [3:0] count;
    reg [7:0] tx_head;
    reg [8:0] cfg = 0;
    reg cfg_valid = 0;
    reg [15:0] instruction;
    reg [6:0] pins, prev_pins;
    wire [5:0] pc;
    wire [2:0] dout, fault;
    wire [3:0] u_data, u_oe;
    wire busy, stage, done;
    wire [7:0] result;
    proto_engine dut (.*);

    localparam [4:0] NONE=0, STAGE=16, DONE=8, TIMEOUT=1, LEVEL=2, WATCHDOG=3, ILLEGAL=4;
    integer ticks = 0;
    task automatic tick(input [4:0] events);
        #1;
        if ({stage,done,fault} !== events)
            $fatal(1,"t=%0d pc=%0d word=%h expected events %b got %b",
                   ticks,pc,instruction,events,{stage,done,fault});
        clk = 1;
        #1;
        clk = 0;
        ticks = ticks + 1;
        if (clear || (events != NONE && events != STAGE)) begin
            if ({busy,dout,u_oe} !== {1'b0,3'h1,4'h0}) $fatal(1,"failed to park");
        end else if (!busy) $fatal(1,"unexpected idle");
        if (clear && u_data !== 0) $fatal(1,"stale preset after clear");
    endtask

    task automatic launch(input [3:0] length, input [7:0] payload);
        count = length;
        tx_head = payload;
        start = 1;
        tick(NONE);
        start = 0;
        tx_head = 8'h00;
        if ({pc,result,dout,u_data,u_oe} !== {6'h0,8'h00,3'h1,8'h00})
            $fatal(1,"incorrect launch state");
    endtask

    task automatic step(input [5:0] address, input [15:0] word, input [4:0] events);
        if (pc !== address) $fatal(1,"t=%0d expected pc=%0d got %0d",ticks,address,pc);
        instruction = word;
        tick(events);
    endtask

    integer i;
    initial begin
        pins = 0;
        prev_pins = 0;
        instruction = 16'hffff;
        clear = 1;
        tick(NONE);
        clear = 0;

        // PAYLOAD is explicit. A held SEND shifts just once. NEXT captures the
        // new queue head, stages old RX and preserves scratch across the group.
        launch(2,8'h80);
        step(0,16'h2000,NONE);
        if (dout !== 0) $fatal(1,"implicit PAYLOAD");
        step(1,16'hc000,NONE);
        step(2,16'h2002,NONE);
        repeat (2) step(3,16'h2000,NONE);
        if (dout !== 1) $fatal(1,"repeated SEND");
        step(3,16'h2000,NONE);
        if (dout !== 0) $fatal(1,"missing shift");
        pins = 1;
        step(4,16'h3100,NONE);
        step(5,16'hc012,NONE);
        if (result !== 8'h80) $fatal(1,"NEXT result before stage");
        tx_head = 8'h01;
        step(6,16'hc001,STAGE);
        tx_head = 0;
        if (result !== 0) $fatal(1,"NEXT did not clear RX");
        step(7,16'hc000,NONE);
        step(8,16'h2100,NONE);
        if (dout !== 1) $fatal(1,"NEXT payload not held");
        step(9,16'hb20c,NONE);
        step(12,16'hc480,NONE);
        step(13,16'hb410,NONE);
        step(16,16'hc1fc,NONE);
        step(17,16'hc2a5,NONE);
        step(18,16'hc30f,NONE);
        step(19,16'hc013,NONE);
        step(20,16'hc014,NONE);
        step(21,16'hb417,NONE);
        if (result !== 8'h09) $fatal(1,"register operations");
        step(23,16'h0000,DONE);

        // CALL/RET preserve counted state. Leaving a region by a taken branch
        // cancels it, permitting a different LOOP later in the same job.
        launch(1,0);
        step(0,16'h9008,NONE);
        step(8,16'hc401,NONE);
        step(9,16'ha000,NONE);
        step(1,16'h8100,NONE);
        step(0,16'h9008,NONE);
        step(8,16'hc401,NONE);
        step(9,16'ha000,NONE);
        step(1,16'h8100,NONE);
        step(2,16'hc013,NONE);
        if (result !== 2) $fatal(1,"LOOP trips");
        step(3,16'hb006,NONE);
        step(4,16'h3000,NONE);
        step(5,16'h8f03,NONE);
        step(3,16'hb006,NONE);
        step(6,16'h6000,NONE);
        step(7,16'h8106,NONE);
        step(6,16'h6000,NONE);
        step(7,16'h8106,NONE);
        step(8,16'h0000,DONE);

        // WAIT succeeds at deadline-1. A match exactly at deadline loses.
        launch(1,0);
        pins = 0;
        repeat (63) step(0,16'h5100,NONE);
        pins = 1;
        step(0,16'h5100,NONE);
        step(1,16'h0000,DONE);
        launch(1,0);
        pins = 0;
        repeat (16384) step(0,16'h51ff,NONE);
        pins = 1;
        step(0,16'h51ff,TIMEOUT);

        // CAP uses the supplied prehistory and samples its data on the match.
        launch(1,0);
        prev_pins = 1;
        step(0,16'hf130,NONE);
        prev_pins = 0;
        pins = 3;
        step(0,16'hf130,NONE);
        if (result !== 1) $fatal(1,"edge CAP");
        step(1,16'h4100,NONE);
        step(2,16'h4000,LEVEL);
        launch(1,0);
        prev_pins = pins;
        repeat (64) step(0,16'hf130,NONE);
        step(0,16'hf130,TIMEOUT);

        // MASK applies atomically. Z releases without changing data. Local
        // HALT keeps the preset, clear scrubs even a stopped bank.
        launch(1,0);
        step(0,16'he390,NONE);
        if (dout !== 2) $fatal(1,"dedicated MASK");
        step(1,16'he980,NONE);
        if ({u_data,u_oe} !== 8'h03) $fatal(1,"open drain");
        step(2,16'hd600,NONE);
        step(3,16'hd780,NONE);
        if ({u_data,u_oe} !== 8'h12) $fatal(1,"preset");
        step(4,16'h1700,NONE);
        if ({u_data,u_oe} !== 8'h13) $fatal(1,"enable");
        step(5,16'h0000,DONE);
        if (u_data !== 1) $fatal(1,"local park");
        clear = 1;
        tick(NONE);
        clear = 0;
        launch(1,0);
        step(0,16'hd780,NONE);
        step(1,16'he980,ILLEGAL); // U0 PP preset disagrees, U1 must stay released.
        if (u_data !== 1) $fatal(1,"illegal MASK changed preset");
        launch(1,0);
        step(0,16'h1600,NONE);
        step(1,16'hd680,ILLEGAL); // Must release before changing mode.
        launch(1,0);
        step(0,16'hd600,NONE);
        step(1,16'h1600,ILLEGAL);
        launch(1,0);
        step(0,16'h1600,NONE);
        clear = 1;
        step(1,16'h0000,NONE);
        clear = 0;

        // Warm restart. At t=5 the top-level U sample still reflects the
        // previous job's low at t=2, with a high sample one edge earlier.
        launch(1,0);
        step(0,16'h6000,NONE);
        step(1,16'h1600,NONE);
        if (u_oe !== 1) $fatal(1,"missing predecessor pulse");
        step(2,16'h0000,DONE);
        launch(1,0);
        prev_pins = 7'b0011000;
        pins      = 7'b0010000;
        step(0,16'hf690,NONE); // CAP U0 falling, sample U1
        if (result !== 1) $fatal(1,"lost previous job edge");
        step(1,16'h0000,DONE);

        launch(1,0); step(0,16'h3400,ILLEGAL); // no dedicated input 2
        launch(1,0); step(0,16'hf060,ILLEGAL); // CAP mixes sample ages
        launch(1,0); step(0,16'hffff,ILLEGAL);
        launch(1,0); step(0,16'hc001,ILLEGAL);
        launch(2,0); step(0,16'h0000,ILLEGAL);
        launch(1,0); step(0,16'ha000,ILLEGAL);
        launch(1,0); step(0,16'h9001,NONE); step(1,16'h9002,ILLEGAL);
        launch(1,0); step(0,16'h8100,ILLEGAL);
        launch(1,0); step(0,16'hb13f,NONE); step(63,16'h9000,ILLEGAL);
        launch(1,0); step(0,16'hb13f,NONE); step(63,16'h6001,NONE);
        tick(NONE);
        tick(ILLEGAL);

        // DLYREG samples the duration at issue. A different config during
        // the hold must neither shorten it nor invalidate the active job.
        for (i=0; i<512; i=i+1) begin
            launch(1,8'h80);
            step(0,16'h1000,NONE); // D0 low
            step(1,16'h1600,NONE); // U0 sinking
            step(2,16'hc1a5,NONE);
            step(3,16'hc013,NONE); // RX = X
            step(4,16'hc000,NONE); // TX = payload
            cfg = i[8:0];
            cfg_valid = 1;
            step(5,16'hc0d0,NONE);
            cfg = ~cfg;
            cfg_valid = 0;
            repeat (i) begin
                step(6,16'h2000,NONE);
                if ({dout,u_data,u_oe,result} !== {3'd0,8'h01,8'ha5})
                    $fatal(1,"DLYREG changed state during hold %0d",i);
            end
            step(6,16'h2000,NONE);
            if ({dout,u_data,u_oe,result} !== {3'd1,8'h01,8'ha5})
                $fatal(1,"SEND did not issue after %0d clocks",i+1);
            step(7,16'h0000,DONE);
        end
        launch(1,0);
        step(0,16'h1602,NONE);
        repeat (2) step(1,16'hc0d0,NONE); // Invalid, but still held by PIN.
        step(1,16'hc0d0,ILLEGAL);
        cfg_valid = 1;
        cfg = 511;
        launch(1,0); step(0,16'hc0cf,ILLEGAL);
        launch(1,0); step(0,16'hc0d1,ILLEGAL);
        launch(1,0);
        step(0,16'h1600,NONE);
        step(1,16'hc0d0,NONE);
        clear = 1;
        step(2,16'h0000,NONE);
        clear = 0;
        launch(1,0); step(0,16'h0000,DONE);

        // Fifteen 4096-tick delays plus 4095 ticks put HALT at 65536.
        launch(1,0);
        for (i=0; i<15; i=i+1) begin
            step(i[5:0],16'h6fff,NONE);
            repeat (4095) tick(NONE);
        end
        step(15,16'h6ffe,NONE);
        repeat (4094) tick(NONE);
        step(16,16'h0000,WATCHDOG);

        // DLYREG starts at tick 65535. Even its first hold tick must lose
        // to the unchanged whole-job watchdog.
        launch(1,0);
        for (i=0; i<15; i=i+1) begin
            step(i[5:0],16'h6fff,NONE);
            repeat (4095) tick(NONE);
        end
        step(15,16'h6ffd,NONE);
        repeat (4093) tick(NONE);
        step(16,16'hc0d0,NONE);
        step(17,16'h0000,WATCHDOG);
        $display("engine unit checks passed (%0d ticks)",ticks);
        $finish;
    end
endmodule
`default_nettype wire
