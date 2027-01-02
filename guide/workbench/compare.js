// SPDX-License-Identifier: Apache-2.0
const fs=require('node:fs');
const vm=require('node:vm');
const net=JSON.parse(fs.readFileSync(__dirname+'/logic.json','utf8'));
const lane=vm.runInNewContext(fs.readFileSync(__dirname+'/core.js','utf8')+'\nmakeLane(net)',{net});
const r=lane.read;
const words=fs.readFileSync('vectors','utf8').trim().split(/\s+/);
let pos=0, tick=0;
const take=(radix=10)=>parseInt(words[pos++],radix), hex=()=>take(16);
const N=take();
const ref=fs.readFileSync('trace','utf8').trim().split('\n');
const fields='busy pc dut.tx result working_x dut.payload dut.bytes_left dut.stamp dout u_data u_oe dut.codec.crc dut.codec.poly dut.codec.line dut.codec.ones q.tx_used q.staged q.rx_used q.stopped'.split(' ');
for(let job=0;job<N;job++){
  const s={clear:take(),count:take(),entry_pc:take(),cfg_valid:take(),cfg:take(),deadline_code:take(),paused:1,pins:0};
  const n=take(), drains=take(), image=Array.from({length:256},hex);
  lane.edge(s,image);s.clear=0;s.push=1;
  for(let i=0;i<s.count;i++){s.data=hex();lane.edge(s,image)}
  s.push=0;
  for(let i=0;i<n+drains;i++){
    s.paused=s.pop=+(i>=n);
    if(!s.pop)s.pins=hex();
    const {events,attempt}=lane.edge(s,image);
    const head=r('failed_head')*512+r('available')*256;
    const row=[events,attempt,...fields.map(r),head+(head?r('forward_data'):0)];
    let priv='';
    for(let j=7;j>=0;j--)priv+=r('dut.private_bytes['+j+']').toString(16).padStart(2,'0');
    const expected=ref[tick++].split(' ');
    for(let j=0;j<row.length;j++)
      if(row[j]!==parseInt(expected[j],16))throw Error(JSON.stringify({job,i,j,v:row[j],want:expected[j]}));
    if(priv!==expected.at(-1).toLowerCase())throw Error('private data '+priv+' '+expected.at(-1));
  }
}
if(tick!==ref.length||pos!==words.length)throw Error('length');
console.log('PASS',N,'jobs',tick,'edges, 23 fields vs Icarus');
