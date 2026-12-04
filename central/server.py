#!/usr/bin/env python3
"""KVNRadar MVP coordinator; Python standard library, persistent SQLite."""
import base64
import hmac
import json
import re
import ipaddress
import os
import sqlite3
import socket
import threading
import time
import urllib.request
from urllib.parse import urlparse, parse_qs
import urllib.error
import blocklists
import agent_aliases
import email_notifications
import kvn_inspect as inspect_jobs
import reports
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DB = os.getenv('DB_PATH', '/data/watch.sqlite3')
CONFIG = os.getenv('WATCH_CONFIG', '/app/config/targets.json')
AGENTS = os.getenv('AGENTS_FILE', '/app/config/agents.json')
LOCK = threading.RLock()
MAX_BODY = 1024 * 1024
CENTRAL_SCAN_STATE={'requested':0,'fulfilled':0,'completed':0.0,'running':False,'error':''}
CENTRAL_SCAN_GUARD=threading.Lock()

def now(): return datetime.now(timezone.utc).isoformat(timespec='seconds')
def readjson(path):
    with open(path, encoding='utf-8') as f: return json.load(f)
def active_agent_credentials():
    configured=readjson(AGENTS)
    with connect() as c:
        revoked={row['agent'] for row in c.execute('SELECT agent FROM revoked_agents')}
    return {name:token for name,token in configured.items() if name not in revoked}
def connect():
    con = sqlite3.connect(DB, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA busy_timeout=15000')
    return con

# Keeping this separate from SQLite auto_vacuum: VACUUM rebuilds the database and
# can reclaim pages after explicitly deleted history. It does NOT trim live data.
VACUUM_INTERVAL = max(0, int(os.getenv('SQLITE_VACUUM_INTERVAL_SECONDS', '86400')))
VACUUM_WAKE = threading.Event()
VACUUM_GUARD = threading.Lock()
VACUUM_STATE = {'running': False, 'error': ''}
HISTORY_TABLES = ('measurements', 'central_resource_check_history', 'inspect_jobs', 'notification_failures')

def maintenance_status():
    with connect() as c:
        last = c.execute("SELECT value FROM settings WHERE key='sqlite_last_vacuum_at'").fetchone()
        counts = {table: c.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0] for table in HISTORY_TABLES}
        # SQLite PRAGMA reports allocated pages even with WAL enabled.
        page_count = c.execute('PRAGMA page_count').fetchone()[0]
        page_size = c.execute('PRAGMA page_size').fetchone()[0]
        free_pages = c.execute('PRAGMA freelist_count').fetchone()[0]
    return {'interval_seconds': VACUUM_INTERVAL, 'last_vacuum_at': last[0] if last else None,
            'db_bytes': page_count * page_size, 'free_bytes': free_pages * page_size,
            'history_counts': counts, 'vacuum_running': VACUUM_STATE['running'],
            'vacuum_error': VACUUM_STATE['error']}

def clear_history():
    # Preserve resource definitions, current RIP/RDO checks, agent state,
    # incidents, blocklist feeds, notification outbox and all settings.
    with LOCK, connect() as c:
        counts = {}
        for table in HISTORY_TABLES:
            counts[table] = c.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]
            c.execute('DELETE FROM ' + table)
        c.execute("DELETE FROM sqlite_sequence WHERE name IN ('central_resource_check_history','notification_failures')")
    VACUUM_WAKE.set()  # Reclaim freed pages asynchronously; API returns promptly.
    return counts

def vacuum_worker():
    # First scheduled run is after one interval, not immediately on deployment.
    # Persist the last completion so a container restart does not reset cadence.
    while True:
        interval = VACUUM_INTERVAL
        if interval == 0:
            VACUUM_WAKE.wait()
        else:
            with connect() as c:
                row = c.execute("SELECT value FROM settings WHERE key='sqlite_last_vacuum_epoch'").fetchone()
            if not row:
                with connect() as c:
                    c.execute("INSERT OR IGNORE INTO settings(key,value) VALUES('sqlite_last_vacuum_epoch',?)", (str(time.time()),))
                last = time.time()
            else:
                last = float(row[0])
            VACUUM_WAKE.wait(max(1, interval - (time.time() - last)))
        VACUUM_WAKE.clear()
        if not VACUUM_GUARD.acquire(blocking=False):
            continue
        VACUUM_STATE['running'] = True
        with connect() as c:
            c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('sqlite_last_vacuum_epoch',?)", (str(time.time()),))
        VACUUM_STATE['error'] = ''
        try:
            # VACUUM requires a connection outside a transaction. Do not take
            # LOCK: WAL allows UI readers to continue while maintenance runs.
            c = sqlite3.connect(DB, timeout=60, isolation_level=None)
            try:
                c.execute('PRAGMA busy_timeout=60000')
                c.execute('VACUUM')
            finally:
                c.close()
            with LOCK, connect() as c:
                c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('sqlite_last_vacuum_at',?)", (now(),))
                c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('sqlite_last_vacuum_epoch',?)", (str(time.time()),))
            print('SQLite VACUUM completed', flush=True)
        except (sqlite3.Error, OSError) as exc:
            VACUUM_STATE['error'] = str(exc)[:160]
            print('SQLite VACUUM failed:', repr(exc), flush=True)
            # Avoid tight retry loops if scheduled maintenance cannot run.
            time.sleep(60)
        finally:
            VACUUM_STATE['running'] = False
            VACUUM_GUARD.release()

