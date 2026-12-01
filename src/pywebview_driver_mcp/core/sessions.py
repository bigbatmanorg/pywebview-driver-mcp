import asyncio, time, os, fnmatch, tempfile, uuid, json, base64, re
from pathlib import Path
from importlib.resources import files
from ..contracts import DriverError, Ready, ReloadConfig, Target
from ..backends.cdp_transport import CDP, discover
from .processes import allocate_port, group_owns_port, environment, drain, terminate
from .evidence import Evidence, redact, safe_url
from .reload import watch, roots

SCRIPT=files('pywebview_driver_mcp.backends').joinpath('snapshot.js').read_text()
NATIVE='Web content only; native dialogs, full desktop/window frame, devices and nested frames are not covered.'

def cleaned(obj):
    if isinstance(obj,str): return redact(obj)
    if isinstance(obj,list): return [cleaned(x) for x in obj]
    if isinstance(obj,dict): return {k:cleaned(v) for k,v in obj.items()}
    return obj

def choose(targets,selector):
    out=[t for t in targets if (not selector.id or t['id']==selector.id) and (not selector.url or fnmatch.fnmatchcase(t.get('url',''),selector.url)) and (not selector.title or fnmatch.fnmatchcase(t.get('title',''),selector.title))]
    if len(out)>1: raise DriverError('AMBIGUOUS_TARGET','Multiple matching pages: '+str([{'id':t['id'],'title':t.get('title'),'url':safe_url(t.get('url',''))} for t in out]),hint='Select exact target id, title or URL')
    return out[0] if out else None

