"""Opt-in resource admission control with global slots and local provider plugins."""
import argparse
from contextlib import closing
import ctypes
from dataclasses import dataclass
import importlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import time
from guard_version import VERSION

BASE = Path(__file__).resolve().parent
DEFAULTS = {'enabled':False,'providers':[], 'build_slots':1,'startup_slots':1,
            'min_free_memory_gb':4,'min_free_memory_percent':20,'max_cpu_percent':85}


@dataclass
class Request:
    build_slots: int = 0
    startup_slots: int = 0
    memory_bytes: int = 0
    label: str = 'resource operation'
    pool: str = ''
    memory_ceiling: int = 0
    memory_committed: int = 0
    cpu_request: float = 0
    cpu_ceiling: float = 0
    cpu_committed: float = 0


class ResourceBusy(ValueError):
    pass


def config(base):
    cfg = dict(DEFAULTS)
    path = base/'config.json'
    raw = json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else {}
    cfg.update(raw.get('resource_guard',{}))
    if any(not math.isfinite(float(cfg[k])) for k in ('max_cpu_percent','min_free_memory_percent','min_free_memory_gb')):
        raise ValueError('Resource thresholds must be finite numbers.')
    if not 0 < float(cfg['max_cpu_percent']) <= 100:
        raise ValueError('max_cpu_percent must be greater than 0 and at most 100.')
    if not 0 <= float(cfg['min_free_memory_percent']) < 100:
        raise ValueError('min_free_memory_percent must be at least 0 and less than 100.')
    if float(cfg['min_free_memory_gb']) < 0 or any(type(cfg[k]) is not int or cfg[k]<1 for k in ('build_slots','startup_slots')):
        raise ValueError('Memory headroom must be nonnegative and slot counts must be positive integers.')
    return cfg


def host_snapshot():
    if os.name=='nt':
        from ctypes import wintypes
        class Memory(ctypes.Structure):
            _fields_=[('length',wintypes.DWORD),('load',wintypes.DWORD)]+[(k,ctypes.c_ulonglong) for k in
                       ('total','available','page_total','page_available','virtual_total','virtual_available','extended')]
        m = Memory(); m.length = ctypes.sizeof(m)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            raise OSError('Host memory measurement failed.')
        def ticks():
            values = [wintypes.FILETIME() for _ in range(3)]
            if not ctypes.windll.kernel32.GetSystemTimes(*(ctypes.byref(x) for x in values)):
                raise OSError('Host CPU measurement failed.')
            return [(v.dwHighDateTime<<32)+v.dwLowDateTime for v in values]
        total,available = m.total,m.available
    elif Path('/proc/meminfo').exists():
        mem = {p[0].rstrip(':'):int(p[1])*1024 for line in Path('/proc/meminfo').read_text().splitlines() if len(p:=line.split())>=2 and p[1].isdigit()}
        total,available = mem['MemTotal'],mem['MemAvailable']
        def ticks():
            values = [int(x) for x in Path('/proc/stat').read_text().splitlines()[0].split()[1:]]
            return [values[3]+(values[4] if len(values)>4 else 0),sum(values[:8]),0]
    else:
        raise OSError('Host measurement requires Windows or Linux; add a host sampler for this platform.')
    before=ticks(); time.sleep(0.1); after=ticks()
    elapsed=(after[1]-before[1])+(after[2]-before[2])
    if elapsed<=0:
        raise OSError('Host CPU measurement unavailable.')
    cpu=max(0,min(100,100*(1-(after[0]-before[0])/elapsed)))
    return {'total_bytes':total,'available_bytes':available,'cpu_percent':cpu}


def command(args,cwd):
    result=subprocess.run(args,cwd=cwd,capture_output=True,text=True,timeout=2,check=False)
    if result.returncode:
        # Do not echo command output: provider configuration can contain secrets.
        raise ResourceBusy('Provider inspection failed. Check the engine and plugin configuration; no operation was started.')
    return result.stdout


def database(base):
    folder=base/'resource-state'; folder.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(folder/'slots.sqlite3',timeout=0.25)
    db.row_factory=sqlite3.Row
    db.execute('CREATE TABLE IF NOT EXISTS leases (token TEXT PRIMARY KEY, session TEXT, build_slots INTEGER, startup_slots INTEGER, memory_bytes INTEGER, label TEXT, acquired REAL)')
    columns={r[1] for r in db.execute('PRAGMA table_info(leases)')}
    for name,spec in (('pool',"TEXT DEFAULT ''"),('cpu_request','REAL DEFAULT 0')):
        if name not in columns:
            db.execute(f'ALTER TABLE leases ADD COLUMN {name} {spec}')
    db.commit()
    return db


