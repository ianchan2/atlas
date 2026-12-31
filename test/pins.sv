`timescale 1ps/1ps
`default_nettype none
module cold;
    reg clk=0, ena=0, rst_n=0;
    reg [7:0] ui_in=8'hfc, outside=8'hff;
    wire [7:0] uo_out, uio_oe, uio_out;
    wire [7:0] uio_in=outside & (~uio_oe | uio_out);
    tt_um_ianchan2_proto chip(.*);
    integer stim,logfd,count,got,n=0,hz=0,carry=0,dt;
    reg [18:0] ins;
    reg speed;
    task automatic half;
        begin
            carry=carry+500000;
            dt=carry/hz;
            carry=carry%hz;
            #(dt);
            clk=~clk;
        end
    endtask
    initial begin
        stim=$fopen("stim.txt","r");
        logfd=$fopen("out.hex","w");
        if(!stim || !logfd) $fatal(1,"files");
        while (!$feof(stim)) begin
            got=$fscanf(stim,"%d %h\n",count,ins);
            if (got!=2 || count<=0) $fatal(1,"stimulus");
            {speed,ena,rst_n,ui_in,outside}=ins;
            if (hz!=(speed?90:60)) begin
                if (rst_n || ena) $fatal(1,"live clock change");
                hz=speed?90:60;
                carry=hz/2;
            end
            repeat(count) begin
                half();half();
                if ((^{uo_out,uio_oe,uio_out})===1'bx) $fatal(1,"unknown %0d",n);
                if ((uio_oe & ~outside)!=0) $fatal(1,"dual drive %0d",n);
                $fdisplay(logfd,"%06x",{uo_out,uio_oe,uio_out});
                n=n+1;
            end
        end
        $fclose(stim);$fclose(logfd);
        $display("Samples %0d",n);
        $finish;
    end
endmodule
`default_nettype wire
