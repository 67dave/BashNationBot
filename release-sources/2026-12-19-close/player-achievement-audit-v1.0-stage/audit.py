"""One-time read-only archive analysis. No awards, delivery, API or production writes."""
import argparse, json, re, sys, hashlib
from pathlib import Path
from collections import defaultdict, Counter
from datetime import datetime, timezone

CLANS={'#YOURCLANTAG':'BashNation','#FAMILYCLAN_2':'Mad RaM','#FAMILYCLAN_3':'I Hawks','#FAMILYCLAN_4':'The Shadow Gate'}
KINDS=('CWL','REGULAR')
APP=Path('/opt/bnsn-player-war')
ROOT=Path('/opt/bash-nation-bot/data')
HERE=Path(__file__).resolve().parent

def require(ok,msg):
    if not ok: raise ValueError(msg)

def physical_id(clan,kind,row):
    if kind=='CWL':
        return ('CWL',row['war_id'])
    return ('REGULAR',*sorted((clan,row['opponent_tag'])),row['start_time'])

def count_lineup(kind,row):
    off=row['attacks' if kind=='CWL' else 'offense']
    defense=row['defenses' if kind=='CWL' else 'defense']
    allowance=1 if kind=='CWL' else 2
    require(row['opportunities']==allowance and row['attacks_used']==len(off) and row['missed_attacks']==allowance-len(off),'participation arithmetic')
    require(len(off)<=allowance and all(type(a['new_stars']) is int and 0<=a['new_stars']<=a['stars']<=3 for a in off),'scoring arithmetic')
    triples=[a for a in off if a['stars']==3]
    up=[a for a in triples if type(a.get('attacker_th')) is int and type(a.get('defender_th')) is int and a['attacker_th']<a['defender_th']]
    durations=[a['duration'] for a in triples if type(a.get('duration')) is int and a['duration']>0]
    hold=bool(defense) and max(a['stars'] for a in defense)<3
    return dict(lineups=1, wars_attacked=int(bool(off)), opportunities=allowance, attacks=len(off),
        missed=row['missed_attacks'],raw_stars=sum(a['stars'] for a in off), net_stars=sum(a['new_stars'] for a in off),
        triples=len(triples),full_attack_lineups=int(len(off)==allowance),
        perfect_lineups=int(len(triples)==allowance),regular_double_triples=int(kind=='REGULAR' and len(triples)==2),
        cwl_triples=int(kind=='CWL' and bool(triples)), fresh_triples=sum(a['new_stars']==3 for a in triples),
        cleanup_triples=sum(0<a['new_stars']<3 for a in triples),
        cleanup_stars=sum(a['new_stars'] for a in off if 0<a['new_stars']<a['stars']),
        higher_th_triples=len(up),same_th_triples=sum(type(a.get('attacker_th')) is int and a['attacker_th']==a.get('defender_th') for a in triples),
        known_th_attacks=sum(type(a.get('attacker_th')) is int and type(a.get('defender_th')) is int for a in off),
        largest_uphit=max((a['defender_th']-a['attacker_th'] for a in up),default=0),
        zero_net_attacks=sum(a['new_stars']==0 for a in off),
        defenses_received=len(defense),defended_lineups=int(bool(defense)),
        held_bases=int(hold),multiple_attack_holds=int(hold and len(defense)>=2),
        fastest_triple_seconds=min(durations,default=None))

SUM_FIELDS=tuple(k for k in count_lineup('CWL',{'attacks':[],'defenses':[],'opportunities':1,'attacks_used':0,'missed_attacks':1}) if k not in ('largest_uphit','fastest_triple_seconds'))

def aggregate(rows):
    m={k:sum(r['metrics'][k] for r in rows) for k in SUM_FIELDS}
    m['largest_uphit']=max((r['metrics']['largest_uphit'] for r in rows),default=0)
    m['fastest_triple_seconds']=min((r['metrics']['fastest_triple_seconds'] for r in rows if r['metrics']['fastest_triple_seconds'] is not None),default=None)
    m['triple_rate']=round(m['triples']/m['attacks']*100,2) if m['attacks'] else None
    m['usage_rate']=round(m['attacks']/m['opportunities']*100,2) if m['opportunities'] else None
    m['net_stars_per_attack']=round(m['net_stars']/m['attacks'],3) if m['attacks'] else None
    m['defensive_hold_rate']=round(m['held_bases']/m['defended_lineups']*100,2) if m['defended_lineups'] else None
    return m

