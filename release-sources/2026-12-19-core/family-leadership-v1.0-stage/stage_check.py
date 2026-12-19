"""Private stage projection, emit aggregate report only. Never sends member records."""
import argparse,json,os,tempfile,time
from pathlib import Path
import family_leadership as f

def main():
    p=argparse.ArgumentParser();p.add_argument('--clan',required=True);p.add_argument('--month',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    os.umask(0o077)
    started=time.monotonic()
    obj=f.project(f.ROOT,a.clan,a.month)
    b=f.encode(obj)
    require=f.require
    require(obj['visibility']=='PRIVATE_BACKEND' and obj['clan_tag']==a.clan and obj['month']==a.month,'Scope mismatch')
    players=obj['players']
    require(1<=len(players)<=50 and len({p['player_tag'] for p in players})==len(players),'Roster bound')
    require(all(p['giveaway_eligibility'] is None for p in players),'Giveaway policy unavailable')
    expected={'#YOURCLANTAG':7,'#FAMILYCLAN_2':5,'#FAMILYCLAN_3':7,'#FAMILYCLAN_4':7}
    if a.month=='2026-12':
        require(obj['war_coverage']['CWL']['validated_finalized_wars']==expected[a.clan],'Known December CWL count changed; review')
    if a.clan!=f.HOME:
        require(all(p['activity']['active_days'] is None for p in players),'Away active day policy must not be inferred')
    # Output root-private, exclusive file in operator-created stage directory.
    with a.output.open('xb') as out:
        out.write(b+b'\n');out.flush();os.fsync(out.fileno())
    print(json.dumps({'clan_tag':a.clan,'month':a.month,'player_count':len(players),'roster':obj['roster'],
        'activity_source':obj['activity_source'],'war_coverage':obj['war_coverage'],
        'players_with_cwl_evidence':sum(p['war_participation']['CWL'] is not None for p in players),
        'players_with_regular_evidence':sum(p['war_participation']['REGULAR'] is not None for p in players),
        'players_with_progression_evidence':sum((p['activity'].get('home_pilot') or p['activity']).get('last_progression_evidence') is not None for p in players),
        'response_bytes':len(b),'elapsed_seconds':round(time.monotonic()-started,3)},sort_keys=True))
if __name__=='__main__': main()
