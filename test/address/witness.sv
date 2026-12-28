// Drive only the public TT pins of the untouched source. Internal taps are
// observation-only. The negative build perturbs the proposed RHS only.
`default_nettype none
module witness;
    reg clk=0, ena=1, rst_n=0;
    reg [7:0] ui_in=4, uio_in=255;
    wire [7:0] uo_out, uio_out, uio_oe;
    tt_um_ianchan2_proto dut (.*);
    wire [5:0] pc [0:2];
    assign pc[0]=dut.bank[0].pc;
    assign pc[1]=dut.bank[1].pc;
    assign pc[2]=dut.bank[2].pc;
    wire [5:0] addr=dut.addr[5:0];
    wire live=dut.live;
    integer ticks=0;
    reg [191:0] seen=0;

    task automatic tick;
        reg [5:0] old_addr, new_addr;
        #1;
        clk=1;
        #1;
        clk=0;
        ticks++;
        for (integer i=0; i<3; i++) begin
            if ((^({pc[i],addr,live})) === 1'bx)
                $fatal(1,"unknown observed address");
            old_addr = live ? pc[i] : addr;
            new_addr = pc[i] | addr;
`ifdef BAD_RAW
            // Remove only the live-side clamp in a hypothetical candidate.
            // The trace must fail at GO with raw FE, PC=0 and observed addr=0.
            if (live) new_addr = pc[i] | dut.link.word_index[5:0];
`endif
            if (old_addr !== new_addr)
                $fatal(1,"mismatch tick=%0d lane=%0d raw=%02h old=%0d proposed=%0d",
                       ticks,i,dut.link.word_index,old_addr,new_addr);
        end
        if (!live) seen[dut.addr]=1;
    endtask

    task automatic send(input [15:0] w);
        for (integer j=15; j>=0; j--) begin
            ui_in={6'b0,w[j],1'b0}; repeat (5) tick();
            ui_in[0]=1; repeat (5) tick();
        end
    endtask

    task automatic close_frame;
        ui_in=0; repeat (5) tick();
        ui_in=4; repeat (15) tick();
        if (!live || !uo_out[0]) $fatal(1,"unacknowledged frame");
    endtask

    // Each selected lane jumps to 63 and stays there. Other words are traps.
    function automatic [15:0] image(input integer i);
        image = i%64 == 0 || i%64 == 63 ? 16'hb13f : 16'hffff;
    endfunction
    initial begin
        tick();
        rst_n=1;
        repeat (10) tick();
        send(16'ha636); send(16'h1110); send(image(0));
        if (live || addr!==1) $fatal(1,"unexpected partial load");
        $display("tick %0d interrupted load at addr=%0d",ticks,addr);
        rst_n=0; tick();
        if (live || addr!==0) $fatal(1,"load reset");
        rst_n=1; ui_in=4; repeat (10) tick();
        seen=0;
        send(16'ha636); send(16'h1110);
        for (integer i=0;i<192;i++) send(image(i));
        if (!(&seen)) $fatal(1,"did not exercise every loader address");
        send(~16'ha636); send(~16'h1110);
        for (integer i=0;i<192;i++) send(~image(i));
        ui_in=0; repeat (20) tick();
        send(16'h5ad0); close_frame();
        $display("tick %0d GO raw=%02h addr=%0d, all 192 loader addresses seen",ticks,dut.link.word_index,addr);
        send(16'h2001); close_frame();
        send(16'h6201); close_frame();
        send(16'ha201); close_frame();
        if ({pc[0],pc[1],pc[2]} !== {3{6'd63}}) $fatal(1,"missing live fetch");
        $display("tick %0d simultaneous live PCs=%0d,%0d,%0d addr=%0d",ticks,pc[0],pc[1],pc[2],addr);
        ena=0; tick();
        if ({live,addr,pc[0],pc[1],pc[2]} !== 0) $fatal(1,"bad disable");
        $display("tick %0d PASS disable parks link and all PCs",ticks);
        $finish;
    end
endmodule
`default_nettype wire
