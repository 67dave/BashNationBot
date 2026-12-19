"""Website structured generation candidate; stage uses fake transport only."""
import contextlib, hashlib, json, os, re, tempfile
from pathlib import Path
from decimal import Decimal
import broker as b
import website_contract as w
import editorial_v0113 as editorial
from receipts import Receipts
from transport import TransportError
import reconciliation

VERSION='1.5-question-capacity-stage'
# Request identity is independent of release version; preserve v1.1 namespace.
IDENTITY_VERSION='1.1-parity-stage'
KINDS={'article':'website_article','rewrite':'website_article_rewrite','question':'website_data_question'}
QUESTION_SCHEMA={'type':'object','properties':{'answer':{'type':'string'},'sources':{'type':'array','items':{'type':'string'}}},'required':['answer','sources'],'additionalProperties':False}

def require(ok,code):b.require(ok,code)
def dumps(x):return json.dumps(x,ensure_ascii=False,allow_nan=False)
def digest(x):return hashlib.sha256(b.encode(x).encode()).hexdigest()
def validate(req):
    require(type(req)==dict and set(req)=={'schema_version','operation','request_id','kind','input'},'INVALID_REQUEST')
    require(type(req['schema_version']) is int and req['schema_version']==1 and req['operation']=='generate','INVALID_REQUEST')
    rid=req['request_id'];kind=req['kind'];inp=req['input']
    require(isinstance(rid,str) and b.ID.fullmatch(rid) and isinstance(kind,str) and kind in KINDS,'INVALID_REQUEST')
    require(type(inp)==dict,'INVALID_INPUT')
    fields={'article':{'facts','voice','automatic'},'rewrite':{'facts','source'},'question':{'question','snapshot','source_labels'}}[kind]
    require(set(inp)==fields,'INVALID_INPUT')
    b.bounded_data(inp)
    require(len(dumps(inp).encode())<=(48000 if kind=='question' else 24000),'INPUT_BOUNDS')
    if kind=='question':
        require(isinstance(inp['question'],str) and bool(inp['question'].strip()) and type(inp['snapshot'])==dict,'INVALID_INPUT')
        labels=inp['source_labels'];require(type(labels)==list and all(isinstance(s,str) and 0<len(s)<=200 for s in labels),'INVALID_INPUT')
    else:
        facts=inp['facts'];require(type(facts)==dict,'INVALID_INPUT')
        rows=facts.get('verified_story_facts');require(type(rows)==list and bool(rows),'INVALID_FACTS')
        require(all(type(x)==dict and isinstance(x.get('id'),str) and bool(x['id']) and isinstance(x.get('verified_statement'),str) for x in rows),'INVALID_FACTS')
        require(len({x['id'] for x in rows})==len(rows),'INVALID_FACTS')
        require(len(dumps(facts).encode())<=(10000 if kind=='article' else 14000),'INPUT_BOUNDS')
        if kind=='article':
            require(type(inp['automatic']) is bool and isinstance(inp['voice'],str) and inp['voice'] in editorial.STYLES,'INVALID_INPUT')
        else:
            require(set(facts)=={'verified_story_facts','current_article','requested_rewrite'} and type(inp['source'])==dict,'INVALID_INPUT')
            require(type(facts['current_article'])==dict and set(facts['current_article'])=={'headline','summary','body'} and all(isinstance(v,str) for v in facts['current_article'].values()) and isinstance(facts['requested_rewrite'],str),'INVALID_INPUT')
    return rid,kind,inp

def build_payload(kind,inp,config,models,correction=''):
    model=config['model'];require(models.supported(model),'MODEL_UNAVAILABLE')
    if kind=='article':
        text=w.ARTICLE_INSTRUCTIONS+(w.AUTO_SUFFIX if inp['automatic'] else '')+editorial.instructions(inp['voice'])+correction
    elif kind=='rewrite':text=w.REWRITE_INSTRUCTIONS
    else:text=w.DATA_QUESTION_INSTRUCTIONS+w.QUESTION_SUFFIX
    question=kind=='question'
    schema=QUESTION_SCHEMA if question else w.article_schema()
    # Compact question JSON losslessly; retain every fact and field. Article and
    # rewrite payload formatting stays identical to the accepted baseline.
    payload=b.encode({'question':inp['question'],'verified_snapshot':inp['snapshot']}) if question else dumps({'facts':inp['facts']})
    limit=1400 if question else 1600
    upper=len(dumps([text,payload,{'answer':'string','sources':['string']} if question else schema]).encode())+2048
    cost=Decimal(str(models.estimated_cost(model,upper,limit)))
    maximum=Decimal(str(models.reservation(model)))
    require(cost.is_finite() and maximum.is_finite() and 0<=cost<=maximum and maximum>0,'REQUEST_BUDGET')
    return {'model':model,'instructions':text,'input':payload,'reasoning':models.reasoning(model),'max_output_tokens':limit,'store':False,'text':{'format':{'type':'json_schema','name':'bnsn_data_answer' if question else 'bnsn_article','strict':True,'schema':schema}}}