def initdb():
    Path(DB).parent.mkdir(parents=True, exist_ok=True)
    with connect() as c:
        c.execute('PRAGMA journal_mode=WAL')
        c.executescript('''
        CREATE TABLE IF NOT EXISTS measurements (
          agent TEXT NOT NULL, event_id TEXT NOT NULL, target TEXT NOT NULL,
          ts TEXT NOT NULL, status TEXT NOT NULL, bytes INTEGER NOT NULL,
          duration_ms INTEGER NOT NULL, http_code INTEGER, error TEXT,
          expected_bytes INTEGER, details TEXT NOT NULL,
          received_at TEXT NOT NULL, PRIMARY KEY(agent,event_id));
        CREATE INDEX IF NOT EXISTS measurements_by_target ON measurements(target, received_at DESC);
        CREATE INDEX IF NOT EXISTS measurements_recent ON measurements(received_at DESC);
        CREATE TABLE IF NOT EXISTS agent_seen (agent TEXT PRIMARY KEY, last_seen TEXT, remote_addr TEXT);
        CREATE TABLE IF NOT EXISTS revoked_agents (agent TEXT PRIMARY KEY, revoked_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS agent_short_names (agent TEXT PRIMARY KEY, short_name TEXT NOT NULL UNIQUE CHECK(length(short_name)=2));
        CREATE TABLE IF NOT EXISTS resources (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, host TEXT NOT NULL,
          url TEXT NOT NULL DEFAULT '', agents TEXT NOT NULL DEFAULT '[]',
          checks TEXT NOT NULL DEFAULT '{}', enabled INTEGER NOT NULL DEFAULT 1,
          updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS incidents (
          agent TEXT NOT NULL, target TEXT NOT NULL, status TEXT NOT NULL,
          changed_at TEXT NOT NULL, PRIMARY KEY(agent,target));
        CREATE TABLE IF NOT EXISTS rkn_matches (target TEXT PRIMARY KEY, matched TEXT NOT NULL, checked_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS outbox (
          id INTEGER PRIMARY KEY AUTOINCREMENT, channel TEXT NOT NULL,
          message TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
          next_attempt INTEGER NOT NULL DEFAULT 0, delivered_at TEXT);
        CREATE TABLE IF NOT EXISTS notification_failures (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          occurred_at TEXT NOT NULL, outbox_id INTEGER NOT NULL,
          channel TEXT NOT NULL CHECK(channel IN ('email','telegram','compass')),
          attempt INTEGER NOT NULL, error_type TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS notification_failures_recent
          ON notification_failures(id DESC);
        ''')
        # KVNRADAR_PUBLIC_COLUMN_V048: opt-in publication; existing hosts stay private.
        if not any(col[1] == 'public' for col in c.execute('PRAGMA table_info(resources)')):
            c.execute('ALTER TABLE resources ADD COLUMN public INTEGER NOT NULL DEFAULT 0 CHECK(public IN (0,1))')
        # KVNRADAR_RIP_EXEMPT_V053: explicit per-resource exception; default remains false.
        if not any(col[1] == 'rip_exempt' for col in c.execute('PRAGMA table_info(resources)')):
            c.execute('ALTER TABLE resources ADD COLUMN rip_exempt INTEGER NOT NULL DEFAULT 0 CHECK(rip_exempt IN (0,1))')
        blocklists.schema(c)
        inspect_jobs.schema(c)
        # KVNRADAR_CENTRAL_RIP_RDO_V0415: always-on central-only checks; no agent assignment.
        c.executescript("""
        CREATE TABLE IF NOT EXISTS central_resource_checks (
          resource_id TEXT PRIMARY KEY,
          rip_status TEXT NOT NULL DEFAULT 'UNKNOWN',
          rdo_status TEXT NOT NULL DEFAULT 'UNKNOWN',
          resolved_ips TEXT NOT NULL DEFAULT '[]',
          rip_matches TEXT NOT NULL DEFAULT '[]',
          rdo_matches TEXT NOT NULL DEFAULT '[]',
          checked_at TEXT NOT NULL DEFAULT '',
          error TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS central_resource_check_history (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          resource_id TEXT NOT NULL,
          rip_status TEXT NOT NULL,
          rdo_status TEXT NOT NULL,
          resolved_ips TEXT NOT NULL DEFAULT '[]',
          rip_matches TEXT NOT NULL DEFAULT '[]',
          rdo_matches TEXT NOT NULL DEFAULT '[]',
          checked_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS central_check_history_resource_time
          ON central_resource_check_history(resource_id,checked_at DESC);
        """)
        if not c.execute('SELECT 1 FROM settings WHERE key=?',('resources_imported',)).fetchone():
            try:
                legacy = readjson(CONFIG).get('targets', [])
                for t in legacy:
                    name = str(t.get('id','legacy'))[:80]
                    kind = str(t.get('type','http'))
                    if kind in ('http','https'):kind='http_content'
                    chk = {kind: {'enabled':True, 'port':t.get('port',443), 'min_bytes':t.get('min_bytes',65536),
                        'interval_sec':t.get('interval_sec',300),'timeout_sec':t.get('timeout_sec',25)}}
                    c.execute('INSERT OR IGNORE INTO resources(id,name,host,url,agents,checks,enabled,updated_at) VALUES(?,?,?,?,?,?,1,?)',
                        (name,name,str(t.get('host') or urlparse(t.get('url','')).hostname or ''),str(t.get('url','')),json.dumps(t.get('agents',[])),json.dumps(chk),now()))
            except Exception as e: print('legacy import failed',repr(e),flush=True)
            c.execute('INSERT INTO settings(key,value) VALUES(?,?)',('resources_imported','1'))

def enqueue(c, message):
    for channel in (('compass', 'telegram', 'email') if email_notifications.enabled() else ('compass', 'telegram')):
        c.execute('INSERT INTO outbox(channel,message) VALUES(?,?)', (channel, message))

def process(c, agent, event):
    if not isinstance(event, dict): return False
    inspected = inspect_jobs.consume_event(c, agent, event)
    if inspected is not None: return inspected
    eid = str(event.get('id', ''))[:100]
    target = str(event.get('target', ''))[:200]
    status = str(event.get('status', ''))[:40]
    if not eid or not target or not status: return False
    try:
        bytes_n = max(0, int(event.get('bytes', 0)))
        ms = max(0, int(event.get('duration_ms', 0)))
        http_code = event.get('http_code')
        http_code = int(http_code) if http_code is not None else None
        expected = int(event.get('expected_bytes', 0))
    except (TypeError, ValueError): return False
    details = json.dumps(event.get('details', {}), ensure_ascii=False)[:3000]
    cur = c.execute('''INSERT OR IGNORE INTO measurements
      (agent,event_id,target,ts,status,bytes,duration_ms,http_code,error,expected_bytes,details,received_at)
      VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''', (agent,eid,target,str(event.get('ts',now()))[:48],status,bytes_n,ms,http_code,
        str(event.get('error',''))[:300],expected,details,now()))
    if cur.rowcount == 0: return True
    # A buffered measurement may arrive after its check has been disabled.
    # Keep the historical measurement but do not reopen its incident or notify.
    if '--' in target:
        resource_id, kind = target.rsplit('--', 1)
        resource_row = c.execute('SELECT enabled,checks,agents FROM resources WHERE id=?',
                                 (resource_id,)).fetchone()
        if resource_row is not None:
            current_checks = json.loads(resource_row['checks'])
            assigned = json.loads(resource_row['agents'])
            if (not resource_row['enabled'] or
                not current_checks.get(kind, {}).get('enabled') or
                (assigned and agent not in assigned)):
                return True
    old = c.execute('SELECT status FROM incidents WHERE agent=? AND target=?',(agent,target)).fetchone()
    if old is None or old['status'] != status:
        c.execute('INSERT INTO incidents(agent,target,status,changed_at) VALUES(?,?,?,?) ON CONFLICT(agent,target) DO UPDATE SET status=excluded.status, changed_at=excluded.changed_at', (agent,target,status,now()))
        if status not in ('OK_FULL','OK_TCP','OK_DNS','OK_ICMP','OK_TLS','OK_HTTP','OK_VPN_PORTAL','OK_TRACE','SHORT_RESPONSE','TLS_CERT_EXPIRING') or (old and old['status'] not in ('OK_FULL','OK_TCP','OK_DNS','OK_ICMP','OK_TLS','OK_HTTP','OK_VPN_PORTAL','OK_TRACE','SHORT_RESPONSE','TLS_CERT_EXPIRING')):
            text = f'KVNRadar | {"RECOVERED" if status.startswith("OK_") else "STATUS CHANGE"}\nTarget: {target}\nAgent: {agent}\nStatus: {status}\nBytes: {bytes_n}/{expected}\nHTTP: {http_code}\nTime: {event.get("ts",now())}\nError: {str(event.get("error",""))[:180]}'
            enqueue(c, text)
    return True

