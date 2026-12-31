`timescale 1ps/1ps
`default_nettype none
module wires;
    reg clk, rst_n, ena;
    reg [7:0] drive;
    reg loopback;
    wire [7:0] ui_in;
    wire [7:0] uo_out, uio_out, uio_oe;
    wire [7:0] uio_in = (~uio_oe | uio_out);
    tt_um_ianchan2_proto chip(.*);
    integer stim, result, n, rate, last, phase, d, count;
    reg [9:0] in;
    assign ui_in = loopback ? {drive[7:6],uo_out[1],drive[4:0]} : drive;
    task half;
        begin
            phase = phase + 500000;
            d = phase / rate;
            phase = phase % rate;
            #(d);
            clk = ~clk;
        end
    endtask
    initial begin
        stim=$fopen("stim.txt","r");
        result=$fopen("out.hex","w");
        last=0; clk=0; count=0;
        if (!stim || !result) $fatal(1,"input or output not opened");
        while (!$feof(stim)) begin
            if ($fscanf(stim,"%d %d %h\n",rate,n,in)!=3 || n<1 || rate<1 || rate>90)
                $fatal(1,"invalid stimulus");
            {loopback,ena,drive}=in; rst_n=ena;
            if (rate!=last) begin
                if (ena) $fatal(1,"live clock change");
                last=rate;
                phase=rate/2;
            end
            repeat(n) begin
                half();half();
                if ((^{uo_out,uio_oe,uio_out})===1'bx) $fatal(1,"unknown at %d",count);
                $fdisplay(result,"%06x",{uo_out,uio_oe,uio_out});
                count=count+1;
            end
        end
        $fclose(stim);
        $fclose(result);
        $display("Sampled %d clocks",count);
        $finish;
    end
endmodule
`default_nettype wire
