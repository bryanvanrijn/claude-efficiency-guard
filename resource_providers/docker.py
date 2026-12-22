"""Docker admission adapter. Inspection only: never starts, stops or edits workloads."""
import json
import math
from pathlib import PurePosixPath
import re
import shlex

from resources import Request, ResourceBusy

OPERATIONS={'build','run','start','restart','up','create','bake'}


def action(tokens,legacy=False):
    args=tokens[1:]
    if not args:return None
    if args[0]=='compose' or legacy:
        args=args[1:] if not legacy else args
        i=0
        valued={'-f','--file','-p','--project-name','--project-directory','--profile','--env-file','--parallel','--progress'}
        while i<len(args) and args[i].startswith('-'):
            i+=2 if args[i] in valued and '=' not in args[i] else 1
        return args[i] if i<len(args) else None
    if args[0]=='buildx':
        return next((t for t in args[1:] if t in OPERATIONS),args[1] if len(args)>1 else None)
    if args[0] in ('container','image'):
        return args[1] if len(args)>1 else None
    if args[0].startswith('-'):
        return next((t for t in args if t in OPERATIONS),None)
    return args[0]


def invocation(raw):
    tokens=[t.strip('"\'') for t in shlex.split(raw,posix=False)]
    for i,token in enumerate(tokens):
        name=PurePosixPath(token.replace('\\','/')).name.lower()
        if name in ('docker','docker.exe','docker-compose','docker-compose.exe'):
            return tokens[i:],name.startswith('docker-compose')
    return [],False


def matches(raw):
    try:
        tokens,legacy=invocation(raw)
        return bool(tokens and action(tokens,legacy) in OPERATIONS)
    except ValueError:
        return bool(re.search(r'\bdocker(?:-compose)?\b.*\b(?:build|run|start|restart|up|create|bake)\b',raw,re.S))


def memory(value):
    match=re.fullmatch(r'(\d+(?:\.\d+)?)\s*([kmgt]i?b?|b)?',str(value).lower())
    if not match:
        raise ResourceBusy('Explicit positive memory limits are required; variable expressions are not accepted.')
    power={'k':1,'m':2,'g':3,'t':4}.get((match[2] or 'b')[0],0)
    return int(float(match[1])*1024**power)


def limits(mem,cpus,options):
    mem=memory(mem); cpu=float(cpus or 0)
    if mem<=0 or not math.isfinite(cpu) or cpu<=0:
        raise ResourceBusy('Every affected container needs explicit positive memory and CPU limits. Do not edit or resize existing containers without approval.')
    if mem>float(options.get('max_container_memory_gb',2))*2**30 or cpu>float(options.get('max_container_cpus',2)):
        raise ResourceBusy('A container exceeds the configured per-container budget. Arrange explicit capacity rather than bypassing QA.')
    return mem,cpu


