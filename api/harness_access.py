"""Musashi — per-user AND per-Splunk-role agent (profile) access configuration.

Storage: STATE_DIR/harness_access.json — store v2:
    {
      "v": 2,
      "users": { "<username>": {"profiles": [...], "default_profile": "...",
                                "roles": ["..."]}, ... },
      "roles": { "<splunk-role>": {"profiles": [...], "default_profile": "..."} }
    }
Legacy v1 ({username: {...}} at top level) is read and migrated transparently.

Resolution order for a user's *visible agents*:
    direct user profiles  ∪  union(profiles of every mapped Splunk role the user
    holds).  An empty result = unrestricted (permissive default — opt-in config).
Default agent: user's own default, else the default of a mapped role.

Admins (HARNESS_ADMINS) always see everything; disabling an agent hides it from
non-admins but admins can still switch to it for testing.

When HARNESS_SPLUNK_DELEGATE=1 the username/roles come from the Splunk-validated
login (roles fetched from splunkd current-context at login time); otherwise it
is the break-glass 'local' user.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path

logger = logging.getLogger(__name__)

_LOCK = threading.RLock()

# Root-config key where harness admins park disabled agents
# (agent-local to this fork; `default` can never be disabled).
PROFILES_DISABLED_KEY = "profiles_disabled"


def _hermes_base() -> Path:
    return Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))


def _path():
    from api.config import STATE_DIR
    return STATE_DIR / "harness_access.json"


def _admins() -> set[str]:
    raw = os.environ.get("HARNESS_ADMINS", "admin,local")
    return {u.strip() for u in raw.split(",") if u.strip()}


# ── storage ────────────────────────────────────────────────────────────────


def _normalize(raw: dict) -> dict:
    """Return a v2 store. Legacy v1 is {username: entry} at top level."""
    if not isinstance(raw, dict):
        return {"v": 2, "users": {}, "roles": {}}
    if raw.get("v") == 2 and ("users" in raw or "roles" in raw):
        return {
            "v": 2,
            "users": dict(raw.get("users") or {}),
            "roles": dict(raw.get("roles") or {}),
        }
    # legacy: {username: {...}} (skip accidental non-dict values)
    users = {
        str(u): dict(e) for u, e in raw.items()
        if u not in ("v", "users", "roles") and isinstance(e, dict)
    }
    return {"v": 2, "users": users, "roles": {}}


def load() -> dict:
    try:
        p = _path()
        if not p.exists():
            return {"v": 2, "users": {}, "roles": {}}
        return _normalize(json.loads(p.read_text(encoding="utf-8")))
    except Exception:
        logger.warning("harness_access: unreadable store, using empty", exc_info=True)
        return {"v": 2, "users": {}, "roles": {}}


def save(store: dict) -> None:
    store = _normalize(store)
    p = _path()
    p.parent.mkdir(exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(store, indent=2), encoding="utf-8")
    tmp.replace(p)


# ── session binding ────────────────────────────────────────────────────────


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


# ── config accessors (store v2) ────────────────────────────────────────────


def user_entry(username: str | None) -> dict:
    if not username:
        return {}
    with _LOCK:
        return dict(load()["users"].get(username) or {})


def role_entries() -> dict:
    with _LOCK:
        return dict(load()["roles"])


def set_user_config(username: str, profiles: list[str],
                    default_profile_name: str | None) -> dict:
    with _LOCK:
        store = load()
        entry: dict = dict(store["users"].get(username) or {})
        entry["profiles"] = sorted({str(p) for p in profiles if str(p).strip()})
        if default_profile_name:
            entry["default_profile"] = str(default_profile_name)
        else:
            entry.pop("default_profile", None)
        if not entry["profiles"] and not entry.get("default_profile"):
            store["users"].pop(username, None)
        else:
            store["users"][username] = entry
        save(store)
        return dict(store["users"].get(username, {}))


def set_user_roles(username: str, roles: list[str]) -> None:
    """Cache a user's Splunk roles (refreshed on every delegated login)."""
    roles = sorted({str(r) for r in roles if str(r).strip()})
    with _LOCK:
        store = load()
        entry = dict(store["users"].get(username) or {})
        if roles:
            entry["roles"] = roles
        else:
            entry.pop("roles", None)
        if entry:
            store["users"][username] = entry
        else:
            store["users"].pop(username, None)
        save(store)


