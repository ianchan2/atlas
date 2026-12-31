// SPDX-License-Identifier: Apache-2.0
// Only the wrapper pins cross the verification boundary.
`timescale 1ps/1ps
`default_nettype none
module pin_tb;
    reg clk = 0;
    reg ena, rst_n;
    reg [7:0] ui, bus_in, peer;
    wire [7:0] uo, bus_out, oe;
    tt_um_ianchan2_proto dut (
        .clk(clk), .ena(ena), .rst_n(rst_n), .ui_in(ui), .uo_out(uo),
        .uio_in(bus_in), .uio_out(bus_out), .uio_oe(oe)
    );
    integer vec, logfd, n, count, tick, total;
    reg [7:0] want_uo, want_oe;
    reg compare_dout, want_dout;

    initial begin
        tick = 0;
        vec = $fopen("vectors.txt", "r");
        logfd = $fopen("pins.csv", "w");
        if (!vec || !logfd) $fatal(1, "file open failed");
        $fdisplay(logfd, "tick,ena,rst_n,ui,peer_low,uio_in,uo,uio_out,uio_oe");
        n = $fscanf(vec, "%d", total);
        if (n != 1 || total < 1) $fatal(1, "bad header");
        while (tick < total) begin
            n = $fscanf(vec, "%d %d %d %d %d %d %d %d %d",
                        count, ena, rst_n, ui, peer, want_uo, want_oe,
                        compare_dout, want_dout);
            if (n != 9 || count < 1 || tick + count > total)
                $fatal(1, "bad vector at tick %0d", tick);
            repeat (count) begin
                #1;
                // Ideal open-drain pull-ups. A change after edge t reaches
                // the input pad by t+1. Sampled clear also clamps OE.
                bus_in = ~(peer | oe);
                #8332 clk = 1;
                #8333 clk = 0;
                $fdisplay(logfd, "%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d",
                          tick, ena, rst_n, ui, peer, bus_in, uo, bus_out, oe);
                if (uo[7:1] !== want_uo[7:1] || bus_out !== 8'b0 ||
                    oe !== want_oe || (^uo === 1'bx) || (^bus_in === 1'bx) ||
                    (compare_dout && uo[0] !== want_dout) ||
                    ((!ena || !rst_n) && uo[0] !== 1'b0)) begin
                    $fflush(logfd);
                    $fatal(1, "tick %0d UO/OE/data %h %h %h, expected %h(mask FE) %h 00 DOUT check/value %b %b",
                           tick, uo, oe, bus_out, want_uo, want_oe, compare_dout, want_dout);
                end
                tick = tick + 1;
            end
        end
        $fclose(vec);
        $fclose(logfd);
        $display("COMPLETE %0d", tick);
        $finish;
    end
endmodule
`default_nettype wire
