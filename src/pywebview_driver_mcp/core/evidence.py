import re, time, os, json
from collections import deque
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

SECRET = re.compile(r'(?i)(bearer\s+|(?:api[_-]?key|password|token|secret|authorization)[\s"\']*[:=][\s"\']*)([^\s"\',;]+)')
def redact(s):
    return SECRET.sub(r'\1[REDACTED]', str(s))[:4000]
def safe_url(s):
    try:
        p=urlsplit(s); return urlunsplit((p.scheme,p.hostname or '',p.path,'',''))[:1000]
    except ValueError: return '[invalid URL]'

class Evidence:
    def __init__(self, root: Path, limit=100*1024*1024):
        self.root=root; root.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.events=deque(maxlen=2000); self.cursor=0; self.limit=limit
    def add(self, stream, message, generation=0, severity='info'):
        self.cursor+=1
        self.events.append(dict(cursor=self.cursor,time=time.time(),stream=stream,severity=severity,generation=generation,message=redact(message)))
    def read(self, stream='all', cursor=0, severity=None, limit=100):
        events=[x for x in self.events if x['cursor']>cursor and (stream=='all' or x['stream']==stream) and (severity is None or x['severity']==severity)]
        selected=events[:limit]
        return dict(events=selected,next_cursor=selected[-1]['cursor'] if len(events)>limit else self.cursor,dropped=max(0,(self.events[0]['cursor'] if self.events else self.cursor+1)-cursor-1))
    def save(self,data,suffix):
        import uuid
        if len(data)>self.limit: raise ValueError('Artifact exceeds evidence cap')
        files=sorted(self.root.glob('artifact-*'),key=lambda p:p.stat().st_mtime)
        size=sum(p.stat().st_size for p in files)
        for p in files:
            if size+len(data)<=self.limit: break
            size-=p.stat().st_size; p.unlink()
        p=self.root/f'artifact-{uuid.uuid4().hex}.{suffix}'
        fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'wb') as f: f.write(data)
        return str(p)
    def flush(self):
        p=self.root/'diagnostics.json'; fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
        with os.fdopen(fd,'w') as f: json.dump(list(self.events),f)
