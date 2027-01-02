// SPDX-License-Identifier: Apache-2.0
// Same stimulus format and sample phase as test/pins.sv, at 60 MHz.
// A zero count flushes the just completed transfer for the UART client.
`timescale 1ps/1ps
`default_nettype none
module stream;
    reg clk = 0, ena = 0, rst_n = 0, speed;
    reg [7:0] ui_in = 8'hfc, outside = 8'hff;
    wire [7:0] uo_out, uio_oe, uio_out;
    wire [7:0] uio_in = outside & (~uio_oe | uio_out);
    tt_um_ianchan2_proto chip(.*);

    integer logfd, got, count, samples = 0, carry = 30, dt;
    reg [18:0] pins;
    initial begin
        logfd = $fopen("out.hex", "w");
        if (!logfd) $fatal(1, "trace");
        forever begin
            got = $fscanf(32'h80000000, "%d %h", count, pins);
            if (got != 2) $fatal(1, "expected count and pins");
            if (count < 0) begin
                $fclose(logfd);
                $finish(0);
            end else if (count == 0) begin
                $fflush(logfd);
                $display("samples %0d", samples);
                $fflush();
            end else begin
                {speed,ena,rst_n,ui_in,outside} = pins;
                if (speed) $fatal(1, "expected 60 MHz");
                repeat (count) begin
                    repeat (2) begin
                        carry = carry + 500000;
                        dt = carry / 60;
                        carry = carry % 60;
                        #(dt);
                        clk = ~clk;
                    end
                    if ((^{uo_out,uio_oe,uio_out}) === 1'bx) $fatal(1, "unknown %0d", samples);
                    if (|(uio_oe & ~outside)) $fatal(1, "dual drive %0d", samples);
                    $fdisplay(logfd, "%06x", {uo_out,uio_oe,uio_out});
                    samples = samples + 1;
                end
            end
        end
    end
endmodule
`default_nettype wire