def player_rows(sources):
    by_player=defaultdict(list); names=defaultdict(set); scopes=set()
    for data in sources:
        clan,kind=data['clan_tag'],data['war_type']
        require((clan,kind) not in scopes,'duplicate source scope');scopes.add((clan,kind))
        require(clan in CLANS and kind in KINDS,'unexpected source scope')
        for p in data['players']:
            tag=p['player_tag']; names[tag].update(p['observed_names'])
            rows=p['rounds' if kind=='CWL' else 'wars']
            present=[r for r in rows if kind!='CWL' or r['lineup_state']=='present']
            require(len(present)==p['lineup_appearances'],'lineup count mismatch')
            for r in present:
                key=physical_id(clan,kind,r)
                by_player[tag].append({'clan_tag':clan,'war_type':kind,'war_key':key,
                    'opponent_tag':r['opponent_tag'],'opponent_name':r.get('opponent_name'),
                    'round':r.get('round'),'start_time':r.get('start_time'),'end_time':r.get('end_time'),
                    'observed_at':r.get('observed_at'),'metrics':count_lineup(kind,r)})
    out=[]
    for tag,rows in sorted(by_player.items()):
        # Same human tag must not be counted twice in the same physical war.
        require(len({r['war_key'] for r in rows})==len(rows),'duplicate/conflicting player-war identity: '+tag)
        out.append({'player_tag':tag,'observed_names':sorted(names[tag]),'clans':sorted({r['clan_tag'] for r in rows}),
                    'combined':aggregate(rows),'by_format':{k:aggregate([r for r in rows if r['war_type']==k]) for k in KINDS},
                    'lineups':rows})
    return out

CATEGORIES=(
    ('most_wars_selected','lineups',None,0),('most_wars_played','wars_attacked',None,0),
    ('most_attacks','attacks',None,0),('most_attack_stars','raw_stars',None,0),
    ('most_scoreboard_stars','net_stars',None,0),('most_triples','triples',None,0),
    ('most_full_attack_lineups','full_attack_lineups',None,0),('most_perfect_lineups','perfect_lineups',None,0),
    ('most_regular_double_triples','regular_double_triples',None,0),('most_cwl_triples','cwl_triples',None,0),
    ('most_three_net_star_hits','fresh_triples',None,0),('most_cleanup_triples','cleanup_triples',None,0),
    ('most_cleanup_stars','cleanup_stars',None,0),('most_higher_th_triples','higher_th_triples',None,0),
    ('largest_th_gap_triple','largest_uphit',None,0),('most_same_th_triples','same_th_triples',None,0),
    ('most_bases_held','held_bases',None,0),('most_multi_attack_holds','multiple_attack_holds',None,0),
    ('highest_triple_rate_min_5_attacks','triple_rate','attacks',5),
    ('highest_net_stars_per_attack_min_5','net_stars_per_attack','attacks',5),
    ('highest_defensive_hold_rate_min_3','defensive_hold_rate','defended_lineups',3),
    ('fastest_reported_triple','fastest_triple_seconds',None,0),
)
def rankings(players):
    result={}
    for label,field,denom,minimum in CATEGORIES:
        scores=[]
        for p in players:
            m=p['combined']; value=m[field]
            if value is None or value<=0 or (denom and m[denom]<minimum):continue
            scores.append((value,p))
        if not scores:continue
        values=sorted({v for v,p in scores},reverse=field!='fastest_triple_seconds')[:3 if label in ('most_wars_selected','most_wars_played') else 1]
        result[label]=[{'rank':i+1,'value':v,'players':[{'player_tag':p['player_tag'],'names':p['observed_names'],'clans':p['clans'],
             'attacks':p['combined']['attacks'],'lineups':p['combined']['lineups'],'opportunities':p['combined']['opportunities'],
             'defended_lineups':p['combined']['defended_lineups']} for score,p in scores if score==v]} for i,v in enumerate(values)]
    for label,pred in (
        ('no_missed_attacks_min_4_lineups',lambda m:m['lineups']>=4 and m['missed']==0),
        ('every_available_attack_tripled_min_4_slots',lambda m:m['opportunities']>=4 and m['triples']==m['opportunities']),
        ('perfect_across_both_formats_min_2_lineups_each',lambda m:False)):
        matches=[]
        for p in players:
            m=p['combined']; f=p['by_format']
            ok=(all(f[k]['lineups']>=2 and f[k]['triples']==f[k]['opportunities'] for k in KINDS)
                if label.startswith('perfect_across') else pred(m))
            if ok:matches.append({'player_tag':p['player_tag'],'names':p['observed_names'],'lineups':m['lineups'],'attacks':m['attacks'],'triples':m['triples']})
        if matches:result[label]=sorted(matches,key=lambda x:(-x['lineups'],x['player_tag']))
    return result

