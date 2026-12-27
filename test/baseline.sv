// Unconstrained inputs. Prove combinational behavior for every binary valuation.
module baseline_formal(
    input [7:0] ui_in, uio_in,
    input ena, clk, rst_n
);
    wire [7:0] uo_out, uio_out, uio_oe;
    tt_um_ianchan2_proto dut (.*);

    wire [8:0] sum = {1'b0, ui_in} + {1'b0, uio_in};
    always @* begin
        assert (uo_out == sum[7:0]);
        assert (uio_out == 0);
        assert (uio_oe == 0);
    end
endmodule
