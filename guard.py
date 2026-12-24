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
from guard_version import VERSION

BASE = Path(__file__).resolve().parent
DEFAULTS = {"context_warning_percent": 75, "agent_warning_count": 4,
            "max_notices_per_session": 6, "retention_days": 30,
            "auto_handover": True}
QA_POLICY = ('QA is never an efficiency trade-off. Never remove, reduce, merge away, replace or downgrade a QA role, '
             'QA agent or independent quality review to save tokens, time, cost or agent calls. '
             'Preserve QA scope, independence, staffing, model capability and necessary rereads, tests and reruns. '
             'Efficiency advice, agent counts and context pressure never override this rule.')
QUALITY_POLICY = ('Quality measurement: use the installed quality.py CLI to record concrete QA findings, deliveries, '
                  'escaped bugs and confirmed actual rework per canonical project root and explicit release ID. '
                  'Use stable event/bug IDs, actual timestamps and evidence references. Read the quality-measurement '
                  'skill reference when needed. Never infer missing counts or minutes, confirm coverage without an '
                  'explicit reviewed scope and cutoff, or use quality metrics to reduce QA. Do not scan unrelated projects.')
RESOURCE_POLICY = ('Resource Guard: honor explicitly enabled local adapters and shared build/start slots across projects. '
                   'Run managed starts/builds as direct foreground tool calls. If admission is denied, wait for a meaningful '
                   'capacity change or arrange approved resources; never retry in a tight loop or bypass the adapter using '
                   'scripts, aliases or background work. Never skip QA to fit a resource budget. Never automatically stop, '
                   'resize or delete existing workloads. Release retained leases only after confirming the operation and '
                   'its children are idle. Read the resource-guard skill reference for parameters and recovery.')


def boundary(prompt):
    return bool(re.match(r'^(?:\[(?:nieuwe-taak|new-task)\]|/efficiency-new-task\b|(?:nieuwe taak|volgende taak|new task|next task)\s*[:.!-])', prompt.strip(), re.I))


