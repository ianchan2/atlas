// SPDX-License-Identifier: Apache-2.0
// Inputs are set while clk is low. Leave a full unit for NBA updates.
reg clk = 0;
task tick;
    begin
        #1 clk = 1;
        #1 clk = 0;
    end
endtask

// Emit the contract and measurement separately. End at the first mismatch
// so that no later test relies on a handshake the mutant already broke.
task check;
    input string label;
    input [31:0] observed, expected;
    begin
        $display("CHECK %0s %08h %08h", label, expected, observed);
        if (observed !== expected) begin
            $display("MISMATCH");
            $finish(0);
        end
    end
endtask
