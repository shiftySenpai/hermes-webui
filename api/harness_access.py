"""Musashi — per-user agent (profile) access configuration.

Maps logged-in users to the Hermes profiles ("agents") they may see/use, plus a
default profile applied at login. Admin-managed via the /access page.

Storage: STATE_DIR/harness_access.json —
    { "<username>": {"profiles": [...], "default_profile": "<name>"}, ... }

When HARNESS_SPLUNK_DELEGATE=1 the username comes from the Splunk-validated
login session; otherwise it is the break-glass 'local' user. Users with no
entry get every profile (permissive default — config is opt-in).
"""
from __future__ import annotations

import json
import logging
import os
import threading

logger = logging.getLogger(__name__)

_LOCK = threading.RLock()


def _path():
    from api.config import STATE_DIR
    return STATE_DIR / "harness_access.json"


def _admins() -> set[str]:
    raw = os.environ.get("HARNESS_ADMINS", "admin,local")
    return {u.strip() for u in raw.split(",") if u.strip()}


def load() -> dict:
    try:
        p = _path()
        if not p.exists():
            return {}
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        logger.warning("harness_access: unreadable store, using empty", exc_info=True)
        return {}


def save(data: dict) -> None:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(p)


def current_username(handler) -> str | None:
    """Username bound to the request's auth session (None for legacy sessions)."""
    try:
        from api.auth import _SESSIONS_LOCK, _sessions, parse_cookie
        cookie = parse_cookie(handler)
        if not cookie or "." not in cookie:
            return None
        token = cookie.rsplit(".", 1)[0]
        with _SESSIONS_LOCK:
            rec = _sessions.get(token)
        if isinstance(rec, dict):
            return rec.get("username") or None
    except Exception:
        logger.debug("harness_access: no session username", exc_info=True)
    return None


def is_admin(username: str | None) -> bool:
    # Legacy/password sessions carry no username → treated as the break-glass admin.
    if username is None:
        return True
    return username in _admins()


def config_for(username: str | None) -> dict:
    if not username:
        return {}
    with _LOCK:
        cfg = load().get(username) or {}
    return cfg if isinstance(cfg, dict) else {}


def allowed_profiles(username: str | None) -> set[str] | None:
    """Set of profile names the user may use; None = unrestricted (admin/legacy)."""
    if is_admin(username):
        return None
    names = config_for(username).get("profiles")
    if not names or not isinstance(names, list):
        return None  # no assignment yet → permissive
    return {str(n) for n in names}


def default_profile(username: str | None) -> str | None:
    dp = config_for(username).get("default_profile")
    return str(dp) if dp else None


def _profile_name(p) -> str:
    return str(p.get("name", "")) if isinstance(p, dict) else str(p)


def filter_payload(handler, payload: dict) -> dict:
    """Apply per-user gating to a /api/profiles response payload."""
    username = current_username(handler)
    allowed = allowed_profiles(username)
    profiles = payload.get("profiles") or []
    if allowed is not None:
        profiles = [p for p in profiles if _profile_name(p) in allowed]
        payload["profiles"] = profiles
        names = [_profile_name(p) for p in profiles]
        active = str(payload.get("active") or "")
        if names and active not in names:
            payload["active"] = default_profile(username) or names[0]
    return payload


def set_user_config(username: str, profiles: list[str],
                    default_profile_name: str | None) -> dict:
    with _LOCK:
        data = load()
        entry: dict = {"profiles": sorted({str(p) for p in profiles if str(p).strip()})}
        if default_profile_name:
            entry["default_profile"] = str(default_profile_name)
        if not profiles and not default_profile_name:
            data.pop(username, None)
        else:
            data[username] = entry
        save(data)
        return data.get(username, {})
