// SPDX-License-Identifier: Apache-2.0
// Two independent clocks. Only the package pins cross between wrappers.
`timescale 1ps/1ps
`default_nettype none
module board #(parameter RIGHT=0, HALF=8334, PHASE=0)
   (input wire [7:0] peer, input wire [7:0] released,
    output wire [7:0] outputs, output wire [7:0] lines, output reg finished=0);
    reg clk=0, ena=0, rst_n=0;
    reg [7:0] ui=8'hfc, external_pins=8'hff;
    wire [7:0] uio_oe, uio_out;
    wire [7:0] ui_in={peer[4],ui[6:5],ui[4]&released[1],ui[3]&peer[5],ui[2:0]};
    wire [7:0] uio_in={1'b1,released[4]^~external_pins[0],released[2],lines[4],
                       peer[7],lines[2],lines[1],1'b1};
    assign lines=~uio_oe | uio_out;
    tt_um_ianchan2_proto chip(.uo_out(outputs),.*);
    integer stim,logfd,count,got,n=0;
    reg [18:0] ins;
    reg unused;
    initial begin
        stim=RIGHT ? $fopen("right.txt","r") : $fopen("stim.txt","r");
        logfd=RIGHT ? $fopen("right.hex","w") : $fopen("out.hex","w");
        if(!stim || !logfd) $fatal(1,"files");
        #(PHASE);
        while (!$feof(stim)) begin
            got=$fscanf(stim,"%d %h\n",count,ins);
            if (got!=2 || count<=0) $fatal(1,"stimulus");
            {unused,ena,rst_n,ui,external_pins}=ins;
            repeat(count) begin
                #(HALF); clk=1;
                #(HALF); clk=0;
                if ((^{outputs,uio_oe,uio_out})===1'bx) $fatal(1,"unknown %0d",n);
                if ((uio_oe & 8'he9)!=0 || uio_out!=0) $fatal(1,"unplanned drive %0d",n);
                $fdisplay(logfd,"%06x",{outputs,uio_oe,uio_out});
                n=n+1;
            end
        end
        $fclose(stim);$fclose(logfd);
        finished=1;
    end
endmodule

module cold;
    wire [7:0] lo,lr,ro,rr;
    wire a,b;
    // Uniform 1.8 ns digital link delay. No pad or board timing model.
    wire [7:0] #1800 left_out=lo, left_data=lr, right_out=ro, right_data=rr;
    board #(.HALF(8334)) l(right_out,right_data,lo,lr,a);
    board #(.RIGHT(1),.HALF(9999),.PHASE(527)) r(left_out,left_data,ro,rr,b);
    initial begin
        wait(a && b);
        $finish;
    end
endmodule
`default_nettype wire
