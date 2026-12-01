import asyncio, json, os, sys, socket
from pathlib import Path
import pytest
from pydantic import ValidationError
from websockets.asyncio.server import serve
from pywebview_driver_mcp.contracts import Locator, ReloadConfig, Target, DriverError, Ready, Condition
from pywebview_driver_mcp.core.sessions import Manager, choose
from pywebview_driver_mcp.core.evidence import Evidence, redact
from pywebview_driver_mcp.core.processes import group_owns_port, environment, terminate
from pywebview_driver_mcp.core.reload import roots, classify
from pywebview_driver_mcp.backends.cdp_transport import CDP, validate_ws
from pywebview_driver_mcp.guides import catalog, export, guide

@pytest.mark.parametrize('bad',[{}, {'css':'#x','text':'x'}, {'name':'x'}, {'css':'#x','index':-1}])
def test_invalid_locator(bad):
    with pytest.raises(ValidationError):Locator(**bad)
@pytest.mark.parametrize('bad',['ws://example.com:9000/devtools/page/1','ws://127.0.0.1:9001/a','ws://user@127.0.0.1:9000/a','wss://127.0.0.1:9000/a'])
def test_ws_policy(bad):
    with pytest.raises(DriverError):validate_ws(bad,9000)
def test_ws_good():assert validate_ws('ws://localhost:9000/a',9000)=='ws://127.0.0.1:9000/a'
def test_targets():
    pages=[dict(id='a',url='http://a',title='One'),dict(id='b',url='http://b',title='Two')]
    with pytest.raises(DriverError,match='Multiple'):choose(pages,Target())
    assert choose(pages,Target(title='Two'))['id']=='b'
    assert choose(pages,Target(title='Unknown')) is None

def test_watch_policy(tmp_path):
    (tmp_path/'src').mkdir();c=ReloadConfig(mode='auto',watch_roots=['src'])
    assert roots(tmp_path,c)==[tmp_path/'src']
    assert classify(tmp_path,tmp_path/'src/x.py',c)==('restart','src/x.py')
    assert classify(tmp_path,tmp_path/'src/x.css',c)==('page','src/x.css')
    assert classify(tmp_path,tmp_path/'src/__pycache__/x.py',c) is None
    assert classify(tmp_path,tmp_path/'profile/config.json',c) is None
    assert classify(tmp_path,tmp_path.parent/'x.py',c) is None
    assert classify(tmp_path,tmp_path/'x.py',ReloadConfig(mode='frontend')) is None
    assert classify(tmp_path,tmp_path/'x.js',ReloadConfig(mode='external_hmr')) is None
    with pytest.raises(DriverError):roots(tmp_path,ReloadConfig(watch_roots=['..']))

def test_evidence(tmp_path):
    e=Evidence(tmp_path/'e',limit=10)
    for i in range(2100):e.add('console',f'api_key=abc{i}')
    r=e.read(limit=3);assert r['dropped']==100 and len(r['events'])==3 and 'abc' not in str(r)
    assert 'foo' not in redact('Bearer foo')
    a=Path(e.save(b'123456','png'));b=Path(e.save(b'abcdef','png'));assert not a.exists() and b.exists() and b.stat().st_mode&0o777==0o600
    e.flush();assert (e.root/'diagnostics.json').exists()

def test_guides(tmp_path):
    assert set(catalog())=={'pywebview-development','pywebview-testing'};assert 'Quickstart' in guide('quickstart')
    paths=export(tmp_path/'skills');assert len(paths)==7 and all(Path(p).is_file() for p in paths)
    with pytest.raises(FileExistsError):export(tmp_path/'skills')
    with pytest.raises(ValueError):guide('../README')

def test_env(tmp_path,monkeypatch):
    monkeypatch.setenv('SOME_SECRET','value');env=environment({},tmp_path/'profile');assert 'SOME_SECRET' not in env and env['XDG_CONFIG_HOME'].endswith('/config')
    with pytest.raises(DriverError):environment({'QTWEBENGINE_REMOTE_DEBUGGING':'0.0.0.0:9000'})

