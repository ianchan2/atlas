`timescale 1ps/1ps
`default_nettype none

// Bits 17:0 use the fixture's enable, reset, UI and external UIO fields.
// Bits above them are local instructions to the client, never chip inputs.
module cold;
    reg clk = 0, ena = 0, rst_n = 0;
    reg [7:0] ui_in = 8'hfc, outside = 8'hff;
    wire [7:0] uo_out, uio_oe, uio_out;
    wire [7:0] uio_in = outside & (~uio_oe | uio_out);
    tt_um_ianchan2_proto chip(.*);

    integer stim, logfd, count, got, tick = 0;
    integer width = 0, received = 0;
    reg [23:0] ins;
    reg [7:0] reply = 0;

    initial begin
        stim = $fopen("stim.txt","r");
        logfd = $fopen("out.hex","w");
        if (!stim || !logfd) $fatal(1,"files");
        while (!$feof(stim)) begin
            got = $fscanf(stim,"%d %h\n",count,ins);
            if (got != 2 || count <= 0) $fatal(1,"stimulus");
            {ena,rst_n,ui_in,outside} = ins[17:0];
            // Between 40 and 120 us of each dependent write pulse, release
            // for a one or keep sinking for a zero. Only the mask is supplied.
            if (ins[19]) begin
                if (received != 8) $fatal(1,"need a complete HDQ reply");
                outside[5] = reply[ins[22:20]] ^ ins[23];
            end
            repeat (count) begin
                #62500 clk = 1;
                #62500 clk = 0;
                if ((^{uo_out,uio_oe,uio_out}) === 1'bx) $fatal(1,"unknown %0d",tick);
                if (uio_oe & ~outside) $fatal(1,"dual drive %0d",tick);
                // The client sees the resolved pin. It times each low pulse
                // in the first reply and classifies it at 65 us.
                if (ins[18]) begin
                    if (!uio_in[5]) width = width + 1;
                    else if (width > 0) begin
                        if (received >= 8) $fatal(1,"extra pulse");
                        reply[received] = (width < 520);
                        received = received + 1;
                        width = 0;
                    end
                end
                $fdisplay(logfd,"%08x",{outside,uo_out,uio_oe,uio_out});
                tick = tick + 1;
            end
        end
        $fclose(stim);
        $fclose(logfd);
        $display("Samples %0d, reply %02x, bits %0d",tick,reply,received);
        $finish;
    end
endmodule
`default_nettype wire
