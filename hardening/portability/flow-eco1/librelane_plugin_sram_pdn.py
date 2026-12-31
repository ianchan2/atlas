# Modified by Atlas contributors (2026) from Tiny Tapeout's SRAM example.
# Recheck both supply rails after extension and retain readings. See NOTICE.
"""
LibreLane plugin: extend the tile's Metal4 power stripes over the IHP SRAM
macro (see odb_stripes.py for what the step does and why).

Based on Ken Pettit's librelane_plugin_prism_pdn.py from
https://github.com/kdp1965/ihp-um-janestreet-prism.

LibreLane loads this file automatically, as it imports any librelane_plugin_*
module from the directory it runs in (the repository root). The "meta" block
in src/config.json runs the step right after OpenROAD.GeneratePDN.
"""
import os
from decimal import Decimal

from librelane.config import Variable
from librelane.steps import Step
from librelane.steps.odb import OdbpyStep

HERE = os.path.dirname(os.path.abspath(__file__))


@Step.factory.register()
class ExtendPowerStripes(OdbpyStep):
    id = "Project.ExtendPowerStripes"
    name = "Extend Power Stripes Over the IHP SRAM"

    config_vars = [
        Variable("EXTEND_STRIPES_LAYER", str, "The tile's vertical single-layer PDN layer, which is also the layer of the IHP SRAM's power columns.", default="Metal4"),
        Variable("EXTEND_STRIPES_CLEARANCE", Decimal, "Spacing kept between a drawn stripe and the tile's signal pins on the stripe layer.", units="µm", default=Decimal("0.24")),
        Variable("EXTEND_STRIPES_PIN_FACE_MARGIN", Decimal, "No rail via stack within this distance of a macro edge that carries pins (the stack would block the pins' escape); 0 leaves pdngen's stacks alone.", units="µm", default=Decimal("3")),
        Variable("EXTEND_STRIPES_SRAM_ARRAY_EVERY_OTHER", bool, "In each bit-cell array of an IHP SRAM, add a VPWR/VGND stripe pair on every other available pair position (the grid's pairs stay; the macro's standard-cell band is left as the grid gives it).", default=False),
    ]

    def get_script_path(self):
        return os.path.join(HERE, "odb_stripes.py")

    def get_command(self):
        cmd = super().get_command() + [
            "--layer", self.config["EXTEND_STRIPES_LAYER"],
            "--clearance", str(self.config["EXTEND_STRIPES_CLEARANCE"]),
            "--pin-face-margin", str(self.config["EXTEND_STRIPES_PIN_FACE_MARGIN"]),
        ]
        if self.config["EXTEND_STRIPES_SRAM_ARRAY_EVERY_OTHER"]:
            cmd += ["--sram-array-every-other"]
        return cmd

    def run(self, state_in, **kwargs):
        # The original PDN step analyzes before the SRAM grid is wired.
        # Measure again on the *new* ODB, with both original rails mandatory.
        # Keep both sets of evidence. The downstream stock checker stays on.
        import json, subprocess, hashlib
        from pathlib import Path
        from librelane.state import DesignFormat
        from librelane.steps.openroad import get_psm_error_count
        views, metrics = super().run(state_in, **kwargs)
        work = Path(self.step_dir) / 'recheck'
        work.mkdir()
        actual = Path(str(views[DesignFormat.ODB]))
        stem = "design__power_grid_violation__count"
        rails = ("VPWR", "VGND")
        before = {k:str(v) for k,v in state_in.metrics.items() if str(k).startswith(stem)}
        path = work / 'check.tcl'
        path.write_text('read_db {'+str(actual)+'}\n'+'''
foreach rail {VPWR VGND} {
    set f [open "$rail.rpt" w]
    close $f
    check_power_grid -net $rail -error_file "$rail.rpt"
}
write_abstract_lef exported.lef
''')
        out = subprocess.run(["openroad","-no_init","-no_splash","-exit","-threads","1","check.tcl"], cwd=work, stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=90)
        (work/'psm.log').write_bytes(out.stdout)
        out.check_returncode()
        report = out.stdout.decode()
        measured = {}
        for rail in rails:
            if report.count(f'[INFO PSM-0040] All shapes on net {rail} are connected.')!=1:
                raise RuntimeError("Missing affirmative power-grid verdict for "+rail)
            with (work/(rail+'.rpt')).open() as stream:
                measured[stem+'__net:'+rail] = get_psm_error_count(stream)
        measured[stem]=sum(measured.values())
        evidence=dict(before=before, after=measured, odb=str(actual),digest=hashlib.sha256(actual.read_bytes()).hexdigest())
        (work/'readings.json').write_text(json.dumps(evidence,indent=2)+'\n')
        if measured[stem] or 'PSM-0025' in report or '[ERROR' in report:
            raise RuntimeError('Supply check failed')
        metrics.update(measured)
        return views, metrics