def clan_wars(players):
    groups=defaultdict(list)
    for p in players:
        for r in p['lineups']:groups[(r['clan_tag'],r['war_key'])].append(r)
    results=[]
    for (clan,key),rows in groups.items():
        m=aggregate(rows);size=len(rows)
        require(1<=size<=50,'lineup size bound')
        r=rows[0]
        require(all(x['end_time']==r['end_time'] and x['opponent_tag']==r['opponent_tag'] for x in rows),'war identity mismatch')
        # No inference from individual triple counts: net scoreboard stars equal reconstructed score.
        perfect=m['net_stars']==3*size
        results.append({'clan':CLANS[clan],'war_key':key,'war_type':r['war_type'],'opponent':r['opponent_name'],
                        'round':r['round'],'end_time':r['end_time'],'team_size':size,'score':m['net_stars'],
                        'perfect_score':perfect,'attacks_used':m['attacks'],'attack_slots':m['opportunities'],
                        'unused_slots_at_final':m['missed'],'triples':m['triples']})
    return results

def run(sources,season):
    players=player_rows(sources)
    boards={}
    for clan,name in CLANS.items():
        selected=[]
        for p in players:
            rr=[r for r in p['lineups'] if r['clan_tag']==clan]
            if rr:selected.append(dict(p,clans=[clan],combined=aggregate(rr),by_format={k:aggregate([r for r in rr if r['war_type']==k]) for k in KINDS}))
        boards[name]=rankings(selected)
    wars=clan_wars(players)
    # Cross-check archive lineage counts before publishing any ranked observation.
    for s in sources:
        actual=sum(w['clan']==CLANS[s['clan_tag']] and w['war_type']==s['war_type'] for w in wars)
        require(actual==s['validated_finalized_wars'],'war coverage count discrepancy')
    coverage=[{k:s.get(k) for k in ('clan_tag','war_type','coverage','validated_finalized_wars','expected_wars','warnings')} for s in sources]
    summaries={name:dict(wars=sum(w['clan']==name for w in wars),perfect_wars=sum(w['clan']==name and w['perfect_score'] for w in wars)) for name in CLANS.values()}
    return {'audit_status':'READ_ONLY_CANDIDATES_NOT_AWARDS','season':season,
        'generated_at_utc':datetime.now(timezone.utc).isoformat(),'scope_names':CLANS,
        'coverage':coverage,'limitations':['CWL season; regular wars ending in UTC calendar month; finalized validated archives only.',
        'Regular archive partial: counts are observed lower bounds, not complete career records or uninterrupted streaks.',
        'Rankings only compare retained eligible lineups; CWL has one attack per lineup, regular has two.',
        'Cross-format rate rankings are descriptive, not difficulty-adjusted; format splits included.',
        'Unused slots at final are not proof of slots available when perfect score was reached.',
        'Defense holds require an observed attack; no-attack bases not credited.',
        'No automatic awards, giveaway eligibility changes, publication or delivery.'],
        'family_rankings':rankings(players),'clan_rankings':boards,'clan_summary':summaries,'war_details':wars,'players':players}

def main():
    p=argparse.ArgumentParser();p.add_argument('--season',required=True);a=p.parse_args()
    require(re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',a.season),'invalid season')
    # Only installed code with matching baseline, not an independent collector.
    for line in (HERE/'LIVE-BASELINE-SHA256').read_text().splitlines():
        h,name=line.split(None,1);path=Path(name.strip())
        require(path.parent==APP and not path.is_symlink() and hashlib.sha256(path.read_bytes()).hexdigest()==h,'installed source parity failed')
    sys.path.insert(0,str(APP))
    from family_directory import historical
    sources=[]
    for clan in CLANS:
        for kind in KINDS:
            data=historical(ROOT/'clan.db',clan,kind,a.season)
            require(data['clan_tag']==clan and data['war_type']==kind and data['season']==a.season,'source scope mismatch')
            sources.append(data)
    result=run(sources,a.season)
    encoded=json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2)
    require(len(encoded.encode())<=4*1024*1024,'output size bound')
    print(encoded)
if __name__=='__main__':main()
