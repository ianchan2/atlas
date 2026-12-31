// SPDX-License-Identifier: Apache-2.0
// Encoding restrictions only. The caller checks pin availability, PC and state.
`default_nettype none
module word_legal (
    input  wire [15:0] word,
    output reg         legal
);
    wire [2:0] pin = word[11:9];
    wire [2:0] src = word[7:5];
    wire [3:0] mask = word[10:7];
    wire [3:0] data = word[6:3];
    wire local_pair = (pin <= 3'd2) && (src <= 3'd2);
    wire u_pair = (pin >= 3'd3 && pin <= 3'd6) &&
                  (src >= 3'd3 && src <= 3'd6);

    always @* begin
        case (word[15:12])
            4'h0, 4'hA: legal = word[11:0] == 12'h000;  // HALT, RET
            4'h1, 4'h2, 4'h3, 4'h4, 4'h5:
                        legal = pin != 3'd7;
            4'h6:       legal = 1'b1;                    // DELAY
            4'h7:       legal = word[11:8] == 4'h0;     // BYTE
            4'h8:       legal = |word[11:8];
            4'h9:       legal = word[11:8] == 4'd0;     // CALL
            4'hB:       legal = word[11:8] <= 4'd4;
            4'hC: begin
                case (word[11:8])
                    4'h0: legal = word[7:1] == 7'd0 ||
                                  (word[7:0] >= 8'h10 && word[7:0] <= 8'h15) ||
                                  word[7:0] == 8'hd0; // DLYREG
                    4'h1, 4'h2, 4'h3, 4'h4: legal = 1'b1;
                    // Slot words C5xx are legal only via port_live.
                    4'h6: legal = word[7:0] <= 8'h05 ||
                                  (word[7:0] >= 8'h10 && word[7:0] <= 8'h3f);
                    4'h7: legal = word[7:0] <= 8'h07 ||  // PLOAD
                                  (word[7:0] >= 8'h10 && word[7:0] <= 8'h17) || // PSTORE
                                  (word[7:0] >= 8'h20 && word[7:0] <= 8'h22);   // timestamp
                    default: legal = 1'b0;
                endcase
            end
            4'hD:       legal = pin >= 3'd3 && pin <= 3'd6 && word[6:0] == 7'd0;
            4'hE:       legal = (|mask) && ((mask & data) == data) &&
                                (word[11] || !mask[3]);
            4'hF:       legal = local_pair || u_pair;
            default:    legal = 1'b0;
        endcase
    end
endmodule
`default_nettype wire
