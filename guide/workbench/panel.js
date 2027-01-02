// SPDX-License-Identifier: Apache-2.0
const ui=name=>document.getElementById('b-'+name);
const hex=(v,w=2)=>v.toString(16).toUpperCase().padStart(w,'0');
const clock=ui('time'), canvas=ui('canvas'), editor=ui('code');
let trace=null;
function display(){
  const w=canvas.clientWidth,h=canvas.clientHeight;
  if(w<90)return;
  const dpr=window.devicePixelRatio||1;
  canvas.width=w*dpr;canvas.height=h*dpr;
  if(!trace)return;
  const ctx=canvas.getContext('2d');
  ctx.scale(dpr,dpr);
  const {log,src}=trace;
  const at=+clock.value, tick=log[at], x=i=>59+(w-65)*i/log.length;
  ctx.font='12px ui-monospace,monospace';
  for(const [i,[name,key,bit]] of [['UI3','pins',0],['UI4','pins',1],['UO1','dout',0],['UO2','dout',1],['UO3','dout',2],['UIO0','bit',0],['OE0','enable',0]].entries()){
    const y=12+i*25, state=t=>(log[t][key]>>bit)&1;
    ctx.fillStyle='#deebf2';ctx.fillText(name,0,y+10);
    ctx.fillStyle=i<2?'#7ee2d0':'#ffbd77';ctx.fillText(state(at),38,y+10);
    ctx.strokeStyle=ctx.fillStyle;ctx.lineWidth=1.8;
    ctx.beginPath();
    let prev=state(0);
    ctx.moveTo(x(0),y+12*(1-prev));
    for(let t=1;t<log.length;t++){
      const v=state(t);
      if(v===prev)continue;
      ctx.lineTo(x(t),y+12*(1-prev));ctx.lineTo(x(t),y+12*(1-v));prev=v;
    }
    ctx.lineTo(x(log.length),y+12*(1-prev));ctx.stroke();
  }
  ctx.beginPath();ctx.strokeStyle='#eff3f5';ctx.lineWidth=1;
  ctx.moveTo(x(at+.5),3);ctx.lineTo(x(at+.5),181);ctx.stroke();
  ctx.fillStyle='#c8e1e9';ctx.fillText('0',59,199);ctx.textAlign='right';
  ctx.fillText(log.length-1,w-3,199);
  const cmd=tick.attempt?hex(tick.attempt&65535,4)+' '+(src[tick.pc]||'padding'):(tick.events&32?'Start':'Hold or refill');
  ui('step').textContent='Tick '+at+' · PC '+hex(tick.pc)+' · '+cmd+
      '   |   X '+hex(tick.x)+' · RX '+hex(tick.rx)+' · TX '+hex(tick.tx)+' · Staged '+tick.staged+' · Ready '+tick.ready;
}
function runProgram(){
  const message=ui('status');
  try{
    trace=runJob(net,opcodes,editor.value,ui('data').value,ui('at').value,+ui('high').value);
    const {log,result}=trace,last=log.at(-1),fault=last.events&7;
    message.classList.toggle('bad',!result.length);
    message.textContent=(fault?'Fault '+fault:result.length?'Result '+result.map(v=>hex(v)).join(' '):'Still running')+' · tick '+last.t;
    clock.max=last.t;
    const first=log.findIndex(row=>row.dout!==1);
    clock.value=first>-1?first:last.t;
  }catch(e){
    trace=null;message.textContent=e.message;message.classList.add('bad');ui('step').textContent='';
  }
  clock.disabled=ui('back').disabled=ui('next').disabled=!trace;
  display();
}
function selectLesson(){
  const [,hint,data,at,high,code]=lessons[+ui('lesson').value];
  ui('tip').textContent=hint;ui('data').value=data;ui('at').value=at;ui('high').value=high;
  editor.value=code;editor.scrollTop=0;runProgram();
}
lessons.forEach(([label],i)=>ui('lesson').add(new Option(label,i)));
ui('lesson').onchange=ui('restore').onclick=selectLesson;
ui('run').onclick=runProgram;
editor.onkeydown=e=>{if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();runProgram()}};
clock.oninput=display;
ui('back').onclick=()=>{clock.stepDown();display()};
ui('next').onclick=()=>{clock.stepUp();display()};
function mark(e){
  if(!trace)return;
  clock.value=Math.floor((e.offsetX-59)*trace.log.length/(canvas.clientWidth-65));display();
}
canvas.onpointerdown=mark;canvas.onpointermove=e=>{if(e.buttons)mark(e)};
new ResizeObserver(display).observe(canvas);
selectLesson();
ui('save').onclick=()=>{
  runProgram();
  if(!trace)return;
  try{
    const file=exportLane(trace,editor.value,ui('data').value,ui('at').value,ui('high').value);
    const anchor=document.createElement('a');
    anchor.download='lane-a.asm';
    anchor.href=URL.createObjectURL(new Blob([file],{type:'text/plain'}));
    anchor.click();
    setTimeout(()=>URL.revokeObjectURL(anchor.href),1500);
  }catch(e){ui('status').textContent=e.message;ui('status').classList.add('bad')}
};
