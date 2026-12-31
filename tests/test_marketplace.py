"""クラウドのセッションに skill を渡す marketplace.json を確かめる。"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = json.loads((ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
PLUGIN = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))["plugins"][0]
LISTED = {Path(path).name for path in PLUGIN["skills"]}


class MarketplaceTest(unittest.TestCase):
    def test_listed_paths_exist(self):
        for path in PLUGIN["skills"]:
            self.assertTrue((ROOT / path / "SKILL.md").is_file(), path)

    def test_default_directories_are_not_scanned(self):
        """この形を崩すと、claude plugin install で入れたときに agents/ や skills/ の全部が読み込まれる。"""
        self.assertEqual(MANIFEST["agents"], [])
        self.assertNotIn("skills", MANIFEST)

    def test_no_bin_directory(self):
        """claude.ai は bin/ のあるプラグインを受け付けない。"""
        self.assertFalse((ROOT / "bin").exists())

    def test_every_skill_is_listed_or_explained(self):
        """足した skill を、渡すかどうか決めないままにしない。"""
        rows = re.findall(r"^\| (`.+?) +\|", (ROOT / "docs/cloud.md").read_text(encoding="utf-8"), re.MULTILINE)
        excluded = set(re.findall(r"`([a-z-]+)`", " ".join(rows)))
        skills = {path.parent.name for path in (ROOT / "skills").glob("*/SKILL.md")}
        self.assertEqual(LISTED | excluded, skills)
        self.assertFalse(LISTED & excluded)


if __name__ == "__main__":
    unittest.main()
