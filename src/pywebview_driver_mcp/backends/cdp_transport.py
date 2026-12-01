import asyncio, json
from urllib.parse import urlsplit
import httpx
from websockets.asyncio.client import connect
from ..contracts import DriverError

def validate_ws(url, port):
    try: p=urlsplit(url); good=p.scheme=='ws' and p.hostname in ('127.0.0.1','localhost','::1') and p.port==port and not p.username and not p.password and not p.fragment
    except (ValueError,TypeError): good=False
    if not good: raise DriverError('POLICY_DENIED','Unexpected debugger WebSocket endpoint')
    # Never resolve an arbitrary hostname; canonical IPv4 endpoint is used for discovery.
    return f'ws://127.0.0.1:{port}{p.path}'+('?' + p.query if p.query else '')

async def discover(port):
    if not 1<=port<=65535: raise DriverError('INVALID_ARGUMENT','Invalid port')
    async with httpx.AsyncClient(trust_env=False,follow_redirects=False,timeout=2) as c:
        r=await c.get(f'http://127.0.0.1:{port}/json')
        if r.is_redirect: raise DriverError('POLICY_DENIED','Debugger redirects forbidden')
        r.raise_for_status(); data=r.json()
        if not isinstance(data,list) or len(data)>200: raise DriverError('INVALID_ARGUMENT','Invalid target listing')
        out=[]
        for x in data:
            if x.get('type')=='page' and x.get('webSocketDebuggerUrl') and x.get('id'):
                x=dict(x); x['webSocketDebuggerUrl']=validate_ws(x['webSocketDebuggerUrl'],port); out.append(x)
        return out

class CDP:
    def __init__(self, ws, event, lost):
        self.ws=ws; self.event=event; self.lost=lost; self.pending={}; self.seq=0; self.closed=False
        self.reader=asyncio.create_task(self.read())
    @classmethod
    async def open(cls,url,event,lost):
        ws=await connect(url,open_timeout=5,max_size=24*1024*1024,proxy=None)
        return cls(ws,event,lost)
    async def read(self):
        try:
            async for raw in self.ws:
                msg=json.loads(raw)
                if 'id' in msg:
                    f=self.pending.get(msg['id'])
                    if f and not f.done(): f.set_result(msg)
                else: self.event(msg.get('method',''),msg.get('params',{}))
        except asyncio.CancelledError: pass
        except Exception: pass
        finally:
            for f in self.pending.values():
                if not f.done(): f.set_exception(DriverError('DISCONNECTED','Debugger disconnected',outcome='unknown'))
            if not self.closed: self.lost()
    async def call(self,method,params=None,timeout=10):
        self.seq+=1; i=self.seq; f=asyncio.get_running_loop().create_future(); self.pending[i]=f
        try:
            await self.ws.send(json.dumps(dict(id=i,method=method,params=params or {})))
            r=await asyncio.wait_for(f,timeout)
            if 'error' in r:
                e=r['error']; raise DriverError('UNSUPPORTED' if e.get('code')==-32601 else 'CDP_ERROR',f'{method}: {e.get("message")}')
            return r.get('result',{})
        except TimeoutError: raise DriverError('TIMEOUT',f'{method} timed out',outcome='unknown') from None
        except DriverError: raise
        except Exception as e: raise DriverError('DISCONNECTED',str(e),outcome='unknown') from None
        finally:
            self.pending.pop(i,None)
            if not f.done(): f.cancel()
    async def js(self,expr,timeout=10):
        r=await self.call('Runtime.evaluate',dict(expression=expr,returnByValue=True,awaitPromise=True),timeout)
        if r.get('exceptionDetails'): raise DriverError('JS_ERROR',r['exceptionDetails'].get('text','JavaScript exception'))
        return r.get('result',{}).get('value')
    async def close(self):
        self.closed=True; self.reader.cancel(); await asyncio.gather(self.reader,return_exceptions=True); await self.ws.close()
