import fnmatch, asyncio
from pathlib import Path
from watchfiles import awatch
from ..contracts import DriverError

EXCLUDED={'.git','.venv','venv','__pycache__','node_modules','.evidence','dist','build','.pytest_cache','.mypy_cache','logs','profile','profiles'}
def roots(cwd,config):
    result=[]
    for item in config.watch_roots:
        p=(cwd/item).resolve()
        if not p.is_relative_to(cwd) or not p.is_dir(): raise DriverError('INVALID_ARGUMENT','Watch root must be a directory inside cwd')
        result.append(p)
    return result

def classify(cwd, path, config, excluded=()):
    p=Path(path).resolve()
    if not p.is_relative_to(cwd) or any(p.is_relative_to(x) for x in excluded): return None
    rel=p.relative_to(cwd); s=rel.as_posix()
    if any(x in EXCLUDED for x in rel.parts) or p.suffix in ('.log','.pyc','.swp','.tmp'): return None
    def matches(globs): return any(fnmatch.fnmatch(s,g) or fnmatch.fnmatch(s,g.removeprefix('**/')) or fnmatch.fnmatch(p.name,g) for g in globs)
    if matches(config.exclude_globs): return None
    if config.mode in ('auto','external_hmr') and matches(config.restart_globs): return ('restart',s)
    if config.mode in ('auto','frontend') and matches(config.frontend_globs): return ('page',s)
    return None

async def watch(session):
    cfg=session.config; paths=roots(session.cwd,cfg)
    async for batch in awatch(*paths,debounce=cfg.debounce_ms,step=min(100,cfg.debounce_ms),watch_filter=None):
        for _,path in batch:
            found=classify(session.cwd,path,cfg,(session.root,))
            if found: session.pending[found[1]]=found[0]
        if session.pending and not session.paused and not (session.worker and not session.worker.done()):
            session.worker=asyncio.create_task(session.consume())
