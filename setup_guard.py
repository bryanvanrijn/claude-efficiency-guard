"""Merge installation without replacing user-owned instruction files."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import time
from guard import atomic

SOURCE = Path(__file__).resolve().parent
START = '<!-- Claude Efficiency Guard: begin -->'
END = '<!-- Claude Efficiency Guard: end -->'
BLOCK = START + '\nEfficiency Guard: meld eenmaal in het eerste antwoord van een nieuwe sessie: **Claude Efficiency Guard actief.** Meld na gecontroleerd opslaan van een handover kort het bestandspad. Bereid automatisch een inhoudelijke handover voor bij een duidelijke taakgrens (vorige taak afgerond of expliciet geparkeerd, nieuw ander werk) of een contextsignaal van de hooks. Gebruik het door de hook opgegeven sessie- en projectgebonden bestand. Leg doel, wijzigingen/bestanden, testopdrachten en uitkomsten, open werk, onzekerheden en volgende stap vast; controleer op juistheid en volledigheid. Bij twijfel geen taak afbreken. Onderbreek geen kritieke stap en sla nooit noodzakelijke tests, securitycontroles of reviews over. Werk daarna verder aan de opdracht. Gebruik bestaande sessiekennis, geen extra agents of aparte LLM-aanroepen. Een handover bewijst geen voltooiing. Wis nooit zelf context en voer geen /clear of /compact uit. Respecteer schrijfmachtigingen; bij geweigerde toegang geef je de overdracht kort in de chat zonder herhaalde pogingen. Gebruik /claude-efficiency-guard optioneel voor uitgebreidere begeleiding.\n' + END


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load(p):
    return json.loads(p.read_text(encoding='utf-8-sig')) if p.exists() else {}


def install(root, status=False):
    dest = root / 'efficiency'
    skill = root / 'skills' / 'claude-efficiency-guard'
    if dest.exists() or skill.exists():
        raise ValueError('Installatiemap bestaat al. Verwijder eerst via uninstall.ps1; bewaar aangepaste bestanden.')
    settings_path = root / 'settings.json'
    settings = load(settings_path)
    hooks = settings.setdefault('hooks', {})
    if not isinstance(hooks, dict):
        raise ValueError('settings.hooks is geen object')
    if status and 'statusLine' in settings:
        raise ValueError('Bestaande statusLine blijft behouden. Installeer zonder -EnableStatusLine.')
    claude = root / 'CLAUDE.md'
    original = claude.read_text(encoding='utf-8-sig') if claude.exists() else ''
    if START in original or END in original:
        raise ValueError('Bestaande Efficiency Guard-instructiemarkering gevonden; controleer handmatig.')
    # Quoted POSIX shell command, compatible with Claude Code on Windows/Git Bash.
    import shlex
    cmd = shlex.quote(Path(sys.executable).as_posix()) + ' ' + shlex.quote((dest / 'guard.py').as_posix())
    entries = {}
    events = ['SessionStart', 'UserPromptSubmit', 'PreToolUse', 'PostToolUse', 'Stop', 'PreCompact', 'SessionEnd']
    for event in events:
        entry = {'hooks': [{'type': 'command', 'command': cmd, 'timeout': 3}]}
        if event in ('PreToolUse', 'PostToolUse'):
            entry['matcher'] = 'Read|Write|Edit|NotebookEdit|Bash|PowerShell|Agent|Task'
        current = hooks.setdefault(event, [])
        if not isinstance(current, list):
            raise ValueError('Hookgroep is geen lijst: ' + event)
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
        for name in ('guard.py', 'config.json', 'setup_guard.py'):
            shutil.copy2(SOURCE / name, dest / name)
        shutil.copytree(SOURCE / 'skill', skill)
        hashes = {str(p.relative_to(root)): digest(p) for folder in (dest, skill) for p in folder.rglob('*') if p.is_file()}
        manifest = {'entries': entries, 'status': settings.get('statusLine') if status else None,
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
    print('Geinstalleerd in ' + str(root) + '\nBackup: ' + str(backup))


def uninstall(root):
    dest = root / 'efficiency'
    manifest_path = dest / 'manifest.json'
    manifest = load(manifest_path)
    if not manifest:
        raise ValueError('Geen installatiemanifest; niets gewijzigd.')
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
            raise ValueError('Ongeldig manifestpad')
        if p.is_file() and digest(p) == expected:
            p.unlink()
        elif p.exists():
            print('Behouden (aangepast): ' + str(p))
    manifest_path.unlink()
    print('Hooks en ongewijzigde pakketbestanden verwijderd. Metrics, handovers, backups en gewijzigde bestanden blijven behouden.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['install', 'uninstall'])
    parser.add_argument('--claude-home', type=Path, default=Path.home() / '.claude')
    parser.add_argument('--status', action='store_true')
    args = parser.parse_args()
    root = args.claude_home.resolve()
    root.mkdir(parents=True, exist_ok=True)
    try:
        install(root, args.status) if args.action == 'install' else uninstall(root)
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
