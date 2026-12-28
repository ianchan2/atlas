    // These are induction lemmas, all checked and none assumed. Successful
    // verification returns word_index to FE. Resident frames never increment it.
    reg past_reset = 0;
    always @(posedge clk) begin
        past_reset <= 1;
        if (past_reset) begin
            if (state == FRAME) assert(live);
            if (live) assert(state != LOAD && state != VERIFY);
            if (live || state == GO || state == PENDING) assert(word_index == 8'hfe);
        end
    end
