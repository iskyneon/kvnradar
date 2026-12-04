"""Read-only statistical reports from existing KVNRadar SQLite history.

Counts are observations, not uptime minutes. No demo figures or external calls.
"""
from datetime import datetime, timedelta, timezone
import heapq
import itertools
import sqlite3

REACHABLE_KINDS = frozenset(('icmp', 'tcp', 'tls', 'http_plain', 'http_status', 'http_content', 'ssl_vpn'))
WARNING_STATUSES = frozenset(('SHORT_RESPONSE',))
MAX_EVENTS = 100


def classification(raw):
    status = str(raw or '')
    if status.startswith('OK_') or status == 'TLS_CERT_EXPIRING':
        return 'success'
    if status in WARNING_STATUSES or status.startswith(('INCONCLUSIVE', 'NOT_TESTABLE', 'STALE')):
        return 'warn'
    return 'fail'


def parse_days(raw):
    try:
        days = int(raw)
    except (TypeError, ValueError):
        raise ValueError('Invalid report period') from None
    if days not in (7, 30, 60):
        raise ValueError('Report period must be 7, 30 or 60 days')
    return days


def parse_datetime(value):
    try:
        parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return (parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc))
    except (ValueError, TypeError, AttributeError):
        return None


def collect(connect, days=30, now=None):
    """Gather 7/30/60-day aggregates, agent counts and transition-based events.

    Stream measurements instead of using fetchall: memory scales with report groups,
    not measurement volume. Transactions are read-only and no tables are changed.
    """
    days = parse_days(days)
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    end = now.astimezone(timezone.utc)
    start = end.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
    since = start.isoformat(timespec='seconds')
    until = end.isoformat(timespec='seconds')
    by_probe = {}
    by_central = {}
    event_heap = []
    sequence = itertools.count()
    def add_event(event):
        item = (event['timestamp'], next(sequence), event)
        if len(event_heap) < MAX_EVENTS:
            heapq.heappush(event_heap, item)
        elif item[0] > event_heap[0][0]:
            heapq.heapreplace(event_heap, item)
    previous_probe = {}
    previous_central = {}
    historical_agents = set()
    with connect() as db:
        resources = [dict(x) for x in db.execute('SELECT id,name FROM resources ORDER BY name COLLATE NOCASE')]
        resource_names = {r['id']: r['name'] for r in resources}
        known = {x['id'] for x in resources}
        # The query walks the existing received_at index. The ordered result
        # is streamed to avoid copying hundreds of thousands of measurements.
        iterator = db.execute('''
            SELECT agent,target,status,received_at
              FROM measurements
             WHERE received_at >= ? AND received_at <= ?
             ORDER BY target,agent,received_at
        ''', (since, until))
        for row in iterator:
            target = row['target']
            if '--' not in target:
                continue
            resource_id, kind = target.rsplit('--', 1)
            if resource_id not in known:
                continue
            agent = row['agent']
            timestamp = parse_datetime(row['received_at'])
            if not timestamp or not (start <= timestamp <= end):
                continue
            day = timestamp.date().isoformat()
            historical_agents.add(agent)
            k = (day, resource_id, agent)
            stats = by_probe.setdefault(k, {'date': day, 'resource_id': resource_id,
                                             'server': resource_names[resource_id], 'agent': agent,
                                             'success': 0, 'warn': 0, 'fail': 0, 'episodes': 0,
                                             'rip': 0, 'rdo': 0})
            state = classification(row['status'])
            stats[state] += 1
            key = (agent, target)
            was = previous_probe.get(key)
            if kind in REACHABLE_KINDS and state == 'fail' and was != 'fail':
                stats['episodes'] += 1
                add_event({'date': day, 'hour': timestamp.strftime('%H:%M'),
                                   'timestamp': timestamp.isoformat(), 'resource_id': resource_id,
                                   'server': resource_names[resource_id], 'agent': agent,
                                   'type': 'eventOutage', 'check': kind.upper(),
                                   'status': row['status']})
            elif kind in REACHABLE_KINDS and state == 'success' and was == 'fail':
                add_event({'date': day, 'hour': timestamp.strftime('%H:%M'),
                                   'timestamp': timestamp.isoformat(), 'resource_id': resource_id,
                                   'server': resource_names[resource_id], 'agent': agent,
                                   'type': 'eventRecovered', 'check': kind.upper(),
                                   'status': row['status']})
            elif state == 'warn' and was != 'warn':
                add_event({'date': day, 'hour': timestamp.strftime('%H:%M'),
                                   'timestamp': timestamp.isoformat(), 'resource_id': resource_id,
                                   'server': resource_names[resource_id], 'agent': agent,
                                   'type': 'eventIssue', 'check': kind.upper(),
                                   'status': row['status']})
            previous_probe[key] = state
        history = db.execute('''
            SELECT resource_id,rip_status,rdo_status,checked_at
              FROM central_resource_check_history
             WHERE checked_at >= ? AND checked_at <= ?
             ORDER BY resource_id,checked_at
        ''', (since, until))
        for row in history:
            rid = row['resource_id']
            if rid not in known:
                continue
            timestamp = parse_datetime(row['checked_at'])
            if not timestamp or not (start <= timestamp <= end):
                continue
            day = timestamp.date().isoformat()
            key = (day, rid)
            stats = by_central.setdefault(key, {'date': day, 'resource_id': rid,
                                                'server': resource_names[rid], 'agent': 'Central',
                                                'rip': 0, 'rdo': 0})
            old = previous_central.get(rid, ('UNKNOWN', 'UNKNOWN'))
            for i, (kind, status) in enumerate((('rip', row['rip_status']), ('rdo', row['rdo_status']))):
                if status == 'BAN':
                    stats[kind] += 1
                    if old[i] != 'BAN':
                        add_event({'date': day, 'hour': timestamp.strftime('%H:%M'),
                                           'timestamp': timestamp.isoformat(), 'resource_id': rid,
                                           'server': resource_names[rid], 'agent': 'Central',
                                           'type': 'eventBlock', 'check': kind.upper(),
                                           'status': status})
            previous_central[rid] = (row['rip_status'], row['rdo_status'])
        aliases = {x['agent']: x['short_name'] for x in db.execute('SELECT agent,short_name FROM agent_short_names')}
    event_rows = [item[2] for item in sorted(event_heap, reverse=True)]
    return {'days': days, 'generated_at': end.isoformat(), 'resources': resources,
            'agents': [{'id': a, 'label': aliases.get(a, a[:2].upper())} for a in sorted(historical_agents)],
            'records': list(by_probe.values()), 'centralRecords': list(by_central.values()),
            'events': event_rows,
            'definitions': {'sla': 'successful / (successful + warnings + failures)',
                            'block_observations': 'RIP/RDO BAN scan records, not unique incidents',
                            'episodes': 'failure runs per agent, resource and reachable check',
                            'period_timezone': 'UTC'}}
