"""Bounded read-only per-job Website accounting. No prompts, content, or provider calls."""
import contextlib, decimal, sqlite3, re
from pathlib import Path
import broker as b

PURPOSES={'website_article','website_article_rewrite','website_data_question','website_article_validation_retry'}
FAILURE_CODES={'HTTP_ERROR','VALIDATION_FAILED','GENERATION_FAILED','INVALID_OUTPUT','UNSUPPORTED_NUMBERS','INVALID_PROVIDER_RESPONSE','INCOMPLETE','USAGE_UNAVAILABLE','OUTPUT_BOUNDS','SENSITIVE_OUTPUT_REJECTED','PROVIDER_TIMEOUT','PROVIDER_TRANSPORT_FAILURE','PROVIDER_CREDENTIAL_INVALID','PROVIDER_REQUEST_INVALID','PROVIDER_REQUEST_TOO_LARGE','PROVIDER_RESPONSE_TOO_LARGE','PROVIDER_RESPONSE_ENCODING','TRANSPORT_DEADLINE_UNAVAILABLE'}
def money(x):
    b.require(type(x) in (float,int),'RESULT_RECONCILE')
    d=decimal.Decimal(str(x));b.require(d.is_finite() and d>=0,'RESULT_RECONCILE')
    return d
def count(x):return type(x) is int and 0<=x<=10**7
def receipt(journal,name,fp,row):
    try:v=journal.read(name)
    except FileNotFoundError:return None
    b.require(type(v)==dict and v.get('fingerprint')==fp and v.get('generation_id')==row,'RESULT_RECONCILE')
    return v
def query(service,req):
    b.require(type(req)==dict and set(req)=={'schema_version','operation','request_id'},'INVALID_REQUEST')
    b.require(type(req['schema_version']) is int and req['schema_version']==1 and req['operation']=='reconcile' and isinstance(req['request_id'],str) and b.ID.fullmatch(req['request_id']),'INVALID_REQUEST')
    rid=req['request_id']
    with b.lock(service.lock_path):
        # URI mode=ro prevents creating or writing a missing database.
        path=Path(service.ai.DB_PATH).resolve(strict=True)
        with contextlib.closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=5)) as db:
            db.execute('PRAGMA query_only=ON')
            rows=db.execute('''SELECT id,fingerprint,purpose,status,input_tokens,output_tokens,
                      reserved_cost_usd,estimated_cost,failure_code,source_service
                      FROM ai_generations WHERE war_id=? ORDER BY id LIMIT 3''',('WebsiteGatewayV11:'+rid,)).fetchall()
        if not rows:
            return b.result(operation='reconcile',request_id=rid,state='NO_RETAINED_ATTEMPTS',fingerprint=None,attempts=[],attempt_count=0,all_usage_known=False,known_usage=None,ledger_estimated_cost_usd=None,credit_disposition='UNKNOWN',correction_blocked=False,correction_interrupted=False)
        b.require(len(rows)<=2,'RESULT_RECONCILE')
        fp=rows[0][1]
        b.require(isinstance(fp,str) and re.fullmatch(r'[0-9a-f]{64}',fp) and all(r[1]==fp and r[9]=='website' for r in rows),'RESULT_RECONCILE')
        b.require(rows[0][2] in PURPOSES-{'website_article_validation_retry'},'RESULT_RECONCILE')
        if len(rows)==2:
            b.require(rows[0][2]=='website_article' and rows[0][3]=='failed' and rows[1][2]=='website_article_validation_retry','RESULT_RECONCILE')
        attempts=[];total=decimal.Decimal(0);known_i=known_o=0;missing=False;correction_blocked=False;correction_interrupted=False
        for seq,(row,_,purpose,state,inp,out,reserved,estimated,code,_) in enumerate(rows,1):
            b.require(type(row) is int and row>0 and state in {'accepted','failed','pending'} and count(inp) and count(out),'RESULT_RECONCILE')
            reserve=money(reserved);cost=money(estimated);total+=cost
            rec=None;http=None;usage=None;usage_status='UNKNOWN';rec_state='NOT_SETTLED' if state=='pending' else 'MISSING'
            if state=='accepted':
                rec=receipt(service.journal,rid+'.json',fp,row)
                # Accepted rows have both token counts by current gateway invariant.
                usage={'input_tokens':inp,'output_tokens':out};usage_status='KNOWN'
                if rec is not None:
                    b.require(rec.get('usage')==usage,'RESULT_RECONCILE');rec_state='VERIFIED'
            elif state=='failed':
                rec=receipt(service.journal,rid+'.'+str(row)+'.failure.json',fp,row)
                if rec is not None:
                    reply=rec.get('reply')
                    b.require(type(reply)==dict and reply.get('error')=='FAILED_RECONCILE' and reply.get('generation_id')==row,'RESULT_RECONCILE')
                    rec_state='VERIFIED';http=reply.get('http_status')
                    b.require(http is None or type(http) is int and 100<=http<=599,'RESULT_RECONCILE')
                    reported=rec.get('usage')
                    if reported is not None:
                        b.require(type(reported)==dict and set(reported)=={'input_tokens','output_tokens'},'RESULT_RECONCILE')
                        if all(count(reported[k]) for k in reported):
                            b.require(reported=={'input_tokens':inp,'output_tokens':out},'RESULT_RECONCILE')
                            usage=reported;usage_status='KNOWN'
                    if len(rows)==1:correction_interrupted=reply.get('correction_interrupted') is True
                # v1.3 failure receipts did not carry usage. Nonzero stored values
                # are known by finish()'s all-or-nothing token settlement; zero/zero
                # without explicit receipt is ambiguous and is not a measured zero.
                if usage is None and (inp or out):
                    usage={'input_tokens':inp,'output_tokens':out};usage_status='KNOWN'
            if state!='pending' and rec_state!='VERIFIED':missing=True
            if usage is not None:known_i+=usage['input_tokens'];known_o+=usage['output_tokens']
            attempts.append({'sequence':seq,'generation_id':row,'purpose':purpose,'status':state,'receipt_status':rec_state,'usage_status':usage_status,'usage':usage,'reserved_cost_usd':float(reserve),'ledger_estimated_cost_usd':float(cost),'cost_basis':'TOKEN_ESTIMATE' if usage_status=='KNOWN' else 'RESERVATION_OR_UNKNOWN','http_status':http,'failure_code':code if code in FAILURE_CODES else ('UNCLASSIFIED' if code else None)})
        if len(rows)==1 and rows[-1][3]=='failed':
            terminal=receipt(service.journal,rid+'.terminal.json',fp,rows[-1][0])
            if terminal is not None:
                reply=terminal.get('reply')
                b.require(type(reply)==dict and reply.get('correction_blocked') is True and reply.get('credit_disposition')=='RETAIN','RESULT_RECONCILE')
                correction_blocked=True;correction_interrupted=False
        state='PENDING' if rows[-1][3]=='pending' else ('NEEDS_RECONCILIATION' if missing else rows[-1][3].upper())
        return b.result(operation='reconcile',request_id=rid,state=state,fingerprint=fp,attempts=attempts,attempt_count=len(attempts),all_usage_known=all(a['usage_status']=='KNOWN' for a in attempts),known_usage={'input_tokens':known_i,'output_tokens':known_o} if any(a['usage_status']=='KNOWN' for a in attempts) else None,ledger_estimated_cost_usd=float(total),credit_disposition='RETAIN',correction_blocked=correction_blocked,correction_interrupted=correction_interrupted)
