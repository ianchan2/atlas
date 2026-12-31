// SPDX-License-Identifier: Apache-2.0
// Pin-only replay. 80 MHz core. The external party only sinks masked bits.
`timescale 1ps/1ps
`default_nettype none
module pin_tb;
    reg clk=0, rst_n;
    reg [7:0] ui, low, bus_in;
    wire [7:0] uo, data, oe;
    wire ena=1'b1;
`ifdef EXPLICIT_POWER
    supply1 VPWR;
    supply0 VGND;
`endif
    tt_um_ianchan2_proto dut (
`ifdef EXPLICIT_POWER
        .VPWR(VPWR), .VGND(VGND),
`endif
        .clk(clk),.rst_n(rst_n),.ena(ena),.ui_in(ui),.uio_in(bus_in),
        .uo_out(uo),.uio_out(data),.uio_oe(oe));
    integer f,fd,n,count,t=0;
    reg [48:0] prev;
    reg [4095:0] infile, outfile;
    initial begin
        if (!$value$plusargs("VECTORS=%s",infile)) infile="vectors.txt";
        if (!$value$plusargs("TRACE=%s",outfile)) outfile="edges.csv";
        f=$fopen(infile,"r"); fd=$fopen(outfile,"w");
        if(!f || !fd) $fatal(1,"files");
        $fdisplay(fd,"tick,rst_n,ui,peer_low,bus_in,uo,data,oe");
        while(!$feof(f)) begin
            n=$fscanf(f,"%d %d %d %d",count,rst_n,ui,low);
            if(n==4 && count>0) repeat(count) begin
                #1; bus_in=~(low|oe);
                #6249; clk=1;
                #6250; clk=0;
                if($time!==12500*(t+1+64'd0) || ^{uo,data,oe,bus_in}===1'bx)
                    $fatal(1,"timing or unknown at %d",t);
                if(data!==0 || (oe & 8'h17)!==0 || (!rst_n && (oe!==0 || uo!==8'hf2)))
                    $fatal(1,"drive at %d",t);
                if(t==0 || prev!=={rst_n,ui,low,bus_in,uo,data,oe})
                    $fdisplay(fd,"%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d",t,rst_n,ui,low,bus_in,uo,data,oe);
                prev={rst_n,ui,low,bus_in,uo,data,oe};
                t=t+1;
            end else if(!$feof(f) || n>0) $fatal(1,"stimulus");
        end
        $fclose(fd);$fclose(f);
        if (t!=366920) $fatal(1,"tick count");
        $display("COMPLETE %0d",t);$finish;
    end
endmodule
`default_nettype wire
