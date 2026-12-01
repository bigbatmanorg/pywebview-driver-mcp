from importlib.resources import files
from pathlib import Path
ROOT=files('pywebview_driver_mcp').joinpath('guidance')
TOPICS=('quickstart','development','testing','reload','troubleshooting','native_limits')

def guide(topic):
    if topic not in TOPICS:raise ValueError('Unknown guide')
    # development/testing guides are the packaged skills themselves: one canonical source.
    if topic in ('development','testing'):return ROOT.joinpath('skills',f'pywebview-{topic}','SKILL.md').read_text(encoding='utf8')
    return ROOT.joinpath(topic+'.md').read_text(encoding='utf8')

def catalog():
    out={}
    for skill in ROOT.joinpath('skills').iterdir():
        if not skill.is_dir():continue
        entries={}
        def collect(d,prefix=''):
            for f in d.iterdir():
                name=prefix+f.name
                if f.is_dir():collect(f,name+'/')
                elif f.name.endswith('.md'):entries[name]=f.read_text(encoding='utf8')
        collect(skill);out[skill.name]=entries
    return out

def export(destination):
    dest=Path(destination).expanduser().absolute(); out=[]
    if dest.exists() and dest.is_symlink():raise ValueError('Destination symlink not allowed')
    for name,entries in catalog().items():
        root=dest/name
        for rel,text in entries.items():
            p=root/rel
            if p.exists() or any(q.is_symlink() for q in (p,*p.parents)):raise FileExistsError(str(p))
            out.append((p,text))
    for p,text in out:
        p.parent.mkdir(parents=True,exist_ok=True)
        with p.open('x',encoding='utf8') as f:f.write(text)
    return [str(p) for p,_ in out]
