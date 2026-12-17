"""Actual installed socket acceptance. No direct database access."""
import concurrent.futures, json, socket, time, sys
from pathlib import Path
SOCKET='/run/bnsn-player-war.sock'
MAX=4*1024*1024
CLANS={'#YOURCLANTAG':(7,'#PRESERVE_TEST_TAG_02',2,'#PRESERVE_TEST_TAG_02'),
       '#FAMILYCLAN_2':(5,'#PRESERVE_TEST_TAG_01',3,'#PRESERVE_TEST_TAG_01'),
       '#FAMILYCLAN_3':(7,'#PRESERVE_TEST_TAG_05',2,'#PRESERVE_TEST_TAG_04'),
       '#FAMILYCLAN_4':(7,'#PRESERVE_TEST_TAG_03',1,'#PRESERVE_TEST_TAG_07')}
def call(clan,op,**kw):
    req=dict(schema_version=1,clan_tag=clan,operation=op,**kw)
    t=time.monotonic()
    # A prior activated connection may be in teardown; retry only transient
    # transport reset/refusal, not an actual error reply or validation failure.
    for attempt in range(3):
        try:
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(55);s.connect(SOCKET);s.sendall(json.dumps(req).encode()+b'\n')
                with s.makefile('rb') as f:raw=f.readline(MAX+1)
                if not raw:raise ConnectionResetError('empty response')
                assert len(raw)<=MAX and raw.endswith(b'\n')
                r=json.loads(raw);break
        except (ConnectionResetError,ConnectionRefusedError,BrokenPipeError):
            if attempt==2:raise
            time.sleep(.3)
    return r,round(time.monotonic()-t,3)
def checked(clan,op,**kw):
    r,elapsed=call(clan,op,**kw)
    assert r.get('ok') is True,(clan,op,r.get('error'))
    x=r['result'];assert x['clan_tag']==clan
    time.sleep(.1)
    return x,elapsed
def unauthorized():
    try:r,_=call('#YOURCLANTAG','current_roster')
    except (PermissionError,ConnectionResetError,BrokenPipeError):print('Unauthorized socket access denied/closed: PASS');return
    assert r.get('ok') is False and r.get('error')=='UNAUTHORIZED'
    print('Unauthorized peer rejection: PASS')
def main():
    if '--unauthorized' in sys.argv:unauthorized();return
    for clan,(cwl,ctag,reg,rtag) in CLANS.items():
        roster,_=checked(clan,'current_roster')
        assert roster['roster_status'] in ('RECENT_OBSERVATION','STALE_OBSERVATION') and roster['roster_members']
        print(clan,'roster:',roster['roster_status'],len(roster['roster_members']),flush=True)
        for kind,n,tag in [('CWL',cwl,ctag),('REGULAR',reg,rtag)]:
            s,_=checked(clan,'season_list',war_type=kind)
            month=next(x for x in s['seasons'] if x['season']=='2026-12')
            assert month['validated_finalized_wars']>=n
            if kind=='CWL':assert month['coverage']=='COMPLETE' and month['expected_wars']==n and month['validated_finalized_wars']==n and month['season_finalized'] is True
            else:assert month['coverage']=='ARCHIVED_ONLY_PARTIAL' and month['season_finalized'] is None
            d,_=checked(clan,'player_directory',war_type=kind,season='2026-12')
            assert any(p['player_tag']==tag and p['historical_participation'] is True for p in d['players'])
            h,seconds=checked(clan,'player_history',war_type=kind,season='2026-12',player_tag=tag)
            assert h['match_status']=='MATCHED' and h['players'][0]['player_tag']==tag
            print(clan,kind,'validated wars',month['validated_finalized_wars'],'directory',len(d['players']),'player match PASS',seconds,'s',flush=True)
    h,_=checked('#YOURCLANTAG','player_history',war_type='CWL',season='2026-12',player_name='Blaze')
    p=h['players'][0];assert (p['player_tag'],p['attack_stars'],p['triples'],p['lineup_appearances'],p['perfect_full_season'])==('#EXTERNALCLAN_1',9,3,3,False)
    h,_=checked('#YOURCLANTAG','player_history',war_type='REGULAR',season='2026-12',player_name='Utsho Jr.')
    assert h['match_status']=='MATCHED'
    assert any(a['stars']==3 and a['attacker_th']==17 and a['defender_th']==19 for w in h['players'][0]['wars'] for a in w['offense'])
    print('Legacy Blaze CWL / Utsho Jr. regular: PASS',flush=True)
    for clan,op,extra in [('#OTHER','current_roster',{}),('#YOURCLANTAG','current_roster',{'sql':'SELECT 1'}),('#YOURCLANTAG','player_history',{'war_type':'REGULAR','season':'2026-12','player_tag':None})]:
        r,_=call(clan,op,**extra);assert r==dict(schema_version=1,ok=False,error='INVALID_REQUEST')
        time.sleep(.1)
    print('Unsupported clan, SQL and invalid selector: PASS',flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        jobs=[ex.submit(checked,c,'player_directory',war_type='CWL',season='2026-12') for c in ('#FAMILYCLAN_2','#FAMILYCLAN_3')]
        print('Two simultaneous directory reads:',[j.result()[1] for j in jobs],flush=True)
    # Verify account cannot access canonical databases directly.
    for path in ('/opt/bash-nation-bot/data/clan.db','/opt/bash-nation-bot/data/family/players.db'):
        try:
            with open(path,'rb'):pass
        except PermissionError:continue
        raise AssertionError('website direct read not denied: '+path)
    print('Website direct Core database access denied: PASS',flush=True)
if __name__=='__main__':main()
