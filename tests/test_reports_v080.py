"""Reports: classification, SLA inputs, episodes, Central RIP/RDO, and filtering."""
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'central'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
import reports

SCHEMA='''
CREATE TABLE resources (id TEXT PRIMARY KEY, name TEXT);
CREATE TABLE measurements(agent TEXT,target TEXT,status TEXT,received_at TEXT);
CREATE TABLE central_resource_check_history(resource_id TEXT,rip_status TEXT,rdo_status TEXT,checked_at TEXT);
CREATE TABLE agent_short_names(agent TEXT,short_name TEXT);
'''

class ReportsTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'test.sqlite3'
        self.now=datetime(2026,12,4,16,tzinfo=timezone.utc)
        self.conn=sqlite3.connect(self.path)
        self.conn.executescript(SCHEMA)
        self.conn.execute('INSERT INTO resources VALUES(?,?)',('r1','LG Web'))
        self.conn.execute('INSERT INTO resources VALUES(?,?)',('r2','LG Mail'))
        self.conn.execute('INSERT INTO agent_short_names VALUES(?,?)',('edge-one','E1'))
        self.conn.commit()
        self.addCleanup(self.conn.close)

    def connect(self):
        c=sqlite3.connect(self.path)
        c.row_factory=sqlite3.Row
        return c

    def meas(self,d,minute,target,status,agent='edge-one'):
        t=(self.now-timedelta(days=d,minutes=minute)).isoformat(timespec='seconds')
        self.conn.execute('INSERT INTO measurements VALUES(?,?,?,?)',(agent,target,status,t))

    def block(self,d,minute,rip,rdo):
        t=(self.now-timedelta(days=d,minutes=minute)).isoformat(timespec='seconds')
        self.conn.execute('INSERT INTO central_resource_check_history VALUES(?,?,?,?)',('r1',rip,rdo,t))

    def test_sla_successful_warnings_failures_and_old_tls(self):
        self.meas(0,40,'r1--tls','TLS_CERT_EXPIRING')
        self.meas(0,30,'r1--tls','OK_TLS')
        self.meas(0,20,'r1--http_content','SHORT_RESPONSE')
        self.meas(0,10,'r1--tcp','TCP_FAIL')
        self.conn.commit()
        result=reports.collect(self.connect,7,now=self.now)
        rows=result['records']
        self.assertEqual(len(rows),1)
        self.assertEqual((rows[0]['success'],rows[0]['warn'],rows[0]['fail']),(2,1,1))
        self.assertEqual(rows[0]['episodes'],1)
        self.assertEqual(result['agents'],[{'id':'edge-one','label':'E1'}])

    def test_episode_grouping_by_agent_target(self):
        for minute,stat in [(60,'TCP_FAIL'),(50,'TCP_FAIL'),(40,'OK_TCP'),(30,'TCP_FAIL'),(20,'OK_TCP')]:
            self.meas(0,minute,'r1--tcp',stat)
        self.meas(0,10,'r1--dns','DNS_FAIL')
        self.conn.commit()
        data=reports.collect(self.connect,7,self.now)
        self.assertEqual(sum(r['episodes'] for r in data['records']),2)
        self.assertEqual(len([e for e in data['events'] if e['type']=='eventOutage']),2)
        self.assertEqual(len([e for e in data['events'] if e['type']=='eventRecovered']),2)

    def test_rip_rdo_history_counts_and_transition_events(self):
        self.block(0,80,'BAN','OK')
        self.block(0,60,'BAN','OK')
        self.block(0,40,'OK','BAN')
        self.block(0,20,'OK','BAN')
        self.conn.commit()
        data=reports.collect(self.connect,30,self.now)
        self.assertEqual(sum(x['rip'] for x in data['centralRecords']),2)
        self.assertEqual(sum(x['rdo'] for x in data['centralRecords']),2)
        self.assertEqual(len([x for x in data['events'] if x['type']=='eventBlock']),2)

    def test_periods_and_resource_name(self):
        self.meas(8,0,'r1--tcp','TCP_FAIL')
        self.meas(0,0,'r2--tcp','OK_TCP',agent='different')
        self.conn.commit()
        week=reports.collect(self.connect,7,self.now)
        month=reports.collect(self.connect,30,self.now)
        self.assertEqual(sum(r['fail'] for r in week['records']),0)
        self.assertEqual(sum(r['fail'] for r in month['records']),1)
        self.assertEqual(set(x['name'] for x in month['resources']),{'LG Web','LG Mail'})
        self.assertEqual(set(x['id'] for x in month['agents']),{'edge-one','different'})

    def test_bad_period(self):
        for value in (0,15,90,'junk',None):
            with self.assertRaises(ValueError): reports.parse_days(value)

    def test_empty_stats(self):
        result=reports.collect(self.connect,7,self.now)
        self.assertEqual(result['records'],[])
        self.assertEqual(result['centralRecords'],[])
        self.assertEqual(result['events'],[])

if __name__=='__main__': unittest.main()