@pytest.mark.asyncio
async def test_cdp_roundtrip():
    events=[];lost=[]
    async def handler(ws):
        async for message in ws:
            r=json.loads(message)
            if r['method']=='hang':continue
            if r['method']=='bad':await ws.send(json.dumps(dict(id=r['id'],error={'code':-32601,'message':'unsupported'})));continue
            await ws.send(json.dumps(dict(method='Console.event',params={'hello':1})))
            await ws.send(json.dumps(dict(id=r['id'],result={'result':{'value':42}})))
    async with serve(handler,'127.0.0.1',0) as server:
        port=server.sockets[0].getsockname()[1];c=await CDP.open(f'ws://127.0.0.1:{port}',lambda m,p:events.append((m,p)),lambda:lost.append(True))
        assert await c.js('42')==42 and events
        with pytest.raises(DriverError) as e:await c.call('bad')
        assert e.value.code=='UNSUPPORTED'
        with pytest.raises(DriverError) as e:await c.call('hang',timeout=.05)
        assert e.value.code=='TIMEOUT' and not c.pending
        await c.close();assert not lost

@pytest.mark.asyncio
async def test_owned_group(tmp_path):
    p=await asyncio.create_subprocess_exec(sys.executable,'-u','-c','import socket,time;s=socket.socket();s.bind(("127.0.0.1",0));s.listen();print(s.getsockname()[1]);time.sleep(60)',stdout=asyncio.subprocess.PIPE,start_new_session=True)
    try:
        port=int(await asyncio.wait_for(p.stdout.readline(),3));assert group_owns_port(p.pid,port);assert not group_owns_port(os.getpid(),port)
    finally:await terminate(p)
    assert p.returncode is not None

@pytest.mark.asyncio
async def test_manager_invalid(tmp_path):
    m=Manager(root=tmp_path/'sessions')
    with pytest.raises(DriverError):await m.create(True,[] ,str(tmp_path),{},'temporary',Target(),Ready(),ReloadConfig(),None,1)
    with pytest.raises(DriverError):await m.create(True,['anything'],str(tmp_path),{},'temporary',Target(),Ready(expression='true'),ReloadConfig(),None,1)
    await m.close()

@pytest.mark.asyncio
async def test_failed_launch_retained(tmp_path):
    m=Manager(root=tmp_path/'sessions')
    with pytest.raises(DriverError):await m.create(True,[sys.executable,'-c','raise SystemExit(7)'],str(tmp_path),{},'temporary',Target(),Ready(),ReloadConfig(),None,2)
    s=next(iter(m.sessions.values()));assert s.state=='FAILED' and s.proc.returncode==7;assert s.evidence.read('process')['events'];await m.close();assert s.state=='STOPPED'

async def eventually(predicate, timeout=8):
    import time
    deadline=time.monotonic()+timeout
    while not predicate():
        if time.monotonic()>deadline:raise AssertionError('condition did not become true')
        await asyncio.sleep(.08)

@pytest.mark.asyncio
async def test_real_watcher_and_sessions_on_protocol_fixture(tmp_path):
    """Real process/HTTP/websocket/watchfiles integration, synthetic renderer only."""
    app=tmp_path/'app';app.mkdir();(app/'style.css').write_text('v1');(app/'main.py').write_text('# v1')
    script=Path(__file__).with_name('fake_debugger.py').resolve();m=Manager(root=tmp_path/'sessions')
    async def launch(config):return await m.create(True,[sys.executable,str(script)],str(app),{},'temporary',Target(title='Fake fixture'),Ready(),config,None,8)
    try:
        a=await launch(ReloadConfig(mode='auto',watch_roots=['.'],debounce_ms=200));b=await launch(ReloadConfig());assert a.proc.pid!=b.proc.pid and a.port!=b.port and a.profile!=b.profile
        attached=await m.create(False,[],str(app),{},'none',Target(title='Fake fixture'),Ready(),ReloadConfig(),b.port,8)
        with pytest.raises(DriverError) as err:await attached.do_reload('restart')
        assert err.value.code=='NOT_OWNER';await attached.stop();assert b.proc.returncode is None
        original_pid=a.proc.pid;original_epoch=a.epoch;original_generation=a.generation
        await asyncio.sleep(.4);(app/'style.css').write_text('v2');await eventually(lambda:a.epoch>original_epoch and a.state=='READY' and a.last_reload is not None)
        assert a.proc.pid==original_pid and a.last_reload['action']=='page'
        await a.configure(operation='pause');(app/'main.py').write_text('# v2');await eventually(lambda:'main.py' in a.pending);assert a.proc.pid==original_pid
        (app/'style.css').write_text('v3');await eventually(lambda:'style.css' in a.pending);await a.configure(operation='resume');await eventually(lambda:a.generation>original_generation and a.state=='READY')
        assert a.proc.pid!=original_pid and a.last_reload['action']=='restart' and len(a.last_reload['paths'])==2
        assert b.generation==1 and b.proc.returncode is None
        await a.stop();assert b.proc.returncode is None
    finally:await m.close()
    assert all(s.state=='STOPPED' for s in m.sessions.values())
