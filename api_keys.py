"""Yous AI — API key management CLI.

Usage:
  python api_keys.py bootstrap          # Create first admin key (no auth)
  python api_keys.py list               # List all keys
  python api_keys.py revoke <key_id>    # Revoke a key
"""
import argparse
import secrets
import sys
from datetime import datetime, timezone

from serveur import db, hash_key, generate_key, init_db


def bootstrap(_args):
    init_db()
    raw = generate_key()
    key_id = secrets.token_hex(8)
    with db() as conn:
        conn.execute(
            "INSERT INTO api_keys (id, name, key_hash, role, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (key_id, "bootstrap", hash_key(raw), "admin",
             datetime.now(timezone.utc).isoformat()),
        )
    print(f"[OK] Admin key created (id: {key_id})")
    print("     Store this key NOW, it will NOT be shown again:")
    print()
    print(f"     {raw}")
    print()
    print(f"     Use it as: Authorization: Bearer {raw}")


def list_keys(_args):
    init_db()
    with db() as conn:
        rows = conn.execute(
            "SELECT id, name, role, created_at, revoked_at "
            "FROM api_keys ORDER BY created_at"
        ).fetchall()
    for r in rows:
        st = "REVOKED" if r["revoked_at"] else "active "
        print(f"[{st}] {r['id']} | {r['role']:10s} | {r['name']:25s} | {r['created_at']}")


def revoke(args):
    init_db()
    with db() as conn:
        r = conn.execute(
            "UPDATE api_keys SET revoked_at = ? "
            "WHERE id = ? AND revoked_at IS NULL",
            (datetime.now(timezone.utc).isoformat(), args.key_id),
        )
    if r.rowcount == 0:
        print(f"[ERR] Key not found or already revoked: {args.key_id}")
        sys.exit(1)
    print(f"[OK] Key revoked: {args.key_id}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Yous AI API key management")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("bootstrap").set_defaults(func=bootstrap)
    sub.add_parser("list").set_defaults(func=list_keys)
    rv = sub.add_parser("revoke")
    rv.add_argument("key_id")
    rv.set_defaults(func=revoke)
    args = p.parse_args()
    args.func(args)