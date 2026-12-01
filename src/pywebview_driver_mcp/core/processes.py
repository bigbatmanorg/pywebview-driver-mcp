import asyncio, os, signal, socket, time
from pathlib import Path
from ..contracts import DriverError

def allocate_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1',0)); return s.getsockname()[1]

def group_owns_port(pid,port):
    """Linux procfs: prove the only IPv4 listener is loopback and belongs to our process group."""
    inodes=set()
    for table in ('tcp','tcp6'):
        for line in Path('/proc/net/'+table).read_text().splitlines()[1:]:
            v=line.split(); addr,p=v[1].split(':')
            if int(p,16)!=port or v[3]!='0A': continue
            if table!='tcp' or addr!='0100007F': raise DriverError('POLICY_DENIED','Debugger listener is not IPv4 loopback-only')
            inodes.add(v[9])
    if not inodes: return False
    owned=set()
    for path in Path('/proc').iterdir():
        if not path.name.isdigit(): continue
        try:
            if os.getpgid(int(path.name))!=pid: continue
            for fd in (path/'fd').iterdir():
                try:
                    dest=os.readlink(fd)
                    if dest.startswith('socket:['): owned.add(dest[8:-1])
                except OSError: pass
        except OSError: pass
    return inodes<=owned

async def drain(reader,evidence,stream,generation):
    buf=b''
    while True:
        chunk=await reader.read(4096)
        if not chunk: break
        buf+=chunk
        while b'\n' in buf or len(buf)>4096:
            idx=buf.find(b'\n'); n=idx+1 if 0<=idx<4096 else 4096
            line=buf[:n].decode(errors='replace'); buf=buf[n:]
            if line.strip(): evidence.add(stream,line.rstrip('\n'),generation,'error' if stream=='stderr' else 'info')
    if buf.strip(): evidence.add(stream,buf.decode(errors='replace'),generation,'error' if stream=='stderr' else 'info')

async def terminate(proc):
    if not proc: return
    try: os.killpg(proc.pid,signal.SIGTERM)
    except ProcessLookupError: pass
    try: await asyncio.wait_for(proc.wait(),3)
    except TimeoutError: pass
    # descendants may outlive leader
    try: os.killpg(proc.pid,signal.SIGKILL)
    except ProcessLookupError: pass
    await asyncio.wait_for(proc.wait(),3)

def environment(overrides, profile=None):
    keep={'PATH','HOME','USER','LOGNAME','SHELL','LANG','LANGUAGE','DISPLAY','WAYLAND_DISPLAY','XDG_RUNTIME_DIR','DBUS_SESSION_BUS_ADDRESS','XAUTHORITY','XDG_CURRENT_DESKTOP','XDG_SESSION_TYPE','TERM','UV_CACHE_DIR','QT_QPA_PLATFORM','LD_LIBRARY_PATH','SSL_CERT_FILE','SYSTEMROOT'}
    env={k:v for k,v in os.environ.items() if k in keep or k.startswith('LC_') or k.startswith('XDG_')}
    for k,v in overrides.items():
        if k.startswith('QTWEBENGINE_') or not k or '=' in k or '\0' in k+v: raise DriverError('POLICY_DENIED','Unsafe or reserved environment override')
        env[k]=v
    if profile:
        for k,sub in [('XDG_CONFIG_HOME','config'),('XDG_DATA_HOME','data'),('XDG_STATE_HOME','state'),('XDG_CACHE_HOME','cache')]:
            p=profile/sub;p.mkdir(mode=0o700,parents=True,exist_ok=True);env[k]=str(p)
    return env
