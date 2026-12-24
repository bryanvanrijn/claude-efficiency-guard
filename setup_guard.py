"""Merge installation without replacing user-owned instruction files."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import shutil
import sys
import time
import uuid
from guard import atomic, QA_POLICY, QUALITY_POLICY, RESOURCE_POLICY
from guard_version import VERSION
from qa import POLICY as QA_GATE_POLICY

SOURCE = Path(__file__).resolve().parent
START = '<!-- Claude Efficiency Guard: begin -->'
END = '<!-- Claude Efficiency Guard: end -->'
BLOCK = START + '\nEfficiency Guard: state once in the first response of a new session: **Claude Efficiency Guard active.** After checking and saving a handover, briefly report its file path. Prepare a substantive handover automatically at a clear task boundary (previous task completed or explicitly parked, new different work) or a context signal from the hooks. Use the session- and project-specific file path supplied by the hook. Record the goal, changes/files, test commands and results, open work, uncertainties and next step; check accuracy and completeness. When uncertain, do not abandon the task. Do not interrupt critical steps or skip necessary tests, security checks or reviews. Then continue the task. Use existing session knowledge; avoid extra model calls solely for drafting, without restricting QA or independent review. A handover does not prove completion. Never clear context yourself or execute /clear or /compact. Respect write permissions; if access is denied, provide a short handover in chat without repeated attempts. Use /claude-efficiency-guard optionally for further guidance.\n' + QA_POLICY + '\n' + QUALITY_POLICY + '\n' + RESOURCE_POLICY + '\n' + END
BLOCK = BLOCK.replace(END, QA_GATE_POLICY + '\n' + END)


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load(p):
    return json.loads(p.read_text(encoding='utf-8-sig')) if p.exists() else {}


def install(root, status=False, resource_options=None):
    dest = root / 'efficiency'
    skill = root / 'skills' / 'claude-efficiency-guard'
    agent = root / 'agents' / 'efficiency-qa.md'
    if dest.exists() or skill.exists() or agent.exists():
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
    events = ['SessionStart', 'UserPromptSubmit', 'PreToolUse', 'PostToolUse', 'PostToolUseFailure', 'SubagentStart', 'SubagentStop', 'Stop', 'PreCompact', 'SessionEnd']
    for event in events:
        entry = {'hooks': [{'type': 'command', 'command': cmd, 'timeout': 20}]}
        if event in ('SubagentStart', 'SubagentStop'):
            entry['matcher'] = 'efficiency-qa'
        if event in ('PreToolUse', 'PostToolUse','PostToolUseFailure'):
            entry['matcher'] = 'Read|Write|Edit|NotebookEdit|Bash|PowerShell|Agent|Task'
        current = hooks.setdefault(event, [])
        if not isinstance(current, list):
            raise ValueError('Hook group is not a list: ' + event)
        current.append(entry)
        entries[event] = entry
    if status:
        settings['statusLine'] = {'type': 'command', 'command': cmd + ' --status'}
    backup = root / 'efficiency-backups' / uuid.uuid4().hex
    backup.mkdir(parents=True)
    existed = {}
    for name in ('settings.json', 'CLAUDE.md'):
        p = root / name
        existed[name] = p.exists()
        if p.exists():
            shutil.copy2(p, backup / name)
    try:
        dest.mkdir()
        for name in ('guard.py', 'config.json', 'setup_guard.py', 'quality.py','resources.py','guard_version.py', 'control.py', 'qa.py', 'guard-control.ps1'):
            shutil.copy2(SOURCE / name, dest / name)
        shutil.copytree(SOURCE/'resource_providers',dest/'resource_providers',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        if resource_options:
            cfg=load(dest/'config.json')
            cfg.setdefault('resource_guard',{}).update(resource_options)
            atomic(dest/'config.json',json.dumps(cfg,indent=2)+'\n')
        shutil.copytree(SOURCE / 'skill', skill)
        agent.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SOURCE / 'agents' / 'efficiency-qa.md', agent)
        hashes = {str(p.relative_to(root)): digest(p) for folder in (dest, skill) for p in folder.rglob('*') if p.is_file()}
        hashes[str(agent.relative_to(root))] = digest(agent)
        manifest = {'version':VERSION, 'entries': entries, 'status': settings.get('statusLine') if status else None,
                    'hashes': hashes, 'backup': str(backup), 'existed': existed, 'instruction_block': BLOCK}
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
        if agent.exists():
            agent.unlink()
        raise
    print('Installed in ' + str(root) + '\nBackup: ' + str(backup))


def uninstall(root):
    dest = root / 'efficiency'
    manifest_path = dest / 'manifest.json'
    manifest = load(manifest_path)
    if not manifest:
        raise ValueError('No installation manifest; nothing changed.')
    if manifest.get('instruction_block'):
        from control import enabled, switch
        if not enabled(dest):
            switch(dest, True)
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
    installed_block = manifest.get('instruction_block', BLOCK)
    new_text = text.replace(installed_block, '', 1) if installed_block in text else text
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


def upgrade(root):
    """Reviewable in-place upgrade; never uninstall or reset retained configuration/data."""
    dest = root / 'efficiency'
    manifest_path = dest / 'manifest.json'
    old = load(manifest_path)
    if not old:
        raise ValueError('No installed manifest to upgrade.')
    if load(dest / 'config.json').get('enabled', True) is False:
        raise ValueError('Turn the existing installation on before upgrading.')
    files = {}
    for name in ('guard.py', 'config.json', 'setup_guard.py', 'quality.py', 'resources.py', 'guard_version.py',
                 'control.py', 'qa.py', 'guard-control.ps1'):
        files[dest / name] = SOURCE / name
    for folder, target in ((SOURCE / 'skill', root / 'skills' / 'claude-efficiency-guard'),
                           (SOURCE / 'resource_providers', dest / 'resource_providers')):
        for src in folder.rglob('*'):
            if src.is_file() and '__pycache__' not in src.parts and src.suffix != '.pyc':
                files[target / src.relative_to(folder)] = src
    files[root / 'agents' / 'efficiency-qa.md'] = SOURCE / 'agents' / 'efficiency-qa.md'
    old_paths = {root / name: value for name, value in old['hashes'].items()}
    for path in old_paths:
        if not path.resolve().is_relative_to(root.resolve()) or path.is_symlink():
            raise ValueError('Invalid managed installation path.')
    for path in files:
        if path.exists() and path != dest / 'config.json':
            if path not in old_paths or digest(path) != old_paths[path]:
                raise ValueError('Modified or user-owned file preserved; reconcile before upgrade: ' + str(path))
    instructions = root / 'CLAUDE.md'
    original = instructions.read_text(encoding='utf-8-sig')
    legacy = BLOCK.replace(QA_GATE_POLICY + '\n', '')
    old_block = old.get('instruction_block', legacy)
    if original.count(old_block) != 1:
        raise ValueError('The Guard instruction block is modified. Nothing changed.')
    settings_path = root / 'settings.json'
    settings = load(settings_path)
    for event, entry in old['entries'].items():
        if entry not in settings.get('hooks', {}).get(event, []):
            raise ValueError('An installed hook was modified; reconcile before upgrading: ' + event)
    # Build new hook entries using only the currently registered executable command.
    command = old['entries']['SessionStart']['hooks'][0]['command']
    entries = {}
    for event in ('SessionStart', 'UserPromptSubmit', 'PreToolUse', 'PostToolUse', 'PostToolUseFailure',
                  'SubagentStart', 'SubagentStop', 'Stop', 'PreCompact', 'SessionEnd'):
        entry = {'hooks': [{'type': 'command', 'command': command, 'timeout': 20}]}
        if event in ('PreToolUse', 'PostToolUse', 'PostToolUseFailure'):
            entry['matcher'] = 'Read|Write|Edit|NotebookEdit|Bash|PowerShell|Agent|Task'
        if event in ('SubagentStart', 'SubagentStop'):
            entry['matcher'] = 'efficiency-qa'
        groups = settings.setdefault('hooks', {}).setdefault(event, [])
        if event in old['entries']:
            groups[groups.index(old['entries'][event])] = entry
        else:
            groups.append(entry)
        entries[event] = entry
    config = load(SOURCE / 'config.json')
    config.update(load(dest / 'config.json'))
    touched = list(files) + [instructions, settings_path, manifest_path]
    backup = root / 'efficiency-backups' / ('upgrade-' + uuid.uuid4().hex)
    backup.mkdir(parents=True)
    saved = {}
    for path in touched:
        saved[path] = path.read_bytes() if path.exists() else None
        if path.exists():
            target = backup / path.relative_to(root)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(saved[path])
    try:
        for target, src in files.items():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, target)
        atomic(dest / 'config.json', json.dumps(config, indent=2, ensure_ascii=False) + '\n')
        atomic(instructions, original.replace(old_block, BLOCK, 1))
        atomic(settings_path, json.dumps(settings, indent=2, ensure_ascii=False) + '\n')
        hashes = dict(old['hashes'])
        hashes.update({str(p.relative_to(root)): digest(p) for p in files})
        config_path = dest / 'config.json'
        if config_path in old_paths and hashlib.sha256(saved[config_path]).hexdigest() != old_paths[config_path]:
            hashes[str(config_path.relative_to(root))] = old_paths[config_path]
        manifest = dict(old, version=VERSION, entries=entries, hashes=hashes, instruction_block=BLOCK)
        manifest['upgrade_backups'] = old.get('upgrade_backups', []) + [str(backup)]
        atomic(manifest_path, json.dumps(manifest, indent=2))
    except Exception:
        for path, content in saved.items():
            if content is None:
                if path.exists():
                    path.unlink()
            else:
                path.write_bytes(content)
        raise
    print('Upgraded in place to ' + VERSION + '\nBackup: ' + str(backup) + '\nRestart Claude Code.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--version',action='version',version='Claude Efficiency Guard '+VERSION)
    parser.add_argument('action', choices=['install', 'uninstall', 'upgrade'])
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
        if args.action == 'install':
            install(root, args.status, options)
        elif args.action == 'upgrade':
            upgrade(root)
        else:
            uninstall(root)
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