def checked_output(kind,inp,data):
    require(type(data)==dict,'INVALID_OUTPUT')
    if kind=='question':
        require(set(data)=={'answer','sources'} and isinstance(data['answer'],str) and type(data['sources'])==list and all(isinstance(s,str) for s in data['sources']),'INVALID_OUTPUT')
        answer=data['answer'].strip()
        require(bool(answer) and len(answer)<=5000,'INVALID_OUTPUT')
        # Deliberate safety tightening: numbers in the question itself are not evidence.
        require(not(set(w.numeric_tokens(answer))-set(w.numeric_tokens(dumps(inp['snapshot'])))),'UNSUPPORTED_NUMBERS')
        labels=inp['source_labels']
        sources=[label for label in labels if label in data['sources']] or labels[:1]
        return {'answer':answer,'sources':sources}
    require(set(data)=={'headline','summary','body','fact_ids'} and all(isinstance(data[k],str) and data[k].strip() for k in ('headline','summary','body')) and type(data['fact_ids'])==list and all(isinstance(s,str) for s in data['fact_ids']),'INVALID_OUTPUT')
    facts=inp['facts'];rows=facts['verified_story_facts']
    source=dumps(facts) if kind=='article' else dumps({'source':inp['source'],'article':'\n'.join(facts['current_article'][k] for k in ('headline','summary','body'))})
    headline,summary,body=w.validate_article_output(data,rows,source)
    return {'headline':headline,'summary':summary,'body':body,'fact_ids':data['fact_ids']}
def correction_for(exc):
    if isinstance(exc,w.UnsupportedArticleNumbers):
        return ' Your previous attempt was rejected because it used unsupported numeral(s): '+', '.join(exc.values)+'. Do not use those numerals or introduce any other numbers unless they appear in the verified facts. Avoid adding dates or round numbers.'
    return ' Your previous attempt was rejected by the length check: '+str(exc)+' Rewrite it to satisfy every length limit. Keep the article useful and factual; do not pad it with repetition.'

