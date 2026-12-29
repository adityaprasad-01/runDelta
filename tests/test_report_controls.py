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

    def test_measurements_table_has_accessible_name(self):
        self.render()
        table = self.page.get_by_role("table", name="Measurements", exact=True)
        self.assertTrue(table.is_visible())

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

    def test_filter_match_count(self):
        self.render("stdout stdout", "stderr")
        search = self.page.get_by_role("searchbox")
        count = self.page.get_by_role("status")
        empty = self.page.locator("#empty")
        self.assertEqual(count.count(), 1)
        self.assertEqual(count.inner_text(), "2 of 2 changes")
        search.fill("stdout")
        self.assertEqual(count.inner_text(), "1 of 2 changes")
        self.assertTrue(search.evaluate("el => el === document.activeElement"))

        search.fill("missing")
        self.assertEqual(count.inner_text(), "0 of 2 changes")
        self.assertEqual(empty.inner_text(), "No matches for this filter.")
        self.assertNotEqual(empty.get_attribute("role"), "status")
        count.evaluate("""el => {
          window.countUpdates = 0;
          new MutationObserver(() => window.countUpdates++).observe(el, {childList: true, characterData: true, subtree: true});
        }""")
        search.fill("still missing")
        self.assertEqual(count.inner_text(), "0 of 2 changes")
        self.assertEqual(self.page.evaluate("window.countUpdates"), 0)

        search.fill("")
        self.assertEqual(count.inner_text(), "2 of 2 changes")
        self.assertTrue(empty.is_hidden())
        self.assertTrue(search.evaluate("el => el === document.activeElement"))

    def test_no_changes(self):
        self.render()
        self.assertTrue(self.page.locator("#controls").is_hidden())
        self.assertTrue(self.page.locator("#empty").is_visible())
        self.assertEqual(self.page.locator("#empty").inner_text(), "No output, file or exit differences.")
        self.assertTrue(self.page.locator("#match-count").is_hidden())
        self.assertEqual(self.page.get_by_role("status").inner_text(), "No output, file or exit differences.")
