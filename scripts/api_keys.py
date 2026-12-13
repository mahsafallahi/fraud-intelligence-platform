"""Create, list, revoke and rotate API keys (Phase 9, docs/phase9_design.md §2).

    python scripts/api_keys.py create --owner reviewer-1 --scopes score --tier public --days 90
    python scripts/api_keys.py list
    python scripts/api_keys.py revoke --key-id 0123456789ab
    python scripts/api_keys.py revoke --owner redteam-main          # every active key of that owner
    python scripts/api_keys.py rotate --key-id 0123456789ab          # old key valid 24 h more
    python scripts/api_keys.py rotate --finish --key-id 0123456789ab # revoke the old key now

The owner runs this in their own terminal. `create` and `rotate` print the full key ONCE;
it is never stored (the store holds sha256(secret) only) and must never be pasted into a
chat, a log or a commit. `list` shows ids, owners, dates and state, never hashes.
Store: data/security/api_keys.json (git-ignored), or --store PATH.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.security.keys import (DEFAULT_DAYS, SCOPES, TIERS, create_key, finish_rotation,  # noqa: E402
                               list_keys, revoke_key, rotate_key)

DEFAULT_STORE = Path(__file__).resolve().parents[1] / "data" / "security" / "api_keys.json"


def main(argv=None, out=None) -> int:
    out = out or sys.stdout
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--store", type=Path, default=DEFAULT_STORE)
    sub = parser.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create")
    c.add_argument("--owner", required=True)
    c.add_argument("--scopes", required=True, help=f"comma-separated, among {','.join(SCOPES)}")
    c.add_argument("--tier", required=True, choices=TIERS)
    c.add_argument("--days", type=int, default=DEFAULT_DAYS)
    sub.add_parser("list")
    r = sub.add_parser("revoke")
    who = r.add_mutually_exclusive_group(required=True)
    who.add_argument("--key-id")
    who.add_argument("--owner", help="revoke every active key of this owner (prints key ids only)")
    o = sub.add_parser("rotate")
    o.add_argument("--key-id", required=True)
    o.add_argument("--days", type=int, default=DEFAULT_DAYS)
    o.add_argument("--finish", action="store_true", help="revoke the old key now (end the 24 h overlap)")
    args = parser.parse_args(argv)

    try:
        if args.cmd == "create":
            key = create_key(args.store, args.owner, args.scopes.split(","), args.tier, args.days)
            print("New key (shown once; store it in a password manager, never in a chat or a file):", file=out)
            print(key, file=out)
        elif args.cmd == "list":
            print(json.dumps(list_keys(args.store), indent=2), file=out)
        elif args.cmd == "revoke" and args.owner:
            ids = [k["key_id"] for k in list_keys(args.store) if k["owner"] == args.owner and k["state"] == "active"]
            for key_id in ids:
                revoke_key(args.store, key_id)
            print(f"revoked {len(ids)} key(s) of {args.owner}: {', '.join(ids) or '-'}", file=out)
        elif args.cmd == "revoke":
            revoke_key(args.store, args.key_id)
            print(f"revoked {args.key_id}", file=out)
        elif args.finish:
            finish_rotation(args.store, args.key_id)
            print(f"rotation finished: {args.key_id} revoked", file=out)
        else:
            key = rotate_key(args.store, args.key_id, args.days)
            print(f"{args.key_id} stays valid for 24 h. New key (shown once):", file=out)
            print(key, file=out)
    except (KeyError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
