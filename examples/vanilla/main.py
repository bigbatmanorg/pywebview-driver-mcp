import os, json
from pathlib import Path
import webview
class API:
    def increment(self):
        path=Path(os.environ['XDG_DATA_HOME'])/'driver-example-counter.json';path.parent.mkdir(parents=True,exist_ok=True)
        n=json.loads(path.read_text()) if path.exists() else 0;n+=1;path.write_text(json.dumps(n));return n
    def version(self):return 'backend-v1'
    def persisted(self):
        p=Path(os.environ['XDG_DATA_HOME'])/'driver-example-counter.json';return json.loads(p.read_text()) if p.exists() else 0
if __name__=='__main__':
    print('fixture starting',flush=True)
    webview.create_window('Driver Fixture',str(Path(__file__).with_name('index.html')),js_api=API(),width=900,height=700)
    webview.start(gui='qt',http_server=True)