def scan_blocklists():
    """Offline-only comparison: domain suffix and explicitly configured IP addresses.
    This is not proof of an RKN block and never uploads target names.
    """
    directory = Path(os.getenv('BLOCKLIST_DIR','/app/config/blocklists'))
    try:
        domains = set()
        cidrs = []
        for raw in (directory/'domains.txt').read_text().splitlines():
            value = raw.strip().lower().strip('.')
            if value and not value.startswith('#'): domains.add(value)
        for raw in (directory/'cidrs.txt').read_text().splitlines():
            value = raw.strip()
            if value and not value.startswith('#'):
                try: cidrs.append(ipaddress.ip_network(value, strict=False))
                except ValueError: print('invalid CIDR in blocklist',value[:100],flush=True)
        entries = compiled_targets()
        with LOCK,connect() as c:
            for target in entries:
                host = target.get('host') or urlparse(target.get('url','')).hostname or ''
                host = host.strip().lower().strip('.')
                matched = ''
                if host:
                    for suffix in domains:
                        if host == suffix or host.endswith('.'+suffix): matched = 'DOMAIN '+suffix;break
                    if not matched:
                        candidates=[host]+target.get('addresses',[])
                        for value in candidates:
                            try: ip=ipaddress.ip_address(value)
                            except ValueError: continue
                            for network in cidrs:
                                if ip in network: matched='CIDR '+str(network);break
                            if matched:break
                previous=c.execute('SELECT matched FROM rkn_matches WHERE target=?',(target['id'],)).fetchone()
                c.execute('INSERT INTO rkn_matches(target,matched,checked_at) VALUES(?,?,?) ON CONFLICT(target) DO UPDATE SET matched=excluded.matched,checked_at=excluded.checked_at',(target['id'],matched,now()))
                if previous and previous['matched']!=matched:
                    enqueue(c,f'KVNRadar | OFFLINE BLOCKLIST CHANGE\nTarget: {target["id"]}\nMatch: {matched or "none"}')
    except Exception as e: print('offline blocklist scan error',repr(e),flush=True)

# KVNRADAR_CENTRAL_RIP_RDO_V0415
CENTRAL_BLOCKLIST_INTERVAL = max(60, int(os.getenv('CENTRAL_BLOCKLIST_INTERVAL','300')))

def scan_rip_rdo_once():
    """Always check each enabled resource against local domain/CIDR feeds centrally.
    Hostnames are resolved by the central server's configured resolver only.
    No resource hostnames/IPs are sent to feed providers or agents.
    """
    try:
        domains, networks = blocklists.load_index(connect)
        with LOCK, connect() as c:
            feed_rows={r['kind']:r['count'] for r in c.execute("SELECT kind,COUNT(*) AS count FROM blocklist_sources WHERE enabled=1 AND records>0 GROUP BY kind")}
            resources=[dict(r) for r in c.execute('SELECT id,host,rip_exempt FROM resources WHERE enabled=1')]
        domain_ready=feed_rows.get('domain',0)>0 and bool(domains)
        cidr_ready=feed_rows.get('cidr',0)>0 and bool(networks[4] or networks[6])
        for resource in resources:
            host=(resource.get('host') or '').strip().lower().strip('.')
            ips=[]; rdo_matches=[]; rip_matches=[]; error=''
            try:
                literal=ipaddress.ip_address(host)
                ips=[str(literal)]
                rdo_status='NA'
            except ValueError:
                literal=None
                if domain_ready:
                    labels=host.split('.')
                    for i in range(len(labels)):
                        suffix='.'.join(labels[i:])
                        if suffix in domains:
                            rdo_matches.extend({'domain':suffix,'source':source} for source in sorted(domains[suffix]))
                rdo_status=('BAN' if rdo_matches else 'OK') if domain_ready else 'UNKNOWN'
                try:
                    infos=socket.getaddrinfo(host,None, family=socket.AF_UNSPEC, type=socket.SOCK_STREAM)
                    ips=sorted({str(ipaddress.ip_address(item[4][0].split('%')[0])) for item in infos})
                except (OSError,ValueError,UnicodeError) as exc:
                    error='DNS: '+str(exc)[:180]
            if resource.get('rip_exempt'):
                rip_status='EXC'
                rip_matches=[]
            elif cidr_ready and ips:
                for iptext in ips:
                    addr=ipaddress.ip_address(iptext)
                    for start,end,source,network in networks[addr.version]:
                        val=int(addr)
                        if start>val: break
                        if val<=end:
                            rip_matches.append({'ip':iptext,'source':source,'cidr':network})
                rip_status='BAN' if rip_matches else 'OK'
            else:
                rip_status='UNKNOWN'
                if not ips and not error: error='No A/AAAA records'
            checked=now()
            with LOCK, connect() as c:
                c.execute("""INSERT INTO central_resource_checks
                  (resource_id,rip_status,rdo_status,resolved_ips,rip_matches,rdo_matches,checked_at,error)
                  VALUES(?,?,?,?,?,?,?,?)
                  ON CONFLICT(resource_id) DO UPDATE SET rip_status=excluded.rip_status,
                  rdo_status=excluded.rdo_status,resolved_ips=excluded.resolved_ips,
                  rip_matches=excluded.rip_matches,rdo_matches=excluded.rdo_matches,
                  checked_at=excluded.checked_at,error=excluded.error""",
                  (resource['id'],rip_status,rdo_status,json.dumps(ips),json.dumps(rip_matches),
                   json.dumps(rdo_matches),checked,error))
                c.execute("""INSERT INTO central_resource_check_history
                  (resource_id,rip_status,rdo_status,resolved_ips,rip_matches,rdo_matches,checked_at)
                  VALUES(?,?,?,?,?,?,?)""",
                  (resource['id'],rip_status,rdo_status,json.dumps(ips),json.dumps(rip_matches),
                   json.dumps(rdo_matches),checked))
                c.execute("DELETE FROM central_resource_check_history WHERE checked_at < datetime('now','-90 days')")
        # Remove stale rows for resources that were deleted or disabled.
        with LOCK, connect() as c:
            c.execute('DELETE FROM central_resource_checks WHERE resource_id NOT IN (SELECT id FROM resources WHERE enabled=1)')
    except Exception as exc:
        print('central RIP/RDO scan error:',type(exc).__name__,str(exc)[:200],flush=True)
        raise