def acquire(base,token,session,request,cfg,snapshot):
    if not token or not session:
        raise ResourceBusy('A session and tool-use ID are required for tracked resource admission.')
    if any(type(x) is not int or x<0 for x in (request.build_slots,request.startup_slots,request.memory_bytes)):
        raise ValueError('Provider returned an invalid reservation.')
    if any(not math.isfinite(float(v)) or v<0 for v in (request.cpu_request,request.cpu_ceiling,request.cpu_committed,request.memory_ceiling,request.memory_committed)):
        raise ValueError('Provider returned invalid pool budgets.')
    with closing(database(base)) as db,db:
        db.execute('BEGIN IMMEDIATE')
        rows=db.execute('SELECT * FROM leases').fetchall()
        old=next((r for r in rows if r['token']==token),None)
        if old:
            if old['session']!=session:
                raise ResourceBusy('Reservation token collision.')
            return
        for field in ('build_slots','startup_slots'):
            if sum(r[field] for r in rows)+getattr(request,field)>cfg[field]:
                raise ResourceBusy(f'Global {field} are occupied. Wait for the active job; do not skip QA or start another background job.')
        headroom=max(float(cfg['min_free_memory_gb'])*2**30,snapshot['total_bytes']*float(cfg['min_free_memory_percent'])/100)
        reserved=sum(r['memory_bytes'] for r in rows)
        if snapshot['available_bytes']-reserved-request.memory_bytes<headroom:
            raise ResourceBusy('Insufficient memory headroom for this reservation. Wait or arrange approved capacity; preserve QA.')
        if snapshot['cpu_percent']>=float(cfg['max_cpu_percent']):
            raise ResourceBusy('Host CPU is above the admission threshold. Wait before retrying; preserve QA.')
        pool_rows=[r for r in rows if r['pool']==request.pool]
        if request.memory_ceiling and request.memory_committed+sum(r['memory_bytes'] for r in pool_rows)+request.memory_bytes>request.memory_ceiling:
            raise ResourceBusy('The shared provider memory budget is reserved by other work. Wait; preserve QA.')
        if request.cpu_ceiling and request.cpu_committed+sum(r['cpu_request'] for r in pool_rows)+request.cpu_request>request.cpu_ceiling:
            raise ResourceBusy('The shared provider CPU budget is reserved by other work. Wait; preserve QA.')
        db.execute('INSERT INTO leases (token,session,build_slots,startup_slots,memory_bytes,label,acquired,pool,cpu_request) VALUES (?,?,?,?,?,?,?,?,?)',
                   (token,session,request.build_slots,request.startup_slots,request.memory_bytes,request.label,time.time(),request.pool,request.cpu_request))


def release(base,token,session=None):
    if not (base/'resource-state/slots.sqlite3').exists():
        return
    with closing(database(base)) as db,db:
        if session is None:
            db.execute('DELETE FROM leases WHERE token=?',(token,))
        else:
            db.execute('DELETE FROM leases WHERE token=? AND session=?',(token,session))


def providers(cfg):
    for spec in cfg['providers']:
        name=spec['name']
        if not re.fullmatch('[a-z][a-z0-9_]*',name):
            raise ValueError('Provider names must be local module names, not paths or shell commands.')
        yield importlib.import_module('resource_providers.'+name),spec.get('options',{})


def pre_tool(data,base=BASE,sampler=host_snapshot,runner=command):
    cfg=config(base)
    if not cfg['enabled'] or data.get('tool_name') not in ('Bash','PowerShell'):
        return None
    raw=(data.get('tool_input') or {}).get('command','')
    matches=[(p,opts) for p,opts in providers(cfg) if p.matches(raw)]
    if not matches:
        return None
    if len(matches)!=1:
        raise ResourceBusy('Multiple providers matched. Split the operation into separate foreground tool calls.')
    if (data.get('tool_input') or {}).get('run_in_background'):
        raise ResourceBusy('Managed builds and container starts must run in the foreground so their slots are released reliably.')
    provider,options=matches[0]
    request=provider.plan(raw,data.get('cwd') or '.',options,runner)
    token=data.get('tool_use_id','')
    acquire(base,token,data.get('session_id',''),request,cfg,sampler())
    return {'hookSpecificOutput':{'hookEventName':'PreToolUse',
            'additionalContext':f'Resource Guard admitted {request.label}; global slots are reserved until this foreground tool call ends. QA remains mandatory.'}}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version',action='version',version='Claude Efficiency Guard '+VERSION)
    parser.add_argument('--data-dir',type=Path,default=BASE)
    sub=parser.add_subparsers(dest='action',required=True)
    sub.add_parser('status')
    unlock=sub.add_parser('release')
    unlock.add_argument('--token',required=True)
    unlock.add_argument('--confirmed-idle',action='store_true',required=True,
                        help='Explicitly confirm the associated operation and its children are no longer running.')
    args=parser.parse_args()
    if args.action=='release':
        release(args.data_dir,args.token)
        print('Reservation released after explicit idle confirmation. No container was stopped.')
    else:
        leases=[]
        if (args.data_dir/'resource-state/slots.sqlite3').exists():
            with closing(database(args.data_dir)) as db:
                leases=[dict(r) for r in db.execute('SELECT * FROM leases')]
        print(json.dumps({'configuration':config(args.data_dir),'host':host_snapshot(),'leases':leases},indent=2))


if __name__=='__main__':
    main()
