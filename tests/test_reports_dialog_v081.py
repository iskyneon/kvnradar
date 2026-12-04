"""Reports dialog UI integration regression checks."""
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]
class ReportsDialogTests(unittest.TestCase):
    def test_native_modal_replaces_drawer(self):
        report=(ROOT/'central/reports.html').read_text(encoding='utf-8')
        shell=(ROOT/'central/ui.html').read_text(encoding='utf-8')
        self.assertNotIn('id="backdrop"',report)
        self.assertNotIn('class="drawer-backdrop"',report)
        self.assertIn("type:'kvnradar-report-detail'",report)
        self.assertIn('id="reports-detail-dialog"',shell)
        self.assertIn('aria-labelledby="reports-detail-title"',shell)

    def test_guarded_and_localized_message(self):
        app=(ROOT/'central/static/app.js').read_text(encoding='utf-8')
        css=(ROOT/'central/static/app.css').read_text(encoding='utf-8')
        self.assertIn("event.origin!==location.origin",app)
        self.assertIn("event.source!==reportsFrame?.contentWindow",app)
        self.assertIn("if(current!=='reports')return",app)
        self.assertIn("renderReportDetails(lastReportDetails)",app)
        self.assertIn("'ИСТОРИЯ СОБЫТИЙ'",app)
        self.assertIn('reports-detail-modal',css)

if __name__=='__main__':
    unittest.main()
