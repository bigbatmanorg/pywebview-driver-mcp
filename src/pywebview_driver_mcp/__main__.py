import argparse,json
from .guides import catalog,export
from . import __version__

def main():
    p=argparse.ArgumentParser(prog='pywebview-driver-mcp');p.add_argument('--version',action='version',version=__version__);p.add_argument('--allow-js',action='store_true',help='Opt in to privileged JS evaluation and custom predicates')
    sub=p.add_subparsers(dest='command');sub.add_parser('serve');sub.add_parser('doctor');skills=sub.add_parser('skills');ss=skills.add_subparsers(dest='skill_command',required=True);ss.add_parser('list');e=ss.add_parser('export');e.add_argument('--destination',required=True)
    a=p.parse_args()
    if a.command=='skills':print(json.dumps(list(catalog()) if a.skill_command=='list' else export(a.destination),indent=2));return
    from .server import make_server,doctor_info
    if a.command=='doctor':print(json.dumps(doctor_info(),indent=2));return
    make_server(a.allow_js).run()
if __name__=='__main__':main()
