(() => {
 const db=ACTUAL_CUTS, q=id=>document.getElementById(id), svg=q('architecture');
 const fmt=n=>n.toLocaleString('en-US'), lanes='ABCDEF', tick=q('tick');
 let lane=5, image=1, block='core', scale=1, x=0, y=0, grab, moved=false;
 const clamp=(v,max)=>Math.min(Math.max(0,v),max);
 const selected=(el,on)=>el.setAttribute('aria-pressed',String(on));
 function view(k=scale,dx=0,dy=0) {
  k=Math.max(1,Math.min(5,k));
  x=clamp(x+425/scale-425/k+dx,850-850/k);
  y=clamp(y+139/scale-139/k+dy,278-278/k);
  scale=k;
  svg.setAttribute('viewBox',[x,y,850/k,278/k].join(' '));
  q('less').disabled=k<=1;q('more').disabled=k>=5;
  q('reset-view').textContent=k===1?'Fit':Number(k.toFixed(1))+'×';
  q('paper').classList.toggle('moving',scale>1)
 }
 q('more').onclick=()=>view(scale*1.5);
 q('less').onclick=()=>view(scale/1.5);
 q('reset-view').onclick=()=>view(1);
 q('paper').onkeydown=e=>{
  const offset={ArrowDown:[0,38],ArrowUp:[0,-38],ArrowLeft:[-65,0],ArrowRight:[65,0]};
  if(offset[e.key])view(scale,...offset[e.key].map(v=>v/scale));
  else if(['+','='].includes(e.key))view(scale*1.5);
  else if(e.key==='-')view(scale/1.5);
  else if(e.key==='Home')view(1);
  else return;
  e.preventDefault()
 };
 svg.onpointerdown=e=>{
  moved=false;
  if(scale>1)grab=[e.clientX,e.clientY,x,y,svg.getScreenCTM().a]
 };
 svg.onpointermove=e=>{
  if(!grab)return;
  const [a,b,c,d,r]=grab, dx=(a-e.clientX)/r,dy=(b-e.clientY)/r;
  if(Math.hypot(e.clientX-a,e.clientY-b)>4||moved){
   moved=true;svg.setPointerCapture(e.pointerId);view(scale,c+dx-x,d+dy-y)
  }
 };
 svg.onpointerup=svg.onpointercancel=()=>{grab=null};
 svg.onpointerleave=()=>{if(!moved)grab=null};
 function describe(){
  const f=lane===5,j=db.jobs[image],a=lanes[lane],e=db.edges[lane];
  const descriptions={
   memory:'A physical 512 × 16 SRAM serves this lane. During a swap, the host writes and reads back the inactive half. Only a checked close selects it.',
   input:f?'A host command queues 96 hex. F is paused, so the byte waits until the host explicitly steps the lane.':'The host supplies one byte to launch '+a+'. The program ignores its value. Its WAIT instruction samples '+e.pin+' directly.',
   core:f?'One instruction changes the value. XOR with '+(image?'FF flips all eight bits. The result is 69.':'00 leaves 96 intact.'):'After its pulse train, '+a+' waits for '+e.pin+' to rise. Its next instruction pulls '+e.out+' low.',
   state:'These eight scratch bytes survive a program swap. A new program must agree on their meaning or initialize them. This example leaves them alone.',
   staged:f?'RX_X saves '+j.value+' in RX at tick 4. It stays private while the byte goes out on the wire.':'This program uses only the timing path. The result stays at its reset value.',
   tx:f?'TX_X loads the same byte into a shifter. Each SEND exposes one bit for four clocks. The host takes no part in spacing the bits.':'Timed PIN instructions drive a pulse train. A WAIT splits it into two parts. The external input decides when the second part starts.',
   output:f?'At tick 44, HALT publishes '+j.value+'. A host read can now consume it.':'The queue publishes at job completion. The pulse at '+e.out+' is visible before the program ends.',
   pins:f?'UIO3 stays low across the frame. On UIO5 a zero pulls down and a one releases the line. Change the image and compare the first bit.':e.pin+' is an input. Read the interval to '+e.out+' in the table below. The capture also checks the other outputs and their enables.'
  };
  for(const g of svg.querySelectorAll('g'))selected(g,g.dataset.block===block);
  q('lab-detail').innerHTML='<strong>'+svg.querySelector('[data-block="'+block+'"] text').textContent+'</strong>'+descriptions[block]
 }
 for(const g of svg.querySelectorAll('g')){
  g.setAttribute('tabindex','0');g.setAttribute('role','button');
  g.onclick=()=>{if(!moved){block=g.dataset.block;describe()}};
  g.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();moved=false;g.onclick()}}
 }
 function draw(){
  const chart=q('byte-scope'), w=Math.round(chart.clientWidth);
  if(lane!==5||w<110)return;
  const t=+tick.value, j=db.jobs[image], dx=(w-72)/45, at=n=>+(58+n*dx).toFixed(3);
  const starts=[2,3,4,5,6,10,14,18,22,26,30,34,38,42,43,44];
  const pc=starts.filter(z=>z<=t).length-1;
  let body='<rect x="'+at(t)+'" width="'+dx+'" height="128" fill="#f8e5c8"/>';
  body+='<g font-size="12" font-family="monospace" fill="#425f73">';
  for(let n=0;n<=44;n+=w<480?10:5){
   body+='<path stroke="#d8e1e3" d="M'+at(n)+' 18V110"/><text x="'+at(n)+'" text-anchor="middle" y="13">'+n+'</text>'
  }
  for(const [key,top,ink] of [['3',30,'#144d72'],['5',83,'#006c5c']]){
   let p='M'+at(0)+' '+top;
   for(let k=0;k<45;k++)p+='V'+(top+21*(1-j.data[key][k]))+'H'+at(k+1);
   body+='<text x="7" y="'+(top+15)+'">UIO'+key+'</text><path stroke="'+ink+'" stroke-width="2.15" fill="none" d="'+p+'"/>'
  }
  for(let n=10;n<42;n+=4)body+='<text x="'+at(n+2)+'" y="76" text-anchor="middle">'+j.data['5'][n]+'</text>';
  body+='<path stroke="#b15519" d="M'+at(t+.5)+' 18V112"/></g>';
  chart.setAttribute('viewBox','0 0 '+w+' 122');chart.innerHTML=body;
  q('time').textContent='t + '+t;
  q('current-instruction').textContent=pc<0?(t?'Fetch':'Launch'):j.words[pc]+(t>starts[pc]?' · hold':'');
  q('readouts').textContent='UIO3 '+j.data['3'][t]+' · UIO5 '+j.data['5'][t];
  q('prev-t').disabled=t===0;q('next-t').disabled=t===44;
  q('sample-note').textContent='Capture index '+fmt(j.start+t)+' · 90 MHz · '+(t*1000/90).toFixed(1)+' ns from launch';
  q('playback').textContent=t<2?'F fetches the first word. Both lines are released.':
   t===2?'The queued byte 96 enters X.':t===3?(image?'XOR with FF changes 96 to 69.':'XOR with 00 preserves 96.'):
   t===4?'RX saves '+j.value+' for the host.':t===5?'The transmitter gets a second copy.':
   t<10?'The frame starts four clocks before the first bit.':
   t<42?'Bit '+(7-Math.floor((t-10)/4))+' is '+j.data['5'][t]+'. F '+(j.data['5'][t]==='1'?'releases UIO5 and the pull-up holds it high.':'pulls UIO5 low.') :
   t===42?'The data line returns to idle.':t===43?'The frame line returns high.':'The result '+j.value+' becomes available to the host.';
 }
 tick.oninput=draw;
 q('prev-t').onclick=()=>{tick.stepDown();draw()};
 q('next-t').onclick=()=>{tick.stepUp();draw()};
 q('byte-scope').onclick=e=>{
  const b=e.currentTarget.getBoundingClientRect();
  tick.value=Math.floor(45*(e.clientX-b.left-58)/(b.width-72));draw()
 };
 function select(){
  const f=lane===5,e=db.edges[lane],a=lanes[lane];
  Array.from(q('lane-pick').children).forEach((el,i)=>selected(el,lane===i));
  Array.from(q('image-choice').children).forEach((el,i)=>selected(el,image===i));
  q('lane-title').textContent='Lane '+a;
  q('op-title').textContent=f?db.jobs[image].words[1]:'WAIT '+e.pin;
  q('tx-title').textContent=f?'MSB first':'Pulse train';
  q('pad-title').textContent=f?'UIO3 / 5':e.out;
  q('pad-sub').textContent=f?'open drain':'output';
  q('for-f').hidden=!f;q('for-peer').hidden=f;
  if(!f){
   const rows=[['Quiet',e.quiet],['Update F',e.replacement],['Later input',e.delayed]];
   q('edge-list').innerHTML='<div class="table"><table><thead><tr><th>Window</th><th>'+e.pin+' ↑</th><th>'+e.out+' ↓</th><th>Clocks</th></tr></thead><tbody>'+rows.map(([title,[before,after]])=>'<tr><td>'+title+'</td><td>'+fmt(before)+'</td><td>'+fmt(after)+'</td><td>'+(after-before)+'</td></tr>').join('')+'</tbody></table></div>';
   const n=e.delayed[0]-e.quiet[0];
   q('peer-caption').textContent='The reference is the start of the transfer or its equivalent in a quiet window. Delaying the input by '+n+' clocks moves the reply by '+n+'. Changing F leaves the edge in place.';
   q('jump').onclick=()=>{const doc=q('frame').contentDocument;doc.querySelector('[data-run="replacement"]').click();doc.querySelector('[data-lane="'+lane+'"]').click()}
  }
  describe();draw()
 }
 for(let i=0;i<6;i++){
  const btn=document.createElement('button');btn.textContent=lanes[i];btn.onclick=()=>{lane=i;block='core';view(1);select()};q('lane-pick').append(btn)
 }
 Array.from(q('image-choice').children).forEach((el,i)=>el.onclick=()=>{image=i;select()});
 new ResizeObserver(draw).observe(q('byte-scope'));
 view();select()
})();
