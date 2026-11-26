// Inside the nt-iso container: live YouTube in a fresh, signed-out Chromium on the private
// 60 Hz Sway output, scrolled with real wheel notches from nt-input's virtual pointer
// (the native wheel suite: 15 notches down, 12 up, 0.1 s apart). Six rounds; round 0 is the
// cold proxy. NT_WEB_TRACE=1 records a Chrome trace per round for presented frames;
// NT_WEB_TRACE=0 leaves tracing off so CPU and PSS are not inflated by it.
import {readFileSync, readdirSync, writeFileSync} from "node:fs";
import {spawn} from "node:child_process";
import {gzipSync} from "node:zlib";
import {setTimeout as sleep} from "node:timers/promises";
const root=Number(process.argv[2]);
const trace=process.env.NT_WEB_TRACE!=="0";
async function endpoint(path) {
  for(let i=0;i<100;i++) {
    try { const r=await fetch("http://127.0.0.1:9333"+path); if(r.ok)return await r.json(); } catch {}
    await sleep(100);
  }
  throw Error("CDP endpoint not ready: "+path);
}
async function connect(url) {
  const socket=new WebSocket(url);
  await new Promise((res,rej)=>{socket.onopen=res;socket.onerror=rej});
  let id=0; const pending=new Map(), events={};
  socket.onmessage=({data})=>{
    const m=JSON.parse(data);
    if(m.id) {const {res,rej}=pending.get(m.id);pending.delete(m.id);m.error?rej(Error(JSON.stringify(m.error))):res(m.result);}
    else events[m.method]?.(m.params);
  };
  return {socket,events,send(method,params={}){return new Promise((res,rej)=>{pending.set(++id,{res,rej});socket.send(JSON.stringify({id,method,params}));});}};
}
const [page]= (await endpoint("/json/list")).filter(x=>x.type==="page");
const tab=await connect(page.webSocketDebuggerUrl);
const browser=await connect((await endpoint("/json/version")).webSocketDebuggerUrl);
const evalPage=async expression=>{
  const r=await tab.send("Runtime.evaluate",{expression,returnByValue:true,awaitPromise:true});
  if(r.exceptionDetails)throw Error(r.exceptionDetails.text);
  return r.result.value;
};
const actions=async(ticks)=>{
  const child=spawn("nt-input",["chromium","wheel","720","510",String(ticks),"100"],{stdio:"inherit"});
  await new Promise((res,rej)=>{child.on("error",rej);child.on("close",code=>code===0?res():rej(Error("virtual pointer exit "+code)));});
};
function cpu(){
  const rows=new Map();
  for(const pid of readdirSync("/proc").filter(x=>/^\d+$/.test(x))) {
    try {const raw=readFileSync("/proc/"+pid+"/stat","utf8");const s=raw.slice(raw.lastIndexOf(")")+2).split(" ");
      rows.set(+pid,{parent:+s[1],ticks:+s[11]+ +s[12],start:s[19]});}catch{}
  }
  const tree=new Set([root]);let size;
  do{size=tree.size;for(const [pid,row] of rows) if(tree.has(row.parent))tree.add(pid);}while(tree.size!==size);
  return Object.fromEntries([...tree].map(pid=>[pid,rows.get(pid)]).filter(([,row])=>row));
}
const url="https://www.youtube.com/results?search_query=blender+big+buck+bunny";
try {
  const gpu=await browser.send("SystemInfo.getInfo");
  writeFileSync("/out/gpu.json",JSON.stringify(gpu.gpu,null,2));
  await tab.send("Page.navigate",{url});
  for(let i=0;i<40;i++){
    if(await evalPage("document.querySelectorAll('a[href^=\"/watch?v=\"]').length >= 12"))break;
    if(i===39)throw Error("YouTube results failed readiness gate: "+await evalPage("document.body.innerText.slice(0,250)"));
    await sleep(500);
  }
  await sleep(1500);
  const context=await evalPage("({url:location.href, viewport:[innerWidth,innerHeight], dpr:devicePixelRatio, visibility:document.visibilityState, anchors:document.querySelectorAll('a[href^=\"/watch?v=\"]').length})");
  console.log(JSON.stringify(context));
  if(context.visibility!=="visible"||String(context.viewport)!=="1280,800"||context.dpr!==1)throw Error("unexpected viewport/visibility");
  await evalPage(`(()=>{ const d=window.probe={wheel:[], scroll:[], raf:[], invalid:false};
    addEventListener("wheel",e=>d.wheel.push([e.timeStamp,performance.now(),e.deltaY,e.deltaMode,e.isTrusted]),{capture:true,passive:true});
    addEventListener("scroll",()=>d.scroll.push([performance.now(),scrollY]),{passive:true});
    addEventListener("visibilitychange",()=>{d.invalid ||= document.hidden;});
    function frame(t){d.raf.push(t); requestAnimationFrame(frame);}requestAnimationFrame(frame);
    return true;})()`);
  const samples=[];
  for(let i=0;i<6;i++){
    await evalPage("scrollTo(0,0); true");await sleep(700);
    if(trace)await browser.send("Tracing.start",{categories:"benchmark,cc,viz,input,latencyInfo,blink.user_timing",transferMode:"ReturnAsStream"});
    await evalPage(`probe.wheel.length=0;probe.scroll.length=0;probe.raf.length=0;performance.mark("nt-wheel-start"); true`);
    const c0=cpu(), wall0=performance.now();
    await actions(15);await actions(-12);await sleep(100);
    const wall1=performance.now(),c1=cpu();
    const sample=await evalPage(`performance.mark("nt-wheel-end");({...probe,position:scrollY,visible:document.visibilityState,origin:performance.timeOrigin})`);
    if(trace){
      const ended=new Promise(res=>browser.events["Tracing.tracingComplete"]=res);
      await browser.send("Tracing.end");const {stream}=await ended;
      let chunks=[];
      while(true){const r=await browser.send("IO.read",{handle:stream,size:1048576});chunks.push(Buffer.from(r.data,r.base64Encoded?"base64":"utf8"));if(r.eof)break;}
      await browser.send("IO.close",{handle:stream});
      writeFileSync("/out/trace-"+i+".json.gz",gzipSync(Buffer.concat(chunks)));
    }
    const wallMs=wall1-wall0;const cpuTicks=Object.entries(c1).reduce((v,[pid,row])=>v+row.ticks-(c0[pid]?.start===row.start?c0[pid].ticks:0),0);
    const lostPids=Object.keys(c0).filter(p=>!c1[p]);
    let pss=0;for(const pid of Object.keys(c1)){try{pss+=+readFileSync("/proc/"+pid+"/smaps_rollup","utf8").match(/^Pss:\s+(\d+)/m)[1];}catch{}}
    sample.process={wallMs,cpuTicks,lostPids,clockTicksPerSecond:100,pssKiB:pss,trace};
    samples.push(sample);
    writeFileSync("/out/results.json",JSON.stringify({context,samples},null,2));
    console.log(JSON.stringify({round:i,wheel:sample.wheel.length,trusted:sample.wheel.filter(e=>e[4]).length,first:sample.wheel[0],spanMs:sample.wheel.at(-1)?.[0]-sample.wheel[0]?.[0],scroll:sample.scroll.length,end:sample.position,wallMs,cpuTicks,lostPids,pssMiB:Math.round(pss/1024)}));
    if(sample.invalid||sample.visible!=="visible"||sample.wheel.length!==27||sample.wheel.some((w,n)=>!w[4]||Math.sign(w[2])!==(n<15?1:-1)))throw Error("wheel validity gate failed");
  }
} finally {tab.socket.close();browser.socket.close();}