def set_role_config(role: str, profiles: list[str],
                    default_profile_name: str | None) -> dict:
    role = str(role).strip()
    if not role:
        raise ValueError("role name required")
    with _LOCK:
        store = load()
        entry: dict = {"profiles": sorted({str(p) for p in profiles if str(p).strip()})}
        if default_profile_name:
            entry["default_profile"] = str(default_profile_name)
        if not entry["profiles"] and not default_profile_name:
            store["roles"].pop(role, None)
        else:
            store["roles"][role] = entry
        save(store)
        return dict(store["roles"].get(role, {}))


def delete_role_config(role: str) -> None:
    with _LOCK:
        store = load()
        store["roles"].pop(str(role).strip(), None)
        save(store)


# ── resolution ─────────────────────────────────────────────────────────────


def _user_and_roles(username: str | None) -> tuple[dict, list[str]]:
    entry = user_entry(username)
    roles = entry.get("roles") if isinstance(entry.get("roles"), list) else []
    return entry, [str(r) for r in roles]


def allowed_profiles(username: str | None) -> set[str] | None:
    """Set of profile names the user may use; None = unrestricted.

    Union of direct user assignment and every mapped Splunk role's assignment.
    """
    if is_admin(username):
        return None
    entry, roles = _user_and_roles(username)
    names: set[str] = {str(p) for p in (entry.get("profiles") or [])}
    if roles:
        with _LOCK:
            role_map = load()["roles"]
        for r in roles:
            mapped = (role_map.get(r) or {}).get("profiles") or []
            names |= {str(p) for p in mapped}
    return names or None  # nothing assigned anywhere → permissive


def default_profile(username: str | None) -> str | None:
    entry, roles = _user_and_roles(username)
    dp = entry.get("default_profile")
    if dp:
        return str(dp)
    for r in sorted(roles):
        rd = (role_entries().get(r) or {}).get("default_profile")
        if rd:
            return str(rd)
    return None


# ── disabled agents ────────────────────────────────────────────────────────


def disabled_profiles() -> list[str]:
    """Agent names hidden from non-admins (stored in root config.yaml)."""
    try:
        from api import yaml_compat as yaml
        data = yaml.safe_load((_hermes_base() / "config.yaml").read_text(encoding="utf-8")) or {}
    except Exception:
        return []
    val = data.get(PROFILES_DISABLED_KEY)
    return [str(x) for x in val] if isinstance(val, list) else []


def set_profile_disabled(name: str, disabled: bool) -> list[str]:
    name = str(name).strip()
    if not name:
        raise ValueError("name required")
    if name == "default":
        raise ValueError("the default agent cannot be disabled")
    from api import yaml_compat as yaml
    path = _hermes_base() / "config.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError("root config unreadable")
    cur = [str(x) for x in (data.get(PROFILES_DISABLED_KEY) or []) if str(x).strip()]
    if disabled:
        if name not in cur:
            cur.append(name)
    else:
        cur = [x for x in cur if x != name]
    data[PROFILES_DISABLED_KEY] = sorted(set(cur))
    with _LOCK:
        tmp = path.with_suffix(".yaml.tmp")
        tmp.write_text((yaml.dump(data, default_flow_style=False, sort_keys=False)
                        or ""), encoding="utf-8")
        tmp.replace(path)
    return data[PROFILES_DISABLED_KEY]


# ── payload gating ─────────────────────────────────────────────────────────


def _profile_name(p) -> str:
    return str(p.get("name", "")) if isinstance(p, dict) else str(p)


def filter_payload(handler, payload: dict) -> dict:
    """Apply per-user gating + disabled agents to a /api/profiles payload."""
    username = current_username(handler)
    admin = is_admin(username)
    disabled = set(disabled_profiles())
    profiles = payload.get("profiles") or []
    if admin:
        # Admins see everything, with a disabled flag surfaced in the UI.
        payload["profiles"] = [
            dict(p, disabled=_profile_name(p) in disabled) if isinstance(p, dict) else p
            for p in profiles
        ]
        return payload
    allowed = allowed_profiles(username)
    profiles = [p for p in profiles if _profile_name(p) not in disabled]
    if allowed is not None:
        profiles = [p for p in profiles if _profile_name(p) in allowed]
    payload["profiles"] = profiles
    names = [_profile_name(p) for p in profiles]
    active = str(payload.get("active") or "")
    if names and active not in names:
        payload["active"] = default_profile(username) or names[0]
    return payload
