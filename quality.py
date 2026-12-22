"""Local, evidence-based quality measurements. No network or automatic estimates."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
from guard_version import VERSION

BASE = Path(__file__).resolve().parent
KINDS = ('finding', 'delivery', 'escape', 'rework', 'coverage', 'void')


def timestamp(value=None):
    value = value or datetime.now(timezone.utc).isoformat()
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('Timestamps must include a timezone, for example 2026-12-22T10:00:00Z.')
    if parsed > datetime.now(timezone.utc):
        raise ValueError('Future observations are not measurements.')
    return parsed.astimezone(timezone.utc).isoformat(timespec='microseconds')


def project_id(path):
    return os.path.normcase(str(Path(path).resolve()))


def connect(base):
    folder = base / 'quality'
    folder.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(folder / 'quality.sqlite3', timeout=5)
    db.row_factory = sqlite3.Row
    db.execute('''CREATE TABLE IF NOT EXISTS events (
        project TEXT, release TEXT, id TEXT, kind TEXT, subject TEXT,
        occurred_at TEXT, minutes INTEGER, reference TEXT,
        PRIMARY KEY(project,id))''')
    return db


def active(rows):
    voided = {r['subject'] for r in rows if r['kind'] == 'void'}
    return [dict(r) for r in rows if r['kind'] != 'void' and r['id'] not in voided]


def record(base, project, release, event_id, kind, subject='', at=None, minutes=None, reference=''):
    if kind not in KINDS or not all(str(v).strip() for v in (release, event_id, reference)):
        raise ValueError('A valid kind, release, unique event ID and evidence reference are required.')
    at = timestamp(at)
    project = project_id(project)
    if kind in ('finding', 'escape', 'rework', 'void', 'coverage') and not subject.strip():
        raise ValueError('This event requires a subject: bug ID, coverage area, or event ID to void.')
    if kind == 'coverage' and subject not in ('qa', 'escapes', 'rework'):
        raise ValueError('Coverage area must be qa, escapes, or rework.')
    if kind == 'rework':
        if type(minutes) is not int or minutes <= 0:
            raise ValueError('Rework requires positive actual minutes, not an estimate.')
    elif minutes is not None:
        raise ValueError('Minutes are allowed only for rework.')
    item = dict(project=project, release=release, id=event_id, kind=kind,
                subject=subject, occurred_at=at, minutes=minutes, reference=reference)
    with closing(connect(base)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        previous = db.execute('SELECT * FROM events WHERE project=? AND id=?', (project,event_id)).fetchone()
        if previous:
            if dict(previous) != item:
                raise ValueError('Event ID already exists with different data; void it and use a new ID.')
            return {'created':False, 'event':item}
        rows = db.execute('SELECT * FROM events WHERE project=? AND release=?', (project,release)).fetchall()
        entries = active(rows)
        delivery = next((e for e in entries if e['kind']=='delivery'), None)
        if kind == 'delivery':
            if delivery:
                raise ValueError('This release already has a delivery event.')
            if any(e['kind']=='finding' and e['occurred_at'] >= at for e in entries):
                raise ValueError('Delivery must be later than pre-delivery QA findings.')
        if kind == 'finding':
            if delivery and at >= delivery['occurred_at']:
                raise ValueError('A QA finding must precede delivery; use escape for a post-delivery bug.')
        if kind in ('finding','escape') and any(e['kind']==kind and e['subject']==subject for e in entries):
            raise ValueError('This bug is already recorded in this category for the release.')
        if kind == 'escape' and (not delivery or at < delivery['occurred_at']):
            raise ValueError('An escaped bug requires a delivery event and a discovery time at or after delivery.')
        if kind == 'coverage' and subject=='escapes' and (not delivery or at < delivery['occurred_at']):
            raise ValueError('Escaped-bug coverage requires a delivery event and a cutoff at or after delivery.')
        if kind == 'rework':
            bugs = [e for e in entries if e['kind'] in ('finding','escape') and e['subject']==subject]
            if not bugs or at < min(e['occurred_at'] for e in bugs):
                raise ValueError('Rework must reference a recorded bug and cannot precede its discovery.')
        if kind == 'void':
            target = next((e for e in entries if e['id']==subject), None)
            if not target:
                raise ValueError('Void must reference an active event in this release; voids cannot be voided.')
            if target['occurred_at'] > at:
                raise ValueError('A correction cannot precede the event it corrects.')
            if target['kind']=='delivery' and any(e['kind']=='escape' for e in entries):
                raise ValueError('Void escaped bugs before voiding their delivery event.')
            if target['kind'] in ('finding','escape'):
                other_bug = any(e['kind'] in ('finding','escape') and e['subject']==target['subject'] and e['id']!=target['id'] for e in entries)
                if not other_bug and any(e['kind']=='rework' and e['subject']==target['subject'] for e in entries):
                    raise ValueError('Void linked rework before voiding the last observation of its bug.')
        db.execute('INSERT INTO events VALUES (:project,:release,:id,:kind,:subject,:occurred_at,:minutes,:reference)',item)
    return {'created':True, 'event':item}


def reports(base, project=None):
    path = base/'quality/quality.sqlite3'
    if not path.exists():
        return []
    with closing(connect(base)) as db:
        if project is None:
            rows = db.execute('SELECT * FROM events ORDER BY project,release,occurred_at,id').fetchall()
        else:
            rows = db.execute('SELECT * FROM events WHERE project=? ORDER BY release,occurred_at,id',(project_id(project),)).fetchall()
    results = []
    for pid, release in sorted({(r['project'],r['release']) for r in rows}):
        entries = active([r for r in rows if r['project']==pid and r['release']==release])
        result = {'project':pid,'release':release,'delivery':next((e for e in entries if e['kind']=='delivery'),None)}
        result['corrections'] = [dict(r) for r in rows if r['project']==pid and r['release']==release and r['kind']=='void']
        for area,kind in (('qa','finding'),('escapes','escape'),('rework','rework')):
            observations = [e for e in entries if e['kind']==kind]
            coverage = max((e for e in entries if e['kind']=='coverage' and e['subject']==area),
                           key=lambda e:e['occurred_at'],default=None)
            cutoff = coverage['occurred_at'] if coverage else None
            measured = [e for e in observations if cutoff and e['occurred_at']<=cutoff]
            def value(items):
                return sum(e['minutes'] for e in items) if area=='rework' else len(items)
            result[area] = {'observed':value(observations),'confirmed_value_through_cutoff':value(measured) if coverage else None,
                            'coverage_through':cutoff,'coverage_reference':coverage['reference'] if coverage else None,
                            'unit':'minutes' if area=='rework' else 'bugs','events':observations}
        rework = result['rework']['events']
        escaped = {e['subject'] for e in result['escapes']['events']}
        result['rework']['observed_minutes_for_escaped_bugs'] = sum(e['minutes'] for e in rework if e['subject'] in escaped)
        result['known_pre_delivery_bugs_also_escaped'] = sorted({e['subject'] for e in result['qa']['events']} & escaped)
        results.append(result)
    return results


def markdown(data):
    lines = ['# Quality report', '', 'Recorded observations are not complete totals. Unknown coverage is not zero.',
             'Confirmed values apply only through their stated cutoff; later observations are listed separately.',
             'These measurements never justify reducing QA roles or independent review.', '']
    if not data:
        return '\n'.join(lines+['No quality observations recorded. QA findings, escapes and rework are unknown.'])
    for row in data:
        lines += [f"## {row['project']} / {row['release']}", '', '| Metric | Recorded | Confirmed through cutoff | Cutoff (UTC) |', '| --- | ---: | ---: | --- |']
        for area,label in (('qa','QA findings before delivery'),('escapes','Escaped bugs'),('rework','Actual rework minutes')):
            metric = row[area]
            confirmed = metric['confirmed_value_through_cutoff']
            lines.append(f"| {label} | {metric['observed']} | {confirmed if confirmed is not None else 'unknown'} | {metric['coverage_through'] or 'unknown'} |")
        lines += ['', f"Recorded rework on escaped bugs: {row['rework']['observed_minutes_for_escaped_bugs']} minutes.", '']
        if not row['delivery']:
            lines += ['No delivery recorded: QA findings belong to an undelivered or unclassified release.', '']
        for area in ('qa','escapes','rework'):
            for e in row[area]['events']:
                ref = e['reference'].replace('\n',' ').replace('\r',' ')
                lines.append(f"- {area}: {e['subject']} at {e['occurred_at']} - {ref}" + (f" ({e['minutes']} actual minutes)" if e['kind']=='rework' else ''))
        if row['known_pre_delivery_bugs_also_escaped']:
            lines += ['', 'Known before delivery and also escaped: '+', '.join(row['known_pre_delivery_bugs_also_escaped'])]
        for correction in row['corrections']:
            lines.append(f"- Correction {correction['id']}: voided {correction['subject']} - {correction['reference']}")
        lines.append('')
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version',action='version',version='Claude Efficiency Guard '+VERSION)
    parser.add_argument('--data-dir',type=Path,default=BASE,help='Guard installation directory, not the database filename.')
    sub = parser.add_subparsers(dest='command',required=True)
    add = sub.add_parser('record')
    add.add_argument('--project',type=Path,required=True,help='Use the same canonical project root for every entry.')
    add.add_argument('--release',required=True)
    add.add_argument('--id',required=True,help='Stable unique event ID; provide --at for exact idempotent replays.')
    add.add_argument('--kind',choices=KINDS,required=True)
    add.add_argument('--subject',default='',help='Bug ID, coverage area, or event ID to void.')
    add.add_argument('--at',help='Actual observation time, with timezone; defaults to now.')
    add.add_argument('--minutes',type=int)
    add.add_argument('--reference',required=True,help='Evidence reference or explicit user confirmation; do not include secrets.')
    show = sub.add_parser('report')
    group = show.add_mutually_exclusive_group(required=True)
    group.add_argument('--project',type=Path)
    group.add_argument('--all',action='store_true')
    show.add_argument('--format',choices=('json','markdown'),default='markdown')
    args = parser.parse_args()
    try:
        if args.command=='record':
            result = record(args.data_dir,args.project,args.release,args.id,args.kind,args.subject,args.at,args.minutes,args.reference)
            print(json.dumps(result,indent=2))
        else:
            data = reports(args.data_dir,args.project)
            print(json.dumps(data,indent=2) if args.format=='json' else markdown(data))
    except (ValueError, sqlite3.Error, OSError) as exc:
        parser.exit(1,f'Quality record error: {exc}\n')


if __name__=='__main__':
    main()
