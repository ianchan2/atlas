#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Link-only transaction accounting and bank safety, under arbitrary pin sequences."""
from hashlib import sha256
import os
from pathlib import Path
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
if not __debug__:
    raise SystemExit("Enable Python assertions")

# This auxiliary counter is separate from the implementation and never synthesized.
PROPERTIES = r"""
    reg started = 0;
    reg [7:0] strobes;
    reg [15:0] saved_crc;
    always @(posedge clk) begin
        if (!started) assume(clear);
        started <= 1;
        if (advance) saved_crc <= read_crc;
        if (clear || cs_n || prev_cs) strobes <= 0;
        else if (stb && !prev_stb && strobes != 255) strobes <= strobes + 1;

        if (started) begin
            assert(chunks <= 64);
            if (!live) assert(!segment && state != FRAME && state != UPEND);
            if (chunks != 0) assert(live && staged_lane < 6 && !backup[staged_lane]);
            if (check_due) assert(prev_stb && (state == VERIFY || state == GO));
            if (state == INDEX) assert(live && segment);
            if (live && state != IDLE) assert(!prev_cs);
            if (live && state == FRAME) assert(strobes == bit_index && bit_index < 18);
            if (live && state == PENDING) assert(strobes == 18);
            if (chunks != 0 && (state == FRAME || state == PENDING || (state == IDLE && prev_cs)))
                assert(read_crc == saved_crc);
            if (live && (state == INDEX || updating)) begin
                assert(target < 6 && !backup[target] && bit_index < 16);
                if (segment) begin
                    assert(chunks < 64 && (chunks == 0 || target == staged_lane));
                    if (state != INDEX) assert(word_index[7:2] == chunks[5:0]);
                    if (state == INDEX || state == LOAD)
                        assert(read_crc == (chunks == 0 ? 16'hffff : saved_crc));
                    if (state == LOAD && word_index[1:0] == 0 && bit_index == 0)
                        assert(shift[15:0] == 16'h5a00 + chunks);
                    case (state)
                    INDEX: assert(strobes == 18 + bit_index);
                    LOAD: assert(strobes == 34 + {word_index[1:0],bit_index[3:0]});
                    VERIFY: assert(strobes == 98 + {word_index[1:0],bit_index[3:0]});
                    GO: assert(strobes == 162 + bit_index);
                    UPEND: assert(strobes == 178 && bit_index == 0);
                    default: assert(0);
                    endcase
                end
            end
            if (live && state == UPEND) assert(!check_due && shift[15:0] == tag);
            if (live && we) assert(updating && addr[10:8] < 6 && !backup[addr[10:8]]);
            if (advance) assert(!flip && strobes == 178 && clean_close && !expired &&
                                !mismatch && writable[target] && shift[15:0] == tag);
            if (publish) assert(chunks == 64 && strobes == 18 && clean_close && !expired &&
                                data == 8'hf0 + staged_lane && writable[staged_lane]);
            if ($past(clear || !live)) begin
                assert(chunks == 0 && image == 0 && backup == 0);
            end else begin
                if ($past(advance)) begin
                    assert(chunks == $past(chunks) + 1 && staged_lane == $past(target));
                    assert(image == $past(image) && backup == $past(backup));
                end else if ($past(!prev_cs && cs_n && !peer_pop)) begin
                    assert(chunks == 0);
                end else begin
                    assert(chunks == $past(chunks) && staged_lane == $past(staged_lane));
                end
                if ($past(publish)) begin
                    assert(image == ($past(image) ^ (6'b1 << $past(staged_lane))));
                    assert(backup == ($past(backup) | (6'b1 << $past(staged_lane))));
                end else if (!$past((verified && !segment) || rollback || retire)) begin
                    assert(image == $past(image) && backup == $past(backup));
                end
            end
        end
    end
"""

script = """read_verilog -formal -sv trial.v
chparam -set LANES 6 proto_link
prep -top proto_link -flatten
memory_map
async2sync
chformal -lower
opt_clean
sat -verify -seq 2 -tempinduct -maxsteps 8 -timeout 30 -set-assumes -prove-asserts
"""
link = (HERE / "candidate.v.in").read_text()
assert link.count("endmodule") == 1
print("link", sha256(link.encode()).hexdigest(), "formal", sha256(PROPERTIES.encode()).hexdigest())
print(sp.check_output(["yosys", "-V"], text=True).strip())
with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp)
    (d / "trial.v").write_text(link.replace("endmodule", PROPERTIES + "\nendmodule"))
    (d / "trial.ys").write_text(script)
    run = sp.run(["yosys", "-Q", "trial.ys"], cwd=d, env=dict(os.environ, TMPDIR=tmp),
                 text=True, stdout=sp.PIPE, stderr=sp.STDOUT)
    if run.returncode:
        raise RuntimeError(run.stdout[-7000:])
    for line in run.stdout.splitlines():
        if "induction step" in line.lower() or "base case" in line.lower():
            print(line)
    assert "Induction step proven: SUCCESS!" in run.stdout
    print("PASS", PROPERTIES.count("assert("), "assertion sites, first edge clear only")
