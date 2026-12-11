import py_compile
import unittest
from pathlib import Path

from src.evaluation.delivery_integrity import check_delivery


BUGGY_DECK = """<!DOCTYPE html>
<html><head><style>
.slide { display: none; position: absolute; inset: 0; }
.slide.active { display: block; }
.title-slide { display: flex; flex-direction: column; justify-content: center; }
</style></head><body>
<section class="slide active title-slide"><h1>Cover</h1></section>
<section class="slide"><h2>Slide 2</h2></section>
</body></html>
"""

FIXED_DECK = BUGGY_DECK.replace(".title-slide {", ".slide.active.title-slide {")

SCROLL_DECK = """<!DOCTYPE html>
<html><head><style>
.slide { min-height: 100vh; display: block; }
.title-slide { display: flex; }
</style></head><body>
<section class="slide title-slide"><h1>Cover</h1></section>
<section class="slide"><h2>Slide 2</h2></section>
</body></html>
"""


class SlideVisibilityCheckTests(unittest.TestCase):
    def test_unqualified_modifier_display_after_slide_hide_is_flagged(self):
        result = check_delivery({"index.html": BUGGY_DECK})
        self.assertFalse(result["success"])
        self.assertEqual(len(result["defects"]), 1)
        defect = result["defects"][0]
        self.assertEqual(defect["files"], ["index.html"])
        self.assertIn(".title-slide", defect["actual"])
        self.assertIn(".slide.active.title-slide", defect["expected"])

    def test_active_qualified_modifier_passes(self):
        result = check_delivery({"index.html": FIXED_DECK})
        self.assertTrue(result["success"], result)

    def test_scroll_snap_deck_without_display_none_passes(self):
        result = check_delivery({"index.html": SCROLL_DECK})
        self.assertTrue(result["success"], result)

    def test_browser_worker_syntax_valid(self):
        py_compile.compile("src/evaluation/browser_worker.py", doraise=True)


if __name__ == "__main__":
    unittest.main()
