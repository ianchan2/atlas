// SPDX-License-Identifier: Apache-2.0
// Run the exact circuit, opcode table and editor code from Atlas.html.
const assert = require('node:assert/strict'), fs=require('node:fs'),vm=require('node:vm');
const doc=fs.readFileSync('Atlas.html','utf8');
const block=doc.split('<article id="bench">')[1].split('</article>')[0].split('<script>')[1];
const code=block.slice(block.indexOf('const net='),block.indexOf('const ui=name=>'));
const {run,lessons,asm,exportLane}=vm.runInNewContext(code+'\n({exportLane,run:(...args)=>runJob(net,opcodes,...args),lessons,asm:text=>assemble(text,opcodes)})');
function trial(i,patch={}){
  const [,hint,data,at,high,text]=lessons[i];
  return run(patch.text??text,patch.data??data,patch.at??at,patch.high??high);
}
const result=t=>Array.from(t.result);
const a=trial(0),b=trial(0,{text:lessons[0][5].replace('MSB','LSB')});
assert.deepEqual(result(a),[0xb2]);assert.deepEqual(result(b),[0xb2]);
assert.equal(a.log.find(x=>x.dout&2).dout&1,1);
assert.equal(b.log.find(x=>x.dout&2).dout&1,0);
assert.deepEqual(result(trial(1)),[1,2,1]);
assert.deepEqual(result(trial(1,{at:257})),[1,1,1]);
assert.deepEqual(result(trial(1,{high:0})),[0,2,1]);
for (const width of [6,12]){
  const pulse=trial(2,{text:lessons[2][5].replace('LOW 6','LOW '+width)});
  assert.equal(pulse.log.filter(x=>!(x.dout&1)).length,width);
}
assert.equal(trial(3).log.at(-1).events&7,2);
assert.deepEqual(result(trial(3,{high:1})),[0xb6]);
for (const lesson of [3,4]) for (const v of [0,1,53,127,128,255]){
  const t=trial(lesson,{data:String(lesson===3 ? 255-v : v),high:1});
  assert.deepEqual(result(t),[v]);
  const start=t.log.findIndex(x=>!(x.dout&1));
  const expected=[0,...Array.from({length:8},(_,i)=>(v>>i)&1),1];
  for(let j=0;j<120;j++)assert.equal(t.log[start+j].dout&1,expected[Math.floor(j/12)]);
  assert.equal(t.log.at(-1).t-start,121);
}
for (const bad of ['LDX 256','WAIT UI3 LOW 0','JMP unknown','SEND UO4 LSB 1','DELAY 4097','LOOP 1 0','foo:\nFOO:','DELAY 4\nLOOP 3 1','HALT 0'])
  assert.throws(()=>asm(bad));
console.log('PASS browser lane examples, edited pin timing, qualifier fault and rejection controls');

if(process.argv[2]){
  for(let i=0;i<lessons.length;i++){
    const [,,data,at,high,text]=lessons[i];
    const fixed=i===3?1:high;
    const script=exportLane(trial(i,{high:fixed}),text,data,at,fixed);
    fs.writeFileSync(process.argv[2]+'/lesson'+i+'.asm',script,{flag:'wx'});
    if(i===0){
      const edit=text.replace('MSB','LSB');
      fs.writeFileSync(process.argv[2]+'/edited.asm',exportLane(trial(i,{text:edit}),edit,data,at,high),{flag:'wx'});
    }
  }
}
