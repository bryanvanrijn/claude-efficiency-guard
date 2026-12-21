"""Claude Efficiency Guard: local, advisory hooks. Python 3.10+, stdlib only."""
import argparse
from contextlib import closing
import hashlib
import json
import os
import re
from pathlib import Path
import sqlite3
import sys
import time

BASE = Path(__file__).resolve().parent
DEFAULTS = {"context_warning_percent": 75, "agent_warning_count": 4,
            "max_notices_per_session": 6, "retention_days": 30,
            "auto_handover": True}


def boundary(prompt):
    return bool(re.match(r'^(?:\[(?:nieuwe-taak|new-task)\]|/efficiency-new-task\b|(?:nieuwe taak|volgende taak|new task|next task)\s*[:.!-])', prompt.strip(), re.I))


def handover_instruction(path, reason):
    return (f'Efficiency Guard — automatische inhoudelijke overdracht ({reason}). '
            f'Schrijf of actualiseer op het eerstvolgende veilige werkmoment dit bestand met Write/Edit: {path}. '
            'Gebruik de huidige sessiekennis: doel en project/branch/revisie indien bekend; concrete wijzigingen en bestanden; '
            'tests met opdracht, resultaat en geteste revisie; open werk, onzekerheden/risico’s en eerstvolgende stap. '
            'Onderscheid zelf uitgevoerde verificatie van uitspraken uit bronnen; noem repo, branch en revisie onbekend als ze niet zijn vastgesteld. '
            'Behoud bij een taakgrens de vorige taak als afzonderlijke sectie; actualiseer bij dezelfde taak alleen die taaksectie. '
            'Markeer onbekende gegevens, controleer de overdracht op juistheid en volledigheid en neem geen geheimen op. '
            'Meld na gecontroleerd opslaan kort in de chat: Efficiency Guard — handover bijgewerkt, met het bestandspad. '
            'Een overdracht is geen bewijs van afronding. Onderbreek geen kritieke stap, sla geen noodzakelijke tests of reviews over '
            'en werk daarna verder aan de gebruikersopdracht. Gebruik geen extra agent of aparte LLM-aanroep voor de overdracht. '
            'Voer nooit /clear of /compact uit en stel ze niet voor zolang noodzakelijk werk loopt. '
            'Respecteer schrijfmachtigingen; bij geweigerde toegang geef je de overdracht kort in de chat, zonder herhaalde pogingen.')


def key(value):
    return hashlib.sha256(value.encode()).hexdigest()


def atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.' + str(os.getpid()) + '.tmp')
    tmp.write_text(text, encoding='utf-8')
    os.replace(tmp, path)


def fingerprint(inp):
    try:
        p = Path(inp['file_path'])
        s = p.stat()
        return key(str(p.resolve())), [s.st_mtime_ns, s.st_size, inp.get('offset'), inp.get('limit')]
    except (OSError, KeyError):
        return None, None


def open_database(path):
    # Concurrent first-start schema/WAL setup can race on Windows. Bound retries
    # below the hook timeout; metrics are advisory, handovers are separate files.
    deadline = time.monotonic() + 1.5
    while True:
        db = sqlite3.connect(path, timeout=0.25)
        try:
            if db.execute('PRAGMA journal_mode').fetchone()[0] != 'wal':
                db.execute('PRAGMA journal_mode=WAL')
            db.execute('PRAGMA synchronous=NORMAL')
            db.execute('CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, updated REAL, state TEXT)')
            db.execute('BEGIN IMMEDIATE')
            return db
        except sqlite3.OperationalError as exc:
            db.close()
            if 'locked' not in str(exc).lower() or time.monotonic() >= deadline:
                raise
            time.sleep(0.025)
        except Exception:
            db.close()
            raise