RIP_WAKE = threading.Event()

def central_rip_rdo_worker():
    while True:
        CENTRAL_SCAN_STATE['running']=True
        with CENTRAL_SCAN_GUARD:
            requested_at_start=CENTRAL_SCAN_STATE['requested']
        try:
            scan_rip_rdo_once()
            CENTRAL_SCAN_STATE['error']=''
        except Exception as exc:
            CENTRAL_SCAN_STATE['error']=str(exc)[:160]
            print('central scan error', repr(exc), flush=True)
        finally:
            with CENTRAL_SCAN_GUARD:
                CENTRAL_SCAN_STATE['fulfilled']=max(CENTRAL_SCAN_STATE['fulfilled'],requested_at_start)
                CENTRAL_SCAN_STATE['completed']=time.time()
                CENTRAL_SCAN_STATE['running']=False
        RIP_WAKE.wait(CENTRAL_BLOCKLIST_INTERVAL)
        RIP_WAKE.clear()

def scan_forever():
    while True:
        scan_blocklists()
        time.sleep(1800)

def notify(channel, msg):
    if channel == 'email':
        return email_notifications.send(msg)
    if channel == 'telegram':
        token = os.getenv('TELEGRAM_TOKEN','')
        chat = os.getenv('TELEGRAM_CHAT_ID','')
        if not token or not chat: return None
        base = os.getenv('TELEGRAM_API_BASE_URL', 'https://api.telegram.org').strip().rstrip('/')
        parsed = urlparse(base)
        if parsed.scheme != 'https' or not parsed.netloc or parsed.query or parsed.fragment or parsed.username or parsed.password:
            raise RuntimeError('TELEGRAM_API_BASE_URL must be a valid HTTPS base URL without credentials/query/fragment')
        url = base+'/bot'+token+'/sendMessage'
        body = {'chat_id': chat, 'text': msg[:4000]}
        headers = {'Content-Type':'application/json'}
    else:
        base = os.getenv('COMPASS_BASE_URL','').rstrip('/')
        token = os.getenv('COMPASS_BOT_TOKEN','')
        group = os.getenv('COMPASS_GROUP_ID','')
        if not base or not token or not group: return None
        url = base+'/userbot/api/v3/group/send'
        body = {'group_id':group,'type':'text','text':msg[:4000]}
        headers = {'Content-Type':'application/json','Authorization':'Bearer '+token}
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method='POST')
    with urllib.request.urlopen(req, timeout=8) as response:
        result = response.read(4096)
        if response.status >= 300: raise RuntimeError('HTTP '+str(response.status))
        payload = json.loads(result)
        if channel == 'telegram' and not payload.get('ok'): raise RuntimeError('Telegram API error')
        if channel == 'compass' and payload.get('status') != 'ok': raise RuntimeError('Compass API error')
    return True

def dispatch_forever():
    while True:
        try:
            with LOCK, connect() as c:
                rows = c.execute('SELECT * FROM outbox WHERE delivered_at IS NULL AND next_attempt<=? ORDER BY id LIMIT 10',(int(time.time()),)).fetchall()
            for row in rows:
                try:
                    result = notify(row['channel'],row['message'])
                    with LOCK, connect() as c:
                        if result is None:
                            # Not configured: keep queued, revisit after configuration changes
                            c.execute('UPDATE outbox SET next_attempt=? WHERE id=?',(int(time.time())+3600,row['id']))
                        else:
                            c.execute('UPDATE outbox SET delivered_at=? WHERE id=?',(now(),row['id']))
                except Exception as e:
                    print('notification error:',row['channel'],type(e).__name__,flush=True)
                    with LOCK, connect() as c:
                        attempts = row['attempts']+1
                        # Store metadata only: exception messages may contain secrets,
                        # email addresses, URLs, or fragments of server responses.
                        failure_type = type(e).__name__
                        c.execute("""INSERT INTO notification_failures
                          (occurred_at,outbox_id,channel,attempt,error_type)
                          VALUES(?,?,?,?,?)""",
                          (now(),row['id'],row['channel'],attempts,failure_type))
                        c.execute('UPDATE outbox SET attempts=?,next_attempt=? WHERE id=?',(attempts,int(time.time())+min(3600,30*(2**min(attempts,7))),row['id']))
                        # Bound retention and database growth independently of outbox.
                        c.execute("DELETE FROM notification_failures WHERE id NOT IN (SELECT id FROM notification_failures ORDER BY id DESC LIMIT 5000)")
        except Exception as e: print('dispatcher error:',str(e),flush=True)
        time.sleep(10)

