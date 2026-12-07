"""Overview regression: semantic logo and enabled HTTP checks."""
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'central'))
import private_status

class PrivateOverviewHttpTests(unittest.TestCase):
    def collect(self, http_enabled):
        with tempfile.TemporaryDirectory() as folder:
            db=Path(folder)/'watch.sqlite3'
            now=datetime.now(timezone.utc)
            with sqlite3.connect(db) as conn:
                conn.executescript("""
                    CREATE TABLE resources(
                        id TEXT, name TEXT, enabled INTEGER, checks TEXT,
                        agents TEXT, updated_at TEXT, rip_exempt INTEGER
                    );
                    CREATE TABLE measurements(
                        target TEXT, agent TEXT, status TEXT, received_at TEXT
                    );
                    CREATE TABLE agent_seen(agent TEXT, last_seen TEXT);
                    CREATE TABLE central_resource_checks(
                        resource_id TEXT, rip_status TEXT, rdo_status TEXT, checked_at TEXT
                    );
                """)
                checks={'icmp':{'enabled':True},'http_plain':{'enabled':http_enabled},'http_status':{'enabled':True}}
                conn.execute('INSERT INTO resources VALUES(?,?,?,?,?,?,?)',
                    ('example','Sample Web',1,json.dumps(checks),json.dumps(['probe-one']),now.isoformat(),0))
                conn.execute('INSERT INTO agent_seen VALUES(?,?)',('probe-one',now.isoformat()))
                for kind in ('icmp','http_plain','http_status'):
                    conn.execute('INSERT INTO measurements VALUES(?,?,?,?)',
                        ('example--'+kind,'probe-one','OK_HTTP',now.isoformat()))
            return private_status.collect(now=now,db_path=str(db))

    def test_numeric_enabled_http_is_visible(self):
        matrix=self.collect(1)['services'][0]['checks']
        self.assertIn('HTTP',[row['code'] for row in matrix])
        self.assertIn('HTTPS',[row['code'] for row in matrix])

    def test_boolean_enabled_http_is_visible(self):
        matrix=self.collect(True)['services'][0]['checks']
        self.assertIn('HTTP',[row['code'] for row in matrix])

    def test_disabled_http_not_fabricated(self):
        matrix=self.collect(False)['services'][0]['checks']
        self.assertNotIn('HTTP',[row['code'] for row in matrix])
        self.assertIn('HTTPS',[row['code'] for row in matrix])

    def test_brand_indicator_uses_actual_element(self):
        ui=(Path(__file__).resolve().parents[1]/'central/ui.html').read_text(encoding='utf-8')
        js=(Path(__file__).resolve().parents[1]/'central/static/private-overview.js').read_text(encoding='utf-8')
        self.assertIn('class="brand-badge"',ui)
        self.assertIn("document.querySelector('.brand-badge')",js)
        self.assertNotIn("document.querySelector('.brand-mark')",js)
        self.assertIn("states.has('outage')?'outage'",js)
        self.assertIn("states.has('degraded')?'degraded'",js)

if __name__ == '__main__':
    unittest.main()
