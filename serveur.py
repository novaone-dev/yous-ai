"""
Yous AI — Evaluation API server (Protocol 1.6)

Production-ready FastAPI server.

Public endpoints (no auth):
  GET  /health
  GET  /leaderboard
  GET  /protocol/{version}

Authenticated endpoints (Bearer token, role-based):
  POST   /submit                    (role: evaluator)
  POST   /evaluate                  (role: evaluator — 501 until Phase 4)
  GET    /audit                     (role: admin)
  POST   /admin/keys                (role: admin)
  DELETE /admin/keys/{key_id}       (role: admin)

Security:
  - Bearer auth with SHA-256 hashed keys
  - Rate limiting per key (in-memory, single-instance)
  - Standard X-RateLimit-* + Retry-After headers on 429
  - Audit logging to SQLite
  - Zero retention by default (prompts/outputs never logged)
  - Optional HTTPS enforcement (YOUS_REQUIRE_TLS=true)

Usage:
  uvicorn serveur:app --host 127.0.0.1 --port 8000

Env vars:
  YOUS_DB_PATH        (default: ./yous_ai.db)
  YOUS_LEADERBOARD    (default: ./leaderboard.json)
  YOUS_RATE_LIMIT     (default: 60 per minute per key)
  YOUS_REQUIRE_TLS    (default: false; set true behind a TLS proxy)
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse

# -----------------------------------------------------------------------------
# Configuration
# -----------------------------------------------------------------------------

DB_PATH = os.getenv("YOUS_DB_PATH", "./yous_ai.db")
LEADERBOARD_PATH = os.getenv("YOUS_LEADERBOARD", "./leaderboard.json")
RATE_LIMIT_PER_MIN = int(os.getenv("YOUS_RATE_LIMIT", "60"))
REQUIRE_TLS = os.getenv("YOUS_REQUIRE_TLS", "false").lower() in {"1", "true", "yes"}

API_KEY_PREFIX = "ysk_"
API_KEY_ENTROPY_BYTES = 32


# -----------------------------------------------------------------------------
# Database
# -----------------------------------------------------------------------------

@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS api_keys (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                key_hash TEXT NOT NULL UNIQUE,
                role TEXT NOT NULL CHECK(role IN ('admin','evaluator','reader')),
                created_at TEXT NOT NULL,
                revoked_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_key_hash ON api_keys(key_hash);

            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                api_key_id TEXT,
                role TEXT,
                endpoint TEXT NOT NULL,
                method TEXT NOT NULL,
                model TEXT,
                protocol_version TEXT,
                result_summary TEXT,
                duration_ms INTEGER,
                remote_addr TEXT,
                status_code INTEGER
            );
            CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_logs(timestamp);
        """)


# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def generate_key() -> str:
    return f"{API_KEY_PREFIX}{secrets.token_urlsafe(API_KEY_ENTROPY_BYTES)}"


# En haut du fichier, ajouter après les autres constantes :
BOOTSTRAP_ADMIN_KEY = os.getenv("YOUS_ADMIN_KEY", "").strip()


def get_api_key_record(raw_key: str) -> Optional[dict]:
    if not raw_key or not raw_key.startswith(API_KEY_PREFIX):
        return None

    # 1. Fallback : clé admin depuis l'env (résiste aux restarts sur free tier)
    if BOOTSTRAP_ADMIN_KEY and secrets.compare_digest(raw_key, BOOTSTRAP_ADMIN_KEY):
        return {
            "id": "env-admin",
            "name": "env-admin",
            "key_hash": "env",
            "role": "admin",
            "created_at": "1970-01-01T00:00:00+00:00",
            "revoked_at": None,
        }

    # 2. Clé en base (comportement normal)
    h = hash_key(raw_key)
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM api_keys WHERE key_hash = ? AND revoked_at IS NULL",
            (h,),
        ).fetchone()
    return dict(row) if row else None


# -----------------------------------------------------------------------------
# Rate limiting (in-memory; documented as single-instance only)
# -----------------------------------------------------------------------------

_RATE_STATE: dict[str, list[float]] = {}


def check_rate_limit(key_id: str) -> tuple[bool, int, int, int]:
    """Returns (allowed, limit, remaining, reset_epoch)."""
    now = time.time()
    window = 60.0
    cutoff = now - window
    hits = [t for t in _RATE_STATE.get(key_id, []) if t > cutoff]
    _RATE_STATE[key_id] = hits
    limit = RATE_LIMIT_PER_MIN
    remaining = max(0, limit - len(hits) - 1)
    reset = int(now + window)
    if len(hits) >= limit:
        return False, limit, 0, reset
    hits.append(now)
    return True, limit, remaining, reset


