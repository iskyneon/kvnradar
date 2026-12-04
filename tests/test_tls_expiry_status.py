"""Near-expiry TLS certificates are informational, not reachability failures."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'central'))
import private_status
import server


class TLSCertificateStateTests(unittest.TestCase):
    def test_expiring_certificate_is_reachable(self):
        self.assertEqual(private_status.state_for('TLS_CERT_EXPIRING'),'healthy')
        self.assertEqual(private_status.state_for('OK_TLS'),'healthy')
        self.assertEqual(private_status.state_for('TLS_FAIL'),'outage')
        self.assertEqual(private_status.worst(['healthy','healthy']),'healthy')

    def test_expiring_certificate_does_not_degrade_service(self):
        checks={'tls':{'enabled':True},'tcp':{'enabled':True}}
        pairs={('tls','edge'):'healthy',('tcp','edge'):'healthy'}
        self.assertEqual(private_status.aggregate_service(checks,['edge'],pairs),'healthy')
        pairs[('tls','edge')]='outage'
        self.assertEqual(private_status.aggregate_service(checks,['edge'],pairs),'degraded')

    def test_legacy_to_ok_tls_does_not_queue_false_recovery(self):
        old_db=server.DB
        with tempfile.TemporaryDirectory() as temp:
            server.DB=str(Path(temp)/'test.sqlite3')
            try:
                server.initdb()
                with server.connect() as c:
                    c.execute("INSERT INTO resources(id,name,host,agents,checks,updated_at) VALUES(?,?,?,?,?,?)",
                              ('r1','Test','example.org','["edge"]','{"tls":{"enabled":true}}',server.now()))
                    c.execute("INSERT INTO incidents(agent,target,status,changed_at) VALUES(?,?,?,?)",
                              ('edge','r1--tls','TLS_CERT_EXPIRING',server.now()))
                    event={'id':'evt-1','target':'r1--tls','ts':server.now(),
                           'status':'OK_TLS','bytes':0,'duration_ms':25,'details':{}}
                    self.assertTrue(server.process(c,'edge',event))
                    self.assertEqual(c.execute('SELECT COUNT(*) FROM outbox').fetchone()[0],0)
                    self.assertEqual(c.execute("SELECT status FROM incidents WHERE agent='edge' AND target='r1--tls'").fetchone()[0],'OK_TLS')
            finally:
                server.DB=old_db


if __name__=='__main__':
    unittest.main()
