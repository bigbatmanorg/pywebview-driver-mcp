"""Real Qt via MCP stdio; never mocks the Python bridge or input."""
import os, sys, shutil, json, asyncio
from pathlib import Path
import pytest
pytestmark=pytest.mark.gui

async def launch_or_explain(c, args):
    """Launch through MCP; on failure, fail with the application's own stderr instead of a bare error."""
    r = await c.call_tool('launch', args)
    if r.is_error:
        sid = r.structured_content.get('session_id')
        logs = (await c.call_tool('diagnostics', {'session_id': sid, 'limit': 200})).structured_content if sid else None
        events = [f"{e['stream']}: {e['message']}" for e in (logs or {}).get('result', {}).get('events', [])]
        raise AssertionError('launch failed: %s\n%s' % (r.structured_content['error'], '\n'.join(events)))
    return r

@pytest.mark.asyncio
async def test_live_development(tmp_path):
    from mcp import Client, StdioServerParameters
    import webview  # mandatory GUI dependency for this test
    root=Path(__file__).resolve().parents[1];app=tmp_path/'app';shutil.copytree(root/'examples/vanilla',app)
    async with Client(StdioServerParameters(command=sys.executable,args=['-m','pywebview_driver_mcp'],env=dict(os.environ))) as c:
        async def call(name,**args):
            r=await c.call_tool(name,args);d=r.structured_content
            assert not r.is_error and d['ok'],d
            return d
        async def error(name,code,**args):
            r=await c.call_tool(name,args);assert r.is_error and r.structured_content['error']['code']==code,r
        a=(await launch_or_explain(c,dict(argv=[sys.executable,str(app/'main.py')],cwd=str(app),target={'title':'Driver Fixture'},reload_config={'mode':'auto','watch_roots':['.']},timeout=30))).structured_content
        sid=a['session_id'];pid=a['result']['pid'];profile=Path(a['result']['profile']);gen=a['process_generation']
        async def use(name,**args):return await call(name,session_id=sid,**args)
        async def click(css):return await use('click',locator={'css':css})
        async def check(kind,css,expected=None):return await use('assert_ui',condition={'kind':kind,'locator':{'css':css},'expected':expected},timeout=15)
        snap=await use('snapshot');assert any(n['name']=='Increment' for n in snap['result']['nodes']);ref=next(n['ref'] for n in snap['result']['nodes'] if n['name']=='Increment')
        await use('fill',locator={'css':'#name'},text='Žluťoučký kůň');await check('value','#name','Žluťoučký kůň')
        await click('#check');await check('checked','#check',True)
        await use('interact',request={'action':'select','locator':{'css':'#choice'},'text':'two'});await check('value','#choice','two')
        await click('#increment');await check('text','#count','1');assert json.loads((profile/'data/driver-example-counter.json').read_text())==1
        await error('click','DISABLED',session_id=sid,locator={'css':'#disabled'})
        await error('click','AMBIGUOUS_LOCATOR',session_id=sid,locator={'role':'button','name':'Duplicate'})
        await click('#open');await error('click','OCCLUDED',session_id=sid,locator={'css':'#increment'},timeout=1);await click('#close')
        await click('#slow');await check('text','#slow-result','Done')
        await click('#error');await click('#network');await asyncio.sleep(.5);assert (await use('diagnostics',stream='errors'))['result']['events']
        shot=await use('screenshot');assert Path(shot['result']['path']).read_bytes().startswith(b'\x89PNG')
        old=(await use('status'))['document_epoch'];html=app/'index.html';html.write_text(html.read_text().replace('Driver fixture','Updated fixture'))
        await use('wait',condition={'kind':'epoch','expected':old+1},timeout=30);await check('text','h1','Updated fixture');assert (await use('status'))['result']['pid']==pid
        await error('click','STALE_REF',session_id=sid,locator={'ref':ref})
        main=app/'main.py';main.write_text(main.read_text().replace('backend-v1','backend-v2'))
        await use('wait',condition={'kind':'generation','expected':gen+1},timeout=45);await check('text','#version','backend-v2');await check('text','#count','1');assert (await use('status'))['result']['pid']!=pid
        await use('stop')

@pytest.mark.asyncio
async def test_real_multiwindow_and_external_attach(tmp_path):
    from pywebview_driver_mcp.core.sessions import Manager
    from pywebview_driver_mcp.contracts import Target, Ready, ReloadConfig, DriverError
    from pywebview_driver_mcp.core.interaction import click
    import webview
    app=Path(__file__).resolve().parents[1]/'examples/multiwindow';m=Manager(root=tmp_path/'sessions')
    try:
        try:a=await m.create(True,[sys.executable,str(app/'main.py')],str(app),{},'temporary',Target(title='First fixture'),Ready(bridge=False),ReloadConfig(),None,30)
        except DriverError as e:
            raise AssertionError('launch failed: %s\n%s'%(e,'\n'.join(x['message'] for s in m.sessions.values() for x in s.evidence.read(limit=200)['events']))) from e
        from pywebview_driver_mcp.backends.cdp_transport import discover
        ts=await discover(a.port);assert {t['title'] for t in ts}>={'First fixture','Second fixture'}
        b=await m.create(False,[],str(app),{},'none',Target(title='Second fixture'),Ready(bridge=False),ReloadConfig(),a.port,20)
        assert b.target['id']!=a.target['id']
        snap=await b.snapshot();assert any(n['name']=='Second' for n in snap['nodes'])
        with pytest.raises(DriverError) as err:await b.do_reload('restart')
        assert err.value.code=='NOT_OWNER';await b.stop();assert a.proc.returncode is None
    finally:await m.close()

