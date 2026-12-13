"""Check a `pip install --dry-run --report` result and write a hashed lock (Phase 9, B2).

    .venv/Scripts/python.exe scripts/check_lock.py REPORT.json --lock requirements-replay.lock \
        --header "..." [--constraints constraints-ci.txt]

Checks (exit 1 on any failure, nothing written):
- stop condition S12: every resolved package exists in constraints-ci.txt with the SAME
  version (a resolution may not move an existing pin, nor add an untested package);
- every artifact is a wheel (no sdist, so nothing is built at install time);
- every artifact comes from files.pythonhosted.org (PyPI) and has a sha256 in the report.
Then writes the lock: one `name==version \\` + `--hash=sha256:...` per package, sorted.
"""

import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

PIN = re.compile(r"^([A-Za-z0-9_.-]+)==([^\s;]+)", re.M)


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def constraints(path: Path) -> dict[str, str]:
    return {norm(k): v for k, v in PIN.findall(Path(path).read_text(encoding="utf-8"))}


def check(report: dict, pins: dict[str, str]) -> tuple[list[tuple[str, str, str]], list[str]]:
    """(name, version, sha256) per package, and the list of problems."""
    rows, problems = [], []
    for item in report.get("install", []):
        meta, info = item["metadata"], item["download_info"]
        name, version = norm(meta["name"]), meta["version"]
        url = info.get("url", "")
        sha = info.get("archive_info", {}).get("hashes", {}).get("sha256")
        if pins.get(name) != version:
            problems.append(f"S12: {name}=={version} resolved, constraints-ci.txt has {pins.get(name)}")
        if not url.endswith(".whl"):
            problems.append(f"{name}: not a wheel ({Path(urlparse(url).path).name})")
        if urlparse(url).hostname != "files.pythonhosted.org":
            problems.append(f"{name}: not from PyPI ({urlparse(url).hostname})")
        if not sha or not re.fullmatch(r"[0-9a-f]{64}", sha):
            problems.append(f"{name}: no sha256 in the report")
        rows.append((name, version, sha or ""))
    if not rows:
        problems.append("the report installs nothing")
    return sorted(rows), problems


def lock_text(rows, header: str) -> str:
    lines = [f"# {h}" if h else "#" for h in header.splitlines()] + [""]
    for name, version, sha in rows:
        lines += [f"{name}=={version} \\", f"    --hash=sha256:{sha}"]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("report")
    ap.add_argument("--lock", required=True)
    ap.add_argument("--header", required=True)
    ap.add_argument("--constraints", default="constraints-ci.txt")
    a = ap.parse_args(argv)
    report = json.loads(Path(a.report).read_text(encoding="utf-8"))
    rows, problems = check(report, constraints(Path(a.constraints)))
    if problems:
        print("\n".join(problems))
        return 1
    Path(a.lock).write_text(lock_text(rows, a.header), encoding="utf-8", newline="\n")
    print(json.dumps({"packages": len(rows), "lock": a.lock}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
