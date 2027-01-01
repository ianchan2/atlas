`timescale 1ps/1ps
`default_nettype none
module cold;
    reg clk=0, ena=0, rst_n=0;
    reg [7:0] given=8'hfc, ext=8'hff;
    wire [7:0] uo_out, uio_oe, uio_out;
    // Digital jumpers. B grants to A. A dispatches to C, D and F.
    wire [7:0] ui_in={uo_out[1],uo_out[1],given[5:0]};
    wire [7:0] outside={ext[7:4],uo_out[1],ext[2:1],uo_out[4]};
    wire [7:0] levels=outside & (~uio_oe | uio_out);
    wire dm=levels[2] & levels[5];
    wire [7:0] uio_in={levels[7:6],dm,levels[4:3],dm,levels[1:0]};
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
            {speed,ena,rst_n,given,ext}=ins;
            if (hz!=(speed?90:60)) begin
                if (rst_n || ena) $fatal(1,"live clock change");
                hz=speed?90:60;
                carry=hz/2;
            end
            repeat(count) begin
                half();half();
                if ((^{uo_out,uio_oe,uio_out})===1'bx) $fatal(1,"unknown %0d",n);
                if ((uio_oe & ~outside)!=0) $fatal(1,"dual drive %0d",n);
                if ((uio_oe & ~8'ha4)!=0 || (uio_oe[2] && uio_oe[5])) $fatal(1,"ownership %0d",n);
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
