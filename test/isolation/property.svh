// SPDX-License-Identifier: Apache-2.0
// MSB-first B pause, resume, marker, rollback, retire, diagnostic, cache.
function permitted(input [17:0] f);
  permitted = f==18'h09a03 || f==18'h09801 || f==18'h39b43 ||
              f==18'h39f63 || f==18'h39d83 || f==18'h39fa3 || f==18'h08001;
endfunction
function valid(input live, armed, input [5:0] row, col,
    input [2:0] state, lane, input prev_cs, sample_due,
    input [4:0] bit_idx, input [10:0] word_idx, input [17:0] shift, input [5:0] pending);
  reg [2:0] partial;
  begin
    partial = shift >> (bit_idx-3);
    valid = live && !armed && !row && !col && state<=6 && (!prev_cs || state==0)
        && (!sample_due || lane==1 || lane==7)
        && (state!=4 || (bit_idx<=17 && (bit_idx<4 || lane==partial)))
        && (state!=5 || (permitted(shift) && lane==shift[17:15] && pending==(6'b1<<lane)))
        && (!(state==1 || state==2 || state==3 || state==6) || word_idx[10:8]==1);
  end
endfunction
function allowed(input [2:0] state, input prev_cs, prev_stb,
                 input [2:0] ui, input [4:0] bit_idx, input [17:0] shift);
  allowed = !(!prev_cs && !ui[2] && !prev_stb && ui[0] && state==4) ||
            ((bit_idx!=3 || shift[2:0]==1 || shift[2:0]==7) &&
             (bit_idx!=17 || permitted({shift[16:0],ui[1]})));
endfunction
`define VALID(S,T) valid(S``_live_``T,S``_armed_a_``T,S``_route_``T,S``_consumers_``T, \
 S``_state_``T,S``_lane_``T,S``_prev_cs_``T,S``_sample_due_``T,S``_bit_index_``T, \
 S``_word_index_``T,S``_shift_``T,S``_pending_lane_``T)
`define ALLOW(S) allowed(S``_state_q,S``_prev_cs_q,S``_prev_stb_q,S``_ui_prev_q[2:0],S``_bit_index_q,S``_shift_q)
`define SAME(W,M) (((l_``W ^ r_``W) & M)==0)
wire [7:0] mask = l_pinmap_q[0] ? 8'hfe : 8'hef;
`define PADS(T) (`SAME(ui_meta_``T,8'hd8) && `SAME(ui_sync_``T,8'hd8) && `SAME(ui_prev_``T,8'hd8) && \
 `SAME(u_meta_``T,mask) && `SAME(u_sync_``T,mask) && `SAME(u_sample_``T,8'hef) && `SAME(u_prev_``T,8'hef))
// Pending event with the source disabled would erroneously sample host data.
`define EVENTS(T) (l_event0_``T!=4 && l_event2_``T!=4 && l_event3_``T!=4 && l_event4_``T!=4 && l_event5_``T!=4)
(* keep *) wire event_pre = `EVENTS(q);
(* keep *) wire event_next = `EVENTS(d);
(* keep *) wire env = event_pre && `VALID(l,q) && `VALID(r,q) && `ALLOW(l) && `ALLOW(r) &&
    `PADS(q) && `SAME(ui_in,8'hd8) && `SAME(uio_in,mask);
(* keep *) wire pin_ok = `SAME(uo_out,8'hee) && `SAME(uio_oe,mask) && `SAME(uio_out,mask);
(* keep *) wire inv_ok = `EVENTS(d) && `VALID(l,d) && `VALID(r,d) && l_pinmap_d==l_pinmap_q &&
    l_counts_d==l_counts_q && r_pinmap_d==r_pinmap_q && r_counts_d==r_counts_q;
(* keep *) wire pad_ok = `PADS(d);
(* keep *) wire step_ok = l_common_d == r_common_d;
`define STORE(I) (l_ram``I == r_ram``I && !l_ram``I[11] && !r_ram``I[11])
(* keep *) wire mem_ok = `STORE(0) && `STORE(2) && `STORE(3) && `STORE(4) && `STORE(5);

// Predict B's management transitions independently of flip/rollback/ack.
wire [2:0] host = r_ui_prev_q[2:0];
wire close = !r_prev_cs_q && host[2] && !host[0] && !r_prev_stb_q;
wire rising = !r_prev_cs_q && !host[2] && host[0] && !r_prev_stb_q;
wire eligible = r_paused_q[1] && r_b_drained && !r_b_owned;
wire writable = eligible && !r_backup_q[1];
wire reversible = eligible && r_backup_q[1];
wire fresh = r_see_age < 63;
wire last_go = rising && fresh && r_state_q==3 && r_bit_index_q==15;
wire match_tag = {r_shift_q[14:0],host[1]} == (r_read_crc_q ^ 16'h5ab1);
wire commit_b = close && r_state_q==6 && fresh && !r_see_mismatch && writable;
wire undo_b = close && r_state_q==5 && r_shift_q==18'h39f63 && reversible;
wire drop_b = close && r_state_q==5 && r_shift_q==18'h39d83 && reversible;
wire swap_close = close && (r_state_q==6 ||
    (r_state_q==5 && (r_shift_q==18'h39f63 || r_shift_q==18'h39d83)));
wire transfer = r_state_q==1 || r_state_q==2 || r_state_q==3 || r_state_q==6;
wire load = r_state_q==1 && fresh && rising && r_bit_index_q==15;
(* keep *) wire control_ok =
    (!last_go || r_state_d==(match_tag ? 6 : 0)) &&
    (!(close && r_state_q<4) || (!r_dout_d && r_state_d==0)) &&
    (!(r_state_q==0 && !r_prev_cs_q) || r_state_d==0) &&
    (!transfer || r_ram1=={load,1'b1,!load,~r_image_q[1],r_word_index_q[7:0]}) &&
    (!swap_close || r_dout_d==(commit_b || undo_b || drop_b)) &&
    r_image_d[1]==(r_image_q[1] ^ (commit_b || undo_b)) &&
    r_backup_d[1]==(commit_b || (r_backup_q[1] && !(undo_b || drop_b)));
(* keep *) wire ok = step_ok && pin_ok && inv_ok && pad_ok && mem_ok && control_ok;

// Corollary for a drained B with no armed service. Even B's program and
// private registers may differ. Only its three idle pin flop values must agree.
(* keep *) wire idle_pre = !l_idle_bits_q && !r_idle_bits_q && l_b_pins_q==r_b_pins_q;
(* keep *) wire idle_ok = !l_idle_bits_d && !r_idle_bits_d && l_b_pins_d==r_b_pins_d &&
    `SAME(uo_out,8'hfe) && l_uio_oe==r_uio_oe && l_uio_out==r_uio_out;

// The following restrictions apply only to witnesses and fault injections.
(* keep *) wire pair_start = l_state_q==0 && l_prev_cs_q && !l_prev_stb_q &&
    l_ui_prev_q[2:0]==4 && l_ui_sync_q[2:0]==4 && l_ui_meta_q[2:0]==4 && l_ui_in[2:0]==4 &&
    l_match==r_match && l_image_q==r_image_q && l_backup_q==r_backup_q &&
    l_dout1==r_dout1 && l_dout6==r_dout6 && l_uio_in==r_uio_in &&
    l_ui_in[7:3]==r_ui_in[7:3] && l_counts_q==24'h111112 && !r_see_check_due &&
    !l_see_check_due && l_read_crc_q==16'hffff && r_lane_q==7 &&
    (r_state_q!=1 || r_shift_q[17:15]==3) &&
    idle_pre && r_pinmap_q==0 && r_paused_q==2 &&
    (r_state_q==5 ? (r_image_q==2 && r_backup_q==2 && !r_see_mismatch && r_see_age==0 &&
                     r_word_index_q==11'h7fd && r_bit_index_q==0) :
                   (r_image_q==0 && r_backup_q==0 && r_word_index_q==256 &&
                    (r_state_q==6 ? (r_see_age==6 && r_bit_index_q==0 && r_shift_q[15:0]==16'heb27) :
                                    (r_see_age==3 && !r_see_mismatch)))) &&
    (r_state_q==5 || r_state_q==1 ? r_read_crc_q==16'hffff :
                                    (r_read_crc_q ^ 16'h5ab1)==16'heb27);
(* keep *) wire write_b = load && writable && r_word_index_q==256;
(* keep *) wire tag_ok = last_go && writable && {r_shift_q[14:0],host[1]}==16'heb27;
(* keep *) wire tag_bad = last_go && writable && {r_shift_q[14:0],host[1]}==16'heb26;
(* keep *) wire install = commit_b && !r_image_q[1];
(* keep *) wire rollback = undo_b && r_image_q[1];
(* keep *) wire refused = close && r_state_q==6 && writable && r_see_mismatch;
(* keep *) wire write_driving = write_b && l_a_busy && l_uio_oe[0] && !l_uio_out[0];
(* keep *) wire install_launch = install && l_launch;
(* keep *) wire bank_diff = ((l_image_d ^ r_image_d) & 6'b111101)!=0;
(* keep *) wire write_a = r_ram0[11] && !l_ram0[11];
(* keep *) wire release_a = l_a_busy && l_uio_oe[0] && !l_uio_out[0] && !r_uio_oe[0];
(* keep *) wire lost_start = l_launch && !r_launch;