def handle(data, base=BASE, status=False):
    cfg = dict(DEFAULTS)
    if (base / 'config.json').exists():
        cfg.update(json.loads((base / 'config.json').read_text(encoding='utf-8-sig')))
    sid = data.get('session_id')
    if not sid:
        return ''
    project = key(str(Path(data.get('cwd') or data.get('workspace', {}).get('current_dir') or '.').resolve()))
    ident = key(str(sid))
    metrics = base / 'metrics'
    metrics.mkdir(parents=True, exist_ok=True)
    with closing(open_database(metrics / 'guard.sqlite3')) as db, db:
        row = db.execute('SELECT state FROM sessions WHERE id=?', (ident,)).fetchone()
        state = json.loads(row[0]) if row else {'projects': {}, 'notices': [], 'counts': {}, 'usage': {}}
        ps = state['projects'].setdefault(project, {'reads': {}, 'commands': {}, 'agents': 0})
        handover = (base / 'handover' / (project[:16] + '-' + ident[:16] + '.md')).resolve()
        event = data.get('hook_event_name', '')
        notice = ''
        handover_notice = False
        stop_continue = False
        if status:
            # Store a replacement snapshot, never sum cumulative/overlapping counters.
            state['usage'] = {k: data[k] for k in ('context_window', 'cost', 'rate_limits', 'model') if k in data}
            state['usage_at'] = time.time()
            state['usage_project'] = project
            pct = state['usage'].get('context_window', {}).get('used_percentage')
            if isinstance(pct, (int, float)) and pct < cfg['context_warning_percent'] - 10:
                ps['high_handover_sent'] = False
        else:
            state['counts'][event] = state['counts'].get(event, 0) + 1
            tool = data.get('tool_name', '')
            inp = data.get('tool_input') or {}
            if event == 'SessionStart':
                notice = 'Efficiency Guard actief: adviezen zijn vrijblijvend; verplichte controles blijven gelden. '
                if data.get('source', 'startup') in ('startup', 'clear'):
                    notice += 'Meld eenmaal kort in je eerste antwoord van deze sessie: **Claude Efficiency Guard actief.** '
                if cfg['auto_handover']:
                    base.joinpath('handover').mkdir(parents=True, exist_ok=True)
                    notice += ('Bereid zonder handmatige skillactivatie een inhoudelijke overdracht voor bij een duidelijke inhoudelijke taakgrens '
                               '(vorige taak afgerond of expliciet geparkeerd, volgende opdracht gaat over ander werk). '
                               'Beoordeel dit vanuit het gesprek; bij twijfel blijf je de huidige taak volgen. '
                               + 'Alleen zodra zo’n grens of een later contextsignaal optreedt, geldt: '
                               + handover_instruction(handover, 'duidelijke taakgrens of contextsignaal'))
                else:
                    notice += 'Automatische handovers zijn uitgeschakeld in config.json; maak ze uitsluitend op expliciet verzoek.'
            elif event == 'UserPromptSubmit':
                if cfg['auto_handover']:
                    if boundary(data.get('prompt', '')):
                        notice = handover_instruction(handover, 'expliciete taakgrens')
                        handover_notice = True
                    else:
                        # Short model-side semantic check; no additional model call or transcript scan.
                        notice = (f'Beoordeel of deze prompt een duidelijke inhoudelijke taakgrens is. Alleen dan: actualiseer de inhoudelijke '
                                  f'handover in {handover} volgens de Guard-afspraken. Bij twijfel geen taak afbreken; '
                                  'behoud tests, open werk en onzekerheden. Nooit zelf context wissen.')
            elif event == 'PreToolUse':
                if tool in ('Write', 'Edit') and inp.get('file_path'):
                    if Path(inp['file_path']).resolve() == handover:
                        ps['handover_write_attempted_at'] = time.time()
                if tool == 'Read':
                    name, sig = fingerprint(inp)
                    if name and ps['reads'].get(name) == sig:
                        notice = 'Deze leesrange is eerder gelezen en bestandsmetadata is gelijk. Overweeg eerder resultaat; metadata bewijst niet dat inhoud onveranderd is. Opnieuw lezen blijft toegestaan.'
                elif tool in ('Agent', 'Task'):
                    if ps['agents'] >= cfg['agent_warning_count']:
                        notice = 'Meerdere agents gebruikt: zet alleen nog een agent in met een concrete zelfstandige taak en verwachte tijdwinst. Bestaande projecteisen blijven gelden.'
                elif tool in ('Bash', 'PowerShell'):
                    command = inp.get('command', '')
                    if command and key(command) in ps['commands']:
                        notice = 'Deze shellopdracht is eerder uitgevoerd. Controleer eerdere uitkomst en gewijzigde invoer voordat je herhaalt. Dit bewijst geen testresultaat; verplichte controles en noodzakelijke herhaling blijven vereist.'
            elif event == 'PostToolUse':
                if tool in ('Write', 'Edit') and inp.get('file_path'):
                    if Path(inp['file_path']).resolve() == handover and handover.is_file():
                        ps['handover_write_observed_at'] = time.time()
                if tool == 'Read':
                    name, sig = fingerprint(inp)
                    if name:
                        ps['reads'][name] = sig
                elif tool in ('Write', 'Edit', 'NotebookEdit', 'Bash', 'PowerShell'):
                    # Shell commands may modify any file, even if they look like tests.
                    ps['reads'].clear()
                    if tool in ('Bash', 'PowerShell') and inp.get('command'):
                        ps['commands'][key(inp['command'])] = True
                elif tool in ('Agent', 'Task'):
                    ps['agents'] += 1
                    ps['reads'].clear()
            usage = state.get('usage', {}).get('context_window', {})
            pct = usage.get('used_percentage')
            high = (isinstance(pct, (int, float)) and pct >= cfg['context_warning_percent']
                    and time.time() - state.get('usage_at', 0) < 120
                    and state.get('usage_project') == project)
            if (cfg['auto_handover'] and high and not ps.get('high_handover_sent')
                    and event in ('UserPromptSubmit', 'PostToolUse', 'Stop')
                    and not data.get('stop_hook_active') and not data.get('background_tasks')):
                # One request per high-context episode; not throttled by generic advice limits.
                notice = handover_instruction(handover, f'context {pct}%')
                handover_notice = True
                stop_continue = event == 'Stop'
                ps['high_handover_sent'] = True
            if handover_notice:
                ps['handover_requested_at'] = time.time()
                ps['handover_stop_retry_used'] = stop_continue
                base.joinpath('handover').mkdir(parents=True, exist_ok=True)
            if (cfg['auto_handover'] and event == 'Stop' and not data.get('stop_hook_active')
                    and not data.get('background_tasks') and not ps.get('handover_stop_retry_used')
                    and ps.get('handover_requested_at', 0) > max(ps.get('handover_write_observed_at', 0),
                                                               ps.get('handover_write_attempted_at', 0))):
                notice = handover_instruction(handover, 'eerder aangevraagde overdracht nog niet geschreven')
                handover_notice = True
                stop_continue = True
                ps['handover_stop_retry_used'] = True
            if event in ('PreCompact', 'SessionEnd', 'Stop'):
                snapshot = {'warning': 'Mechanisch overzicht; geen inhoudelijke handover of bewijs van voltooiing.',
                            'counts': state['counts'], 'usage': state['usage'], 'updated': time.time()}
                atomic(metrics / (ident + '-snapshot.json'), json.dumps(snapshot, indent=2))
                report = '# Efficiency Guard sessierapport\n\n' + json.dumps(snapshot, indent=2) + '\n\nAdviezen gegeven: ' + str(len(state['notices'])) + '\nGeen gemeten tokenbesparing; geen volledige dekking van subagents of externe bestandswijzigingen.\n'
                atomic(metrics / (ident + '-report.md'), report)
        token = key(event + notice)
        semantic_check = event == 'UserPromptSubmit' and cfg['auto_handover'] and not handover_notice
        emit = bool(notice and (handover_notice or semantic_check or
                    (token not in state['notices'] and len(state['notices']) < cfg['max_notices_per_session'])))
        if emit and not semantic_check and not handover_notice:
            state['notices'].append(token)
        db.execute('INSERT OR REPLACE INTO sessions VALUES (?,?,?)', (ident, time.time(), json.dumps(state)))
        db.execute('DELETE FROM sessions WHERE updated < ?', (time.time() - cfg['retention_days'] * 86400,))
        for p in metrics.glob('*-*.*'):
            if p.suffix in ('.md', '.json') and p.stat().st_mtime < time.time() - cfg['retention_days'] * 86400:
                p.unlink()
    if status:
        u = state['usage']
        pct = u.get('context_window', {}).get('used_percentage')
        parts = ['Efficiency Guard', 'context: ' + (str(pct) + '%' if pct is not None else 'onbekend')]
        for label, field in [('5u', 'five_hour'), ('7d', 'seven_day')]:
            val = u.get('rate_limits', {}).get(field, {}).get('used_percentage')
            if val is not None:
                parts.append(f'{label}: {val}% gebruikt')
        return ' | '.join(parts)
    if emit:
        if stop_continue:
            # Compatible with the installed client: one bounded continuation, never a tool denial.
            return json.dumps({'decision': 'block', 'reason': notice}, ensure_ascii=False)
        return json.dumps({'hookSpecificOutput': {'hookEventName': event, 'additionalContext': notice}}, ensure_ascii=False)
    return ''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--status', action='store_true')
    args = parser.parse_args()
    try:
        raw = sys.stdin.read(1048577)
        if len(raw) > 1048576:
            return
        result = handle(json.loads(raw), status=args.status)
        if result:
            print(result)
    except Exception:
        # Advisory failure must not block work; no payloads/secrets in error logs.
        print('Efficiency Guard: lokale meting niet beschikbaar.', file=sys.stderr)


if __name__ == '__main__':
    main()