class Service:
    def __init__(self,ai,models,provider,lock_path,receipt_dir,*,transport=None):
        self.ai=ai;self.models=models;self.provider=provider;self.transport=transport;self.lock_path=Path(lock_path)
        self.journal=Receipts(receipt_dir);self.receipts=self.journal.root
    def rows(self,rid):
        with contextlib.closing(self.ai.connect()) as db:
            db.execute('PRAGMA query_only=ON')
            return db.execute('SELECT id,fingerprint,status,purpose FROM ai_generations WHERE war_id=? ORDER BY id LIMIT 3',('WebsiteGatewayV11:'+rid,)).fetchall()
    def store(self,rid,fp,row_id,out,usage,version,provider_id):
        v={'fingerprint':fp,'generation_id':row_id,'output':out,'usage':{'input_tokens':usage[0],'output_tokens':usage[1]},'prompt_version':version,'provider_response_id':provider_id}
        require(len(b.encode(v).encode())<=b.MAX_RESPONSE-1024,'OUTPUT_BOUNDS')
        return self.journal.put(rid+'.json',v)
    def terminal(self,rid,fp,row,reply):
        return self.journal.put(rid+'.terminal.json',{'fingerprint':fp,'generation_id':row,'reply':reply})
    def replay(self,rid,fp,rows):
        require(len(rows)<=2 and all(r[1]==fp for r in rows),'IDEMPOTENCY_CONFLICT')
        row=rows[-1]
        if row[2]=='pending':return b.error('PENDING_RECONCILE',generation_id=row[0])
        if row[2]=='failed':
            # Correction refusal is recorded only after the first failure is settled.
            for name in (rid+'.terminal.json',rid+'.'+str(row[0])+'.failure.json'):
                try:receipt=self.journal.read(name)
                except FileNotFoundError:continue
                require(receipt['fingerprint']==fp and receipt['generation_id']==row[0],'RESULT_RECONCILE')
                return {**receipt['reply'],'replayed':True}
            return b.error('FAILED_RECONCILE',generation_id=row[0],replayed=True)
        require(row[2]=='accepted','RESULT_RECONCILE')
        try:
            receipt=self.journal.read(rid+'.json')
            require(receipt['fingerprint']==fp and receipt['generation_id']==row[0],'RESULT_RECONCILE')
            return b.result(**receipt,replayed=True,attempts=len(rows))
        except (OSError,ValueError,KeyError):return b.error('RESULT_RECONCILE',generation_id=row[0])
    def generate(self,req):
        rid,kind,inp=validate(req);fp=digest([IDENTITY_VERSION,kind,inp])
        with b.lock(self.lock_path):
            rows=self.rows(rid)
            if rows:return self.replay(rid,fp,rows)
            self.journal.capacity()
            correction='';previous_row=None
            for attempt in range(2 if kind=='article' else 1):
                cfg=self.ai.settings()
                require(bool(cfg.get('key')),'PROVIDER_UNAVAILABLE')
                payload=build_payload(kind,inp,cfg,self.models,correction)
                require(cfg['key'] not in dumps(payload),'SENSITIVE_INPUT_REJECTED')
                version=('bnsn-data-assistant:sha256:' if kind=='question' else 'bnsn-article-instructions:sha256:')+hashlib.sha256(payload['instructions'].encode()).hexdigest()
                try:row=self.ai.reserve('WebsiteGatewayV11:'+rid,fp,KINDS[kind] if not attempt else 'website_article_validation_retry',{'gateway_contract':VERSION,'request_id':rid,'input_sha256':fp,'attempt':attempt+1},cfg)
                except ValueError:
                    reply=b.error('CORE_POLICY_BLOCKED',attempts=attempt)
                    if previous_row is not None:
                        reply.update(generation_id=previous_row,credit_disposition='RETAIN',correction_blocked=True)
                        try:self.terminal(rid,fp,previous_row,reply)
                        except Exception:return b.error('FAILED_RECONCILE',generation_id=previous_row)
                    else:reply.update(credit_disposition='NO_RESERVATION')
                    return reply
                usage=(None,None);pid=None;correction='';status=0;data=None
                try:
                    status,data=self.transport(payload,cfg['key']) if self.transport is not None else self.provider(payload)
                    require(type(status)==int and 100<=status<=599,'INVALID_PROVIDER_RESPONSE')
                    usage=tuple(x if type(x) is int and 0<=x<=10**7 else None for x in w._provider_usage(data))
                    pid=w._safe_response_id(data.get('id') if isinstance(data,dict) else None)
                    if pid and cfg['key'] in pid:pid=None
                    require(status==200,'HTTP_ERROR')
                    require(type(data)==dict and data.get('status')=='completed','INCOMPLETE')
                    require(all(type(x) is int and 0<=x<=10**7 for x in usage),'USAGE_UNAVAILABLE')
                    text=''.join(p['text'] for i in data['output'] for p in i.get('content',[]) if p.get('type')=='output_text')
                    require(len(text.encode())<=b.MAX_RESPONSE,'OUTPUT_BOUNDS')
                    require(cfg['key'] not in text,'SENSITIVE_OUTPUT_REJECTED')
                    out=checked_output(kind,inp,b.decode(text))
                    require(cfg['key'] not in dumps(out),'SENSITIVE_OUTPUT_REJECTED')
                except Exception as exc:
                    if isinstance(exc,w.ArticleCorrectionNeeded) and attempt==0 and kind=='article':correction=correction_for(exc)
                    code=str(exc) if isinstance(exc,b.Fault) else ('VALIDATION_FAILED' if isinstance(exc,w.ArticleCorrectionNeeded) else 'GENERATION_FAILED')
                    # All codes above are fixed internal enums; never retain transport/provider messages.
                    detail=w._provider_error_detail(status,data if type(data)==dict else {}) if code=='HTTP_ERROR' else 'Core generation failed; no automatic transport retry.'
                    reply=b.error('FAILED_RECONCILE',generation_id=row,http_status=status if code=='HTTP_ERROR' else None,failure_code=code,attempts=attempt+1,credit_disposition='RETAIN',correction_interrupted=bool(correction))
                    # Preserve even 401 and 429 on replay; persist before settlement.
                    try:
                        self.journal.put(rid+'.'+str(row)+'.failure.json',{'fingerprint':fp,'generation_id':row,'reply':reply,'usage':{'input_tokens':usage[0],'output_tokens':usage[1]}})
                        done=self.ai.finish(row,'failed',input_tokens=usage[0],output_tokens=usage[1],provider_response_id=pid,prompt_version=version,failure_stage='editorial_validation' if correction else 'generation',failure_code=code,failure_detail=detail)
                    except Exception:return b.error('PENDING_RECONCILE',generation_id=row)
                    if not done:return b.error('PENDING_RECONCILE',generation_id=row)
                    if correction:previous_row=row;continue
                    return reply
                try:receipt=self.store(rid,fp,row,out,usage,version,pid)
                except Exception:return b.error('PENDING_RECONCILE',generation_id=row)
                try:done=self.ai.finish(row,'accepted',out.get('headline','BNSN Admin data question'),out.get('body',out.get('answer')),usage[0],usage[1],provider_response_id=pid,prompt_version=version)
                except Exception:return b.error('PENDING_RECONCILE',generation_id=row)
                if not done:return b.error('PENDING_RECONCILE',generation_id=row)
                return b.result(**receipt,replayed=False,attempts=attempt+1)
    def dispatch(self,req):
        try:
            if isinstance(req,dict) and req.get('operation')=='reconcile':return reconciliation.query(self,req)
            return self.generate(req)
        except b.Fault as e:return b.error(str(e))
        except Exception:return b.error('BACKEND_UNAVAILABLE')
