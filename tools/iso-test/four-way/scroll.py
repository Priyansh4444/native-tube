from pathlib import Path
import json
import os
import subprocess
import sys
import time

app,pid=sys.argv[1],int(sys.argv[2])
def cpu():
    rows={}
    for info in Path('/proc').glob('[0-9]*/stat'):
        try:
            f=info.read_text().rsplit(')',1)[1].split()
            rows[int(info.parent.name)]=(int(f[1]),int(f[11])+int(f[12]))
        except (ValueError,FileNotFoundError,ProcessLookupError,PermissionError,IndexError):
            continue
    tree={pid}
    while True:
        added={p for p,(parent,_) in rows.items() if parent in tree}
        if added<=tree: break
        tree.update(added)
    return {p:rows[p][1] for p in tree if p in rows}
start=cpu()
wall=time.time_ns()/1e6
clock=time.monotonic()
for notches in (15,-12):
    subprocess.run(['nt-input',app,'wheel','720','510',str(notches),'100'],stdout=subprocess.DEVNULL,check=True)
elapsed=time.monotonic()-clock
end=cpu()
if set(start)-set(end):
    raise RuntimeError('process exited within scroll window')
seconds=sum(v-start.get(p,0) for p,v in end.items())/os.sysconf('SC_CLK_TCK')
print(json.dumps(dict(start_epoch_ms=wall,wall_s=elapsed,cpu_cores=seconds/elapsed,cpu_seconds=seconds,notches=[15,-12],interval_ms=100)))
