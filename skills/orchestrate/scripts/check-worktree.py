"""実行役に指定した linked worktree・ブランチ・HEAD を読み取りで照合する。"""

from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path


def git(path: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(path), *args], text=True, stderr=subprocess.PIPE).strip()


def check(path: Path, branch: str, sha: str) -> None:
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", sha):
        raise ValueError("SHA は完全なコミット ID を指定する")
    path = path.resolve(strict=True)
    root = Path(git(path, "rev-parse", "--show-toplevel")).resolve()
    git_dir = Path(git(path, "rev-parse", "--absolute-git-dir")).resolve()
    common = Path(git(path, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
    if root != path or git_dir == common:
        raise ValueError("指定先は独立した linked worktree のルートではない")
    if git(path, "branch", "--show-current") != branch:
        raise ValueError("ブランチが一致しない")
    if git(path, "rev-parse", "HEAD") != git(path, "rev-parse", "--verify", sha + "^{commit}"):
        raise ValueError("HEAD が一致しない")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("branch")
    parser.add_argument("sha")
    args = parser.parse_args()
    try:
        check(args.path, args.branch, args.sha)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"worktree の照合に失敗: {exc}\n")
    print("worktree・ブランチ・HEAD が一致")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
