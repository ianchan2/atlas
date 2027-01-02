# Credits and notices

The following notice also accompanies the standalone layout. Keep it
with the Apache 2.0 license when copying the guide or package.

```text
Atlas programmable I/O

This project started from Tiny Tapeout's IHP Verilog template
https://github.com/TinyTapeout/ttihp-verilog-template
revision 3b87b05b738e62103995470f655c4d218d6407fb, Apache License 2.0.
Original template test copyright 2024 Tiny Tapeout.

The original adder, configuration and test infrastructure are in the
development history. Atlas replaces the example circuit, cocotb example,
clock constraints, workflows, project documentation and project metadata.
The early development commits modify the original workflow YAML, README,
.gitignore, info.yaml, docs/info.md, src/config.json, src/project.v,
test/Makefile, test/README.md, test/tb.gtkw, test/tb.v and test/test.py.

The physical flow under hardening/portability/flow-eco1 adapts the SRAM
power delivery plugin and stripe script from Ken Pettit's PRISM project
https://github.com/kdp1965/ihp-um-janestreet-prism under Apache License 2.0.
It uses Atlas memory instances and layout inputs. The power-grid Tcl
derives from LibreLane and OpenLane.
Copyright 2025 LibreLane Contributors
Copyright 2020-2022 Efabless Corporation

The design uses IHP SG13 CMOS5L technology. The layout includes the
routed standard cells and memory macros. Tools, simulation libraries and
the process kit are separate dependencies under their respective terms.

Atlas contributors modified the following files from Tiny Tapeout's
SG13CMOS5L SRAM example in 2026 (Apache License 2.0).
https://github.com/TinyTapeout/ttihp-cmos5l-sram-example
librelane_plugin_sram_pdn.py checks the extended grid and saves both rail
measurements. odb_stripes.py checks the seven macro placements and divides
27 VPWR stripes into 90 local segments. The example credits PRISM.
Copyright 2026 Ken Pettit

The embedded standard cells and both SRAM types use the sg13cmos5l_stdcell
and sg13cmos5l_sram libraries from the IHP Open PDK, Apache License 2.0.
https://github.com/IHP-GmbH/IHP-Open-PDK
revision e73adb4045731ddec21634146d536380057f6a26
Copyright 2023 IHP PDK Authors
Copyright 2024 IHP PDK Authors
Copyright 2025 IHP PDK Authors
```

## Physical inputs

The [Tiny Tapeout SRAM example](https://github.com/TinyTapeout/ttihp-cmos5l-sram-example) supplied the power-grid adapters. The original Git object IDs identify the source files used in the layout.

| File | Git object ID |
|---|---|
| SRAM plugin | `522d22b39c02f935ad49409d701904254a04a582` |
| Stripe script | `5f3e2a301a1c842197433def12a87bff42ae0cfa` |
| Power-grid Tcl | `1e2a5f7e26b1999cb87bf0603cc9fe26d05d088d` |

The distributed Python files include notices describing the changes for Atlas. The [rebuild](hardening.md) checks those notices and restores the exact inputs used by the layout tools. Reading this guide requires neither a process kit nor simulation libraries.

## Protocols

The [catalogue](catalogue.md) links to specifications, format descriptions and reference implementations. The examples use the published device codes, symbol mappings and checksums to generate test traffic locally.

The [device driver test](../test/interop/README.md) uses an optional, separately obtained copy of the MIT-licensed Analog Devices TMC-API. The [instrument tests](../test/recordings/README.md) include timing data from public-domain sigrok-dumps recordings. The external sigrok decoders and the Analog Devices driver remain upstream. The linked test instructions identify the exact revisions.

The [SPI register client](../test/adc/driver.md) uses the separately obtained BSD-3-Clause Analog Devices no-OS software. The [neighbor checks](../test/round/decoder.md) run upstream libsigrokdecode modules outside the project. No copies of those third-party programs are included.

## Guide

For more on the approach used in the opening experiment, see Jane Street’s [Hardcaml starter project](https://github.com/janestreet/hardcaml_template_project) and [The Joy of Expect Tests](https://blog.janestreet.com/the-joy-of-expect-tests/).
