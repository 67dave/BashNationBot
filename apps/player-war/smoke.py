import socket,json,sys
from pathlib import Path
from player_war_intelligence import HOME, MAX_OUTPUT

def call(**fields):
    request=dict(schema_version=1,operation='player_history',war_type='CWL',season='2026-12',clan_tag=HOME,player_name='Blaze'); request.update(fields)
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(55); s.connect('/run/bnsn-player-war.sock'); s.sendall(json.dumps(request).encode()+b'\n')
        with s.makefile('rb') as f: line=f.readline(MAX_OUTPUT+1)
        assert line.endswith(b'\n') and len(line)<=MAX_OUTPUT
    return json.loads(line)
if __name__=='__main__':
    r=call(); assert r['ok'],r; v=r['result']; assert v['coverage']=='COMPLETE' and v['validated_finalized_wars']==7 and v['expected_wars']==7 and not v['warnings']; assert len(v['players'])==1; p=v['players'][0]; assert (p['player_tag'],p['attack_stars'],p['triples'],p['missed_attacks'],p['lineup_appearances'],p['perfect_full_season'])==('#EXTERNALCLAN_1',9,3,0,3,False); print('Actual socket December / Blaze: PASS')
    assert call(clan_tag='#AAA')['error']=='INVALID_REQUEST'; assert call(sql='SELECT 1')['error']=='INVALID_REQUEST'; print('Actual socket wrong clan / arbitrary SQL rejection: PASS')
