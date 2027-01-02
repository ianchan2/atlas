`timescale 1ps/1ps
`default_nettype none
module cold;
    reg clk = 0, ena = 0, rst_n = 0;
    reg [7:0] ui_in = 8'hfc, outside = 8'hff;
    wire [7:0] uo_out, uio_oe, uio_out;
    wire [7:0] uio_in = outside & (~uio_oe | uio_out);
    tt_um_ianchan2_proto chip(.*);

    integer stim, logfd, count, got, tick = 0;
    reg [18:0] ins;

    // Rational half period in ps at 7.3728 MHz.
    integer carry = 0, dt;
    task automatic half;
        begin
            carry = carry + 78125000;
            dt = carry / 1152;
            carry = carry % 1152;
            #(dt);
            clk = ~clk;
        end
    endtask

    initial begin
        stim = $fopen("stim.txt", "r");
        logfd = $fopen("out.hex", "w");
        if (!stim || !logfd) $fatal(1,"files");
        while (!$feof(stim)) begin
            got = $fscanf(stim,"%d %h\n",count,ins);
            if (got != 2 || count <= 0 || ins[18]) $fatal(1,"stimulus");
            {ena,rst_n,ui_in,outside} = ins[17:0];
            repeat (count) begin
                half();
                half();
                if ((^{uo_out,uio_oe,uio_out}) === 1'bx) $fatal(1,"unknown %0d",tick);
                if (uio_oe & ~outside) $fatal(1,"dual drive %0d",tick);
                $fdisplay(logfd,"%06x",{uo_out,uio_oe,uio_out});
                tick = tick + 1;
            end
        end
        $fclose(stim);
        $fclose(logfd);
        $display("Samples %0d",tick);
        $finish;
    end
endmodule
`default_nettype wire
