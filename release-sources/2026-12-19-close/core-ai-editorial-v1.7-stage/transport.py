"""Bounded Core-owned HTTPS adapter. No endpoint override, redirect or retries.

No production entrypoint is shipped. A live factory requires explicit activation;
the stage uses injected fake connections exclusively.
"""
import contextlib, http.client, json, signal, ssl, threading, time
import broker as b

HOST='api.openai.com'
PATH='/v1/responses'
TIMEOUT=45
MAX_BODY=512*1024
MAX_REQUEST=64*1024
class TransportError(b.Fault):pass

@contextlib.contextmanager
def deadline(seconds):
    # A dedicated process must run this on its main thread, with no other timer.
    # Systemd runtime limit will additionally enforce the whole worker deadline.
    if threading.current_thread() is not threading.main_thread() or signal.getitimer(signal.ITIMER_REAL)!=(0.0,0.0):
        raise TransportError('TRANSPORT_DEADLINE_UNAVAILABLE')
    previous=signal.getsignal(signal.SIGALRM)
    def expired(*_):raise TransportError('PROVIDER_TIMEOUT')
    signal.signal(signal.SIGALRM,expired)
    try:
        signal.setitimer(signal.ITIMER_REAL,seconds)
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL,0)
        signal.signal(signal.SIGALRM,previous)

class Transport:
    def __init__(self,*,allow_network=False,connection_factory=None):
        self.factory=connection_factory
        self.enabled=allow_network is True
        if connection_factory is None and not self.enabled:
            raise TransportError('NETWORK_NOT_AUTHORIZED')
    def __call__(self,payload,key):
        # Only the Core service constructs payload and obtains key from Core config.
        if not isinstance(key,str) or not key.strip() or len(key)>4096 or any(ord(c)<33 or ord(c)>126 for c in key):
            raise TransportError('PROVIDER_CREDENTIAL_INVALID')
        try:raw=json.dumps(payload,ensure_ascii=False,allow_nan=False).encode()
        except (TypeError,ValueError,RecursionError):raise TransportError('PROVIDER_REQUEST_INVALID') from None
        if len(raw)>MAX_REQUEST:raise TransportError('PROVIDER_REQUEST_TOO_LARGE')
        conn=None
        try:
            with deadline(TIMEOUT):
                factory=self.factory or http.client.HTTPSConnection
                # Default SSL context validates certificates and the fixed hostname.
                conn=factory(HOST,443,timeout=TIMEOUT,context=ssl.create_default_context())
                conn.request('POST',PATH,body=raw,headers={'Authorization':'Bearer '+key,'Content-Type':'application/json','Accept':'application/json','Accept-Encoding':'identity','Connection':'close'})
                response=conn.getresponse()
                status=response.status
                if type(status) is not int or not 100<=status<=599:raise TransportError('INVALID_PROVIDER_RESPONSE')
                # Never follow redirects or send credentials to Location.
                if 300<=status<400:return status,{}
                encoding=response.getheader('Content-Encoding','identity')
                if encoding.lower()!='identity':raise TransportError('PROVIDER_RESPONSE_ENCODING')
                length=response.getheader('Content-Length')
                if length is not None:
                    if not length.isdecimal() or len(length)>10:raise TransportError('INVALID_PROVIDER_RESPONSE')
                    if int(length)>MAX_BODY:raise TransportError('PROVIDER_RESPONSE_TOO_LARGE')
                data=bytearray()
                while True:
                    chunk=response.read(min(16384,MAX_BODY+1-len(data)))
                    if not chunk:break
                    data.extend(chunk)
                    if len(data)>MAX_BODY:raise TransportError('PROVIDER_RESPONSE_TOO_LARGE')
                if length is not None and len(data)!=int(length):raise TransportError('INVALID_PROVIDER_RESPONSE')
                try:decoded=b.decode(data.decode('utf-8'))
                except (ValueError,UnicodeError,RecursionError):
                    if status!=200:return status,{}
                    raise TransportError('INVALID_PROVIDER_RESPONSE') from None
                if type(decoded) is not dict:
                    if status!=200:return status,{}
                    raise TransportError('INVALID_PROVIDER_RESPONSE')
                return status,decoded
        except TransportError:raise
        except TimeoutError:raise TransportError('PROVIDER_TIMEOUT') from None
        except (OSError,http.client.HTTPException,ValueError,OverflowError):raise TransportError('PROVIDER_TRANSPORT_FAILURE') from None
        finally:
            if conn is not None:
                try:conn.close()
                except Exception:pass
