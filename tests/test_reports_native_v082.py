"""Reports must run inside the regular KVNRadar page, not in an iframe."""
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]
class NativeReportsTests(unittest.TestCase):
    def test_native_markup_and_assets(self):
        ui=(ROOT/'central/ui.html').read_text(encoding='utf-8')
        self.assertIn('id="page-reports"',ui)
        self.assertIn('id="reports-root"',ui)
        self.assertIn('id="reports-events-body"',ui)
        self.assertNotIn('<iframe',ui)
        self.assertIn('/ui/static/reports.js',ui)
        self.assertIn('/ui/static/reports.css',ui)

    def test_native_dialog_and_events(self):
        app=(ROOT/'central/static/app.js').read_text(encoding='utf-8')
        reports=(ROOT/'central/static/reports.js').read_text(encoding='utf-8')
        self.assertIn("new CustomEvent('kvnradar:reports-detail'",reports)
        self.assertIn("document.addEventListener('kvnradar:reports-detail'",app)
        self.assertIn("window.KVNReports?.load()",app)
        self.assertIn("window.KVNReports?.languageChanged()",app)
        self.assertNotIn('reportsFrame',app)
        self.assertNotIn('window.parent',reports)
        self.assertNotIn('postHeight',reports)

    def test_scoped_styles_and_no_legacy_page(self):
        css=(ROOT/'central/static/reports.css').read_text(encoding='utf-8')
        self.assertIn('@scope (#page-reports)',css)
        self.assertIn('.reports-main',css)
        self.assertNotIn('reports-frame',(ROOT/'central/static/app.css').read_text(encoding='utf-8'))
        self.assertFalse((ROOT/'central/reports.html').exists())

    def test_release_number(self):
        self.assertIn("return {'version':'0.8.2'",(ROOT/'central/server.py').read_text(encoding='utf-8'))
        self.assertIn('v0.8.2',(ROOT/'central/ui.html').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
