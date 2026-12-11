"""Stage, commit, and push daily trend reports to GitHub for Vercel auto-deployment."""

from __future__ import annotations

import argparse
from pathlib import Path
import subprocess
import sys


def run_git(repo_dir: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    """Run a git command inside the report repository."""
    return subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Commit and push generated trend reports to GitHub.")
    parser.add_argument("report_dir", help="Path to the dated report folder (e.g. D:\\cyber-dost-reports\\2026-12-10)")
    args = parser.parse_args()

    target = Path(args.report_dir).resolve()
    repo_dir = target.parent if target.is_dir() else target.parent.parent
    date_label = target.name

    if not (repo_dir / ".git").exists():
        print(f"Error: No Git repository found in {repo_dir}", file=sys.stderr)
        return 1

    paths_to_stage = [
        date_label,
        "index.html",
        "archive.html",
        "methodology.html",
        "about.html",
        "contact.html",
        "dates.json",
        "recent-topics.md",
    ]
    existing_paths = [p for p in paths_to_stage if (repo_dir / p).exists()]
    if not existing_paths:
        print("Nothing to stage.")
        return 0

    add_res = run_git(repo_dir, ["add", "--", *existing_paths])
    if add_res.returncode != 0:
        print(f"git add failed: {add_res.stderr}", file=sys.stderr)
        return add_res.returncode

    diff_res = run_git(repo_dir, ["diff", "--cached", "--quiet"])
    if diff_res.returncode == 0:
        print("No new staged changes to commit.")
    else:
        commit_res = run_git(repo_dir, ["commit", "-m", f"Daily India social & music trend report ({date_label})"])
        if commit_res.returncode != 0:
            print(f"git commit failed: {commit_res.stderr}", file=sys.stderr)
            return commit_res.returncode
        print(commit_res.stdout.strip())

    remote_res = run_git(repo_dir, ["remote", "get-url", "origin"])
    if remote_res.returncode != 0:
        print("No 'origin' remote configured yet; committed locally without pushing.")
        return 0

    push_res = run_git(repo_dir, ["push", "origin", "main"])
    if push_res.returncode != 0:
        print(f"git push failed: {push_res.stderr}", file=sys.stderr)
        return push_res.returncode

    print(f"Pushed {date_label} to origin/main (Vercel auto-deploy triggered).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
