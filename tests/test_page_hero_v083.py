"""The same page header component is present in all KVNRadar sections."""
from pathlib import Path
import re
import unittest

ROOT=Path(__file__).resolve().parents[1]
PAGES=('overview','hosts','agents','blocklists','inspect','history','reports','settings')

class SharedPageHeroTests(unittest.TestCase):
    def test_all_pages_have_same_heading_component(self):
        ui=(ROOT/'central/ui.html').read_text(encoding='utf-8')
        for name in PAGES:
            match=re.search(r'<section id="page-'+name+r'"\b[\s\S]*?(?=<section id="page-|</main>)',ui)
            self.assertIsNotNone(match,name)
            self.assertEqual(len(re.findall(r'class="[^"]*\bpage-hero\b',match.group(0))),1,name)
            self.assertIn('page-hero-copy',match.group(0),name)
        self.assertIn('id="add-host"',ui)
        self.assertIn('id="add-blocklist-source"',ui)
        self.assertIn('data-i18n-key="hero.agents.title"',ui)
        self.assertIn('data-i18n-key="hero.history.title"',ui)
        self.assertIn('data-i18n-key="hero.overview.title"',ui)

    def test_unified_css_and_translations(self):
        css=(ROOT/'central/static/app.css').read_text(encoding='utf-8')
        i18n=(ROOT/'central/static/i18n.js').read_text(encoding='utf-8')
        self.assertIn('.page-hero.toolbar.surface',css)
        self.assertIn('#page-reports .reports-main{max-width:none',css)
        for key in ('hero.overview.title','hero.overview.description','hero.agents.title',
                    'hero.agents.description','hero.history.title','hero.history.description'):
            self.assertIn("'"+key+"'",i18n)

    def test_version(self):
        ui=(ROOT/'central/ui.html').read_text(encoding='utf-8')
        server=(ROOT/'central/server.py').read_text(encoding='utf-8')
        self.assertIn('v0.8.3',ui)
        self.assertIn("'version':'0.8.3'",server)

if __name__=='__main__':
    unittest.main()
