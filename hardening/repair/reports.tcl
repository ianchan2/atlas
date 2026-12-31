set clocks [all_clocks]
set ck [lindex $clocks 0]
puts "CLOCK85 [llength $clocks] [get_property $ck name] [get_property $ck period] [expr {!![get_property $ck is_propagated]}]"
report_clock_latency -clock $ck
report_parasitic_annotation -report_unannotated
puts F4_COVER_SETUP
check_setup -verbose -unconstrained_endpoints -multiple_clock -no_clock -no_input_delay -loops -generated_clocks
puts F4_COVER_END
report_check_types -max_slew -max_capacitance -max_fanout -violators
puts "F4_FLOW_ELEC [sta::max_slew_violation_count] [sta::max_capacitance_violation_count] [sta::max_fanout_violation_count]"
proc census85 {label side args} {
    foreach path [find_timing_paths -unique_paths_to_endpoint -path_delay $side -sort_by_slack -group_path_count 20000 -endpoint_path_count 1 {*}$args] {
        set a [get_property [get_property $path startpoint] full_name]
        set b [get_property [get_property $path endpoint] full_name]
        puts "$label $side $a $b [get_property $path slack]"
    }
}
foreach side {min max} {
    puts "F4_FLOW_WS $side [worst_slack -$side] [total_negative_slack -$side]"
    report_checks -sort_by_slack -path_delay $side -fields {slew cap input net fanout} -format full_clock_expanded -group_path_count 4
    census85 F4_FLOW_PATH $side
}
puts PRIMARY_DONE
if {[catch {
    set groups(FF) [get_pins */CLK]
    set groups(PORT) [get_ports {ena rst_n ui_in* uio_in*}]
    set groups(SRAM) [get_pins */A_CLK]

    foreach kind [lsort [array names groups]] {
        set pins $groups($kind)
        puts "LAUNCH85 $kind [llength $pins]"
        if {![llength $pins]} {continue}
        foreach side {min max} {
            census85 FROM_$kind $side -from $pins
            report_checks -path_delay $side -from $pins -sort_by_slack -group_path_count 1 -fields {slew cap input net fanout} -format full_clock_expanded
        }
    }
} msg]} {puts "GROUP_ERROR $msg"}
puts END85
if {[string match "*_main90" [pwd]]} {
    set n 0
    foreach pin [get_pins */A_ADDR*] {
        set id [get_property $pin full_name]
        puts "ADDRESS $id"
        report_checks -to $pin -path_delay max -fields {slew cap input net fanout} -format full_clock_expanded
        incr n
    }
    puts "ADDR_END $n"
    report_check_types -max_slew -max_capacitance -max_fanout

}
puts PULSE_BEGIN
report_check_types -min_pulse_width -max_count 20000 -digits 6 -no_line_splits
puts PULSE_VIOLATORS
report_check_types -min_pulse_width -digits 6 -violators
puts PULSE_END