# -----------------------------------------------------------------------------
# Auth dependency
# -----------------------------------------------------------------------------

def get_current_key(
    request: Request,
    authorization: Optional[str] = Header(None),
) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "missing_api_key",
                "message": "Authorization header must be 'Bearer <key>'.",
            },
        )
    raw = authorization[len("Bearer "):].strip()
    rec = get_api_key_record(raw)
    if not rec:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "invalid_api_key",
                "message": "The provided API key is invalid or revoked.",
            },
        )
    allowed, limit, remaining, reset = check_rate_limit(rec["id"])
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"error": "rate_limit_exceeded"},
            headers={
                "Retry-After": str(max(1, reset - int(time.time()))),
                "X-RateLimit-Limit": str(limit),
                "X-RateLimit-Remaining": "0",
                "X-RateLimit-Reset": str(reset),
            },
        )
    request.state.rate_limit = {
        "limit": limit, "remaining": remaining, "reset": reset,
    }
    return rec


def require_role(role: str):
    def dep(rec: dict = Depends(get_current_key)) -> dict:
        if rec["role"] != "admin" and rec["role"] != role:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error": "forbidden",
                    "message": f"Role '{role}' required; your role is '{rec['role']}'.",
                },
            )
        return rec
    return dep


# -----------------------------------------------------------------------------
# Audit logging
# -----------------------------------------------------------------------------

