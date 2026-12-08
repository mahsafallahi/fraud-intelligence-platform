"""Scan the repository (and optional log files) for secrets (Phase 9, docs/phase9_design.md §2 test 9).

    python scripts/secret_scan.py [LOG_FILE ...]

Scans every tracked file (`git ls-files`) plus the given files for:
- api_key:   an API key of this project (fip_<12 hex>_<43 base64url>)
- hex_secret: a run of 64 hex characters on a line that has the word "key" or "secret"
              (a SHA-256-shaped key value next to its name)
- env_value: the literal value of any non-empty .env entry (read in memory, never printed)

Findings are printed as `path:line kind` only, never the matched text. Exit 1 if
anything is found, 0 otherwise. The test runs a positive control first (a planted fake
key must be found) before a zero is trusted (rule H7).
"""

import re
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
API_KEY = re.compile(r"fip_[0-9a-f]{12}_[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-])")
HEX64 = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{64}(?![0-9a-fA-F])")
KEY_WORD = re.compile(r"(?i)(?<![a-z])(key|secret)")
MIN_ENV_LEN = 12      # shorter .env values (e.g. a default user name) are not distinctive enough


def env_values(env_path: Path) -> list[str]:
    if not env_path.is_file():
        return []
    values = []
    for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        value = line.split("=", 1)[1].strip().strip('"').strip("'")
        if len(value) >= MIN_ENV_LEN:
            values.append(value)
    return values


def tracked_files(root: Path = PROJECT_ROOT) -> list[Path]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True, timeout=60)
    return [root / p for p in out.stdout.decode("utf-8").split("\0") if p]


def scan_text(text: str, secrets_: list[str]) -> list[tuple[int, str]]:
    found = []
    for n, line in enumerate(text.splitlines(), start=1):
        if API_KEY.search(line):
            found.append((n, "api_key"))
        if HEX64.search(line) and KEY_WORD.search(line):
            found.append((n, "hex_secret"))
        if any(v in line for v in secrets_):
            found.append((n, "env_value"))
    return found


def scan(paths, secrets_: list[str], root: Path = PROJECT_ROOT) -> list[str]:
    findings = []
    for path in paths:
        path = Path(path)
        if not path.is_file():
            continue
        text = path.read_bytes().decode("utf-8", errors="ignore")
        try:
            name = path.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            name = str(path)
        findings += [f"{name}:{n} {kind}" for n, kind in scan_text(text, secrets_)]
    return findings


def main(argv=None) -> int:
    extra = [Path(a) for a in (argv if argv is not None else sys.argv[1:])]
    secrets_ = env_values(PROJECT_ROOT / ".env")
    findings = scan(tracked_files() + extra, secrets_)
    for f in findings:
        print(f)
    print(f"{len(findings)} finding(s) in {len(tracked_files()) + len(extra)} file(s); "
          f"{len(secrets_)} .env value(s) checked")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