HTML = '''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>KVNRadar</title><style>body{background:#10141c;color:#e9edf4;font:15px system-ui;margin:0}main{max-width:1200px;margin:45px auto;padding:0 24px}h1{font-size:30px}.muted{color:#a1adbf}table{width:100%;border-collapse:collapse;background:#19212d;border-radius:12px;overflow:hidden}td,th{padding:13px;text-align:left;border-bottom:1px solid #303a48}th{color:#aebdd0}code{color:#b8daff}.ok{color:#6ed89b}.bad{color:#ff9d83}.card{display:inline-block;background:#19212d;padding:18px 26px;border-radius:10px;margin:0 10px 20px 0}a{color:#a9cfff}</style><main><h1>KVNRadar</h1><p class="muted">Локальная система мониторинга · обновление каждые 30 секунд</p><section id="cards"></section><h2>Последние результаты</h2><table><thead><tr><th>Время</th><th>Агент</th><th>Ресурс</th><th>Статус</th><th>Байты</th><th>Время</th></tr></thead><tbody id="results"></tbody></table><h2>Агенты</h2><table><thead><tr><th>Агент</th><th>Последняя связь</th></tr></thead><tbody id="agents"></tbody></table><script>function safe(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}async function refresh(){try{let d=await(await fetch('/ui/data',{cache:'no-store'})).json();document.getElementById('cards').innerHTML='<div class="card">Агентов: <b>'+d.agents.length+'</b></div><div class="card">Последних измерений: <b>'+d.recent.length+'</b></div><div class="card">Неотправленных уведомлений: <b>'+d.pending+'</b></div>';document.getElementById('results').innerHTML=d.recent.map(x=>'<tr><td>'+safe(x.ts)+'</td><td>'+safe(x.agent)+'</td><td>'+safe(x.target)+'</td><td class="'+(x.status.startsWith('OK_')?'ok':'bad')+'">'+safe(x.status)+'</td><td>'+safe(x.bytes)+'</td><td>'+safe(x.duration_ms)+' ms</td></tr>').join('');document.getElementById('agents').innerHTML=d.agents.map(x=>'<tr><td>'+safe(x.agent)+'</td><td>'+safe(x.last_seen)+'</td></tr>').join('')}catch(e){console.warn(e)}}refresh();setInterval(refresh,30000)</script></main></html>'''

# KVNRADAR_DISABLE_SSL_VPN_0411: VPN probe retired; legacy rows retained as history.
# KVNRADAR_HTTP_PORTS_V0413: independent HTTP and HTTPS checks; existing agents use http_status.
CHECK_TYPES = ('icmp','dns','tcp','tls','http_plain','http_status','http_content','traceroute')

def list_resources():
    with LOCK,connect() as c:
        rows=[dict(r) for r in c.execute('SELECT * FROM resources ORDER BY name COLLATE NOCASE')]
    for r in rows:
        r['agents']=json.loads(r['agents']);r['checks']=json.loads(r['checks']);r['enabled']=bool(r['enabled']);r['public']=bool(r.get('public',0));r['rip_exempt']=bool(r.get('rip_exempt',0))
    return rows

def validate_resource(r):
    import re
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}',str(r.get('id',''))): return False,'Invalid resource ID'
    if not str(r.get('name','')).strip() or len(str(r['name']))>100:return False,'Invalid name'
    if not str(r.get('host','')).strip() or len(str(r['host']))>253:return False,'Invalid host'
    if type(r.get('public',False)) is not bool:return False,'Invalid public flag'
    if len(str(r.get('url','')))>2048:return False,'URL too long'
    if r.get('url') and urlparse(r['url']).scheme not in ('http','https'):return False,'Only HTTP(S) URLs'
    if not isinstance(r.get('agents',[]),list) or any(not isinstance(a,str) for a in r['agents']):return False,'Invalid agents'
    chk=r.get('checks')
    if not isinstance(chk,dict) or any(k not in CHECK_TYPES for k in chk):return False,'Invalid checks'
    for k,v in chk.items():
        if not isinstance(v,dict):return False,'Invalid check settings'
        if 'path' in v and (not isinstance(v['path'],str) or not v['path'].startswith('/') or v['path'].startswith('//') or len(v['path'])>512):return False,'Invalid HTTP path'
        for field,lo,hi in (('port',1,65535),('interval_sec',60,86400),('timeout_sec',1,120),('min_bytes',1,4194304)):
            if field in v and (type(v[field]) is not int or not lo<=v[field]<=hi):return False,'Invalid '+field
    return True,''

def compiled_targets():
    out=[]
    for r in list_resources():
        if not r['enabled']:continue
        for kind,options in r['checks'].items():
            if kind == 'ssl_vpn':continue  # retired, even before migration
            if not options.get('enabled'):continue
            x={'id':r['id']+'--'+kind, 'resource':r['id'], 'type':kind,
               'url':r['url'], 'host':r['host'], 'agents':r['agents'],
               'port':options.get('port',443),
               'min_bytes':options.get('min_bytes',65536),
               'interval_sec':options.get('interval_sec',300),
               'timeout_sec':options.get('timeout_sec',25)}
            # Per-check HTTP destinations. Never require a resource-level URL.
            # Target ID remains stable for existing HTTPS checks; plain HTTP gets a new ID.
            if kind in ('http_plain','http_status','http_content'):
                scheme = 'http' if kind == 'http_plain' else 'https'
                legacy = urlparse(r.get('url',''))
                legacy_same_scheme = legacy.scheme == scheme
                default_port = 80 if scheme == 'http' else 443
                # Backward compatible: old HTTPS URL port/path remain until user edits the check.
                try:
                    legacy_port = legacy.port if legacy_same_scheme else None
                except ValueError:
                    legacy_port = None
                port = options.get('port', legacy_port or default_port)
                path = options.get('path')
                if path is None:
                    path = (legacy.path or '/') if legacy_same_scheme else '/'
                    if legacy_same_scheme and legacy.query:
                        path += '?' + legacy.query
                if not isinstance(path,str) or not path.startswith('/') or path.startswith('//'):
                    path = '/'
                # IPv6 host needs brackets in the URL authority.
                host = r['host']
                authority = '[' + host + ']' if ':' in host and not host.startswith('[') else host
                x['url'] = f'{scheme}://{authority}:{port}{path}'
                x['port'] = int(port)
                # Go probe currently uses http_status to check status for both schemes.
                if kind == 'http_plain':
                    x['type'] = 'http_status'
            out.append(x)
    return out

# KVNRADAR_BLOCKLISTS_CENTRAL_MATCHES_V04151
def central_blocklist_matches():
    """Current RIP/RDO BANs, derived from the persisted central scan results."""
    out=[]
    with LOCK, connect() as c:
        rows=c.execute("""SELECT x.resource_id,r.name,r.host,x.rip_status,x.rdo_status,
            x.rip_matches,x.rdo_matches,x.checked_at
            FROM central_resource_checks x JOIN resources r ON r.id=x.resource_id
            WHERE r.enabled=1 AND (x.rip_status='BAN' OR x.rdo_status='BAN')
            ORDER BY r.name COLLATE NOCASE""").fetchall()
    for row in rows:
        x=dict(row)
        for code,status,key in (('RIP',x['rip_status'],'rip_matches'),('RDO',x['rdo_status'],'rdo_matches')):
            if status!='BAN':
                continue
            try: matches=json.loads(x.get(key) or '[]')
            except (TypeError,ValueError): matches=[]
            if not matches: matches=[{'match':'BAN detected; detail unavailable'}]
            for match in matches:
                if isinstance(match,dict):
                    detail=match.get('cidr') or match.get('domain') or match.get('ip') or match.get('match') or json.dumps(match,ensure_ascii=False)
                    source=match.get('source') or 'Local blocklist'
                else:
                    detail=str(match); source='Local blocklist'
                out.append({'resource_id':x['resource_id'],'resource_name':x['name'],
                    'hostname':x['host'],'type':code,'source':source,'match':detail,
                    'checked_at':x['checked_at']})
    return out

