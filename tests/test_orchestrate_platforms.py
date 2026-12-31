"""共有 orchestrate の配布設定と worktree 照合を確かめる。"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills/orchestrate"


class PlatformInstructionsTest(unittest.TestCase):
    def test_codex_distribution_and_platform_references(self):
        variables = (ROOT / "ansible/roles/codex_config/vars/main.yml").read_text()
        skills = variables.split("codex_shared_skills:", 1)[1].split("codex_shared_skill_sources:", 1)[0]
        self.assertIn("  - orchestrate\n", skills)
        hooks = variables.split("codex_shared_hooks:", 1)[1].split("codex_claude_hook_names:", 1)[0]
        self.assertNotIn("  - orchestrate-scope-guard.py", hooks)
        self.assertNotIn("  - orchestrate-slots-guard.py", hooks)
        body = (SKILL / "SKILL.md").read_text()
        for name in ("claude", "codex"):
            relative = f"platforms/{name}.md"
            self.assertIn(f"({relative})", body)
            self.assertTrue((SKILL / relative).is_file())

    def test_common_docs_do_not_depend_on_platform_specific_tools(self):
        for path in SKILL.glob("*.md"):
            with self.subTest(path=path.name):
                source = path.read_text()
                self.assertNotRegex(source, r"CLAUDE_(?:CODE|SKILL)|AskUserQuestion|SendMessage|isolation:|spawn_agent")


class WorktreeCheckTest(unittest.TestCase):
    def test_requires_exact_linked_worktree_branch_and_commit(self):
        with tempfile.TemporaryDirectory() as directory:
            main = Path(directory) / "main"
            linked = Path(directory) / "linked"
            main.mkdir()

            def git(*args: str) -> str:
                return subprocess.check_output(["git", "-C", str(main), *args], text=True).strip()

            git("init", "-q")
            git(
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.com",
                "-c",
                "commit.gpgsign=false",
                "commit",
                "--allow-empty",
                "-qm",
                "initial",
            )
            sha = git("rev-parse", "HEAD")
            branch = git("branch", "--show-current")
            git("worktree", "add", "-qb", "feature/test", str(linked), sha)
            script = SKILL / "scripts/check-worktree.py"

            def run(path: Path, name: str, commit: str) -> int:
                result = subprocess.run(
                    [sys.executable, str(script), str(path), name, commit],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                return result.returncode

            self.assertEqual(run(linked, "feature/test", sha), 0)
            self.assertNotEqual(run(main, branch, sha), 0)
            self.assertNotEqual(run(linked, branch, sha), 0)
            self.assertNotEqual(run(linked, "feature/test", "0" * 40), 0)
            child = linked / "child"
            child.mkdir()
            self.assertNotEqual(run(child, "feature/test", sha), 0)


if __name__ == "__main__":
    unittest.main()