def plan(raw,cwd,options,runner):
    for key,default in (('max_container_memory_gb',2),('max_container_cpus',2),('build_reservation_gb',2),
                        ('build_reservation_cpus',2),('engine_headroom_gb',1.5),('engine_reserved_cpus',1)):
        if not math.isfinite(float(options.get(key,default))) or float(options.get(key,default))<=0:
            raise ResourceBusy('Docker resource budgets must be finite positive numbers.')
    tokens,legacy=invocation(raw)
    if not tokens or legacy:
        raise ResourceBusy('This adapter requires Docker CLI and Compose v2; legacy docker-compose is not supported.')
    # Shell syntax is not a resource plan: avoid interpreting substitutions or chains.
    if re.search(r'[;|\n`$<>]',raw) or '&' in raw.lstrip().lstrip('&'):
        raise ResourceBusy('Use one direct foreground Docker operation without shell chains or substitutions; set paths with Docker options.')
    if tokens[1:2] and tokens[1].startswith('-'):
        raise ResourceBusy('Global Docker options require an adapter extension; remote contexts are not admitted by this adapter.')
    if tokens[1:2]==['buildx'] or any(a=='--builder' or a.startswith('--builder=') for a in tokens):
        raise ResourceBusy('Explicit/custom Buildx builders require a target-aware adapter extension.')
    compose=tokens[1:2]==['compose']
    args=tokens[2:] if compose else tokens[1:]
    operation=action(tokens)
    if operation is None:
        raise ResourceBusy('Unsupported Docker operation.')
    build=operation in ('build','bake') or '--build' in args
    startup=operation in ('run','start','restart','up','create')
    if compose and operation=='run':
        raise ResourceBusy('Compose run needs explicit implicit-build planning; use bounded docker run or extend the adapter.')
    if compose and operation=='up' and '--no-build' not in args and '--build' not in args:
        raise ResourceBusy('Compose up must use --no-build, or explicit --build with --parallel 1, so implicit builds cannot bypass slots.')
    if compose and build:
        parallel=None
        for i,arg in enumerate(args):
            if arg=='--parallel' and i+1<len(args):parallel=args[i+1]
            elif arg.startswith('--parallel='):parallel=arg.split('=',1)[1]
        if parallel!='1':
            raise ResourceBusy('Compose builds require explicit global --parallel 1 to avoid unbounded service-build fan-out.')
    if operation in ('bake','create'):
        raise ResourceBusy('This operation requires an adapter extension; no operation was started.')
    exe=tokens[0]
    info=json.loads(runner([exe,'info','--format','{{json .}}'],cwd))
    if info.get('OSType')!='linux':
        raise ResourceBusy('This adapter currently supports Linux containers only.')
    ids=runner([exe,'ps','-q'],cwd).split()
    committed_mem=0; committed_cpu=0
    template='{"memory":{{.HostConfig.Memory}},"nano_cpus":{{.HostConfig.NanoCpus}},"quota":{{.HostConfig.CpuQuota}},"period":{{.HostConfig.CpuPeriod}}}'
    if ids:
        for line in runner([exe,'inspect','--format',template,*ids],cwd).splitlines():
            item=json.loads(line)
            cpu=item['nano_cpus']/1e9 if item['nano_cpus'] else (item['quota']/item['period'] if item['quota']>0 and item['period']>0 else 0)
            if item['memory']<=0 or cpu<=0:
                raise ResourceBusy('A running container has no explicit memory/CPU limit. Aggregate budgeting is unknown; obtain approval to configure limits before adding work. Existing containers were not changed.')
            committed_mem+=item['memory']; committed_cpu+=cpu
    planned_mem=0; planned_cpu=0
    if startup:
        if compose:
            index=args.index(operation)
            prefix=args[:index]
            config=json.loads(runner([exe,'compose',*prefix,'config','--format','json'],cwd))
            services=config.get('services',{})
            if not services:
                raise ResourceBusy('Compose service configuration is unavailable.')
            for service in services.values():
                deployment=service.get('deploy',{})
                spec=deployment.get('resources',{}).get('limits',{})
                mem,cpu=limits(service.get('mem_limit',spec.get('memory',0)),service.get('cpus',spec.get('cpus',0)),options)
                replicas=int(deployment.get('replicas',1))
                if replicas<1 or '--scale' in args or any(a.startswith('--scale=') for a in args):
                    raise ResourceBusy('Dynamic scaling requires an adapter extension.')
                planned_mem+=mem*replicas; planned_cpu+=cpu*replicas
        elif operation=='run':
            # Only engine flags before the image affect limits; image arguments do not.
            run_args=args[args.index('run')+1:]
            valued={'--memory','-m','--cpus','--memory-swap','--name','-e','--env','--env-file','-v','--volume','--mount',
                    '-p','--publish','--network','--entrypoint','--user','-u','--workdir','-w','--label','-l','--restart',
                    '--hostname','--add-host','--pull'}
            flags={'-d','--detach','--rm','-i','-t','-it','--init','--read-only'}
            values={};i=0
            while i<len(run_args) and run_args[i].startswith('-'):
                option=run_args[i].split('=',1)[0]
                if option in valued:
                    if '=' in run_args[i]:value=run_args[i].split('=',1)[1];i+=1
                    else:
                        if i+1>=len(run_args):raise ResourceBusy('Missing Docker option value.')
                        value=run_args[i+1];i+=2
                    key='--memory' if option=='-m' else option
                    if key in ('--memory','--cpus','--memory-swap') and key in values:
                        raise ResourceBusy('Duplicate resource flags are not admitted.')
                    values[key]=value
                elif option in flags:i+=1
                else:raise ResourceBusy('Unsupported Docker run flag; extend the adapter before using it.')
            if i>=len(run_args):raise ResourceBusy('Docker image is missing.')
            planned_mem,planned_cpu=limits(values.get('--memory',0),values.get('--cpus',0),options)
            if '--memory-swap' in values and memory(values['--memory-swap'])>planned_mem*2:
                raise ResourceBusy('Swap exceeds the bounded container budget.')
        else:
            raise ResourceBusy('Direct start/restart needs target-aware planning; use a bounded compose configuration or extend the adapter.')
    reservation=int(float(options.get('build_reservation_gb',2))*2**30) if build else 0
    cpu_reservation=float(options.get('build_reservation_cpus',2)) if build else 0
    engine_headroom=float(options.get('engine_headroom_gb',1.5))*2**30
    if committed_mem+planned_mem+reservation+engine_headroom>info['MemTotal']:
        raise ResourceBusy('Docker engine memory budget is exhausted. Wait or arrange approved capacity; do not start more containers.')
    if committed_cpu+planned_cpu+cpu_reservation>info['NCPU']-float(options.get('engine_reserved_cpus',1)):
        raise ResourceBusy('Docker engine CPU budget is exhausted. Wait or arrange approved capacity.')
    return Request(int(build),int(startup),planned_mem+reservation,'Docker '+operation,
                   pool='docker:'+str(info.get('ID','default')),memory_ceiling=int(info['MemTotal']-engine_headroom),
                   memory_committed=committed_mem,cpu_request=planned_cpu+cpu_reservation,
                   cpu_ceiling=info['NCPU']-float(options.get('engine_reserved_cpus',1)),cpu_committed=committed_cpu)
