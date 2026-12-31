// SPDX-License-Identifier: Apache-2.0
// One X bit per command, one or two bits ready for MSB-first SEND.
// CRC is MSB-first, no reflection or final XOR. Both widths share state.
`default_nettype none
module proto_codec (
    input wire clk, clear, step,
    input wire [5:0] cmd,
    input wire [7:0] x,
    output wire [7:0] crc_byte,
    output wire [1:0] symbols,
    output wire pair
);
    reg [15:0] crc;
    // Left-aligned polynomial with implicit top term. Load both bytes
    // after reset for a custom width. Fixed step commands are unchanged.
    reg [15:0] poly;
    reg [2:0] ones;
    reg line;
    wire b = x[cmd[2:0]];
    wire stuff = cmd[4] && b && (ones == 4);
    wire manchester = cmd[5:3] == 3'b101;
    wire nrzi = cmd[5:3] == 3'b100 || cmd[5:3] == 3'b111;
    wire first = nrzi ? (line ^ ~b) : b;
    // Stuffed zero is differential-encoded *after* the fifth one.
    wire second = manchester ? ~b : (stuff && nrzi && !first);
    assign pair = manchester || stuff;
    assign symbols = {first,second};
    assign crc_byte = cmd[2] ? crc[15:8] : crc[7:0];

    always @(posedge clk) begin
        if (clear || (step && cmd == 0)) begin
            crc <= 0;
            poly <= 0;
            ones <= 0;
            line <= 0;
        end else if (step) begin
            case (cmd[5:3])
                3'b000: case (cmd[2:0])
                    1: crc[7:0] <= x;
                    2: crc[15:8] <= x;
                    6: poly[7:0] <= x;
                    7: poly[15:8] <= x;
                    5: begin line <= x[0]; ones <= 0; end
                    default: ;
                endcase
                3'b001: crc <= {crc[14:0],1'b0} ^ ({16{crc[15]^b}} & poly);
                3'b010: crc <= {8'b0,crc[6:0],1'b0} ^ ({16{crc[7]^b}} & 16'h0007);
                3'b011: crc <= {crc[14:0],1'b0} ^ ({16{crc[15]^b}} & 16'h1021);
                3'b100,3'b101,3'b110,3'b111: begin
                    line <= pair ? second : first;
                    if (cmd[4]) ones <= (!b || stuff) ? 3'd0 : ones + 1'b1;
                end
                default: ;
            endcase
        end
    end
endmodule
`default_nettype wire
