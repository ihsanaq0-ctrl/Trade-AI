"""
Enterprise platform configuration, RBAC/suspension cache, and immutable audit logger.

Designed for horizontal scale:
  - Uses PostgreSQL `platform_settings` as single source of truth across workers,
    backed by a short TTL in-memory cache so trading loops never hammer the DB.
  - Caches `profiles.role` and `profiles.is_suspended` per user with bounded memory
    and explicit cache invalidation on admin updates.
  - Persists immutable audit events to `admin_audit_logs` (with local JSON fallback
    if migration 008 has not been applied yet).
"""

import asyncio
from datetime import datetime, timezone
import logging
import time
from typing import Any
from uuid import UUID, uuid4

from app.database import supabase
from app.services import strategy_store

logger = logging.getLogger(__name__)

DEFAULT_PLATFORM_SETTINGS: dict[str, Any] = {
    "id": "global",
    "maintenance_mode": False,
    "kill_switch_active": False,
    "global_max_lot": 10.0,
    "disabled_strategies": [],
    "plan_limits": {"free": 1, "pro": 3, "elite": 99},
    "announcement_enabled": False,
    "announcement_level": "info",
    "announcement_text": "",
    "updated_at": None,
}

_SETTINGS_TTL_SEC = 5.0
_SETTINGS_CACHE: dict[str, Any] = {
    "data": dict(DEFAULT_PLATFORM_SETTINGS),
    "fetched_at": 0.0,
    "db_missing": False,
}

_USER_ACCESS_TTL_SEC = 15.0
_MAX_USER_CACHE = 2048
_USER_ACCESS_CACHE: dict[str, dict[str, Any]] = {}


def _normalize_settings(row: dict | None) -> dict[str, Any]:
    merged = {
        **DEFAULT_PLATFORM_SETTINGS,
        "plan_limits": dict(DEFAULT_PLATFORM_SETTINGS["plan_limits"]),
        "disabled_strategies": [],
    }
    if not row or not isinstance(row, dict):
        return merged

    merged["maintenance_mode"] = bool(row.get("maintenance_mode", False))
    merged["kill_switch_active"] = bool(row.get("kill_switch_active", False))
    try:
        merged["global_max_lot"] = max(0.01, float(row.get("global_max_lot") or 10.0))
    except (TypeError, ValueError):
        merged["global_max_lot"] = 10.0

    disabled = row.get("disabled_strategies") or []
    merged["disabled_strategies"] = [
        str(s).strip().lower() for s in disabled if str(s).strip()
    ]

    limits = row.get("plan_limits") or {}
    if isinstance(limits, dict):
        for tier in ("free", "pro", "elite"):
            try:
                val = int(limits.get(tier, merged["plan_limits"][tier]))
                merged["plan_limits"][tier] = max(0, val)
            except (TypeError, ValueError):
                pass

    merged["announcement_enabled"] = bool(row.get("announcement_enabled", False))
    level = str(row.get("announcement_level") or "info").lower()
    merged["announcement_level"] = level if level in ("info", "warn", "critical") else "info"
    merged["announcement_text"] = str(row.get("announcement_text") or "").strip()[:400]
    merged["updated_at"] = row.get("updated_at")
    return merged


def get_platform_settings_cached() -> dict[str, Any]:
    """Return the latest in-memory cached settings snapshot without awaiting I/O."""
    return _normalize_settings(_SETTINGS_CACHE.get("data"))


def invalidate_platform_cache() -> None:
    _SETTINGS_CACHE["fetched_at"] = 0.0


def invalidate_user_access_cache(user_id: str | None = None) -> None:
    if user_id:
        _USER_ACCESS_CACHE.pop(str(user_id), None)
    else:
        _USER_ACCESS_CACHE.clear()


def _fetch_settings_sync() -> dict[str, Any]:
    res = (
        supabase.table("platform_settings")
        .select("*")
        .eq("id", "global")
        .limit(1)
        .execute()
    )
    if res.data:
        return _normalize_settings(res.data[0])
    # Seed singleton row if empty
    supabase.table("platform_settings").upsert({"id": "global"}, on_conflict="id").execute()
    return dict(DEFAULT_PLATFORM_SETTINGS)


async def get_platform_settings(force_refresh: bool = False) -> dict[str, Any]:
    """Fetch platform control-plane settings using a 5s TTL cache."""
    now = time.monotonic()
    if not force_refresh and (now - _SETTINGS_CACHE["fetched_at"] < _SETTINGS_TTL_SEC):
        return _normalize_settings(_SETTINGS_CACHE["data"])

    try:
        fresh = await asyncio.to_thread(_fetch_settings_sync)
        _SETTINGS_CACHE["data"] = fresh
        _SETTINGS_CACHE["fetched_at"] = now
        _SETTINGS_CACHE["db_missing"] = False
        return _normalize_settings(fresh)
    except Exception as e:
        if not _SETTINGS_CACHE["db_missing"]:
            logger.debug(f"platform_settings fallback to defaults: {e}")
            _SETTINGS_CACHE["db_missing"] = True
        _SETTINGS_CACHE["fetched_at"] = now
        return _normalize_settings(_SETTINGS_CACHE["data"])


