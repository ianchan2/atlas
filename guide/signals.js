(() => {
 const data=PIN_RUNS, id=s=>document.getElementById(s);
 const sel=id("case"), svg=id("instrument"), slider=id("cursor"), sep=n=>n.toLocaleString("en-US");
 let row, span, low, high, left, width;
 const clamp=(n,a,b)=>Math.min(b,Math.max(a,n));
 const colors=['#225c8e','#007466','#ac4e26','#70448c','#9c325b','#65711f'];
 const labels={curtain:'Sign',usb_enum:'USB IN',ledger:'Ledger',switch:'B pad',arbitration:'CAN',usb_control:'USB',i2c_target:'I²C',ps2_host:'PS/2',fsk_rx:'FSK',mixed:'Six lanes',ibus:'iBus',spi_target:'SPI',usb_ls:'USB',ethernet10:'Ethernet',eeprom:'EEPROM',usb_retry:'USB OUT',recovery:'Recovery',live_memory:'Live I²C'};
 function draw(){
  if(!row||svg.clientWidth<110)return;
  const t=+slider.value, w=svg.clientWidth, keys=Object.keys(row.wave), h=52+keys.length*51;
  left=w<570?84:149; width=w-left-14;
  low=clamp(t-Math.floor(span/2),row.start,row.end-span);
  high=low+span;
  const x=k=>+(left+width*(k-low)/span).toFixed(2);
  let p='<defs><clipPath id="crop"><rect x="'+left+'" y="24" width="'+width+'" height="'+(h-30)+'"/></clipPath></defs>';
  p+='<rect x="'+left+'" y="25" width="'+width+'" height="'+(h-38)+'" fill="#f4f8f8"/>';
  const divisions=w<620?2:6;
  for(let i=0;i<=divisions;i++){
   const u=low+Math.round((span-1)*i/divisions),pos=x(u);
   p+='<path stroke="#d5e0e2" d="M'+pos+' 25V'+(h-14)+'"/><text x="'+pos+'" y="17" text-anchor="'+(i===0?'start':i===divisions?'end':'middle')+'">'+sep(u)+'</text>'
  }
  if(x(row.cursor)>=left&&x(row.cursor)<left+width)p+='<path stroke="#c88741" stroke-width="6" opacity=".38" d="M'+x(row.cursor)+' 25V'+(h-14)+'"/>';
  let readings=[];
  keys.forEach((title,i)=>{
   const y=40+51*i, a=row.wave[title], after=b=>y+(b?0:24);
   const desc=title.split(' '), name=desc.shift();
   p+='<text x="10" y="'+(y+8)+'" fill="'+colors[i]+'" font-weight="bold">'+name+'</text><text x="10" y="'+(y+25)+'" font-size="'+(w<570?10:12)+'">'+desc.join(' ')+'</text>';
   let b=a[0], v=b, path='M'+left+' '+after(b);
   for(let j=1;j<a.length;j++){
    const k=a[j]+row.start;
    if(k<=t)v^=1;
    if(k>=high)break;
    b^=1;
    if(k<=low){path='M'+left+' '+after(b);continue}
    path+='H'+x(k)+'V'+after(b)
   }
   p+='<path d="'+path+'H'+(left+width)+'" clip-path="url(#crop)" stroke="'+colors[i]+'" fill="none" stroke-width="'+(span>5000?1.2:1.9)+'"/>';
   p+='<circle cx="'+x(t+.45)+'" cy="'+after(v)+'" r="3" fill="'+colors[i]+'"/>';
   readings.push(name+' '+v)
  });
  p+='<path stroke="#112e3d" stroke-width="1.1" stroke-dasharray="3 3" d="M'+x(t+.45)+' 24V'+(h-14)+'"/>';
  svg.setAttribute("viewBox","0 0 "+w+" "+h);
  svg.innerHTML='<g font-family="monospace" font-size="'+(w<570?10:12)+'" fill="#40576b">'+p+'</g>';
  id("probe-value").textContent=readings.join('   ·   ');
  id("timescale").textContent=row.rate+' MHz · '+sep(span)+' clocks · '+(span/row.rate).toFixed(3)+' µs';
  id("ruler").textContent='Tick '+sep(t)+'   Δ '+(t>row.cursor?'+':'')+sep(t-row.cursor);
  id('left-clock').disabled=t<=row.start; id('right-clock').disabled=t>=row.end-1;
  id("narrow").disabled=span<=16;id("widen").disabled=span>=row.end-row.start;
  id('export').textContent='python3 -IB wave.py '+row.name+' --temp --start '+low+' --stop '+high
 }
 function choose(){
  row=data[+sel.value];span=row.end-row.start;
  slider.min=row.start;slider.max=row.end-1;slider.value=row.cursor;
  id('lesson').textContent=row.detail;draw()
 }
 data.forEach((r,i)=>sel.add(new Option(labels[r.name]+' · '+r.title,i)));
 sel.onchange=choose;id('center').onclick=choose;
 id('narrow').onclick=()=>{span=Math.max(16,Math.floor(span/3));draw()};
 id('widen').onclick=()=>{span=Math.min(row.end-row.start,3*span+2);draw()};
 id('left-clock').onclick=()=>{slider.stepDown();draw()};
 id('right-clock').onclick=()=>{slider.stepUp();draw()};
 slider.oninput=draw;
 svg.onclick=e=>{slider.value=clamp(Math.floor(low+span*((e.clientX-svg.getBoundingClientRect().left-left)/width)),low,high-1);draw()};
 new ResizeObserver(draw).observe(svg);
 choose()
})();
