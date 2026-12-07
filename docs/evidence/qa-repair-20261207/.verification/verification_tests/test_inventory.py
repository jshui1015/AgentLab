import re
import unittest
from app import page


def inventory_table(html):
    m = re.search(r"<table\b[^>]*>(.*?)</table>", html, re.S | re.I)
    return m.group(0) if m else ""


class TestInventory(unittest.TestCase):
    def test_removed_row(self):
        html = page()
        table = inventory_table(html)
        self.assertTrue(table, "inventory table not found in page: %r" % (html,))
        self.assertNotIn("Alex", table)

    def test_removal_confirmation_outside_table(self):
        html = page()
        table = inventory_table(html)
        outside = html.replace(table, "")
        self.assertIn("Alex", outside)


if __name__ == "__main__":
    unittest.main()