# Explicit allowlist: do not return os.environ, .env, token names or identifiers.
# Network endpoints are reduced to a safe hostname; any URL userinfo, path,
# query and fragment (which might contain credentials) are discarded.
def readonly_environment():
    from urllib.parse import urlsplit
    specs = [
        ('CENTRAL_BLOCKLIST_INTERVAL', '300', 'seconds'),
        ('BLOCKLIST_UPDATE_SECONDS', '21600', 'seconds'),
        ('BLOCKLIST_RESOLVE_DNS', '0', 'boolean'),
        ('PORT', '8080', 'port'),
        ('SQLITE_VACUUM_INTERVAL_SECONDS', '86400', 'seconds'),
    ]
    result = []
    for key, default, kind in specs:
        raw = os.environ.get(key, default)
        if kind in ('seconds','port'):
            try:
                val = str(int(raw)) if 0 <= int(raw) <= 864000 else default
            except (ValueError, TypeError):
                val = default
        else:
            val = 'enabled' if raw.strip().lower() in ('1','true','yes','on') else 'disabled'
        result.append({'key':key,'value':val,'source':'environment' if key in os.environ else 'default'})
    # No raw URLs: private endpoints can contain credentials in path/query/userinfo.
    for key in ('COMPASS_BASE_URL', 'TELEGRAM_API_BASE_URL'):
        raw = os.environ.get(key, '')
        try:
            parsed = urlsplit(raw)
            host = parsed.hostname
            if parsed.scheme in ('https','http') and host and len(host) <= 253:
                value = parsed.scheme + '://' + host + ((':' + str(parsed.port)) if parsed.port else '')
            else:
                value = 'not set'
        except (ValueError, TypeError):
            value = 'not set'
        result.append({'key':key,'value':value,'source':'environment' if raw else 'default'})
    # Explicitly permitted SMTP metadata. Never expose username, password,
    # recipient list, SMTP URL, auth details or raw environment values.
    smtp_host = os.environ.get('SMTP_HOST', '').strip()
    if not re.fullmatch(r'[A-Za-z0-9.:-]{1,253}',smtp_host):
        smtp_host = 'not set'
    smtp_port = os.environ.get('SMTP_PORT','587').strip()
    if not smtp_port.isascii() or not smtp_port.isdecimal() or not 1 <= int(smtp_port) <= 65535:
        smtp_port = 'invalid'
    smtp_mode = os.environ.get('SMTP_TLS_MODE','starttls').strip().lower()
    if smtp_mode not in ('starttls','ssl'): smtp_mode = 'invalid'
    smtp_from = os.environ.get('SMTP_FROM','').strip()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[A-Za-z]{2,63}",smtp_from) or len(smtp_from)>254:
        smtp_from = 'not set'
    for key,value in (('SMTP_HOST',smtp_host),('SMTP_PORT',smtp_port),
                      ('SMTP_TLS_MODE',smtp_mode),('SMTP_FROM',smtp_from)):
        result.append({'key':key,'value':value,'source':'environment' if key in os.environ else 'default'})
    return {'version':'0.8.0','entries':result,
            'maintenance':maintenance_status(),
            'notifications':{'compass':bool(os.getenv('COMPASS_BASE_URL') and os.getenv('COMPASS_BOT_TOKEN') and os.getenv('COMPASS_GROUP_ID')),
                             'telegram':bool(os.getenv('TELEGRAM_TOKEN') and os.getenv('TELEGRAM_CHAT_ID')),
                             'email':email_notifications.enabled()}}

