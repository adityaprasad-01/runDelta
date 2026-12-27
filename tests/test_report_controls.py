"""Optional browser regression tests. Install Playwright and Chromium to run them."""

import unittest
from pathlib import Path
from string import Template

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "requires Playwright")
class ReportControlsTest(unittest.TestCase):
    def setUp(self):
        playwright = sync_playwright().start()
        self.addCleanup(playwright.stop)
        browser = playwright.chromium.launch()
        self.addCleanup(browser.close)
        self.page = browser.new_page(offline=True)

    def render(self, *names):
        template = Path(__file__).parents[1] / "rundelta" / "report.html"
        details = "".join(f"<details><summary>{name}</summary></details>" for name in names)
        self.page.set_content(Template(template.read_text(encoding="utf-8")).safe_substitute(details=details))

    def test_filtered_changes(self):
        self.render("stdout", "stderr")
        button = self.page.get_by_role("button")
        search = self.page.get_by_role("searchbox")
        button.click()
        self.page.locator("summary").first.click()
        search.fill("stdout")
        self.assertEqual(button.inner_text(), "Expand all")
        button.press("Enter")
        self.assertEqual(button.inner_text(), "Collapse all")
        button.click()
        search.fill("")
        self.assertEqual(self.page.locator("details[open] summary").all_text_contents(), ["stderr"])
        self.page.locator("summary").first.press("Space")
        self.page.get_by_role("button", name="Collapse all").wait_for(timeout=2000)
        search.fill("missing")
        self.assertTrue(button.is_disabled())

    def test_no_changes(self):
        self.render()
        self.assertTrue(self.page.locator("#controls").is_hidden())
        self.assertTrue(self.page.locator("#empty").is_visible())
