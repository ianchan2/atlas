// Standalone, synchronous pin-level test. No hierarchical reads of DUT state.
`default_nettype none
module link_tb;
    logic clk = 0, clear = 0, stb = 0, din = 0, cs_n = 1;
    logic [11:0] snapshot = 0;
    wire dout, live, we, commit, push, pop;
    logic [2:0] permit = 0;
    wire cfg_write;
    wire [8:0] cfg_value;
    wire [11:0] counts;
    wire [7:0] addr, data;
    wire [15:0] wdata;
    wire [1:0] lane;
    logic [15:0] mem [0:191];
    wire [15:0] rdata = mem[addr];
    proto_link dut (.*);

    function automatic logic [15:0] image(input logic [7:0] i);
        image = {i ^ 8'ha5, i ^ 8'h53};
    endfunction

    // Test oracle observes write and commit signals *before* the capture edge.
    integer writes;
    logic [2:0] events = 0;
    task automatic tick;
        #1;
        if ({commit,push,pop} !== events)
            $fatal(1, "commit/push/pop %b, wanted %b", {commit,push,pop}, events);
        if (we !== 1'b0) begin
            if (clear || live || cs_n || !stb || writes >= 192 ||
                addr !== writes[7:0] || wdata !== image(addr))
                $fatal(1, "write #%0d to %h of %h", writes, addr, wdata);
            mem[addr] = wdata;
            writes++;
        end
        clk = 1;
        #1;
        clk = 0;
        events = 0;
    endtask

    task automatic reset_link;
        clear = 1;
        tick();
        if ({dout,live,counts} !== '0) $fatal(1, "unclean reset");
        clear = 0;
    endtask

    task automatic select_link;
        cs_n = 1;
        stb = 0;
        tick();
        writes = 0;
        cs_n = 0;
        tick();
    endtask

    // Ten clocks per bit. First rise five ticks after selection.
    task automatic serial_bit(input logic b);
        din = b;
        repeat (4) tick();
        stb = 1;
        tick();
        repeat (4) tick();
        stb = 0;
        tick();
    endtask

    task automatic word(input logic [15:0] sent, expected);
        for (int i = 15; i >= 0; i--) begin
            serial_bit(sent[i]);
            if (dout !== expected[i])
                $fatal(1, "sent %h, expected readback %h at bit %0d, got %b",
                       sent, expected, i, dout);
        end
    endtask

    task automatic finish_boot(input logic ok, input int gap);
        repeat (gap-6) tick();
        cs_n = 1;
        tick();
        if ({dout,live} !== {ok,ok} || (ok && counts !== 12'h811))
            $fatal(1, "boot close gap=%0d got %b/%b/%h", gap, dout, live, counts);
    endtask

    task automatic load;
        select_link();
        word(16'ha636, 0);
        word(16'h8110, 0);
        for (int i = 0; i < 192; i++) word(image(i[7:0]), 0);
        if (writes != 192 || live) $fatal(1, "load wrote %0d words", writes);
    endtask

    task automatic compare_image(input logic corrupt_din);
        word(~16'ha636, 16'ha636);
        word(~16'h8110, 16'h8110);
        for (int i = 0; i < 192; i++)
            word(~image(i[7:0]) ^ ((corrupt_din && i == 64) ? 16'h8 : 16'h0), mem[i]);
        if (writes != 192 || live) $fatal(1, "unexpected write or GO during verify");
        repeat (20) tick();
    endtask

    // Freeze a one-tick pulse at rise 3 + 1. An early or late read sees its inverse.
    task automatic frame(input logic [15:0] cmd, input logic [11:0] credit,
                         input int bits, input logic ack, input logic [2:0] effects,
                         input logic [15:0] response, input logic kill);
        logic [15:0] observed;
        logic receipt;
        receipt = dout;
        observed = 0;
        snapshot = credit ^ 12'hffe;
        select_link();
        if (receipt !== dout) $fatal(1, "prior receipt lost on select");
        for (int i = 0; i < bits; i++) begin
            din = i < 16 ? cmd[15-i] : 1'b0;
            repeat (4) tick();
            stb = 1;
            tick();
            if (i == 2) begin
                if (ack && lane !== cmd[15:14]) $fatal(1, "lane not ready");
                snapshot = credit;
            end
            tick();
            snapshot = credit ^ 12'hffe;
            repeat (3) tick();
            stb = 0;
            tick();
            observed = {observed[14:0],dout};
        end
        repeat (4) tick();
        cs_n = 1;
        clear = kill;
        events = effects;
        if (effects[2] && (lane !== cmd[15:14] || data !== cmd[8:1]))
            $fatal(1, "commit lane=%0d data=%h", lane, data);
        #1; // Allow the combinational close and grant to settle.
        if (cfg_write !== (events[2] && cmd[11]) ||
            (cfg_write && cfg_value !== {cmd[10],cmd[8:1]}))
            $fatal(1, "config pulse/value on %h", cmd);
        tick();
        clear = 0;
        if (live !== !kill || dout !== ack || (ack && observed !== response))
            $fatal(1, "cmd %h got ack=%b response=%h vs %b/%h", cmd, dout, observed, ack, response);
    endtask

    // Deselect must see STB low on two successive samples. Both ending
    // the pulse with CS and leaving it high would otherwise commit 0xb0ab.
    task automatic bad_close(input logic high);
        logic [15:0] cmd;
        cmd = 16'hb0ab;
        select_link();
        for (int i = 15; i > 0; i--) serial_bit(cmd[i]);
        din = cmd[0];
        repeat (4) tick();
        stb = 1;
        tick();
        cs_n = 1;
        stb = high;
        tick();
        if (!live || dout !== 0) $fatal(1, "unclean close acknowledged");
    endtask

    initial begin
        reset_link();
        select_link();
        word(16'ha636, 0);
        word(16'h8110, 0);
        word(image(0), 0);
        if (writes != 1) $fatal(1, "partial load");
        reset_link();
        word(16'ha636, 0);
        word(16'h8110, 0);
        word(image(1), 0);
        if (writes != 1) $fatal(1, "rearmed without idle");
        finish_boot(0, 10);

        // Wrong profile and out-of-range counts must never write the first bank.
        for (int i = 0; i < 5; i++) begin
            select_link();
            word(i == 0 ? 16'ha626 : 16'ha636, 0);
            case (i)
                1: word(16'h0110, 0);
                2: word(16'h8910, 0);
                3: word(16'h8100, 0);
                4: word(16'h8111, 0);
                default: word(16'h8110, 0);
            endcase
            word(image(0), 0);
            if (writes != 0) $fatal(1, "invalid header accepted");
            finish_boot(0, 10);
        end

        load();
        word(~16'ha636, 16'ha636);
        finish_boot(0, 10); // short compare
        load();
        mem[191] ^= 16'h0001; // actual stored bit must appear on DOUT
        compare_image(0);
        word(16'h5ad0, 0);
        finish_boot(0, 10);
        load();
        compare_image(1);
        word(16'h5ad0, 0);
        finish_boot(0, 10);
        load();
        compare_image(0);
        word(16'h5ad1, 0);
        finish_boot(0, 10);
        load();
        compare_image(0);
        word(16'h5ad0, 0);
        serial_bit(0); // extra rise
        finish_boot(0, 10);
        load();
        compare_image(0);
        word(16'h5ad0, 0);
        finish_boot(0, 64);
        load();
        compare_image(0);
        word(16'h5ad0, 0);
        finish_boot(1, 63);

        // Exact wire vectors. Probe returns cached snapshot with the CURRENT phase.
        frame(16'h0201, 0, 16, 1, 3'b000, 16'h0000, 0);
        frame(16'hb0ab, 12'hd54, 16, 1, 3'b111, 16'h0d54, 0);
        frame(16'h0201, 0, 16, 1, 3'b000, 16'h3d54, 0);
        frame(16'h6201, 0, 16, 1, 3'b100, 16'h3000, 0); // refused, still commits
        frame(16'h0201, 12'hd54, 16, 1, 3'b000, 0, 0);
        frame(16'h1001, 12'h608, 16, 1, 3'b101, 16'h1608, 0);
        for (int i = 0; i < 16; i++)
            frame(16'hb0ab ^ (16'h1 << i), 12'hd54, 16, 0, 0, 0, 0);
        frame(16'hf2ab, 0, 16, 0, 0, 0, 0); // nonexistent lane
        frame(16'hbcab, 0, 16, 0, 0, 0, 0); // reserved field, parity still even
        frame(16'hb2aa, 0, 16, 0, 0, 0, 0); // low guard missing
        frame(16'hb0ab, 0, 15, 0, 0, 0, 0);
        frame(16'hb0ab, 0, 17, 0, 0, 0, 0);
        bad_close(0);
        bad_close(1);
        frame(16'h0201, 0, 16, 1, 0, 16'h2608, 0);
        // Two data-bit flips change 55 to 56 without upsetting parity.
        frame(16'hb0ad, 12'h800, 16, 1, 3'b110, 16'h2800, 0);
        frame(16'hb0ab, 12'h608, 16, 1, 3'b101, 16'h1608, 0);
        frame(16'hb0ab, 12'hd54, 16, 0, 0, 0, 1); // reset wins at close
        load();
        compare_image(0);
        word(16'h5ad0, 0);
        finish_boot(1, 10);
        frame(16'h0201, 12'hd54, 16, 1, 0, 0, 0); // no stale phase or cache
        // Same setting on B (290) refused then admitted. Probe returns
        // an explicitly typed echo, never a queue credit or data byte.
        frame(16'h4c45, 0, 16, 0, 0, 0, 0);
        frame(16'h0201, 0, 16, 1, 0, 0, 0);
        permit = 3'b010;
        for (int i = 0; i < 16; i++)
            frame(16'h4c45 ^ (16'h1 << i), 0, 16, 0, 0, 0, 0);
        frame(16'h4c45, 0, 16, 1, 3'b100, 0, 0);
        frame(16'h0201, 0, 16, 1, 0, 16'h2645, 0);
        frame(16'h4c45, 0, 16, 0, 0, 0, 1);
        $display("PASS link boot, readback, timeout, parity, frozen grants, probe, reset");
        $finish;
    end
endmodule
`default_nettype wire