class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    def log_message(self, fmt, *args): print('%s %s' %(self.address_string(),fmt%args),flush=True)
    def reply(self, status, body, mime='application/json'):
        raw = body if isinstance(body,bytes) else body.encode() if isinstance(body,str) else json.dumps(body,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', mime+'; charset=utf-8')
        self.send_header('Content-Length',str(len(raw)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Connection','close')
        self.end_headers(); self.wfile.write(raw); self.close_connection=True
    def do_POST(self):
        if self.path.startswith('/ui/api/'):
            return self.admin_post()
        if self.path != '/api/sync': return self.reply(404, {'error':'not found'})
        try:
            length = int(self.headers.get('Content-Length','0'))
            if not 0 < length <= MAX_BODY: return self.reply(413,{'error':'invalid body size'})
            request = json.loads(self.rfile.read(length))
            agent = request.get('agent','')
            configured = readjson(AGENTS)
            key = configured.get(agent,'')
            bearer = self.headers.get('Authorization','').removeprefix('Bearer ')
            if not key or not hmac.compare_digest(key,bearer): return self.reply(401,{'error':'unauthorized'})
            events = request.get('events',[])
            if not isinstance(events,list) or len(events)>100: return self.reply(400,{'error':'invalid event count'})
            accepted=[]
            with LOCK,connect() as c:
                if c.execute('SELECT 1 FROM revoked_agents WHERE agent=?',(agent,)).fetchone():
                    return self.reply(403,{'error':'agent revoked'})
                c.execute('INSERT INTO agent_seen(agent,last_seen,remote_addr) VALUES(?,?,?) ON CONFLICT(agent) DO UPDATE SET last_seen=excluded.last_seen,remote_addr=excluded.remote_addr',(agent,now(),self.headers.get('X-Real-IP',self.client_address[0])[:80]))
                for e in events:
                    if process(c,agent,e): accepted.append(str(e['id']))
            targets = [t for t in compiled_targets() if not t.get('agents') or agent in t['agents']]
            # One-shot targets are fetched once and never enter normal monitoring.
            with LOCK:
                targets.extend(inspect_jobs.dispatch(connect, agent))
            return self.reply(200, {'accepted':accepted,'targets':targets,'config_version':2,'server_time':now()})
        except (ValueError,KeyError,TypeError,json.JSONDecodeError) as e:
            return self.reply(400,{'error':'invalid request'})
        except Exception as e:
            print('sync error',repr(e),flush=True);return self.reply(500,{'error':'internal error'})
    def admin_post(self):
        if self.headers.get('X-KVNRadar-Admin') != '1': return self.reply(403,{'error':'admin header required'})
        try:
            if self.path not in ('/ui/api/resources/save','/ui/api/resources/delete','/ui/api/resources/toggle','/ui/api/agents/short-name','/ui/api/blocklists/source/save','/ui/api/blocklists/source/delete','/ui/api/blocklists/source/update','/ui/api/inspect','/ui/api/history/clear','/ui/api/agents/delete','/ui/api/blocklists/check-now'):
                return self.reply(404,{'error':'not found'})
            length=int(self.headers.get('Content-Length','0'))
            if length <= 0 or length > 65536: return self.reply(413,{'error':'body too large'})
            obj=json.loads(self.rfile.read(length))
            if self.path == '/ui/api/history/clear':
                if obj.get('confirm') != 'CLEAR_HISTORY':
                    return self.reply(400, {'error':'Explicit confirmation required'})
                return self.reply(200, {'ok':True,'deleted':clear_history()})
            if self.path == '/ui/api/agents/delete':
                agent=obj.get('agent')
                if obj.get('confirm')!='DELETE_AGENT' or not isinstance(agent,str) or not agent or len(agent)>128:
                    return self.reply(400,{'error':'Invalid removal request'})
                with LOCK,connect() as c:
                    if not c.execute('SELECT 1 FROM agent_seen WHERE agent=?',(agent,)).fetchone():
                        return self.reply(404,{'error':'Unknown agent'})
                    c.execute('INSERT OR REPLACE INTO revoked_agents(agent,revoked_at) VALUES(?,?)',(agent,now()))
                    c.execute('DELETE FROM agent_short_names WHERE agent=?',(agent,))
                    c.execute('DELETE FROM agent_seen WHERE agent=?',(agent,))
                    c.execute("UPDATE inspect_jobs SET state='expired' WHERE agent=? AND state IN ('queued','dispatched')",(agent,))
                return self.reply(200,{'ok':True,'agent':agent})
            if self.path == '/ui/api/blocklists/check-now':
                with CENTRAL_SCAN_GUARD:
                    CENTRAL_SCAN_STATE['requested']+=1
                RIP_WAKE.set()
                return self.reply(202,{'ok':True,'queued':True})
            if self.path == '/ui/api/inspect':
                result=inspect_jobs.create(connect,obj,active_agent_credentials())
                return self.reply(200,{'job':result})
            if self.path.startswith('/ui/api/blocklists/source/'):
                action=self.path.rsplit('/',1)[-1]
                name=obj.get('name')
                if action=='save':
                    result=blocklists.save_source(connect,name,obj.get('kind'),obj.get('url'),obj.get('enabled',True))
                elif action=='delete':
                    blocklists.validate_source(name,'domain','https://example.com/list')
                    result=blocklists.delete_source(connect,name)
                elif action=='update':
                    blocklists.validate_source(name,'domain','https://example.com/list')
                    with LOCK, connect() as c:
                        active=c.execute('SELECT 1 FROM blocklist_sources WHERE name=? AND enabled=1',(name,)).fetchone()
                    if not active: return self.reply(400,{'error':'Source is missing or disabled'})
                    blocklists.queue_update(name)
                    result={'ok':True,'queued':True}
                RIP_WAKE.set()
                return self.reply(200,result)
            if self.path == '/ui/api/agents/short-name':
                with LOCK, connect() as c:
                    short = agent_aliases.set_alias(c, obj.get('agent'), obj.get('short_name'))
                return self.reply(200, {'ok': True, 'short_name': short})
            rid=str(obj.get('id',''))
            if self.path == '/ui/api/resources/toggle':
                # Change only enabled state. Keep existing checks, assigned agents,
                # RIP exception, notification settings and historical measurements.
                if type(obj.get('enabled')) is not bool:
                    return self.reply(400, {'error':'enabled must be boolean'})
                with LOCK,connect() as c:
                    cur=c.execute('UPDATE resources SET enabled=?,updated_at=? WHERE id=?',
                                  (int(obj['enabled']),now(),rid))
                    if cur.rowcount != 1:
                        return self.reply(404,{'error':'Resource not found'})
                RIP_WAKE.set()
                return self.reply(200,{'ok':True,'id':rid,'enabled':obj['enabled']})
            if self.path.endswith('/delete'):
                with LOCK,connect() as c: c.execute('DELETE FROM resources WHERE id=?',(rid,))
                return self.reply(200,{'ok':True})
            valid,err=validate_resource(obj)
            if not valid: return self.reply(400,{'error':err})
            with LOCK,connect() as c:
                c.execute('''INSERT INTO resources(id,name,host,url,agents,checks,enabled,updated_at,public,rip_exempt)
                    VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET name=excluded.name,
                    host=excluded.host,url=excluded.url,agents=excluded.agents,checks=excluded.checks,
                    enabled=excluded.enabled,updated_at=excluded.updated_at,public=excluded.public,
                    rip_exempt=excluded.rip_exempt''',
                    (rid,obj['name'],obj['host'],obj.get('url',''),json.dumps(obj.get('agents',[])),
                     json.dumps(obj['checks']),int(obj.get('enabled',True)),now(),int(obj.get('public',False)),int(obj.get('rip_exempt',False))))
            return self.reply(200,{'ok':True})
        except Exception as e:
            print('admin error',repr(e),flush=True)
            return self.reply(400,{'error':str(e)[:160]})

    def do_GET(self):
        if self.path == '/ui/reports':
            return self.reply(200, Path(__file__).with_name('reports.html').read_text(encoding='utf-8'), 'text/html')
        if urlparse(self.path).path == '/ui/api/reports':
            params=parse_qs(urlparse(self.path).query)
            try:
                days=reports.parse_days(params.get('days',['30'])[0])
                return self.reply(200, reports.collect(connect, days))
            except ValueError as exc:
                return self.reply(400, {'error':str(exc)})
            except (sqlite3.Error, OSError) as exc:
                print('Reports API failed:',type(exc).__name__,str(exc)[:160],flush=True)
                return self.reply(503, {'error':'reports temporarily unavailable'})
        if self.path in ("/ui/static/app.css", "/ui/static/app.js", "/ui/static/private-overview.js", "/ui/static/private-overview.css", "/ui/static/i18n.js", "/ui/static/settings.js", "/ui/static/inspect.js", "/ui/static/inspect.css", "/ui/static/notification-history.js"):
            name = self.path.rsplit("/", 1)[-1]
            path = Path("/app/static") / name
            try:
                content = path.read_bytes()
                self.send_response(200)
                self.send_header(
                    "Content-Type",
                    "text/css; charset=utf-8" if name.endswith(".css")
                    else "application/javascript; charset=utf-8"
                )
                self.send_header("Content-Length", str(len(content)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(content)
            except FileNotFoundError:
                self.send_error(404)
            return

        if self.path.startswith('/ui/api/inspect'):
            if self.path == '/ui/api/inspect':
                return self.reply(200,{'jobs':inspect_jobs.recent_jobs(connect),'agents':sorted(active_agent_credentials())})
            q=parse_qs(urlparse(self.path).query)
            if urlparse(self.path).path != '/ui/api/inspect': return self.reply(404,{'error':'not found'})
            job=inspect_jobs.read_job(connect,q.get('id',[''])[0])
            return self.reply(200,{'job':job}) if job else self.reply(404,{'error':'inspection not found'})
        if self.path=='/ui/api/notification-failures':
            with LOCK,connect() as c:
                rows=[dict(r) for r in c.execute("""SELECT id,occurred_at,outbox_id,channel,attempt,error_type
                    FROM notification_failures ORDER BY id DESC LIMIT 250""")]
            return self.reply(200,{'failures':rows})
        if self.path=='/ui/api/settings': return self.reply(200,readonly_environment())
        if self.path=='/ui/api/private-status':
            import private_status
            try:
                return self.reply(200, private_status.collect(db_path=DB))
            except Exception as exc:
                print('private overview API failed', repr(exc), flush=True)
                return self.reply(500, {'error':'status unavailable'})
        if self.path=='/health': return self.reply(200,{'ok':True})
        if self.path=='/': return self.reply(200,Path(__file__).with_name('ui.html').read_text(encoding='utf-8'),'text/html')
        if self.path=='/ui/api/resources': return self.reply(200,{'resources':list_resources()})
        if self.path=='/ui/api/blocklists':
            snap=blocklists.snapshot(connect)
            snap['central_matches']=central_blocklist_matches()
            snap['central_scan']={'running':CENTRAL_SCAN_STATE['running'],
                                  'pending':CENTRAL_SCAN_STATE['requested']>CENTRAL_SCAN_STATE['fulfilled'],
                                  'last_completed_at':CENTRAL_SCAN_STATE['completed'],
                                  'error':CENTRAL_SCAN_STATE['error']}
            return self.reply(200,snap)
        if self.path.startswith('/ui/api/results'):
            q=parse_qs(urlparse(self.path).query)
            rid=q.get('resource',[''])[0]
            with LOCK,connect() as c:
                if rid:
                    rows=[dict(x) for x in c.execute('SELECT * FROM measurements WHERE target LIKE ? ORDER BY received_at DESC,rowid DESC LIMIT 250',(rid+'--%',))]
                else:
                    rows=[dict(x) for x in c.execute('SELECT * FROM measurements ORDER BY received_at DESC,rowid DESC LIMIT 250')]
            return self.reply(200,{'results':rows})
        if self.path=='/ui/api/current':
            # A point-in-time result for EACH configured check and agent.
            # Unlike /ui/data, no global LIMIT 100 hides less frequent checks.
            configured = list_resources()
            targets = [r['id'] + '--' + kind
                       for r in configured if r.get('enabled')
                       for kind, opts in (r.get('checks') or {}).items()
                       if isinstance(opts, dict) and opts.get('enabled')]
            current = []
            if targets:
                # Fixed-size batches avoid SQLite's SQL variable limit.
                with LOCK, connect() as c:
                    for start in range(0, len(targets), 400):
                        part = targets[start:start + 400]
                        marks = ','.join('?' for _ in part)
                        query = ("SELECT agent,target,ts,status,bytes,duration_ms,received_at "
                                 "FROM (SELECT agent,target,ts,status,bytes,duration_ms,received_at, "
                                 "ROW_NUMBER() OVER (PARTITION BY target,agent "
                                 "ORDER BY received_at DESC,rowid DESC) AS rank "
                                 "FROM measurements WHERE target IN (" + marks + ")) "
                                 "WHERE rank=1")
                        current.extend(dict(x) for x in c.execute(query, part))
            return self.reply(200, {'current': current})
        if self.path=='/ui/data':
            with LOCK,connect() as c:
                recent=[dict(x) for x in c.execute('SELECT agent,target,ts,status,bytes,duration_ms FROM measurements ORDER BY received_at DESC,rowid DESC LIMIT 100')]
                agents=[dict(x) for x in c.execute('SELECT agent,last_seen FROM agent_seen ORDER BY agent')]
                agent_aliases_map=agent_aliases.aliases_for_agents(c, [a['agent'] for a in agents])
                pending=c.execute('SELECT COUNT(*) FROM outbox WHERE delivered_at IS NULL').fetchone()[0]
                blocks=[dict(x) for x in c.execute("SELECT target,matched,checked_at FROM rkn_matches WHERE matched <> '' ORDER BY target")]
            with LOCK,connect() as c:
                central_checks={x['resource_id']:dict(x) for x in c.execute('SELECT * FROM central_resource_checks')}
            return self.reply(200,{'recent':recent,'agents':agents,'agent_short_names':agent_aliases_map,'pending':pending,'blocklist_matches':blocks,'resources':list_resources(), 'blocklists':{**blocklists.snapshot(connect),'central_matches':central_blocklist_matches(), 'central_scan':{'running':CENTRAL_SCAN_STATE['running'],'pending':CENTRAL_SCAN_STATE['requested']>CENTRAL_SCAN_STATE['fulfilled'],'last_completed_at':CENTRAL_SCAN_STATE['completed'],'error':CENTRAL_SCAN_STATE['error']}}, 'central_checks':central_checks})
        return self.reply(404,{'error':'not found'})

if __name__=='__main__':
    initdb()
    threading.Thread(target=vacuum_worker,daemon=True,name='sqlite-vacuum').start()
    threading.Thread(target=dispatch_forever,daemon=True).start()
    threading.Thread(target=blocklists.worker,args=(connect,LOCK,RIP_WAKE.set),daemon=True).start()
    threading.Thread(target=central_rip_rdo_worker,daemon=True).start()
    port=int(os.getenv('PORT','8080'))
    print(f'KVNRadar listening on 127.0.0.1:{port} (proxy required)',flush=True)
    ThreadingHTTPServer(('0.0.0.0',port),Handler).serve_forever()
