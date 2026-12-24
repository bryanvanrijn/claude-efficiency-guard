"""Switch the installed Guard on/off without removing its installation or history."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sys

from guard import atomic
from guard_version import VERSION

BASE = Path(__file__).resolve().parent
DISABLED_BLOCK = '<!-- Claude Efficiency Guard: begin -->\nEfficiency Guard is OFF. Do not run its automatic guidance or QA.\n<!-- Claude Efficiency Guard: end -->'


def load_config(base):
    path = base / 'config.json'
    config = json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else {}
    if not isinstance(config, dict) or type(config.get('enabled', True)) is not bool:
        raise ValueError('Guard config.enabled must be a boolean.')
    return config


def enabled(base):
    return load_config(base).get('enabled', True)


@contextmanager
def locked(base):
    path = base / 'control.lock'
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise ValueError('Another control operation is active. Do not edit the installation concurrently.')
    try:
        os.close(descriptor)
        yield
    finally:
        path.unlink()


def state(base):
    manifest_path = base / 'manifest.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8-sig')) if manifest_path.exists() else {}
    return {'enabled': enabled(base), 'version': VERSION,
            'icon': '\U0001f7e2' if enabled(base) else '\u26aa',
            'status_line_installed': bool(manifest.get('status')),
            'restart_required_for_loaded_instructions': True}


def switch(base, active):
    base = base.resolve()
    with locked(base):
        config = load_config(base)
        manifest_path = base / 'manifest.json'
        if not manifest_path.is_file():
            raise ValueError('No installation manifest. Run this command against an installed Guard.')
        manifest = json.loads(manifest_path.read_text(encoding='utf-8-sig'))
        block = manifest.get('instruction_block')
        if not block:
            raise ValueError('This installation needs an upgrade before on/off is available.')
        root = base.parent
        instructions = root / 'CLAUDE.md'
        original = instructions.read_text(encoding='utf-8-sig')
        expected = DISABLED_BLOCK if config.get('enabled', True) is False else block
        if original.count(expected) != 1:
            raise ValueError('The Guard instruction block was modified; nothing changed. Preserve and reconcile it first.')
        skill = root / 'skills' / 'claude-efficiency-guard'
        parked_skill = base / 'disabled-skill'
        agent = root / 'agents' / 'efficiency-qa.md'
        parked_agent = base / 'disabled-agent.md'
        pairs = [(parked_skill, skill), (parked_agent, agent)] if active else [(skill, parked_skill), (agent, parked_agent)]
        same = config.get('enabled', True) == active
        if same:
            return state(base)
        for src, dst in pairs:
            if not src.exists() or dst.exists():
                raise ValueError('A managed skill/agent is missing or its destination is occupied; nothing changed.')
            if src.is_symlink() or (hasattr(src, 'is_junction') and src.is_junction()):
                raise ValueError('Managed paths must not be symbolic links or junctions.')
        # Back up only the owned configuration/instructions; history and user hooks are never rewritten.
        import uuid
        backup = root / 'efficiency-backups' / ('control-' + uuid.uuid4().hex)
        backup.mkdir(parents=True)
        before_config = (base / 'config.json').read_bytes()
        (backup / 'config.json').write_bytes(before_config)
        (backup / 'CLAUDE.md').write_bytes(instructions.read_bytes())
        moved = []
        try:
            # Hook snapshots already loaded by Claude consult this switch on every call.
            config['enabled'] = active
            atomic(base / 'config.json', json.dumps(config, indent=2, ensure_ascii=False) + '\n')
            for src, dst in pairs:
                dst.parent.mkdir(parents=True, exist_ok=True)
                src.rename(dst)
                moved.append((src, dst))
            atomic(instructions, original.replace(expected, block if active else DISABLED_BLOCK, 1))
        except Exception:
            for src, dst in reversed(moved):
                dst.rename(src)
            (base / 'config.json').write_bytes(before_config)
            instructions.write_bytes((backup / 'CLAUDE.md').read_bytes())
            raise
        return state(base)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('on', 'off', 'status'))
    parser.add_argument('--data-dir', type=Path, default=BASE)
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args()
    try:
        value = state(args.data_dir) if args.action == 'status' else switch(args.data_dir, args.action == 'on')
        if args.json:
            print(json.dumps(value))
        else:
            print('Guard ' + ('ON' if value['enabled'] else 'OFF') + ' | ' + value['version'])
            if args.action != 'status':
                print('Restart Claude Code to reload instructions and skill/agent discovery. History and settings are retained.')
    except (OSError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
