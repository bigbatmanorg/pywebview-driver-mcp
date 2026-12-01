import asyncio,time
from ..contracts import DriverError
from .evidence import redact,safe_url

async def observe(s,c):
    k=c.kind;e=c.expected
    if k=='ready':return s.state=='READY',s.state
    if k in ('generation','epoch'):
        n=s.generation if k=='generation' else s.epoch
        if not isinstance(e,int) or isinstance(e,bool):raise DriverError('INVALID_ARGUMENT','Expected integer generation/epoch')
        return s.state=='READY' and n>=e,n
    s.require()
    if k=='url':
        url=await s.cdp.js('location.href'); return (url==e if c.exact else str(e) in url),safe_url(url)
    if not c.locator:raise DriverError('INVALID_ARGUMENT','Locator required')
    if k=='count':
        if c.locator.ref:_,n=await s.resolve(c.locator,missing=True);v=int(n is not None)
        else:v=await s.script('count',c.locator.model_dump(exclude_none=True))
        return v==e,v
    _,n=await s.resolve(c.locator,missing=True)
    if k=='hidden':return not n or not n['visible'],not n or not n['visible']
    if k=='visible':return bool(n and n['visible']),bool(n and n['visible'])
    if not n:return False,None
    if k=='value' and n['secret']:raise DriverError('POLICY_DENIED','Secret value assertions unsupported; fill verifies without exposing values')
    v=not n['disabled'] if k=='enabled' else n[k]
    if k in ('enabled','checked') and e is None:e=True
    passed=v==e if c.exact or not isinstance(v,str) else str(e) in v
    return passed,redact(v) if isinstance(v,str) else v

async def wait(s,c,timeout=10,assertion=False):
    end=time.monotonic()+timeout;v=None
    while True:
        async with s.lock:
            try:ok,v=await observe(s,c)
            except DriverError as ex:
                if ex.code not in ('NOT_READY','NOT_VISIBLE'):raise
                if s.state in ('FAILED','STOPPED','DISCONNECTED'):raise DriverError('NOT_READY',f'Session state is {s.state}; see diagnostics')
                ok=False;v=ex.code
        if ok:return {'passed':True,'observed':v,'kind':c.kind}
        if time.monotonic()>=end:raise DriverError('ASSERTION_FAILED' if assertion else 'TIMEOUT',f'{c.kind}: observed {v!r}; expected condition not met',retryable=True)
        await asyncio.sleep(.15)