def handover_instruction(path, reason):
    return (f'Efficiency Guard - automatic task handover ({reason}). '
            f'At the next safe point, write or update this file using Write/Edit: {path}. '
            'Use current session knowledge: goal and project/branch/revision if known; concrete changes and files; '
            'tests with command, result and tested revision; open work, uncertainties/risks and next step. '
            'Distinguish verification you performed from source claims; mark repository, branch and revision unknown unless established. '
            'At a task boundary, retain the previous task as a separate section; for the same task, update only its section. '
            'Mark unknown information, check accuracy and completeness, and do not include secrets. '
            'After checking and saving, briefly report in chat: Efficiency Guard - handover updated, including the file path. '
            'A handover is not proof of completion. Do not interrupt a critical step or skip necessary tests or reviews; '
            'then continue the user task. Avoid extra model calls solely to draft the handover; this never restricts QA or independent review. '
            'Never execute /clear or /compact, or suggest them while necessary work is ongoing. '
            'Respect write permissions; if access is denied, provide a short handover in chat without repeated attempts. '
            + QA_POLICY)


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
    from control import enabled
    if not enabled(base):
        return '\u26aa Guard OFF | QA off' if status else ''
    if not status:
        from qa import hook as qa_hook, POLICY as QA_GATE_POLICY
        try:
            qa_result = qa_hook(data, base)
        except Exception:
            # Unknown QA must never become an approval, while preserving interrupt/stop-loop safety.
            qa_result = None
            if data.get('hook_event_name') == 'Stop' and not data.get('stop_hook_active'):
                qa_result = {'decision': 'block', 'reason': 'QA unavailable: inspect the Guard QA state and report incomplete work. Do not claim approval.'}
            elif data.get('hook_event_name') in ('SessionStart', 'SubagentStart'):
                qa_result = {'hookSpecificOutput': {'hookEventName': data['hook_event_name'],
                             'additionalContext': 'QA unavailable. No approval has been established. ' + QA_GATE_POLICY}}
        if qa_result:
            return json.dumps(qa_result, ensure_ascii=False)
    if not status and data.get('hook_event_name') in ('PostToolUse','PostToolUseFailure') and data.get('tool_name') in ('Bash','PowerShell'):
        from resources import release
        response=data.get('tool_response') or {}
        unfinished=bool(data.get('is_interrupt') or (data.get('tool_input') or {}).get('run_in_background'))
        if isinstance(response,dict):
            unfinished=unfinished or any(response.get(k) for k in ('interrupted','backgroundTaskId','background_task_id','task_id','isAsync'))
        if data.get('hook_event_name')=='PostToolUseFailure' and re.search(r'timeout|timed out|interrupt|background',str(data.get('error','')),re.I):
            unfinished=True
        if not unfinished:
            release(base,data.get('tool_use_id',''),data.get('session_id',''))
    if not status and data.get('hook_event_name')=='PreToolUse':
        from resources import pre_tool
        try:
            resource_result=pre_tool(data,base)
        except Exception as exc:
            from resources import ResourceBusy
            reason=str(exc) if isinstance(exc,ResourceBusy) else 'Resource admission could not be verified. Check the local adapter/configuration; do not bypass the guard.'
            return json.dumps({'hookSpecificOutput':{'hookEventName':'PreToolUse','permissionDecision':'deny',
                              'permissionDecisionReason':reason+' Delay resource work rather than reducing QA.'}})
        if resource_result:
            return json.dumps(resource_result)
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
                notice = 'Efficiency Guard active: advice is optional; required checks still apply. ' + QA_POLICY + ' '
                notice += (QA_GATE_POLICY + f' QA session ID: {sid}. Requirements CLI: "{Path(sys.executable).as_posix()}" '
                           f'"{(base / "qa.py").as_posix()}" begin --project "{data.get("cwd") or "."}" '
                           f'--session "{sid}" --requirements <JSON-file>. Read the qa-workflow skill reference. ')
                notice += 'Respect enabled Resource Guard adapters and shared slots. Run managed starts/builds in foreground; if denied, wait or arrange approved capacity. Never skip QA or bypass a resource denial. '
                notice += (f'Quality measurement is available through "{Path(sys.executable).as_posix()}" '
                           f'"{(base / "quality.py").as_posix()}". When concrete QA findings, delivery, escaped bugs or '
                           'actual rework become known, use its record command with the canonical project root, release ID, '
                           'stable event/bug IDs and evidence reference. Read the quality-measurement skill reference when needed. '
                           'Never infer missing counts or minutes, mark coverage complete without explicit confirmation, '
                           'or use these metrics to reduce QA. Do not scan unrelated projects. ')
                if data.get('source', 'startup') in ('startup', 'clear'):
                    notice += 'Briefly state once in the first response of this session: **Claude Efficiency Guard active.** '
                if cfg['auto_handover']:
                    base.joinpath('handover').mkdir(parents=True, exist_ok=True)
                    notice += ('Prepare a substantive handover automatically at a clear task boundary without requiring manual skill activation '
                               '(previous task completed or explicitly parked, next request concerns different work). '
                               'Assess this from the conversation; when uncertain, continue the current task. '
                               + 'Only when such a boundary or a later context signal occurs, apply the following: '
                               + handover_instruction(handover, 'clear task boundary or context signal'))
                else:
                    notice += 'Automatic handovers are disabled in config.json; create them only when explicitly requested.'
            elif event == 'UserPromptSubmit':
                if cfg['auto_handover']:
                    if boundary(data.get('prompt', '')):
                        notice = handover_instruction(handover, 'explicit task boundary')
                        handover_notice = True
                    else:
                        # Short model-side semantic check; no additional model call or transcript scan.
                        notice = (f'Assess whether this prompt marks a clear task boundary. Only then update the substantive '
                                  f'handover at {handover} following the Guard instructions. When uncertain, do not abandon the task; '
                                  'preserve tests, open work and uncertainties. Never clear context yourself.')
            elif event == 'PreToolUse':
                if tool in ('Write', 'Edit') and inp.get('file_path'):
                    if Path(inp['file_path']).resolve() == handover:
                        ps['handover_write_attempted_at'] = time.time()
                if tool == 'Read':
                    name, sig = fingerprint(inp)
                    if name and ps['reads'].get(name) == sig:
                        notice = 'For non-QA work only: this range was read earlier and file metadata is unchanged. Consider reusing the earlier result; metadata does not prove unchanged content. QA rereads and independent investigation are exempt; never reduce them for efficiency. Reading again remains allowed.'
                elif tool in ('Agent', 'Task'):
                    if ps['agents'] >= cfg['agent_warning_count']:
                        # Do not classify roles from free text or discourage an unidentified QA agent.
                        notice = QA_POLICY
                elif tool in ('Bash', 'PowerShell'):
                    command = inp.get('command', '')
                    if command and key(command) in ps['commands']:
                        notice = 'For non-QA work only: this shell command was executed earlier. Check its previous result and changed inputs before repeating it. This does not prove a test result. QA verification, independent checks and their reruns are exempt; never reduce them for efficiency. Required checks and necessary reruns still apply.'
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
                notice = handover_instruction(handover, 'previously requested handover has not been written')
                handover_notice = True
                stop_continue = True
                ps['handover_stop_retry_used'] = True
            if event in ('PreCompact', 'SessionEnd', 'Stop'):
                snapshot = {'warning': 'Mechanical snapshot; not a substantive handover or proof of completion.',
                            'counts': state['counts'], 'usage': state['usage'], 'updated': time.time()}
                atomic(metrics / (ident + '-snapshot.json'), json.dumps(snapshot, indent=2))
                report = '# Efficiency Guard session report\n\n' + json.dumps(snapshot, indent=2) + '\n\nNotices issued: ' + str(len(state['notices'])) + '\nNo measured token savings; coverage of subagents and external file changes is incomplete.\n'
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
        from qa import status as qa_status
        try:
            qa_state = qa_status(base, data.get('cwd') or data.get('workspace', {}).get('current_dir') or '.', sid)['status']
        except Exception:
            qa_state = 'unavailable'
        icon = '\u2705' if qa_state == 'passed' else '\u23f3' if qa_state in ('pending', 'stale') else '\u26a0' if qa_state in ('blocked', 'unavailable') else '\u2014'
        parts = ['\U0001f7e2 Guard ON', f'{icon} QA {qa_state}', 'context: ' + (str(pct) + '%' if pct is not None else 'unknown')]
        for label, field in [('5h', 'five_hour'), ('7d', 'seven_day')]:
            val = u.get('rate_limits', {}).get(field, {}).get('used_percentage')
            if val is not None:
                parts.append(f'{label}: {val}% used')
        return ' | '.join(parts)
    if emit:
        if stop_continue:
            # Compatible with the installed client: one bounded continuation, never a tool denial.
            return json.dumps({'decision': 'block', 'reason': notice}, ensure_ascii=False)
        return json.dumps({'hookSpecificOutput': {'hookEventName': event, 'additionalContext': notice}}, ensure_ascii=False)
    return ''


def main():
    # Hook stdout is a UTF-8 protocol even when Windows' console code page is not.
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser()
    parser.add_argument('--version',action='version',version='Claude Efficiency Guard '+VERSION)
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
        if args.status:
            print('\u26a0 Guard unavailable | QA unknown')
        print('Efficiency Guard: local measurements unavailable.', file=sys.stderr)


if __name__ == '__main__':
    main()
