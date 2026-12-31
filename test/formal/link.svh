// SPDX-License-Identifier: Apache-2.0
// No assumptions on host timing, readback bits or permissions. Track the
// tag edge independently, including expiration, extra strobes and aborts.
reg f_tagged;
wire f_rise = stb && !prev_stb;
wire [15:0] f_tag = read_crc ^ (live ? (16'h5ab0 | {13'b0,word_index[10:8]}) : 16'h5ad0);
wire f_last_go = state == GO && bit_index == 15 && f_rise && {shift[14:0],din} == f_tag;
always @(posedge clk)
    f_tagged <= !clear && !prev_cs && !cs_n && age < 63 &&
                (f_last_go || (f_tagged && !f_rise));

// Compare the bit actually returned with the DIN sampled on the preceding
// VERIFY strobe. A mismatch or early first bit poisons the entire window.
reg f_due, f_sent, f_bad;
wire f_verify = !clear && !prev_cs && !cs_n && state == VERIFY && age < 63 && f_rise;
always @(posedge clk) begin
    f_due <= f_verify;
    f_sent <= din;
    if (clear || (prev_cs && !cs_n && !stb && !prev_stb)) f_bad <= 0;
    else if ((f_due && f_sent == dout) ||
             (f_verify && word_index < 11'h7fd && bit_index == 0 && age < 3)) f_bad <= 1;
end

wire [2:0] f_partial = shift >> (bit_index - 5'd3);
wire [2:0] f_addr = shift[17:15];
wire [5:0] f_lane = 6'd1 << f_addr;
wire [5:0] f_bank = 6'd1 << word_index[10:8];
wire [5:0] f_old = 6'd1 << shift[3:1];
wire f_update = live && (state == LOAD || state == VERIFY || state == GO || state == UPEND);
wire f_parity = shift[0] && !(^shift);
wire f_request = shift[12:10] == 0 && shift[14:13] != 0;
wire f_inv = state <= UPEND && (!prev_cs || state == IDLE)
    && (live || (image == 0 && backup == 0 && !phase))
    && (state != UPEND || live)
    && check_due == f_due && mismatch == f_bad
    && (!f_due || (!prev_cs && f_sent == shift[0] && (state == VERIFY || state == GO)))
    && f_tagged == (state == UPEND || (!live && state == PENDING))
    && (state != FRAME || (live && bit_index <= 17 && (bit_index < 4 || lane == f_partial)))
    && (!(live && state == PENDING) || (lane == f_addr &&
        pending_lane == (f_parity ? f_lane : 6'd0) && transfer_op == f_request))
    && (!f_update || (f_bank != 0 && (f_bank & backup) == 0));
(* keep *) wire f_pre = clear || f_inv;

wire f_clean = !clear && cs_n && !prev_cs && !stb && !prev_stb;
wire f_install = f_clean && live && f_tagged && !f_bad && age < 63
                 && |(f_bank & update_ok & ~backup);
wire f_boot = f_clean && !live && f_tagged && !f_bad && age < 63;
wire f_frame = f_clean && live && state == PENDING && f_parity;
wire f_mgmt = f_frame && shift[17:10] == 8'he7 && |(f_old & update_ok & backup);
wire f_rollback = f_mgmt && shift[8:4] == 5'b10110;
wire f_retire = f_mgmt && shift[8:4] == 5'b11000;
wire f_transfer = f_frame && f_request && f_addr < 6 && !(armed_a && f_addr < 2)
    && (!shift[14] || |(host_tx & f_lane))
    && (!shift[13] || |(host_rx & f_lane) || (frozen[10:9] == 3 && |(route_fault & f_lane)));

reg [5:0] f_image, f_backup;
reg f_effects, f_live, f_phase, f_keep_cfg, f_keep_cache, f_ack_due, f_must_ack;
reg [26:0] f_cfg;
reg [12:0] f_cache;
always @(posedge clk) begin
    f_image <= clear ? 0 : image ^ (f_install ? f_bank : f_rollback ? f_old : 6'b0);
    f_backup <= clear ? 0 : f_install ? backup | f_bank :
                (f_retire || f_rollback) ? backup & ~f_old : backup;
    f_live <= !clear && (live || f_boot);
    f_phase <= !clear && (phase ^ commit);
    f_cfg <= {counts,pinmap};
    f_keep_cfg <= !clear && live;
    f_cache <= cache;
    f_keep_cache <= !clear && !commit;
    f_ack_due <= !clear && !prev_cs && cs_n && (!live || f_update ||
                 (state == PENDING && shift[17:10] == 8'he6));
    f_must_ack <= f_install || f_boot;
    f_effects <= (!we || (!clear && !cs_n && f_rise && state == LOAD &&
                 bit_index == 15 && age < 63 && addr == word_index && addr < 1536 &&
                 (!live || (f_update && !(|(backup & f_bank))))))
        && (!commit || (f_frame || f_install))
        && (!(f_install || f_rollback || f_retire || f_transfer) || commit)
        && (!(live && state == PENDING && shift[17:10] == 8'he6) || !commit)
        && push == (f_transfer && shift[14] && frozen[11])
        && pop == (f_transfer && shift[13] && frozen[10])
        && (!service_write || (!push && !pop))
        && (clear || xfer_q == (f_transfer ? f_lane : 6'd0));
end
(* keep *) wire f_ok = f_inv && f_effects && image == f_image && backup == f_backup
    && live == f_live && phase == f_phase && (!f_keep_cfg || {counts,pinmap} == f_cfg)
    && (!f_keep_cache || cache == f_cache) && (!f_ack_due || dout == f_must_ack);

// Witness cut points are used only for examples. None are proof premises.
(* keep *) wire f_cold = f_inv && state == LOAD && !live &&
    word_index == 11'h7fd && bit_index == 15;
(* keep *) wire f_at_go = f_inv && live && state == GO && word_index == 0
    && bit_index == 15 && !prev_stb && !check_due && age == 3
    && image == 0 && backup == 0 && !phase && f_last_go;
(* keep *) wire f_at_frame = f_inv && live && state == FRAME && bit_index == 17
    && !prev_stb && image == 0 && backup == 0 && !phase && frozen[11]
    && {shift[16:0],din} == 18'h04155;
(* keep *) wire f_grant = f_transfer && push && !pop && commit && xfer_q == 1;
(* keep *) wire f_installed = f_ok && live && dout && image == 1 && backup == 1 && phase;
(* keep *) wire f_refused = f_ok && live && !dout && image == 0 && backup == 0 && !phase;
(* keep *) wire f_denied_boot = f_ok && !live && !dout && state == IDLE;
