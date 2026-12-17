"""Explicitly approved single upstream verification of the existing MisClicks clan."""
import sys
sys.path.insert(0,'/opt/bnsn-atw-activation')
import contextlib,sqlite3,json
import atw_activation as a

def main():
    try:
        with contextlib.closing(sqlite3.connect(a.ops.DB,timeout=3)) as db:
            with a.ops.lock(a.ops.DB.parent/a.LOCK_NAME):
                if '#EXTERNALCLAN_2' in a.policy.protected(): raise ValueError('protected')
                if not db.execute('SELECT 1 FROM clans WHERE clan_tag=? AND enabled=1',('#EXTERNALCLAN_2',)).fetchone(): raise ValueError('not_registered')
                a.reserve_verification(db)
                raw=a.ops.live_verify('#EXTERNALCLAN_2')
                a.ops.w.validate('#EXTERNALCLAN_2','profile',raw)
                name=raw.get('name')
                if not isinstance(name,str) or not name.strip() or len(name)>100: raise ValueError('invalid_name')
                print(json.dumps({'tag':'#EXTERNALCLAN_2','verified_name':name,'probe':'PASS','collection_observation_created':False},ensure_ascii=True))
    except a.ops.VerificationError as exc:
        print(json.dumps({'probe':'FAIL','code':exc.code,'retryable':exc.retryable}));raise SystemExit(1) from None
    except Exception:
        print('{"probe":"FAIL","code":"verification_precondition_or_invalid_profile"}');raise SystemExit(1) from None
if __name__=='__main__':main()