def log_audit(
    conn: sqlite3.Connection,
    rec: Optional[dict],
    request: Request,
    endpoint: str,
    model: Optional[str] = None,
    protocol_version: Optional[str] = None,
    result_summary: Optional[str] = None,
    duration_ms: Optional[int] = None,
    status_code: int = 200,
) -> None:
    conn.execute(
        """
        INSERT INTO audit_logs
          (timestamp, api_key_id, role, endpoint, method, model,
           protocol_version, result_summary, duration_ms, remote_addr, status_code)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            now_iso(),
            rec["id"] if rec else None,
            rec["role"] if rec else None,
            endpoint,
            request.method,
            model,
            protocol_version,
            result_summary,
            duration_ms,
            request.client.host if request.client else None,
            status_code,
        ),
    )


# -----------------------------------------------------------------------------
# FastAPI app
# -----------------------------------------------------------------------------

app = FastAPI(
    title="Yous AI API",
    version="1.6.0",
    description="Physical Adaptation Benchmark — Protocol 1.6 (frozen)",
)


@app.on_event("startup")
def _startup():
    init_db()


@app.middleware("http")
async def enforce_tls(request: Request, call_next):
    if REQUIRE_TLS:
        proto = request.headers.get("x-forwarded-proto", request.url.scheme)
        if proto != "https":
            return JSONResponse(
                status_code=400,
                content={"error": "tls_required", "message": "Use HTTPS."},
            )
    return await call_next(request)


@app.middleware("http")
async def add_rate_headers(request: Request, call_next):
    response = await call_next(request)
    rl = getattr(request.state, "rate_limit", None)
    if rl:
        response.headers["X-RateLimit-Limit"] = str(rl["limit"])
        response.headers["X-RateLimit-Remaining"] = str(rl["remaining"])
        response.headers["X-RateLimit-Reset"] = str(rl["reset"])
    return response


# --- Public endpoints --------------------------------------------------------

@app.get("/health", tags=["public"])
def health():
    try:
        from version import PROTOCOL_VERSION_SEMVER, PROTOCOL_STATUS, PROTOCOL_NAME
        return {
            "status": "ok",
            "protocol_name": PROTOCOL_NAME,
            "protocol_version": PROTOCOL_VERSION_SEMVER,
            "protocol_status": PROTOCOL_STATUS,
        }
    except ImportError:
        return {"status": "ok", "protocol_version": "1.6", "protocol_status": "frozen"}


@app.get("/leaderboard", tags=["public"])
def leaderboard():
    if not Path(LEADERBOARD_PATH).exists():
        return {"entries": []}
    try:
        data = json.loads(Path(LEADERBOARD_PATH).read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"entries": [], "warning": "leaderboard.json malformed"}
    entries = data if isinstance(data, list) else data.get("entries", [])
    return {"entries": entries}


@app.get("/protocol/{version}", tags=["public"])
def protocol(version: str):
    try:
        from protocole import get_protocol_metadata, PROTOCOL_VERSION
    except ImportError:
        raise HTTPException(status_code=500, detail={"error": "protocole_missing"})
    if version != PROTOCOL_VERSION:
        raise HTTPException(status_code=404, detail={"error": "unknown_protocol_version"})
    return {"version": version, "constants": get_protocol_metadata()}


# --- Authenticated endpoints -------------------------------------------------

@app.post("/submit", tags=["evaluation"])
async def submit(request: Request, rec: dict = Depends(require_role("evaluator"))):
    start = time.time()
    body = await request.json()

    with tempfile.NamedTemporaryFile(
        "w", suffix=".json", delete=False, encoding="utf-8"
    ) as f:
        json.dump(body, f)
        tmp_path = f.name

    try:
        verifier = Path(__file__).parent / "verify_certificat.py"
        if not verifier.exists():
            raise HTTPException(
                status_code=500,
                detail={"error": "verifier_missing",
                        "message": "verify_certificat.py not found"},
            )
        result = subprocess.run(
            [sys.executable, str(verifier), tmp_path, "--strict"],
            capture_output=True, text=True, timeout=30,
        )
    finally:
        Path(tmp_path).unlink(missing_ok=True)

    duration_ms = int((time.time() - start) * 1000)

    if result.returncode != 0:
        with db() as conn:
            log_audit(conn, rec, request, "/submit",
                      result_summary="invalid_certificate",
                      duration_ms=duration_ms, status_code=400)
        raise HTTPException(
            status_code=400,
            detail={
                "error": "invalid_certificate",
                "message": "verify_certificat.py rejected the report.",
                "stdout": result.stdout[-500:],
                "stderr": result.stderr[-500:],
            },
        )

    entry = {
        "model_name": body.get("model_name"),
        "model_version": body.get("model_version"),
        "protocol_version": body.get("protocol_version"),
        "mode": body.get("mode"),
        "nb_taches": body.get("nb_taches"),
        "seed": body.get("seed"),
        "success_rate": body.get("scores", {}).get("success_rate"),
        "submitted_at": now_iso(),
        "report_hash": hash_key(json.dumps(body, sort_keys=True)),
    }

    entries = []
    if Path(LEADERBOARD_PATH).exists():
        try:
            data = json.loads(Path(LEADERBOARD_PATH).read_text(encoding="utf-8"))
            entries = data if isinstance(data, list) else data.get("entries", [])
        except json.JSONDecodeError:
            entries = []
    entries.append(entry)
    Path(LEADERBOARD_PATH).write_text(
        json.dumps(entries, indent=2), encoding="utf-8"
    )

    with db() as conn:
        log_audit(conn, rec, request, "/submit",
                  model=body.get("model_name"),
                  protocol_version=body.get("protocol_version"),
                  result_summary="accepted",
                  duration_ms=duration_ms, status_code=200)

    return {
        "status": "accepted",
        "report_hash": entry["report_hash"],
        "timestamp": entry["submitted_at"],
    }


@app.post("/evaluate", tags=["evaluation"])
async def evaluate(request: Request, rec: dict = Depends(require_role("evaluator"))):
    raise HTTPException(
        status_code=501,
        detail={
            "error": "not_implemented",
            "message": "/evaluate is planned for Phase 4 (paid tier).",
            "docs": "https://novaone-dev.github.io/yous-ai/",
        },
    )


@app.get("/audit", tags=["evaluation"])
def audit(rec: dict = Depends(require_role("admin")), limit: int = 100):
    with db() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return {"logs": [dict(r) for r in rows]}


@app.post("/admin/keys", tags=["admin"])
def create_key(body: dict, rec: dict = Depends(require_role("admin"))):
    name = (body.get("name") or "").strip()
    role = (body.get("role") or "").strip()
    if not name or role not in {"admin", "evaluator", "reader"}:
        raise HTTPException(status_code=400, detail={"error": "invalid_request"})
    raw = generate_key()
    key_id = secrets.token_hex(8)
    with db() as conn:
        conn.execute(
            "INSERT INTO api_keys (id, name, key_hash, role, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (key_id, name, hash_key(raw), role, now_iso()),
        )
    return {
        "id": key_id,
        "name": name,
        "role": role,
        "key": raw,
        "warning": "Store this key now. It will never be shown again.",
    }


@app.delete("/admin/keys/{key_id}", tags=["admin"])
def revoke_key(key_id: str, rec: dict = Depends(require_role("admin"))):
    with db() as conn:
        r = conn.execute(
            "UPDATE api_keys SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
            (now_iso(), key_id),
        )
    if r.rowcount == 0:
        raise HTTPException(status_code=404, detail={"error": "key_not_found"})
    return {"status": "revoked", "id": key_id}