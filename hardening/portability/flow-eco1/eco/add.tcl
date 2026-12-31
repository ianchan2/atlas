# checkpoint.json 6bfc3cf758840f9fdadad1a04793507b4b0a25718fe2a6abb95a99c5bbceca40
# input_id 2deca530bf5796c5a4af49fa8b5c8b985f2bac311daa5190cda9d4b6f22d837a
# flow d81e8b7f7a34e17826afa567c722f05fdaf6293e6ef70ee7382e49e9b8d87f06
# stage47.def b9ac08a734700fb79c0e3fc4d376a3b2dfb59cb02852e32d7e09ed73bcb0ef09
# stage47.odb 3f1ea5bac65712caeb8acaca356e44ecb1af4d4130051cd6f5289a28b2ef54ce
set total 34476
set expected {
    {fix_uio7 sg13cmos5l_dlygate4sd2_1 122880 699300 R0}
    {fix_ui3 sg13cmos5l_dlygate4sd2_1 169440 691740 R0}
    {fix_uio0 sg13cmos5l_dlygate4sd2_1 141120 699300 R0}
    {fix_ui4 sg13cmos5l_dlygate4sd2_1 158880 687960 MX}
    {fix_uio6 sg13cmos5l_dlygate4sd2_1 126720 691740 R0}
    {fix_ui2 sg13cmos5l_dlygate4sd2_1 180000 684180 R0}
    {fix_uio5 sg13cmos5l_dlygate4sd2_1 134400 699300 R0}
    {fix_ui5 sg13cmos5l_dlygate4sd2_1 152640 691740 R0}
    {fix_uio4 sg13cmos5l_dlygate4sd2_1 131040 680400 MX}
    {fix_ui1 sg13cmos5l_dlygate4sd2_1 173280 684180 R0}
    {fix_uio2 sg13cmos5l_dlygate4sd2_1 144000 680400 MX}
    {fix_uio3 sg13cmos5l_dlygate4sd2_1 134880 657720 MX}
    {fix_ui6 sg13cmos5l_dlygate4sd2_1 155040 687960 MX}
    {fix_slew_f3 sg13cmos5l_buf_8 1328640 498960 MX}
    {fix_slew_f0 sg13cmos5l_buf_2 1303680 483840 MX}
    {fix_slew_c5 sg13cmos5l_buf_2 778560 207900 R0}
    {fix_slew_f5 sg13cmos5l_buf_2 1307520 483840 MX}
    {fix_slew_cwen sg13cmos5l_buf_2 795840 215460 R0}
    {fix_dout sg13cmos5l_buf_2 603840 532980 R0}
}
set groups 19
set original(0) {net18}
set driver(0) [list {input18} {sg13cmos5l_buf_2} {X}]
set pins(0) [list [list {input18} {sg13cmos5l_buf_2} {X}] [list {_31277_} {sg13cmos5l_and2_1} {A}]]
set branch(fix_uio7) 0
set load(fix_uio7) [list {_31277_} {sg13cmos5l_and2_1} {A}]
set original(1) {net6}
set driver(1) [list {input6} {sg13cmos5l_buf_2} {X}]
set pins(1) [list [list {input6} {sg13cmos5l_buf_2} {X}] [list {_31314_} {sg13cmos5l_and2_1} {A}]]
set branch(fix_ui3) 1
set load(fix_ui3) [list {_31314_} {sg13cmos5l_and2_1} {A}]
set original(2) {net11}
set driver(2) [list {input11} {sg13cmos5l_buf_2} {X}]
set pins(2) [list [list {input11} {sg13cmos5l_buf_2} {X}] [list {_31270_} {sg13cmos5l_and2_1} {A}]]
set branch(fix_uio0) 2
set load(fix_uio0) [list {_31270_} {sg13cmos5l_and2_1} {A}]
set original(3) {net7}
set driver(3) [list {input7} {sg13cmos5l_buf_2} {X}]
set pins(3) [list [list {input7} {sg13cmos5l_buf_2} {X}] [list {_31310_} {sg13cmos5l_and2_1} {A}]]
set branch(fix_ui4) 3
set load(fix_ui4) [list {_31310_} {sg13cmos5l_and2_1} {A}]
set original(4) {net17}
set driver(4) [list {input17} {sg13cmos5l_buf_2} {X}]
set pins(4) [list [list {input17} {sg13cmos5l_buf_2} {X}] [list {_31276_} {sg13cmos5l_and2_1} {A}]]
set branch(fix_uio6) 4
set load(fix_uio6) [list {_31276_} {sg13cmos5l_and2_1} {A}]
set original(5) {net5}
set driver(5) [list {input5} {sg13cmos5l_buf_2} {X}]
set pins(5) [list [list {input5} {sg13cmos5l_buf_2} {X}] [list {_31313_} {sg13cmos5l_and2_1} {A}]]
set branch(fix_ui2) 5
set load(fix_ui2) [list {_31313_} {sg13cmos5l_and2_1} {A}]
set original(6) {net16}
set driver(6) [list {input16} {sg13cmos5l_buf_2} {X}]
set pins(6) [list [list {input16} {sg13cmos5l_buf_2} {X}] [list {_31273_} {sg13cmos5l_and2_1} {A}]]
set branch(fix_uio5) 6
set load(fix_uio5) [list {_31273_} {sg13cmos5l_and2_1} {A}]
set original(7) {net8}
set driver(7) [list {input8} {sg13cmos5l_buf_2} {X}]
set pins(7) [list [list {input8} {sg13cmos5l_buf_2} {X}] [list {_31312_} {sg13cmos5l_and2_1} {A}]]
set branch(fix_ui5) 7
set load(fix_ui5) [list {_31312_} {sg13cmos5l_and2_1} {A}]
set original(8) {net15}
set driver(8) [list {input15} {sg13cmos5l_buf_2} {X}]
set pins(8) [list [list {input15} {sg13cmos5l_buf_2} {X}] [list {_31272_} {sg13cmos5l_and2_1} {A}]]
set branch(fix_uio4) 8
set load(fix_uio4) [list {_31272_} {sg13cmos5l_and2_1} {A}]
set original(9) {net4}
set driver(9) [list {input4} {sg13cmos5l_buf_2} {X}]
set pins(9) [list [list {input4} {sg13cmos5l_buf_2} {X}] [list {_31309_} {sg13cmos5l_and2_1} {A}]]
set branch(fix_ui1) 9
set load(fix_ui1) [list {_31309_} {sg13cmos5l_and2_1} {A}]
set original(10) {net13}
set driver(10) [list {input13} {sg13cmos5l_buf_2} {X}]
set pins(10) [list [list {input13} {sg13cmos5l_buf_2} {X}] [list {_31268_} {sg13cmos5l_and2_1} {A}]]
set branch(fix_uio2) 10
set load(fix_uio2) [list {_31268_} {sg13cmos5l_and2_1} {A}]
set original(11) {net14}
set driver(11) [list {input14} {sg13cmos5l_buf_2} {X}]
set pins(11) [list [list {input14} {sg13cmos5l_buf_2} {X}] [list {_31269_} {sg13cmos5l_and2_1} {A}]]
set branch(fix_uio3) 11
set load(fix_uio3) [list {_31269_} {sg13cmos5l_and2_1} {A}]
set original(12) {net9}
set driver(12) [list {input9} {sg13cmos5l_buf_2} {X}]
set pins(12) [list [list {input9} {sg13cmos5l_buf_2} {X}] [list {_34975_} {sg13cmos5l_and2_1} {A}]]
set branch(fix_ui6) 12
set load(fix_ui6) [list {_34975_} {sg13cmos5l_and2_1} {A}]
set original(13) {bank\[5\].row\[3\]}
set driver(13) [list {_33961_} {sg13cmos5l_o21ai_1} {Y}]
set pins(13) [list [list {bank\[5\].program_store} {RM_IHPSG13_1P_512x16_c2_bm_bist} {A_ADDR[3]}] [list {_33961_} {sg13cmos5l_o21ai_1} {Y}]]
set branch(fix_slew_f3) 13
set load(fix_slew_f3) [list {bank\[5\].program_store} {RM_IHPSG13_1P_512x16_c2_bm_bist} {A_ADDR[3]}]
set original(14) {bank\[5\].row\[0\]}
set driver(14) [list {_32907_} {sg13cmos5l_o21ai_1} {Y}]
set pins(14) [list [list {bank\[5\].program_store} {RM_IHPSG13_1P_512x16_c2_bm_bist} {A_ADDR[0]}] [list {_32907_} {sg13cmos5l_o21ai_1} {Y}]]
set branch(fix_slew_f0) 14
set load(fix_slew_f0) [list {bank\[5\].program_store} {RM_IHPSG13_1P_512x16_c2_bm_bist} {A_ADDR[0]}]
set original(15) {bank\[2\].row\[5\]}
set driver(15) [list {_31704_} {sg13cmos5l_o21ai_1} {Y}]
set pins(15) [list [list {bank\[2\].program_store} {RM_IHPSG13_1P_512x16_c2_bm_bist} {A_ADDR[5]}] [list {_31704_} {sg13cmos5l_o21ai_1} {Y}]]
set branch(fix_slew_c5) 15
set load(fix_slew_c5) [list {bank\[2\].program_store} {RM_IHPSG13_1P_512x16_c2_bm_bist} {A_ADDR[5]}]
set original(16) {bank\[5\].row\[5\]}
set driver(16) [list {_36873_} {sg13cmos5l_o21ai_1} {Y}]
set pins(16) [list [list {bank\[5\].program_store} {RM_IHPSG13_1P_512x16_c2_bm_bist} {A_ADDR[5]}] [list {_36873_} {sg13cmos5l_o21ai_1} {Y}]]
set branch(fix_slew_f5) 16
set load(fix_slew_f5) [list {bank\[5\].program_store} {RM_IHPSG13_1P_512x16_c2_bm_bist} {A_ADDR[5]}]
set original(17) {bank\[2\].wr}
set driver(17) [list {_26498_} {sg13cmos5l_nor2_1} {Y}]
set pins(17) [list [list {bank\[2\].program_store} {RM_IHPSG13_1P_512x16_c2_bm_bist} {A_WEN}] [list {_37883_} {sg13cmos5l_nor3_1} {B}] [list {_26498_} {sg13cmos5l_nor2_1} {Y}]]
set branch(fix_slew_cwen) 17
set load(fix_slew_cwen) [list {bank\[2\].program_store} {RM_IHPSG13_1P_512x16_c2_bm_bist} {A_WEN}]
set original(18) {_08163_}
set driver(18) [list {_36568_} {sg13cmos5l_nor4_1} {Y}]
set pins(18) [list [list {_36570_} {sg13cmos5l_o21ai_1} {A1}] [list {_36568_} {sg13cmos5l_nor4_1} {Y}]]
set branch(fix_dout) 18
set load(fix_dout) [list {_36570_} {sg13cmos5l_o21ai_1} {A1}]
set match {^(fix_uio7|fix_ui3|fix_uio0|fix_ui4|fix_uio6|fix_ui2|fix_uio5|fix_ui5|fix_uio4|fix_ui1|fix_uio2|fix_uio3|fix_ui6|fix_slew_f3|fix_slew_f0|fix_slew_c5|fix_slew_f5|fix_slew_cwen|fix_dout)$}
# Require a separately pinned source ODB, read.tcl, libraries and SDC.
if {![file isdirectory changed] || [llength [glob -nocomplain changed/*]]} {error "need empty changed/"}
set f [open sites.txt r]
set rows [split [string trim [read $f]] "\n"]
close $f
if {$rows ne [list {*}$expected]} {error "sites mismatch"}
source read.tcl
set block [ord::get_db_block]
set db [ord::get_db]
proc valid {obj name} {
    if {$obj eq "" || $obj eq "NULL"} {error "missing $name"}
    return $obj
}
proc target {owner master pin} {
    global block
    set i [valid [$block findInst $owner] $owner]
    if {[[$i getMaster] getName] ne $master} {error "wrong master $owner"}
    return [valid [$i findITerm $pin] $owner/$pin]
}
proc terminals {net expected} {
    set actual {}
    foreach term [$net getITerms] {
        lappend actual [list [[$term getInst] getName] [[$term getMTerm] getName]]
    }
    if {[llength [$net getBTerms]] || [lsort $actual] ne [lsort $expected]} {
        error "connectivity [$net getName] $actual"
    }
}
if {[$block getName] ne "tt_um_ianchan2_proto" || [llength [$block getInsts]] != $total} {error "wrong database"}
# Validate complete original fanout, including siblings, before touching the database.
for {set a 0} {$a<$groups} {incr a} {
    set src [target {*}$driver($a)]
    set par($a) [valid [$src getNet] $original($a)]
    if {[$par($a) getName] ne $original($a)} {error "net changed $original($a)"}
    if {[$par($a) getSigType] ne "SIGNAL"} {error "non-signal parent $original($a)"}
    set oldwire($a) [valid [$par($a) getWire] $original($a)]
    set kept($a) {}
    foreach triple $pins($a) {
        lassign $triple i m p
        target $i $m $p
        lappend kept($a) [list $i $p]
    }
    terminals $par($a) $kept($a)
}
foreach row $rows {
    lassign $row key cell x y orient
    set a $branch($key)
    set master($key) [valid [$db findMaster $cell] $cell]
    set dst($key) [target {*}$load($key)]
    lassign $load($key) i m p
    set moved($key) [list $i $p]
    set at [lsearch -exact $kept($a) $moved($key)]
    if {$at<0 || [[$dst($key) getNet] getName] ne $original($a)} {error "sink mismatch $key"}
    set kept($a) [lreplace $kept($a) $at $at [list $key A]]
}
for {set a 0} {$a<$groups} {incr a} {
    odb::dbWire_destroy $oldwire($a)
}
foreach row $rows {
    lassign $row key cell x y orient
    set a $branch($key)
    set leaf [format "%s_out" $key]
    set sub($key) [valid [odb::dbNet_create $block $leaf] $key]
    set buf [valid [odb::dbInst_create $block $master($key) $key] $cell]
    odb::dbITerm_connect [$buf findITerm A] $par($a)
    odb::dbITerm_disconnect $dst($key)
    odb::dbITerm_connect $dst($key) $sub($key)
    odb::dbITerm_connect [$buf findITerm X] $sub($key)
    $buf setOrient $orient
    $buf setLocation $x $y
    $buf setPlacementStatus PLACED
    puts "BRANCH $key [$par($a) getName] [$sub($key) getName] [lindex $driver($a) 0] $x $y $orient"
}
add_global_connection -net VPWR -inst_pattern $match -pin_pattern {^VDD$} -power
add_global_connection -net VGND -inst_pattern $match -pin_pattern {^VSS$} -ground
global_connect
proc audit_hold {} {
    global block rows groups par sub moved kept total
    if {[llength [$block getInsts]]!=$total+[llength $rows]} {error "changed cell count"}
    for {set a 0} {$a<$groups} {incr a} {terminals $par($a) $kept($a)}
    foreach row $rows {
        lassign $row key cell x y orient
        if {[$sub($key) getSigType] ne "SIGNAL"} {error "non-signal leaf $key"}
        terminals $sub($key) [list [list $key X] $moved($key)]
        foreach {pin net} {VDD VPWR VSS VGND} {
            set power [target $key $cell $pin]
            if {![$power isSpecial] || [[$power getNet] getName] ne $net} {error "rail $key/$pin"}
        }
    }
}
audit_hold
set rc [check_placement -verbose]
if {$rc ne "" && $rc ne "0"} {error "placement $rc"}
set_routing_layers -signal Metal2-Metal4 -clock Metal2-Metal4
set_global_routing_layer_adjustment * 0.3
set_macro_extension 0
set_propagated_clock [all_clocks]
global_route -congestion_iterations 50 -verbose
audit_hold
set top changed/tt_um_ianchan2_proto
write_verilog $top.nl.v
write_verilog -include_pwr_gnd $top.pnl.v
write_def $top.def
write_db $top.odb
puts "LOCAL_ECO_DONE"