class Session:
    def __init__(self,root,owned,argv,cwd,env,profile_mode,selector,ready,config,port=None,allow_js=False):
        self.id=uuid.uuid4().hex; self.root=root/self.id; self.root.mkdir(mode=0o700)
        self.owned=owned; self.argv=argv; self.cwd=cwd; self.overrides=env; self.profile_mode=profile_mode; self.selector=selector; self.ready=ready; self.config=config; self.port=port; self.allow_js=allow_js
        self.profile=self.root/'profile' if profile_mode=='temporary' else None
        self.generation=0; self.epoch=0; self.state='STARTING'; self.target=None; self.proc=None; self.cdp=None; self.logs=[]; self.lock=asyncio.Lock(); self.evidence=Evidence(self.root/'evidence'); self.refs={}; self.snap=0; self.watcher=None; self.worker=None; self.pending={}; self.paused=False; self.last_reload=None; self.caps={}; self.monitor=None; self.network={}; self.last_error=None;self.process_terminated=False
    def info(self):
        return dict(session_id=self.id,target_id=self.target['id'] if self.target else None,process_generation=self.generation,document_epoch=self.epoch)
    def transition(self,state,reason=''):
        self.state=state;self.evidence.add('lifecycle',state+' '+reason,self.generation)
    def invalidate(self): self.epoch+=1;self.refs.clear()
    def status(self):
        return {**self.info(),'state':self.state,'owned':self.owned,'pid':self.proc.pid if self.proc and self.proc.returncode is None else None,'exit_code':self.proc.returncode if self.proc else None,'port':self.port,'target':self.public_target(self.target) if self.target else None,'isolation':{'temporary':'best_effort','app_specific':'app_specific','none':'none'}[self.profile_mode],'profile':str(self.profile) if self.profile else None,'reload_config':self.config.model_dump(exclude={'safe_expression'}),'paused':self.paused,'pending':list(self.pending)[:100],'last_reload':self.last_reload,'capabilities':self.caps,'last_error':self.last_error,'evidence':str(self.evidence.root),'warning':NATIVE}
    @staticmethod
    def public_target(t):return dict(id=t['id'],title=redact(t.get('title','')),url=safe_url(t.get('url','')),type=t.get('type'))
    def event(self,method,p):
        if method=='Page.frameNavigated' and not p.get('frame',{}).get('parentId'): self.invalidate()
        if method=='Runtime.executionContextsCleared': self.invalidate()
        if method=='Runtime.consoleAPICalled': self.evidence.add('console',' '.join(str(x.get('value',x.get('description',''))) for x in p.get('args',[])),self.generation,p.get('type','info'))
        if method=='Runtime.exceptionThrown':
            d=p.get('exceptionDetails',{}); self.evidence.add('errors',d.get('exception',{}).get('description',d.get('text','exception')),self.generation,'error')
        if method=='Log.entryAdded':
            e=p.get('entry',{}); self.evidence.add('console',e.get('text',''),self.generation,e.get('level','info'))
        if method=='Network.requestWillBeSent':
            if len(self.network)>1000:self.network.clear()
            self.network[p['requestId']]=safe_url(p.get('request',{}).get('url',''))
        if method=='Network.loadingFailed': self.evidence.add('network',f'{self.network.pop(p.get("requestId"),"")} {p.get("errorText","")}',self.generation,'error')
        if method=='Network.responseReceived' and p.get('response',{}).get('status',0)>=400:
            r=p['response'];self.evidence.add('network',f'{r["status"]} {safe_url(r.get("url",""))}',self.generation,'error')
        if method=='Page.javascriptDialogOpening': self.evidence.add('errors','JavaScript dialog open; no automatic dismissal',self.generation,'warning')
    def lost(self):
        if self.state not in ('STOPPING','STOPPED','RESTARTING','FAILED'):
            self.invalidate(); self.transition('DISCONNECTED','CDP connection lost')
    async def close_cdp(self):
        if self.cdp: c=self.cdp;self.cdp=None;await c.close()
    async def connect(self,target,timeout):
        await self.close_cdp(); self.target=target;self.invalidate();self.cdp=await CDP.open(target['webSocketDebuggerUrl'],self.event,self.lost)
        self.caps={}
        for domain in ('Runtime','Page','DOM','Log','Network','Accessibility'):
            try: await self.cdp.call(domain+'.enable',timeout=3);self.caps[domain]=True
            except DriverError: self.caps[domain]=False
        if not self.caps['Runtime'] or not self.caps['Page']:raise DriverError('UNSUPPORTED','Required Runtime/Page CDP domains unavailable')
        await self.wait_ready(timeout)
        self.transition('READY')
    async def wait_ready(self,timeout):
        deadline=time.monotonic()+timeout; last=''
        while time.monotonic()<deadline:
            try:
                expr="document.readyState === 'complete'"+(' && !!window.pywebview?.api' if self.ready.bridge else '')
                if await self.cdp.js(expr,timeout=min(2,max(.1,deadline-time.monotonic()))):
                    if not self.ready.expression or await self.cdp.js(self.ready.expression,timeout=2):return
            except DriverError as e:last=e.code
            if self.proc and self.proc.returncode is not None:raise DriverError('PROCESS_EXITED','Application exited during readiness')
            await asyncio.sleep(.15)
        raise DriverError('TIMEOUT','Document/bridge did not become ready '+last,hint='Check logs, target selector and readiness condition')
    async def find_target(self,timeout):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            if self.proc and self.proc.returncode is not None:raise DriverError('PROCESS_EXITED',f'Application exited ({self.proc.returncode})')
            try:
                if self.owned and not group_owns_port(self.proc.pid,self.port):await asyncio.sleep(.1);continue
                ts=await discover(self.port);t=choose(ts,self.selector)
                if t:
                    # brief settling interval to avoid choosing the first of multiple startup windows
                    await asyncio.sleep(.3);t=choose(await discover(self.port),self.selector)
                    if t and (not self.owned or group_owns_port(self.proc.pid,self.port)):return t
            except (OSError,ValueError):pass
            except DriverError:raise
            except Exception:pass
            await asyncio.sleep(.15)
        raise DriverError('TIMEOUT','No matching debugger page target became available',hint='The app must use the Qt renderer (webview.start(gui="qt") or env PYWEBVIEW_GUI=qt with PySide6 installed in the app environment). Check the target title/url selector and diagnostics stream stderr.')
    async def observe_process(self,proc,generation):
        code=await proc.wait();self.evidence.add('process',f'exit {code}',generation,'error' if code else 'info')
        if self.proc is proc and self.state not in ('STOPPING','STOPPED','RESTARTING','FAILED'):
            self.invalidate();self.transition('FAILED','process exited');self.last_error=f'exit {code}'
    async def start(self,timeout):
        if self.owned:
            self.generation+=1;self.process_terminated=False;self.port=allocate_port();env=environment(self.overrides,self.profile);env['QTWEBENGINE_REMOTE_DEBUGGING']=f'127.0.0.1:{self.port}'
            self.proc=await asyncio.create_subprocess_exec(*self.argv,cwd=self.cwd,env=env,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE,start_new_session=True)
            self.logs=[asyncio.create_task(drain(self.proc.stdout,self.evidence,'stdout',self.generation)),asyncio.create_task(drain(self.proc.stderr,self.evidence,'stderr',self.generation))];self.monitor=asyncio.create_task(self.observe_process(self.proc,self.generation))
        t=await self.find_target(timeout);await self.connect(t,timeout)
    async def stop_process(self):
        await self.close_cdp()
        if self.proc and self.owned and not self.process_terminated:
            await terminate(self.proc);self.process_terminated=True
        if self.logs:
            try:await asyncio.wait_for(asyncio.gather(*self.logs,return_exceptions=True),2)
            except TimeoutError:pass
        if self.monitor:await asyncio.gather(self.monitor,return_exceptions=True)
    async def stop(self):
        if self.state=='STOPPED':return
        for task in (self.watcher,self.worker):
            if task and task is not asyncio.current_task():task.cancel()
        await asyncio.gather(*(t for t in (self.watcher,self.worker) if t and t is not asyncio.current_task()),return_exceptions=True)
        async with self.lock:
            if self.state=='STOPPED':return
            self.transition('STOPPING');await self.stop_process();self.invalidate();self.transition('STOPPED');self.evidence.flush()
    def require(self):
        if self.state!='READY' or not self.cdp:raise DriverError('NOT_READY',f'Session state is {self.state}',hint='Inspect status and diagnostics')
    async def script(self,method,*args):
        self.require(); expr=f'({SCRIPT})[{json.dumps(method)}](...{json.dumps(args,ensure_ascii=True)})';return await self.cdp.js(expr)
    async def ax_snapshot(self,filter,offset,limit):
        """Use AX ordering and accessible names; map to live DOM identities, never click AX-only nodes."""
        ax=await self.cdp.call('Accessibility.getFullAXTree',timeout=5)
        roles={'RootWebArea','generic','none','StaticText','InlineTextBox','LineBreak','paragraph','group','LabelText','text'}
        nodes=[];seen=set()
        for n in ax.get('nodes',[]):
            role=n.get('role',{}).get('value','');name=n.get('name',{}).get('value','');backend=n.get('backendDOMNodeId')
            if n.get('ignored') or role in roles or not backend or backend in seen:continue
            if filter and filter.lower() not in (str(role)+' '+str(name)).lower():continue
            seen.add(backend);nodes.append(n)
        # Scope-specific queries use the DOM fallback. Resolve only the requested page.
        async def convert(n):
            try:
                r=await self.cdp.call('DOM.resolveNode',{'backendNodeId':n['backendDOMNodeId'],'objectGroup':'driver-snapshot'},timeout=3)
                oid=r['object']['objectId']
                d=await self.cdp.call('Runtime.callFunctionOn',{'objectId':oid,'functionDeclaration':f'function(){{return this.nodeType===1 && window===window.top && this.getRootNode()===document ? ({SCRIPT}).describe(this) : null}}','returnByValue':True},timeout=3)
                x=d.get('result',{}).get('value')
                if not x or not x['visible']:return None
                x['role']=n.get('role',{}).get('value',x['role']); x['name']=n.get('name',{}).get('value',x['name']) if not x['secret'] else x['name'];x['ax_node']=n.get('nodeId');x['ax_parent']=n.get('parentId');return x
            except (DriverError,KeyError):return None
        result=[]
        try:
            chosen=nodes[offset:offset+limit]
            for i in range(0,len(chosen),12):result.extend(await asyncio.gather(*(convert(n) for n in chosen[i:i+12])))
        finally:
            try:await self.cdp.call('Runtime.releaseObjectGroup',{'objectGroup':'driver-snapshot'},timeout=2)
            except DriverError:pass
        valid=[x for x in result if x]
        if chosen and not valid:raise DriverError('UNSUPPORTED','AX nodes could not be mapped to DOM')
        return {'nodes':valid,'total':len(nodes),'method':'accessibility','ax_available':True,'warnings':[NATIVE,'AX totals may include unmapped/offscreen nodes; use DOM scope for exact matching.']}
    async def snapshot(self,scope=None,filter=None,offset=0,limit=100):
        self.require();epoch=self.epoch
        result=await self.script('snapshot',scope,filter,offset,limit)
        if result.get('missing'):raise DriverError('NOT_VISIBLE','Scope not found')
        result['method']='dom';result['warnings']=[NATIVE,'DOM accessibility approximation; re-snapshot after navigation.']
        if not scope and self.caps.get('Accessibility'):
            try:
                ax=await self.ax_snapshot(filter,offset,limit)
                if ax['nodes'] or not result['nodes']:result.update(ax)
            except DriverError:result['ax_available']=False
        if epoch!=self.epoch:raise DriverError('RELOAD_INTERRUPTED','Document changed during snapshot')
        self.snap+=1;self.refs.clear()
        for n in result['nodes']:
            ref=f's{self.snap}:d{epoch}:r{n.pop("id")}'; self.refs[ref]=int(ref.split(':r')[-1]);n['ref']=ref
        return cleaned(result)
    async def resolve(self,locator,missing=False):
        self.require();l=locator.model_dump(exclude_none=True)
        if locator.ref:
            if locator.ref not in self.refs:raise DriverError('STALE_REF','Reference expired',hint='Call snapshot again')
            l={'identity':self.refs[locator.ref]}
        nodes=await self.script('find',l)
        if not nodes:
            if locator.ref:raise DriverError('STALE_REF','Referenced element detached',hint='Call snapshot again')
            if missing:return None,None
            raise DriverError('NOT_VISIBLE','No matching top-level element',hint='Nested frames, closed shadow roots and native widgets are unsupported')
        if locator.index is None and len(nodes)!=1:raise DriverError('AMBIGUOUS_LOCATOR',f'{len(nodes)} matching elements; scope or index required')
        i=locator.index or 0
        if i>=len(nodes):raise DriverError('NOT_VISIBLE','Index out of range')
        return {'identity':nodes[i]['id']},nodes[i]
    async def point(self,locator,timeout=5):
        l,n=await self.resolve(locator);end=time.monotonic()+timeout;prev=None;epoch=self.epoch
        while time.monotonic()<end:
            p=await self.script('point',l)
            if epoch!=self.epoch or not p:raise DriverError('STALE_REF','Document or element changed')
            if p['disabled']:raise DriverError('DISABLED','Element disabled')
            if p['visible'] and not p['covered'] and prev==p['rect']:return l,p
            prev=p['rect'];await asyncio.sleep(.1)
        raise DriverError('OCCLUDED' if p['covered'] else 'NOT_VISIBLE','Element not actionable (native modal may be outside CDP)')
    async def do_reload(self,action,timeout=30,paths=None):
        if self.state=='STOPPED':raise DriverError('NOT_READY','Stopped session cannot reload')
        if action=='restart' and not self.owned:raise DriverError('NOT_OWNER','Attached application cannot be restarted')
        started=time.monotonic();self.transition('RESTARTING' if action=='restart' else 'RELOADING');self.invalidate()
        try:
            if action=='restart':await self.stop_process();await self.start(timeout)
            else:
                if not self.cdp:raise DriverError('DISCONNECTED','No page connection')
                before=self.epoch
                try:await self.cdp.call('Page.reload',{'ignoreCache':True})
                except DriverError as e:
                    if e.code!='CDP_ERROR':raise
                    await self.cdp.call('Page.reload');self.evidence.add('reload','Cache bypass unsupported',self.generation,'warning')
                end=time.monotonic()+timeout
                while self.epoch==before and time.monotonic()<end:await asyncio.sleep(.1)
                if self.epoch==before:raise DriverError('TIMEOUT','No document navigation after reload')
                await self.wait_ready(timeout);self.transition('READY')
            self.last_reload=dict(action=action,paths=paths or [],duration_ms=int((time.monotonic()-started)*1000),ok=True,epoch=self.epoch,generation=self.generation)
        except BaseException as e:
            self.transition('FAILED');self.last_error=redact(str(e));self.last_reload=dict(action=action,ok=False,paths=paths or [],error=self.last_error);raise
        finally:self.evidence.add('reload',self.last_reload,self.generation)
    async def consume(self):
        while self.pending and not self.paused:
            try:
                async with self.lock:
                    if self.paused:return
                    if self.config.safe_expression and not await self.cdp.js(self.config.safe_expression):
                        pass
                    else:
                        batch=self.pending.copy();self.pending.clear();await self.do_reload('restart' if 'restart' in batch.values() else 'page',self.config.timeout,list(batch));continue
                await asyncio.sleep(.5)
            except Exception as e:
                self.paused=True;self.evidence.add('reload','Auto reload paused after failure: '+str(e),self.generation,'error');return
    async def configure(self,config=None,operation='set'):
        if operation=='pause':self.paused=True;return
        if operation=='resume':
            self.paused=False
            if self.pending and not (self.worker and not self.worker.done()):self.worker=asyncio.create_task(self.consume())
            return
        if operation=='flush':
            self.paused=False
            if self.pending and not (self.worker and not self.worker.done()):self.worker=asyncio.create_task(self.consume())
            return
        if operation=='status':return
        if config is None:raise DriverError('INVALID_ARGUMENT','Config required')
        if self.state=='STOPPED':raise DriverError('NOT_READY','Stopped session cannot configure reload')
        if not self.owned and config.mode in ('auto','external_hmr'):raise DriverError('NOT_OWNER','Cannot enable backend restart on attached session')
        if config.mode!='off':roots(self.cwd,config)
        if self.watcher:self.watcher.cancel();await asyncio.gather(self.watcher,return_exceptions=True)
        if self.worker and not self.worker.done():self.worker.cancel();await asyncio.gather(self.worker,return_exceptions=True)
        self.config=config;self.pending.clear();self.paused=False
        if config.mode!='off':
            self.watcher=asyncio.create_task(watch(self))
            self.watcher.add_done_callback(self.watch_done)

    def watch_done(self,task):
        if not task.cancelled() and task.exception():
            self.paused=True;self.evidence.add('reload','Watcher failed: '+str(task.exception()),self.generation,'error')

