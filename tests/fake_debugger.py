"""Protocol fixture ONLY. Does not represent a Qt GUI or user input evidence."""
import asyncio, json, os, signal
from pathlib import Path
from websockets.asyncio.server import serve
from websockets.http11 import Response
from websockets.datastructures import Headers

async def main():
    port=int(os.environ['QTWEBENGINE_REMOTE_DEBUGGING'].split(':')[-1]);done=asyncio.Event()
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM,done.set)
    pages=[dict(id='app',type='page',title='Fake fixture',url='http://127.0.0.1/app',webSocketDebuggerUrl=f'ws://127.0.0.1:{port}/devtools/page/app')]
    async def http(conn,request):
        if request.path=='/json':
            body=json.dumps(pages).encode();return Response(200,'OK',Headers([('Content-Type','application/json'),('Content-Length',str(len(body))),('Connection','close')]),body)
    async def ws_handler(ws):
        async for message in ws:
            r=json.loads(message);m=r['method'];params=r.get('params',{});result={}
            if m=='Runtime.evaluate':result={'result':{'type':'boolean','value':True}}
            if m=='Page.reload':
                await ws.send(json.dumps(dict(method='Runtime.executionContextsCleared',params={})))
                await ws.send(json.dumps(dict(method='Page.frameNavigated',params={'frame':{'id':'root'}})))
            await ws.send(json.dumps(dict(id=r['id'],result=result)))
    async with serve(ws_handler,'127.0.0.1',port,process_request=http):
        print('fake debugger ready',flush=True);await done.wait()
asyncio.run(main())