@pytest.mark.asyncio
async def test_input_recovery_and_cleanup(tmp_path):
    """Regression: keyboard focus must not click; crash, restart, stop and stdio EOF must be handled."""
    from mcp import Client, StdioServerParameters
    import webview
    root = Path(__file__).resolve().parents[1]
    app = tmp_path / 'app'
    shutil.copytree(root / 'examples/vanilla', app)
    launch_args = dict(argv=[sys.executable, str(app / 'main.py')], cwd=str(app), target={'title': 'Driver Fixture'}, timeout=30)
    async with Client(StdioServerParameters(command=sys.executable, args=['-m', 'pywebview_driver_mcp'], env=dict(os.environ))) as c:
        started = await launch_or_explain(c, launch_args)
        sid = started.structured_content['session_id']
        counter = Path(started.structured_content['result']['profile']) / 'data/driver-example-counter.json'

        async def use(name, **args):
            r = await c.call_tool(name, {'session_id': sid, **args})
            assert not r.is_error, r
            return r

        async def error(name, code, **args):
            r = await c.call_tool(name, {'session_id': sid, **args})
            assert r.is_error and r.structured_content['error']['code'] == code, r
            return r.structured_content['error']

        async def expect(kind, css, expected=None):
            await use('assert_ui', condition={'kind': kind, 'locator': {'css': css}, 'expected': expected})

        # press with a locator focuses without clicking: Enter activates the button exactly once.
        await use('press', key='Enter', locator={'css': '#increment'})
        await expect('text', '#count', '1')
        assert json.loads(counter.read_text()) == 1
        # role, text and ref locators reach the same real control.
        snap = (await use('snapshot')).structured_content['result']
        ref = next(n['ref'] for n in snap['nodes'] if n['name'] == 'Increment')
        for locator in ({'ref': ref}, {'role': 'button', 'name': 'Increment'}, {'text': 'Increment'}):
            await use('click', locator=locator)
        await expect('text', '#count', '4')
        assert json.loads(counter.read_text()) == 4
        # fill replaces existing text; type appends at the caret; Backspace removes the last character.
        await use('fill', locator={'css': '#name'}, text='first value')
        await use('fill', locator={'css': '#name'}, text='日本 ✓')
        await use('interact', request={'action': 'type', 'locator': {'css': '#name'}, 'text': '!?'})
        await expect('value', '#name', '日本 ✓!?')
        await use('press', key='Backspace', locator={'css': '#name'})
        await expect('value', '#name', '日本 ✓!')
        await use('press', key='Control+a')
        await use('press', key='Shift+a')
        await expect('value', '#name', 'A')
        await use('press', key='F6')
        await error('press', 'INVALID_ARGUMENT', key='NoSuchKey')
        # keyboard input cannot reach a control covered by a modal.
        await use('click', locator={'css': '#open'})
        await error('press', 'OCCLUDED', key='Enter', locator={'css': '#increment'})
        await use('press', key='Escape')
        await expect('hidden', '#modal')
        await expect('text', '#count', '4')
        # secrets are verified but never echoed.
        await use('fill', locator={'role': 'textbox', 'name': 'Password'}, text='hunter2-secret')
        inspected = await use('inspect', locator={'css': '#secret'})
        assert 'hunter2' not in json.dumps(inspected.structured_content)
        await error('assert_ui', 'POLICY_DENIED', condition={'kind': 'value', 'locator': {'css': '#secret'}, 'expected': 'hunter2-secret'})
        await error('assert_ui', 'ASSERTION_FAILED', condition={'kind': 'text', 'locator': {'css': '#count'}, 'expected': '999'}, timeout=1)
        await error('evaluate_js', 'POLICY_DENIED', expression='1+1')
        # scroll, hover and element screenshots; the image is MCP image content.
        await use('click', locator={'css': '#bottom'})
        await use('interact', request={'action': 'scroll', 'dy': -2000})
        await use('interact', request={'action': 'hover', 'locator': {'css': '#open'}})
        shot = await use('screenshot', locator={'css': '#increment'})
        assert [b.type for b in shot.content] == ['text', 'image']
        stderr = (await use('diagnostics', stream='stderr')).structured_content['result']['events']
        assert all(e['message'].strip() for e in stderr)
        # crash: structured failure, diagnostics retained, explicit restart recovers with the same profile.
        pid = (await use('status')).structured_content['result']['pid']
        os.kill(pid, 9)
        for _ in range(50):
            status = (await use('status')).structured_content['result']
            if status['state'] == 'FAILED':
                break
            await asyncio.sleep(.1)
        assert status['state'] == 'FAILED' and status['exit_code'] == -9 and status['pid'] is None
        await error('snapshot', 'NOT_READY')
        await error('click', 'NOT_READY', locator={'css': '#increment'})
        assert json.loads(counter.read_text()) == 4
        assert any('exit -9' in e['message'] for e in (await use('diagnostics', stream='process')).structured_content['result']['events'])
        restarted = (await use('reload', action='restart')).structured_content
        assert restarted['result']['state'] == 'READY' and restarted['result']['pid'] not in (None, pid)
        await error('click', 'STALE_REF', locator={'ref': ref})
        await expect('text', '#count', '4')
        # stop is idempotent and removes the owned process.
        pid = restarted['result']['pid']
        await use('stop')
        assert (await use('stop')).structured_content['result']['state'] == 'STOPPED'
        assert not os.path.exists(f'/proc/{pid}')
        # a session left running is cleaned up when the client disconnects.
        second = await c.call_tool('launch', launch_args)
        orphan = second.structured_content['result']['pid']
        assert os.path.exists(f'/proc/{orphan}')
    for _ in range(100):
        if not os.path.exists(f'/proc/{orphan}'):
            break
        await asyncio.sleep(.1)
    assert not os.path.exists(f'/proc/{orphan}')
