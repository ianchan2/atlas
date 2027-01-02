// SPDX-License-Identifier: Apache-2.0
// Evaluate the generated combinational network and clock all DFFs together.
function makeLane(net){
  const {inputs,outputs,first}=net;
  const nodes=new Uint32Array(net.nodes), q=new Uint32Array(net.q), d=new Uint32Array(net.d);
  const bits=new Uint8Array(first+nodes.length), latch=new Uint8Array(q.length);
  const put=(b,v)=>{bits[b]=v;bits[b+1]=v^1};
  for(let i=0;i<first;i+=2)put(i,0);
  function evaluate(){
    for(let i=0;i<nodes.length;i+=2){
      const b=bits[nodes[i]]&bits[nodes[i+1]];
      bits[i+first]=b;bits[i+first+1]=1-b;
    }
  }
  function read(name){
    const pins=outputs[name];
    let n=0;
    for(let j=pins.length-1;j>=0;j--)n=(n<<1)|bits[pins[j]];
    return n;
  }
  let previous=0, instruction=0;
  function edge(signal,program){
    signal.prev_pins=previous;
    signal.instruction=instruction;
    previous=signal.pins;
    for(const k in inputs){
      const pins=inputs[k], value=signal[k]||0;
      for(let j=0;j<pins.length;j++)put(pins[j],(value>>j)&1);
    }
    evaluate();
    const events=read('start')*32+read('stage')*16+read('done')*8+read('fault');
    const attempt=read('busy')&&read('dut.issue')?65536+read('issue_word'):0;
    const pc=read('pc');
    instruction=read('read_next')?program[read('next_row')]:0;
    for(let j=0;j<q.length;j++)latch[j]=bits[d[j]];
    for(let j=0;j<q.length;j++)put(q[j],latch[j]);
    evaluate();
    return {events,attempt,pc};
  }
  return {read,edge};
}
