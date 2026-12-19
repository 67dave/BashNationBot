"""Observe at least two fresh scheduled publications after initial acceptance."""
import argparse,json,os,sys
from datetime import datetime,timezone
from pathlib import Path
import deploy as d
def main():
    d.platform()
    p=argparse.ArgumentParser();p.add_argument('kind',choices=d.NAMES);p.add_argument('receipt',type=Path);a=p.parse_args()
    root=a.receipt.resolve();d.require(root.parent==Path('/root') and root.name.startswith('core-preview-'+a.kind+'-') and root.stat().st_uid==0,'receipt path')
    receipt=json.loads(d.read(root/'receipt.json'))
    d.require(receipt['kind']==a.kind and receipt['status'] in ('INITIAL_PRODUCTION_PREVIEW_ACCEPTED_PERIODIC_PENDING','PERIODIC_ACCEPTED'),'receipt status')
    name,worker,consumer,units=d.names(a.kind)
    initial=datetime.fromisoformat(receipt['projection']['metadata']['generated_at'])
    since='@'+str(int(initial.timestamp()))
    out=d.call(['journalctl','-u',units[0],'--since',since,'-o','cat','--no-pager','-n','200'],quiet=True).stdout.decode()
    good={}
    for line in out.splitlines():
        if not line.startswith('{'):continue
        try:r=json.loads(line);ts=datetime.fromisoformat(r['generated_at'])
        except (ValueError,KeyError,TypeError):continue
        if ts>initial and r.get('kind')==a.kind and r.get('projection_version')=='1.0-rc2' and r.get('delivery_enabled')=='false':good[ts.isoformat()]=r
    print('PUBLISHED AFTER INITIAL:',len(good))
    for k,r in sorted(good.items()):print(json.dumps(r))
    d.call(['systemctl','list-timers','--all','--no-pager',units[1]])
    d.call(['systemctl','show',units[0],'-p','Result','-p','ExecMainStatus','-p','MemoryPeak','-p','CPUUsageNSec'])
    d.health();d.call(['systemctl','is-active',units[1],units[2]])
    latest=d.validate_project(a.kind,worker,Path('/var/lib')/name)
    print('CURRENT PROJECTION',json.dumps(latest))
    d.require(len(good)>=2,'Wait for two later successful scheduled refreshes; no acceptance recorded yet')
    # Validates actual live consumer again; timers only, no manual projection start.
    files=d.payload(a.kind);d.check_source(files,a.kind);d.canonical_modes();d.probe_users(files,a.kind)
    receipt['periodic']={'publications_after_initial':len(good),'latest':latest,'verified_at':datetime.now(timezone.utc).isoformat()}
    receipt['status']='PERIODIC_ACCEPTED';d.put_receipt(root,receipt)
    print('PERIODIC ACCEPTANCE PASS — at least two later successful publications in journal; no delivery or application cutover')
if __name__=='__main__':main()
