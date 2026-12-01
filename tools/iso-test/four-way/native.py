from pathlib import Path
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, '/iso')
from batch import Driver

app, folder, prewarm = sys.argv[1:]
out = Path(folder)
query = 'blender big buck bunny'
video_id = 'aqz-KE-bpKQ'
d = Driver(app, out)
d.profile = Path(os.environ['XDG_RUNTIME_DIR']) / out.name
d.extra_env = {
    'NT_LIVE': '1',
    'NT_PREWARM': prewarm,
    'NT_MAX_HEIGHT': '720',
    'NT_MPV_OPTS': 'ao=null',
}
p = out / 'receipt.json'
refined='blender big buck bunny official'
next_id='YE7VzlLtp-4'

def sample(stage,x,y,seconds):
    binary='search-timer' if stage=='search' else 'screen-timer'
    with (out/f'{stage}.csv').open('w') as clock:
        subprocess.run([f'/bench/{binary}',str(x),str(y),str(seconds),str(out/f'{stage}.rgb')],
                       stdout=clock,timeout=seconds+4,check=True)

evidence = {'client': app, 'profile': 'fresh', 'prewarm': prewarm, 'max_requested_height': 720, 'query': query}

try:
    with d.launch('app'):
        result = d.search(query)
        time.sleep(1.05)
        evidence['scroll']=json.loads(subprocess.check_output(['python','/bench/scroll.py',app,str(d.process.pid)]))
        evidence['wheel_request_epoch_ms']=evidence['scroll']['start_epoch_ms']
        time.sleep(.70)
        d.click({'search_field'})
        d.input('key','ctrl+a')
        before=d.input('type',refined)
        d.wait(lambda s:s['query']==refined,'typed revised query',after=before)
        x,y=d.point(d.target({'search_button'}))
        sample('search',x,y,2.8)
        result=d.wait(lambda s:s['page']=='search' and s['results_query']==refined and not s['loading'],'revised search results',seconds=10)
        target = d.target({'row', 'card'}, r'^Big Buck Bunny 60fps 4K')
        x, y = d.point(target)
        # Right after search readiness and hit target validation: identical dwell in all clients.
        evidence.update(target=target, result_count=result['items'], target_settle_ms=1100)
        time.sleep(1.1)
        sample('open',x,y,4.2)
        state = d.state()
        evidence['watch_state'] = {k: state.get(k) for k in ('page','video','error')}
        video = state.get('video') or {}
        if state.get('page') != 'watch' or video.get('id') != video_id:
            raise RuntimeError(f'wrong playback target or watch page unavailable: {evidence["watch_state"]}')
        if not video.get('first_frame') or not video.get('position', 0) > 0.05:
            raise RuntimeError(f'playback did not advance after selection: {video}')
        evidence['status'] = 'observed'
        p.write_text(json.dumps(evidence,indent=2)+'\n')
        evidence['related_options']=[t['label'] for t in state['targets'] if t['kind']=='related']
        d.click({'back'})
        d.wait(lambda s:s['page']=='search' and s['results_query']==refined and not s['loading'],'restored search results')
        target=d.target({'row','card'},r'^Big Buck Bunny$')
        x0,y0,w,h=target['rect']
        x,y=round(x0+min(150,w/2)),round(y0+h/2)
        sample('switch',x,y,5.5)
        state=d.state()
        video=state.get('video') or {}
        if state.get('page')!='watch' or video.get('id')!=next_id or not video.get('position',0)>.05:
            raise RuntimeError(f'Second upload unavailable: {video}')
        evidence.update(status='complete',switch_target=target,switch_playback=video)
except Exception as e:
    if evidence.get('status')!='observed':
        evidence['status']='failed'
    evidence['error']=str(e)
finally:
    p.write_text(json.dumps(evidence, indent=2)+'\n')
print(app, out.name, evidence['status'], evidence.get('error',''), flush=True)
