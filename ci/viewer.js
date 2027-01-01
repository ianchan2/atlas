// From the checkout root: node ci/viewer.js. Exercise the shipped Protocols
// script with synthetic controls. Browser layout stays outside this test.
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {gunzipSync} = require('node:zlib');
const {runInNewContext} = require('node:vm');

const page = readFileSync('Atlas.html', 'utf8');
function exercise(page) {
  const panel = page.match(/<article id="signals">([\s\S]*?)<\/article>/)[1];
  const scripts = [...page.matchAll(/<script>([\s\S]*?)<\/script>/g)]
    .filter(m => m[1].includes('instrument') && m[1].includes('wave.py'));
  assert.equal(scripts.length, 1);
  class Control {
    value = 0;
    children = [];
    clientWidth = 800;
    setAttribute(key, value) { this[key] = value; }
    add(item) { this.children.push(item); }
    stepUp() { this.value++; }
    stepDown() { this.value--; }
  }
  class Option {
    constructor(text, value) { Object.assign(this, {text, value}); }
  }
  class ResizeObserver {
    constructor(draw) { this.observe = () => draw(); }
  }
  const controls = new Map([...panel.matchAll(/ id="([^"]+)"/g)].map(m => [m[1], new Control()]));
  const get = id => controls.get(id);
  runInNewContext(scripts[0][1], {document:{getElementById:get}, Option, ResizeObserver});
  const menu = get('case'), cursor = get('cursor'), svg = get('instrument');
  assert.ok(new Set(menu.children.map(item => item.text)).size === 44, 'missing capture choices');
  const usb = new Map([
    ['USB OUT · First delivery', [202280, 1]],
    ['USB OUT · Retry after lost ACK', [209203, 1]],
    ['USB OUT · Damaged retry', [216089, 0]],
  ]);
  let previous, pins, checks = 0, first;
  for (const {text, value} of menu.children) {
    assert.doesNotMatch(text, /undefined/);
    menu.value = value;
    menu.onchange();
    const t = +cursor.value;
    const cmd = get('export').textContent;
    const [, name] = cmd.match(/^python3 -IB wave\.py (\w+) /);
    assert.equal(cmd, `python3 -IB wave.py ${name} --temp --start ${cursor.min} --stop ${+cursor.max + 1}`);
    first ??= cmd;
    if (name !== previous) {
      pins = gunzipSync(readFileSync(`examples/extensions/${name}/capture/pins.hex.gz`));
      previous = name;
    }
    // Compare against the packed wrapper samples, independently of guide/record.py.
    function check(at) {
      assert.equal(+cursor.value, at);
      const sample = parseInt(pins.toString('ascii', 7 * at, 7 * at + 6), 16);
      assert.ok(Number.isInteger(sample));
      const values = get('probe-value').textContent.split(/\s*·\s*/);
      const dots = [...svg.innerHTML.matchAll(/<circle [^>]*cy="(\d+)"/g)];
      assert.equal(dots.length, values.length);
      assert.doesNotMatch(svg.innerHTML, /NaN|undefined|Infinity/);
      let count = 0;
      values.forEach((entry, i) => {
        const m = entry.match(/^(UO|OE)([0-7]) ([01])$/);
        if (!m) return;
        const bit = (sample >> ((m[1] === 'UO' ? 16 : 8) + Number(m[2]))) & 1;
        assert.equal(+m[3], bit, `${text} @ ${at} · ${entry}`);
        assert.equal(+dots[i][1], 40 + 51*i + (bit ? 0 : 24));
        count++;
      });
      assert.ok(count > 0, text);
      checks += count;
    }
    check(t);
    if (usb.has(text)) {
      const [tick, ack] = usb.get(text);
      assert.equal(t, tick);
      // UO3 enables the 19-bit ACK at 60 clocks/bit only for valid requests.
      for (const offset of [-1, 0, 1139, 1140]) {
        cursor.value = t + offset;
        cursor.oninput();
        check(t + offset);
        const expected = offset >= 0 && offset < 1140 ? ack : 0;
        assert.ok(get('probe-value').textContent.includes('UO3 ' + expected));
      }
      get('center').onclick();
      usb.delete(text);
    }
    svg.clientWidth = 320;
    get('narrow').onclick();
    assert.notEqual(get('export').textContent, cmd);
    get('left-clock').onclick(); check(t - 1);
    get('right-clock').onclick(); check(t);
    svg.clientWidth = 800;
    get('center').onclick(); check(t);
    assert.equal(get('export').textContent, cmd);
  }
  assert.equal(usb.size, 0);
  console.log(`Protocols: ${menu.children.length} views, ${checks} UO/OE comparisons. USB delivery, retry and damaged retry checked.`);
  return first;
}

// A second copy of the same command must produce a new file outside the checkout.
const {execFileSync} = require('node:child_process');
const {mkdtempSync, rmSync} = require('node:fs');
const {join, dirname, resolve} = require('node:path');
const temp = mkdtempSync(join(require('node:os').tmpdir(), 'atlas-export-'));
try {
  const [python, ...args] = exercise(page).split(' ');
  const generate = () => execFileSync(python, args, {
    encoding:'utf8', env:{...process.env, TMPDIR:temp}
  }).trim().split(') in ')[1];
  const a = generate(), b = generate();
  const base = require('node:fs').realpathSync(temp);
  assert.notEqual(dirname(a), dirname(b));
  for (const path of [a, b]) {
    assert.equal(dirname(dirname(path)), base);
    assert.ok(!path.startsWith(resolve('.') + '/'));
  }
  assert.match(readFileSync(a,'ascii'), /\$enddefinitions/);
  assert.deepEqual(readFileSync(a), readFileSync(b));
  console.log('Repeated temporary VCD export matched in two fresh directories.');
} finally {
  rmSync(temp, {recursive:true, force:true});
}
// A one-sample error at the boundary must be visible against the packed capture.
const shifted = page.replace("if(k<=t)v^=1;", "if(k<t)v^=1;");
assert.notEqual(shifted, page);
assert.throws(() => exercise(shifted), /@ 214342/);
console.log("Rejected an injected one-clock shift at tick 214342.");
