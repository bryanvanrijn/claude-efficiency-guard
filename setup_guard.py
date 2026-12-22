"""Merge installation without replacing user-owned instruction files."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import shutil
import sys
import time
from guard import atomic, QA_POLICY, QUALITY_POLICY, RESOURCE_POLICY
from guard_version import VERSION

SOURCE = Path(__file__).resolve().parent
START = '<!-- Claude Efficiency Guard: begin -->'
END = '<!-- Claude Efficiency Guard: end -->'
BLOCK = START + '\nEfficiency Guard: state once in the first response of a new session: **Claude Efficiency Guard active.** After checking and saving a handover, briefly report its file path. Prepare a substantive handover automatically at a clear task boundary (previous task completed or explicitly parked, new different work) or a context signal from the hooks. Use the session- and project-specific file path supplied by the hook. Record the goal, changes/files, test commands and results, open work, uncertainties and next step; check accuracy and completeness. When uncertain, do not abandon the task. Do not interrupt critical steps or skip necessary tests, security checks or reviews. Then continue the task. Use existing session knowledge; avoid extra model calls solely for drafting, without restricting QA or independent review. A handover does not prove completion. Never clear context yourself or execute /clear or /compact. Respect write permissions; if access is denied, provide a short handover in chat without repeated attempts. Use /claude-efficiency-guard optionally for further guidance.\n' + QA_POLICY + '\n' + QUALITY_POLICY + '\n' + RESOURCE_POLICY + '\n' + END


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load(p):
    return json.loads(p.read_text(encoding='utf-8-sig')) if p.exists() else {}


def install(root, status=False, resource_options=None):
    dest = root / 'efficiency'
    skill = root / 'skills' / 'claude-efficiency-guard'
    if dest.exists() or skill.exists():
        raise ValueError('Installation directory already exists. Uninstall using uninstall.ps1 first; keep modified files.')
    settings_path = root / 'settings.json'
    settings = load(settings_path)
    hooks = settings.setdefault('hooks', {})
    if not isinstance(hooks, dict):
        raise ValueError('settings.hooks is not an object')
    if status and 'statusLine' in settings:
        raise ValueError('Existing statusLine will be preserved. Install without -EnableStatusLine.')
    claude = root / 'CLAUDE.md'
    original = claude.read_text(encoding='utf-8-sig') if claude.exists() else ''
    if START in original or END in original:
        raise ValueError('Existing Efficiency Guard instruction marker found; inspect it manually.')
    # Quoted POSIX shell command, compatible with Claude Code on Windows/Git Bash.
    import shlex
    cmd = shlex.quote(Path(sys.executable).as_posix()) + ' ' + shlex.quote((dest / 'guard.py').as_posix())
    entries = {}
    events = ['SessionStart', 'UserPromptSubmit', 'PreToolUse', 'PostToolUse', 'PostToolUseFailure', 'Stop', 'PreCompact', 'SessionEnd']
    for event in events:
        entry = {'hooks': [{'type': 'command', 'command': cmd, 'timeout': 15 if event=='PreToolUse' else 3}]}
        if event in ('PreToolUse', 'PostToolUse','PostToolUseFailure'):
            entry['matcher'] = 'Read|Write|Edit|NotebookEdit|Bash|PowerShell|Agent|Task'
        current = hooks.setdefault(event, [])
        if not isinstance(current, list):
            raise ValueError('Hook group is not a list: ' + event)
        current.append(entry)
        entries[event] = entry
    if status:
        settings['statusLine'] = {'type': 'command', 'command': cmd + ' --status'}
    backup = root / 'efficiency-backups' / str(time.time_ns())
    backup.mkdir(parents=True)
    existed = {}
    for name in ('settings.json', 'CLAUDE.md'):
        p = root / name
        existed[name] = p.exists()
        if p.exists():
            shutil.copy2(p, backup / name)
    try:
        dest.mkdir()
        for name in ('guard.py', 'config.json', 'setup_guard.py', 'quality.py','resources.py','guard_version.py'):
            shutil.copy2(SOURCE / name, dest / name)
        shutil.copytree(SOURCE/'resource_providers',dest/'resource_providers',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        if resource_options:
            cfg=load(dest/'config.json')
            cfg.setdefault('resource_guard',{}).update(resource_options)
            atomic(dest/'config.json',json.dumps(cfg,indent=2)+'\n')
        shutil.copytree(SOURCE / 'skill', skill)
        hashes = {str(p.relative_to(root)): digest(p) for folder in (dest, skill) for p in folder.rglob('*') if p.is_file()}
        manifest = {'version':VERSION, 'entries': entries, 'status': settings.get('statusLine') if status else None,
                    'hashes': hashes, 'backup': str(backup), 'existed': existed}
        atomic(dest / 'manifest.json', json.dumps(manifest, indent=2))
        atomic(settings_path, json.dumps(settings, indent=2, ensure_ascii=False) + '\n')
        atomic(claude, original + ('\n\n' if original else '') + BLOCK + '\n')
    except Exception:
        for name, was_present in existed.items():
            p = root / name
            if was_present:
                shutil.copy2(backup / name, p)
            elif p.exists():
                p.unlink()
        # Only the two freshly created, verified child directories are rolled back.
        for p in (dest, skill):
            if p.exists() and p.resolve().is_relative_to(root.resolve()):
                shutil.rmtree(p)
        raise
    print('Installed in ' + str(root) + '\nBackup: ' + str(backup))


def uninstall(root):
    dest = root / 'efficiency'
    manifest_path = dest / 'manifest.json'
    manifest = load(manifest_path)
    if not manifest:
        raise ValueError('No installation manifest; nothing changed.')
    settings_path = root / 'settings.json'
    settings = load(settings_path)
    for event, entry in manifest['entries'].items():
        groups = settings.get('hooks', {}).get(event, [])
        if entry in groups:
            groups.remove(entry)
        if not groups and event in settings.get('hooks', {}):
            del settings['hooks'][event]
    if manifest['status'] and settings.get('statusLine') == manifest['status']:
        del settings['statusLine']
    claude = root / 'CLAUDE.md'
    text = claude.read_text(encoding='utf-8-sig') if claude.exists() else ''
    new_text = text.replace(BLOCK, '', 1) if BLOCK in text else text
    atomic(settings_path, json.dumps(settings, indent=2, ensure_ascii=False) + '\n')
    if claude.exists() and new_text != text:
        atomic(claude, new_text)
    for rel, expected in manifest['hashes'].items():
        p = root / rel
        if not p.resolve().is_relative_to(root.resolve()):
            raise ValueError('Invalid manifest path')
        if p.is_file() and digest(p) == expected:
            p.unlink()
        elif p.exists():
            print('Preserved (modified): ' + str(p))
    manifest_path.unlink()
    print('Hooks and unchanged package files removed. Metrics, handovers, backups and modified files are preserved.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--version',action='version',version='Claude Efficiency Guard '+VERSION)
    parser.add_argument('action', choices=['install', 'uninstall'])
    parser.add_argument('--claude-home', type=Path, default=Path.home() / '.claude')
    parser.add_argument('--status', action='store_true')
    parser.add_argument('--resource-providers',nargs='+')
    parser.add_argument('--build-slots',type=int,default=1)
    parser.add_argument('--startup-slots',type=int,default=1)
    parser.add_argument('--min-free-memory-gb',type=float,default=4)
    parser.add_argument('--max-cpu-percent',type=float,default=85)
    args = parser.parse_args()
    root = args.claude_home.resolve()
    root.mkdir(parents=True, exist_ok=True)
    try:
        options=None
        if args.resource_providers:
            options={'enabled':True,'providers':[{'name':name,'options':{}} for name in args.resource_providers],
                     'build_slots':args.build_slots,'startup_slots':args.startup_slots,
                     'min_free_memory_gb':args.min_free_memory_gb,'max_cpu_percent':args.max_cpu_percent}
            from resources import config, providers
            # Validate before installation, without loading or starting an engine.
            import re
            if args.build_slots<1 or args.startup_slots<1 or not math.isfinite(args.min_free_memory_gb) or args.min_free_memory_gb<0 or not 0<args.max_cpu_percent<=100:
                raise ValueError('Invalid resource thresholds.')
            list(providers(options))
        install(root, args.status, options) if args.action == 'install' else uninstall(root)
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
