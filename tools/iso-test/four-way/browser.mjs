import {spawn, execFile} from 'node:child_process';
import {once} from 'node:events';
import {openSync, closeSync, writeFileSync} from 'node:fs';
import {mkdtemp, rm} from 'node:fs/promises';
import {promisify} from 'node:util';
import {setTimeout as sleep} from 'node:timers/promises';
import {installFrameProbe} from './frame-probe.mjs';

const execute = promisify(execFile);
const port = 9333;
const home = 'https://www.youtube.com/';
const search = 'https://www.youtube.com/results?search_query=blender+big+buck+bunny';
const watchId = 'aqz-KE-bpKQ';

async function until(fn, ms, interval = 40) {
  const deadline = performance.now() + ms;
  do {
    try {
      const result = await fn();
      if (result) return result;
    } catch {}
    if (performance.now() >= deadline) break;
    await sleep(interval);
  } while (true);
  return null;
}

async function connect() {
  const {webSocketDebuggerUrl} = await until(async () => {
    const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`, {signal:AbortSignal.timeout(1000)})).json();
    return targets.find(target => target.type === 'page');
  }, 10000) ?? {};
  if (!webSocketDebuggerUrl) throw new Error('Chromium CDP endpoint unavailable');
  const socket = new WebSocket(webSocketDebuggerUrl);
  await once(socket, 'open');
  let seq = 0;
  const pending = new Map();
  const receipts = [];
  socket.addEventListener('message', ({data}) => {
    const msg = JSON.parse(data);
    if (msg.method === 'Runtime.bindingCalled' && msg.params.name === 'ntReceipt') {
      receipts.push(JSON.parse(msg.params.payload));
    }
    pending.get(msg.id)?.(msg);
  });
  async function send(method, params = {}) {
    const id = ++seq;
    const {promise, resolve} = Promise.withResolvers();
    pending.set(id, resolve);
    const timer = setTimeout(() => resolve({error:{message:'deadline'}}), 2500);
    socket.send(JSON.stringify({id, method, params}));
    try {
      const msg = await promise;
      if (msg.error || msg.result?.exceptionDetails) throw new Error(method + ': ' + JSON.stringify(msg));
      return msg.result;
    } finally {
      clearTimeout(timer);
      pending.delete(id);
    }
  }
  const evalPage = async expression => (await send('Runtime.evaluate', {expression, returnByValue:true})).result.value;
  return {socket, send, evalPage, receipts};
}

async function windowRect(pid) {
  const {stdout} = await execute('swaymsg', ['-t','get_tree','-r']);
  const tree = JSON.parse(stdout);
  function find(node) {
    if (node.pid === pid && node.app_id === 'nttest-chromium' && node.rect.width > 0) return node.rect;
    for (const child of [...node.nodes,...node.floating_nodes]) {
      const found = find(child);
      if (found) return found;
    }
    return null;
  }
  return find(tree);
}


const folder = process.argv[2];
const result = {client:'chromium', profile:'fresh', query:'blender big buck bunny', target_settle_ms:1100};
const profile = await mkdtemp('/tmp/nt-web-audit-');
const log = openSync(folder + '/app.log', 'w');
const browser = spawn('chromium',[
  '--no-sandbox','--force-dark-mode','--no-first-run','--no-default-browser-check',
  '--disable-sync','--disable-background-networking','--ozone-platform=wayland',
  '--window-size=1280,800','--kiosk','--class=nttest-chromium','--mute-audio',
  '--autoplay-policy=no-user-gesture-required',`--user-data-dir=${profile}`,
  `--remote-debugging-port=${port}`,home,
],{stdio:['ignore',log,log],detached:true});
closeSync(log);
let client;
async function sample(stage, target, seconds) {
  const clock = openSync(folder+'/'+stage+'.csv','w');
  try {
    const binary = stage==='search' ? '/bench/search-timer' : '/bench/screen-timer';
    const run = spawn(binary,[target.x,target.y,seconds,folder+'/'+stage+'.rgb'],{stdio:['ignore',clock,'inherit']});
    const [code,signal] = await once(run,'close');
    if (code!==0) throw Error(stage+' screen timer '+code+' / '+signal);
  } finally {closeSync(clock);}
}
try {
  client = await connect();
  const {send, evalPage, receipts} = client;
  const rect = await until(() => windowRect(browser.pid), 10000, 30);
  if (!rect || rect.x !== 0 || rect.y !== 0 || rect.width !== 1280 || rect.height !== 800)
    throw Error('Unexpected browser geometry ' + JSON.stringify(rect));
  await send('Emulation.setEmulatedMedia',{features:[{name:'prefers-color-scheme',value:'dark'}]});
  await send('Page.enable');
  await send('Runtime.enable');
  await send('Runtime.addBinding',{name:'ntReceipt'});
  await send('Page.addScriptToEvaluateOnNewDocument',{source:`(${installFrameProbe})()`});
  await send('Network.enable');
  await send('Network.setCookie',{name:'PREF',value:'f6=400',domain:'.youtube.com',path:'/',secure:true});

  // As with native, start at Home and wait before searching. The measured window begins later.
  const homeVisible = await until(async () => await evalPage(`document.documentElement &&
    document.querySelector('ytd-app') !== null && document.visibilityState === 'visible'`),10000);
  if (!homeVisible) throw Error('Home was not visible');
  await send('Page.navigate',{url:search});
  const waitStart = performance.now();
  const selector = '#contents a[href^="/watch?v="]';
  const findTarget = (id=watchId) => until(async () => {
    const result = await evalPage(`(() => {
      if (!location.href.startsWith('https://www.youtube.com/results?')) return null;
      const links = [...document.querySelectorAll(${JSON.stringify(selector)})];
      const matching = links.filter(a => new URL(a.href).searchParams.get('v') === ${JSON.stringify(id)});
      const link = matching.find(a => a.textContent.trim().includes('Big Buck Bunny')) ??
                   matching.find(a => a.getBoundingClientRect().height > 20);
      if (!link) return null;
      let box = link.getBoundingClientRect();
      if (box.top < 82 || box.bottom > innerHeight) {
        link.scrollIntoView({block:'center',behavior:'instant'});
        box = link.getBoundingClientRect();
      }
      const x = Math.round(box.left + Math.min(box.width / 2, 30));
      const y = Math.round(box.top + box.height / 2);
      if (!link.contains(document.elementFromPoint(x,y))) return null;
      return {x,y,id:new URL(link.href).searchParams.get('v'),label:link.textContent.trim(),
              result_count:links.length,dark:document.documentElement.hasAttribute('dark')};
    })()`);
    return result?.dark ? result : null;
  },18000);
  const initialTarget = await findTarget();
  if (!initialTarget) throw Error('Visible matching search link in dark mode not found');
  await sleep(1050);
  const {stdout:wheel} = await execute('python',['/bench/scroll.py','chromium',String(browser.pid)]);
  result.scroll = JSON.parse(wheel);
  result.wheel_request_epoch_ms = result.scroll.start_epoch_ms;
  await sleep(700);

  const input = await evalPage(`(() => {
    const field = document.querySelector('input[name=search_query]');
    if (!field) return null;
    const box = field.getBoundingClientRect();
    return {x:Math.round(box.left+box.width/3),y:Math.round(box.top+box.height/2)};
  })()`);
  if (!input) throw Error('search field missing');
  await execute('nt-input',['chromium','click',input.x,input.y]);
  await send('Input.dispatchKeyEvent',{type:'rawKeyDown',key:'a',code:'KeyA',windowsVirtualKeyCode:65,modifiers:2,commands:['SelectAll']});
  await send('Input.dispatchKeyEvent',{type:'keyUp',key:'a',code:'KeyA',windowsVirtualKeyCode:65,modifiers:2});
  await send('Input.insertText',{text:'blender big buck bunny official'});
  const typed = await evalPage("document.querySelector('input[name=search_query]')?.value");
  if (typed!=='blender big buck bunny official') throw Error('Revised search text was not entered: '+typed);
  const button = await evalPage(`(() => {
    const b=document.querySelector('button[aria-label="Search"],button#search-icon-legacy');
    if (!b) return null;
    const r=b.getBoundingClientRect();
    return {x:Math.round(r.left+r.width/2),y:Math.round(r.top+r.height/2)};
  })()`);
  if (!button) throw Error('search submit button missing');
  await sample('search',button, 2.8);
  result.refined_result_url = await evalPage('location.href');
  if (new URL(result.refined_result_url).searchParams.get('search_query')!=='blender big buck bunny official')
    throw Error('Expected revised query did not load: '+result.refined_result_url);
  const target = await findTarget();
  result.search_target = target;

  if (!target) {
    result.search_observation = await evalPage(`({url:location.href, title:document.title,
      dark:document.documentElement.hasAttribute('dark'),
      links:document.querySelectorAll('a[href^="/watch?v="]').length,
      text:document.body?.innerText.slice(0,280)})`);
    throw Error('Visible matching search link in dark mode not found');
  }
  result.target = target;
  result.search_wait_ms = performance.now() - waitStart;
  await sleep(1100);
  await evalPage(`window.ntArm(${JSON.stringify(watchId)}, true)`);
  await sample('open',target,4.2);
  const playback = await evalPage(`(() => {
    const p = document.querySelector('#movie_player');
    const v = p?.querySelector('video');
    return {playerId:p?.getVideoData()?.video_id,url:location.href,
            position:v?.currentTime, receipts:window.ntFrameReceipts??[]};
  })()`);
  const all = [...receipts,...playback.receipts].filter(r=>r.id===watchId);
  const unique = [...new Map(all.map(r=>[r.kind+':'+r.at,r])).values()];
  result.page = {...playback, receipts:unique};
  if (playback.playerId !== watchId || !(playback.position > .05)) throw Error('Wrong or stalled video');
  const click = unique.find(r=>r.kind==='click');
  const frame = unique.find(r=>r.kind==='content-frame'&&r.playerId===watchId);
  if (!click || !frame || unique.some(r=>r.kind==='ad-frame'||r.kind==='unclassified-frame'||(r.kind==='ad-state'&&r.ad)))
    throw Error('Missing content receipt or pre-roll appeared');
  result.browser_marker_ms = frame.presentedAt-click.at;
  result.first_frame_px = [frame.width,frame.height];
  result.status = 'observed';
  writeFileSync(folder+'/receipt.json',JSON.stringify(result,null,2)+'\n');
  // Both native apps and Chromium return to the exact query and click the same second upload.
  result.related_options = await evalPage(`[...document.querySelectorAll('#related a[href^="/watch?v="]')].map(a=>({id:new URL(a.href).searchParams.get('v'),title:a.textContent.trim()})).filter(x=>x.title).slice(0,25)`);
  await send('Page.getNavigationHistory').then(async history=> {
    await send('Page.navigateToHistoryEntry',{entryId:history.entries[history.currentIndex-1].id});
  });
  const nextId='YE7VzlLtp-4';
  const next = await findTarget(nextId);
  if (!next) throw Error('Original Blender upload absent from search results');
  await evalPage(`window.ntArm(${JSON.stringify(nextId)},true)`);
  await sample('switch',next,5.5);
  const nextPlayback=await evalPage(`(() => {
    const p=document.querySelector('#movie_player'); const v=p?.querySelector('video');
    return {id:p?.getVideoData()?.video_id, position:v?.currentTime, receipts:window.ntFrameReceipts??[]};
  })()`);
  result.switch_target=next;
  result.switch_observation=nextPlayback;
  if (nextPlayback.id!==nextId||!(nextPlayback.position>.05)||
      nextPlayback.receipts.some(r=>r.id===nextId&&(r.kind==='ad-frame'||r.kind==='ad-state'&&r.ad))) throw Error('Second upload unavailable or ad appeared');
  result.switch_playback=nextPlayback;
  result.switch_target=next;
  result.status='complete';
} catch (e) { if (result.status!=='observed') result.status='failed'; result.error=e.message; }
finally {
  writeFileSync(folder+'/receipt.json',JSON.stringify(result,null,2)+'\n');
  console.log(result.client, folder, result.status, result.error??'');
  client?.socket.close();
  if (browser.exitCode===null && browser.signalCode===null) {
    try {process.kill(-browser.pid,'SIGTERM');} catch {}
    await Promise.race([once(browser,'exit'),sleep(1500)]);
    if (browser.exitCode===null && browser.signalCode===null) try {process.kill(-browser.pid,'SIGKILL');} catch {}
  }
  await rm(profile,{recursive:true,force:true,maxRetries:3});
}