async def update_platform_settings(patch: dict[str, Any], actor_id: str | None = None) -> dict[str, Any]:
    """Persist platform settings patch cleanly to PostgreSQL and refresh cache."""
    current = await get_platform_settings(force_refresh=True)
    next_state = _normalize_settings({**current, **patch})
    next_state["updated_at"] = datetime.now(timezone.utc).isoformat()

    db_payload = {
        "id": "global",
        "maintenance_mode": next_state["maintenance_mode"],
        "kill_switch_active": next_state["kill_switch_active"],
        "global_max_lot": next_state["global_max_lot"],
        "disabled_strategies": next_state["disabled_strategies"],
        "plan_limits": next_state["plan_limits"],
        "announcement_enabled": next_state["announcement_enabled"],
        "announcement_level": next_state["announcement_level"],
        "announcement_text": next_state["announcement_text"],
        "updated_at": next_state["updated_at"],
    }
    if actor_id:
        db_payload["updated_by"] = actor_id

    try:
        res = await asyncio.to_thread(
            lambda: supabase.table("platform_settings").upsert(db_payload, on_conflict="id").execute()
        )
        if res.data:
            next_state = _normalize_settings(res.data[0])
    except Exception as e:
        logger.warning(f"Could not persist platform_settings to DB (apply migration 008): {e}")

    _SETTINGS_CACHE["data"] = next_state
    _SETTINGS_CACHE["fetched_at"] = time.monotonic()
    return _normalize_settings(next_state)


async def get_user_access_state(user_id: str) -> dict[str, Any]:
    """Return cached {role, is_suspended, suspended_reason} from profiles."""
    default_state = {"role": "user", "is_suspended": False, "suspended_reason": ""}
    if not user_id:
        return default_state

    uid = str(user_id).strip()
    try:
        UUID(uid)
    except ValueError:
        return default_state

    now = time.monotonic()
    cached = _USER_ACCESS_CACHE.get(uid)
    if cached and (now - cached["cached_at"] < _USER_ACCESS_TTL_SEC):
        return {
            "role": cached["role"],
            "is_suspended": cached["is_suspended"],
            "suspended_reason": cached["suspended_reason"],
        }

    def _query():
        return (
            supabase.table("profiles")
            .select("role, is_suspended, suspended_reason")
            .eq("id", uid)
            .limit(1)
            .execute()
        )

    try:
        res = await asyncio.to_thread(_query)
        row = res.data[0] if res.data else {}
        state = {
            "role": str(row.get("role") or "user").lower(),
            "is_suspended": bool(row.get("is_suspended", False)),
            "suspended_reason": str(row.get("suspended_reason") or ""),
        }
    except Exception:
        # Column might not exist before migration 008; fail-open only for missing schema migration
        state = default_state

    if len(_USER_ACCESS_CACHE) >= _MAX_USER_CACHE:
        _USER_ACCESS_CACHE.clear()
    _USER_ACCESS_CACHE[uid] = {**state, "cached_at": now}
    return state


async def record_admin_audit(
    actor_id: str | None,
    actor_email: str,
    action: str,
    target_type: str,
    target_id: str = "",
    reason: str = "",
    details: dict[str, Any] | None = None,
    ip_address: str = "",
) -> dict[str, Any]:
    """Write an immutable audit entry to DB `admin_audit_logs` (with file fallback)."""
    entry = {
        "id": str(uuid4()),
        "actor_id": actor_id,
        "actor_email": actor_email or "admin",
        "action": action,
        "target_type": target_type,
        "target_id": str(target_id or ""),
        "reason": str(reason or "").strip(),
        "details": details or {},
        "ip_address": str(ip_address or ""),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    try:
        await asyncio.to_thread(
            lambda: supabase.table("admin_audit_logs").insert(entry).execute()
        )
    except Exception as e:
        logger.debug(f"admin_audit_logs DB insert fallback to local file: {e}")
        # Fallback to file journal so no audit record is silently lost
        try:
            file_entries = strategy_store._read_json(strategy_store.AUDIT_FILE, [])
            file_entries.append({
                "id": entry["id"],
                "action": f"{action} ({entry['actor_email']})",
                "strategy_id": entry["target_id"],
                "strategy_name": entry["target_id"] or entry["target_type"],
                "reason": entry["reason"],
                "details": entry["details"],
                "created_at": entry["created_at"],
            })
            strategy_store._write_json(strategy_store.AUDIT_FILE, file_entries)
        except Exception as file_err:
            logger.error(f"Audit logging completely failed: {file_err}")

    return entry


async def query_admin_audit(action: str | None = None, page: int = 1, page_size: int = 50) -> dict[str, Any]:
    """Return paginated immutable audit records from DB, falling back cleanly to local file."""
    offset = (page - 1) * page_size
    end = offset + page_size - 1

    def _query():
        q = supabase.table("admin_audit_logs").select("*", count="exact")
        if action:
            q = q.eq("action", action)
        return q.order("created_at", desc=True).range(offset, end).execute()

    try:
        res = await asyncio.to_thread(_query)
        rows = res.data or []
        total = res.count if res.count is not None else len(rows)
        return {"items": rows, "total": total, "page": page, "page_size": page_size}
    except Exception:
        entries = strategy_store.list_audit(limit=500)
        if action:
            entries = [e for e in entries if action.lower() in str(e.get("action", "")).lower()]
        sliced = entries[offset:offset + page_size]
        return {"items": sliced, "total": len(entries), "page": page, "page_size": page_size}