class Manager:
    def __init__(self,allow_js=False,root=None):
        self.root=Path(root or tempfile.mkdtemp(prefix='pywebview-driver-'));self.root.mkdir(mode=0o700,exist_ok=True);self.sessions={};self.allow_js=allow_js
    def get(self,id):
        if id not in self.sessions:raise DriverError('INVALID_ARGUMENT','Unknown session')
        return self.sessions[id]
    async def create(self,owned,argv,cwd,env,profile,selector,ready,config,port,timeout):
        p=Path(cwd)
        if not p.is_absolute() or not p.is_dir() or p.resolve()==Path('/'):raise DriverError('INVALID_ARGUMENT','cwd must be an absolute project directory')
        if owned and (not argv or any(not x or '\0' in x for x in argv)):raise DriverError('INVALID_ARGUMENT','Nonempty argv required')
        if (ready.expression or config.safe_expression) and not self.allow_js:raise DriverError('POLICY_DENIED','Custom JS predicates require --allow-js')
        s=Session(self.root,owned,argv,p.resolve(),env,profile,selector,ready,config,port,self.allow_js);self.sessions[s.id]=s
        try:
            if config.mode!='off':roots(s.cwd,config)
            await s.start(timeout);await s.configure(config);return s
        except BaseException as e:
            s.last_error=redact(str(e));s.transition('FAILED');
            import anyio
            with anyio.CancelScope(shield=True):
                await s.stop_process();s.evidence.flush()
            if isinstance(e,DriverError):e.session_id=s.id
            elif isinstance(e,Exception):
                failure=DriverError('PROCESS_EXITED' if s.proc and s.proc.returncode is not None else 'START_FAILED',redact(str(e)));failure.session_id=s.id;raise failure from e
            raise
    async def close(self):await asyncio.gather(*(s.stop() for s in self.sessions.values()),return_exceptions=True)
