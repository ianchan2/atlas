        // In the existing bank generate loop. One initial assumption.
        reg past_reset = 0;
        if (i == 0) begin : first_edge
            always @(posedge clk) if (!past_reset) assume(clear);
        end
        always @(posedge clk) begin
            past_reset <= 1;
            if (past_reset) begin
                if (!live) assert(pc == 0);
                if (live) assert(addr[5:0] == 0);
                assert((live ? pc : addr[5:0]) == (pc | addr[5:0]));
            end
        end
