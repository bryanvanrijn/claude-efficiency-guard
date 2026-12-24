"""Independent QA lifecycle. Hook observations, not a parent-agent approval CLI."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
import uuid

BASE = Path(__file__).resolve().parent
REVIEWER = 'efficiency-qa'
POLICY = ('For programming work, register the complete agreed requirements using qa.py begin before implementation. '
          'Use the dedicated efficiency-qa subagent for independent review of the final code and actual test evidence. '
          'Resolve every finding and rerun review after changes. No placeholders, hidden deferrals, weakened tests or '
          'shortcuts. If blocked, explicitly report incomplete work; never claim completion or QA approval. '
          'The reviewer must compare the original request and project instructions against the registered requirements. '
          'A green test run alone does not establish completeness. Existing project QA remains required.')


def project_id(project):
    return os.path.normcase(str(Path(project).resolve()))


def connect(base):
    folder = base / 'qa-gate'
    folder.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(folder / 'reviews.sqlite3', timeout=2)
    db.execute('CREATE TABLE IF NOT EXISTS tasks (project TEXT, session TEXT, state TEXT, PRIMARY KEY(project,session))')
    return db


def get(db, project, session):
    row = db.execute('SELECT state FROM tasks WHERE project=? AND session=?', (project, session)).fetchone()
    return json.loads(row[0]) if row else None


def put(db, project, session, state):
    db.execute('INSERT OR REPLACE INTO tasks VALUES (?,?,?)', (project, session, json.dumps(state)))


def git(project, *args):
    result = subprocess.run(['git', '-c', 'core.fsmonitor=false', '-c', 'core.hooksPath=', *args],
                            cwd=project, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=4)
    if result.returncode:
        raise ValueError('QA cannot fingerprint this Git working tree. Report verification as unavailable.')
    if len(result.stdout) > 32 * 1024 * 1024:
        raise ValueError('QA diff exceeds the bounded snapshot size; verification is unavailable.')
    return result.stdout


def fingerprint(project):
    """Include revision, staged/unstaged changes and non-ignored untracked content."""
    project = project_id(project)
    root = os.fsdecode(git(project, 'rev-parse', '--show-toplevel')).strip()
    h = hashlib.sha256()
    h.update(git(root, 'rev-parse', '--verify', 'HEAD'))
    h.update(git(root, 'diff', 'HEAD', '--binary', '--no-ext-diff', '--no-textconv'))
    total = 0
    for raw in sorted(git(root, 'ls-files', '--others', '--exclude-standard', '-z').split(b'\0')):
        if not raw:
            continue
        path = Path(root) / os.fsdecode(raw)
        if path.is_symlink():
            content = os.fsencode(os.readlink(path))
        else:
            with path.open('rb') as stream:
                content = stream.read(16 * 1024 * 1024 + 1)
        total += len(content)
        if len(content) > 16 * 1024 * 1024 or total > 32 * 1024 * 1024:
            raise ValueError('Untracked files exceed the bounded QA snapshot size.')
        h.update(raw + b'\0' + hashlib.sha256(content).digest())
    return h.hexdigest()


def fresh():
    return {'id': str(uuid.uuid4()), 'requirements': [], 'status': 'pending', 'generation': 0,
            'reviewers': {}, 'history': [], 'created_at': time.time()}


def begin(base, project, session, requirements):
    if (not session or not isinstance(requirements, list) or not requirements or len(requirements) > 100
            or any(not isinstance(r, str) or not r.strip() or len(r) > 4000 for r in requirements)):
        raise ValueError('Provide a session ID and 1-100 complete, nonempty requirements (JSON string array).')
    project = project_id(project)
    snapshot = fingerprint(project)
    with closing(connect(base)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        old = get(db, project, session)
        if (old and old['requirements']
                and (old['status'] != 'passed' or old.get('approved_snapshot') != snapshot)):
            raise ValueError('The current task is not approved. Finish it; use amend for additional requirements.')
        state = fresh()
        if old:
            state['history'] = old.get('history', []) + [{k: v for k, v in old.items() if k != 'history'}]
        state.update(requirements=[{'id': f'R{i+1}', 'text': r.strip()} for i, r in enumerate(requirements)],
                     baseline=snapshot)
        put(db, project, session, state)
        return state


def amend(base, project, session, requirements):
    if (not isinstance(requirements, list) or not requirements
            or any(not isinstance(r, str) or not r.strip() or len(r) > 4000 for r in requirements)):
        raise ValueError('Supply additional nonempty requirements, not a replacement scope.')
    project = project_id(project)
    with closing(connect(base)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        state = get(db, project, session)
        if not state or not state['requirements'] or len(state['requirements']) + len(requirements) > 100:
            raise ValueError('Begin a task first; maximum 100 requirements.')
        for text in requirements:
            state['requirements'].append({'id': f'R{len(state["requirements"])+1}', 'text': text.strip()})
        invalidate(state)
        put(db, project, session, state)
        return state


def invalidate(state):
    state['generation'] += 1
    state['status'] = 'pending'
    state.pop('approved_snapshot', None)
    state.pop('stop_notice', None)


def status(base, project, session):
    path = base / 'qa-gate' / 'reviews.sqlite3'
    if not path.exists():
        return {'status': 'idle'}
    with closing(connect(base)) as db:
        state = get(db, project_id(project), session)
    if not state:
        return {'status': 'idle'}
    if state['status'] == 'passed':
        try:
            if fingerprint(project) != state.get('approved_snapshot'):
                return dict(state, status='stale')
        except (OSError, ValueError, subprocess.SubprocessError):
            return dict(state, status='unavailable')
    return state


def report_payload(text):
    text = text.strip()
    if text.startswith('```json') and text.endswith('```'):
        text = text[7:-3].strip()
    report = json.loads(text)
    if not isinstance(report, dict):
        raise ValueError('Expected a QA report object.')
    return report


def validate(report, requirements):
    rows = report.get('requirements')
    if (not isinstance(rows, list) or len(rows) != len(requirements)
            or any(not isinstance(r, dict) or not isinstance(r.get('id'), str) for r in rows)
            or {r.get('id') for r in rows if isinstance(r, dict)} != {r['id'] for r in requirements}
            or any(not isinstance(r, dict) or r.get('status') != 'pass'
                   or not isinstance(r.get('evidence'), str) or not r['evidence'].strip() for r in rows)):
        return False
    checks = report.get('checks')
    return (report.get('verdict') == 'pass' and report.get('scope_complete') is True
            and report.get('findings') == [] and isinstance(checks, list) and bool(checks)
            and all(isinstance(c, dict) and c.get('result') == 'pass'
                    and isinstance(c.get('command'), str) and c['command'].strip()
                    and isinstance(c.get('evidence'), str) and c['evidence'].strip() for c in checks))


def hook(data, base):
    """No inferred approval from Agent counts, parent claims or a report file."""
    event = data.get('hook_event_name')
    session = data.get('session_id')
    if not session:
        return None
    project = project_id(data.get('cwd') or '.')
    tool = data.get('tool_name')
    # SubagentStop identifies the finishing child; other child hooks are not parent stops.
    if event == 'Stop' and data.get('agent_id'):
        return None
    watched = event in ('SessionStart', 'PreToolUse', 'PostToolUse', 'SubagentStart', 'SubagentStop', 'Stop')
    if not watched:
        return None
    is_reviewer = data.get('agent_type') == REVIEWER
    with closing(connect(base)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        state = get(db, project, session)
        if event == 'SessionStart' or (event == 'PreToolUse' and tool in ('Bash', 'PowerShell', 'Write', 'Edit', 'NotebookEdit')):
            if state is None:
                try:
                    state = fresh()
                    state.update(status='idle', baseline=fingerprint(project))
                except (ValueError, OSError, subprocess.SubprocessError):
                    state = fresh()
                    state.update(status='idle', baseline=None)
            if event == 'PreToolUse' and tool in ('Write', 'Edit', 'NotebookEdit'):
                raw = (data.get('tool_input') or {}).get('file_path') or (data.get('tool_input') or {}).get('notebook_path')
                if raw and not Path(raw).resolve().is_relative_to(base.resolve()):
                    # Invalidate before the operation, including failed writes: never accept stale QA.
                    invalidate(state)
        if state is None:
            if event != 'SubagentStart' or not is_reviewer:
                return None
            state = fresh()
        if (event in ('Stop', 'SubagentStart', 'SubagentStop')
                or (event == 'PostToolUse' and tool in ('Bash', 'PowerShell', 'Write', 'Edit', 'NotebookEdit', 'Agent', 'Task'))):
            try:
                snapshot = fingerprint(project)
                if snapshot != state.get('baseline'):
                    invalidate(state)
                    state['baseline'] = snapshot
                state.pop('snapshot_error', None)
            except (ValueError, OSError, subprocess.SubprocessError):
                snapshot = None
                state['snapshot_error'] = True
                if state['status'] == 'passed':
                    invalidate(state)
        result = None
        if event == 'SubagentStart' and is_reviewer:
            agent = data.get('agent_id')
            if agent:
                state['reviewers'][agent] = {'snapshot': snapshot, 'generation': state['generation'], 'task': state['id']}
            context = {'task_id': state['id'], 'requirements': state['requirements'], 'snapshot': snapshot,
                       'generation': state['generation']}
            result = {'hookSpecificOutput': {'hookEventName': event,
                      'additionalContext': 'Independent QA scope from Guard: ' + json.dumps(context) + '. ' + POLICY}}
        elif event == 'SubagentStop' and is_reviewer:
            observation = state['reviewers'].pop(data.get('agent_id'), None)
            try:
                report = report_payload(data.get('last_assistant_message') or '')
            except (ValueError, TypeError):
                report = {'verdict': 'blocked', 'reason': 'Missing or invalid structured reviewer report.'}
            passed = (observation is not None and snapshot is not None and bool(state['requirements'])
                      and observation == {'snapshot': snapshot, 'generation': state['generation'], 'task': state['id']}
                      and report.get('task_id') == state['id'] and validate(report, state['requirements']))
            state['status'] = 'passed' if passed else 'blocked'
            state['report'] = report
            state['reviewed_at'] = time.time()
            state['reviewer_id'] = data.get('agent_id')
            if passed:
                state['approved_snapshot'] = snapshot
            else:
                state.pop('approved_snapshot', None)
        elif event == 'Stop' and state['status'] not in ('idle', 'passed'):
            # One corrective continuation per generation. Do not trap a user asking for help/approval in a stop loop.
            if not data.get('stop_hook_active') and not data.get('background_tasks') and state.get('stop_notice') != state['generation']:
                state['stop_notice'] = state['generation']
                result = {'decision': 'block', 'reason': (
                    'QA NOT APPROVED. Complete the agreed requirements and run the efficiency-qa reviewer with the '
                    'original request and test evidence. Fix findings, then rerun review. If permissions, dependencies '
                    'or user decisions block progress, report the task as incomplete with the exact blocker. Do not '
                    'claim completion. This continuation is bounded; lack of another block is not QA approval. '
                    f'Session ID: {session}. ' + POLICY)}
        put(db, project, session, state)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-dir', type=Path, default=BASE)
    sub = parser.add_subparsers(dest='action', required=True)
    for action in ('begin', 'amend', 'status'):
        p = sub.add_parser(action)
        p.add_argument('--project', required=True)
        p.add_argument('--session', required=True)
        if action != 'status':
            p.add_argument('--requirements', type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == 'status':
            value = status(args.data_dir, args.project, args.session)
        else:
            if args.requirements.stat().st_size > 512_000:
                raise ValueError('Requirements file is too large.')
            requirements = json.loads(args.requirements.read_text(encoding='utf-8-sig'))
            value = (begin if args.action == 'begin' else amend)(args.data_dir, args.project, args.session, requirements)
        print(json.dumps(value, indent=2))
    except (ValueError, OSError, sqlite3.Error, subprocess.SubprocessError) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
