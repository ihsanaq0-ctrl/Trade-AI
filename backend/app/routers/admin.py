"""Enterprise Operations Console routes: overview, user/license RBAC, kill switch,
platform guardrails, live bot/trade monitors, strategy sandbox testing, and audit trail."""

import asyncio
from datetime import datetime, timedelta, timezone
import logging
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.database import supabase
from app.middleware import get_client_ip, require_admin
from app.schemas.admin import (
    AdminLicenseIssueRequest,
    AdminLicenseRevokeRequest,
    BotForceStopRequest,
    KillSwitchRequest,
    PlatformSettingsUpdate,
    StrategyCreate,
    StrategyDryRunRequest,
    StrategyToggleRequest,
    UserPlanUpdate,
    UserRoleUpdate,
    UserSuspendRequest,
)
from app.services import bot_engine, metaapi_service as mt5, platform_config, strategy_store

logger = logging.getLogger(__name__)
router = APIRouter(tags=["admin"])


def _is_valid_uuid(val: str) -> bool:
    try:
        UUID(str(val))
        return True
    except (ValueError, TypeError):
        return False


async def _head_count(table: str, eq_filters: dict | None = None, gte_filters: dict | None = None) -> int:
    """Execute an O(1) index-only COUNT(*) query without fetching row payloads."""
    def _sync():
        q = supabase.table(table).select("id", count="exact", head=True)
        for col, val in (eq_filters or {}).items():
            q = q.eq(col, val)
        for col, val in (gte_filters or {}).items():
            q = q.gte(col, val)
        res = q.execute()
        return int(res.count or 0)

    try:
        return await asyncio.to_thread(_sync)
    except Exception as e:
        logger.debug(f"Head count warning on {table}: {e}")
        return 0


async def _batch_profile_map(user_ids: list[str]) -> dict[str, dict]:
    """Resolve user profiles in a single batched query (eliminates N+1 DB calls)."""
    unique_ids = sorted({str(uid) for uid in user_ids if uid and _is_valid_uuid(str(uid))})
    if not unique_ids:
        return {}

    def _sync():
        res = (
            supabase.table("profiles")
            .select("id, email, name, plan, role, is_suspended")
            .in_("id", unique_ids)
            .execute()
        )
        return {str(r["id"]): r for r in (res.data or [])}

    try:
        return await asyncio.to_thread(_sync)
    except Exception:
        # Fallback if role/is_suspended columns aren't migrated yet
        try:
            res = await asyncio.to_thread(
                lambda: supabase.table("profiles").select("id, email, name, plan").in_("id", unique_ids).execute()
            )
            return {str(r["id"]): r for r in (res.data or [])}
        except Exception:
            return {}


# ---------------------------------------------------------------------------
# Public Lightweight Platform Status & Strategy Catalog
# ---------------------------------------------------------------------------

@router.get("/api/platform/status")
async def get_public_platform_status():
    """Return cached maintenance mode, kill switch status, and global banner for active clients."""
    cfg = await platform_config.get_platform_settings()
    return {
        "maintenance_mode": cfg["maintenance_mode"],
        "kill_switch_active": cfg["kill_switch_active"],
        "global_max_lot": cfg["global_max_lot"],
        "plan_limits": cfg["plan_limits"],
        "disabled_strategies": cfg["disabled_strategies"],
        "announcement": {
            "enabled": cfg["announcement_enabled"],
            "level": cfg["announcement_level"],
            "text": cfg["announcement_text"],
        },
    }


@router.get("/api/strategies")
async def list_strategies():
    """Strategy catalog (built-ins + custom) decorated with live enabled/disabled flags."""
    cfg = await platform_config.get_platform_settings()
    disabled = set(cfg.get("disabled_strategies") or [])
    items = strategy_store.list_all()
    for it in items:
        it["disabled"] = it["name"].lower() in disabled
    return items


# ---------------------------------------------------------------------------
# Admin Overview & Shared Control Plane Settings
# ---------------------------------------------------------------------------

@router.get("/api/admin/overview")
async def admin_overview(user=Depends(require_admin)):
    """Constant-time aggregate KPIs + MT5 terminal telemetry + shared control plane state."""
    since_24h = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()

    (
        total_users,
        pro_users,
        elite_users,
        suspended_users,
        total_bots,
        running_bots_db,
        connected_accounts,
        open_trades,
        trades_24h,
        active_subs,
        cfg,
        terminal_info,
    ) = await asyncio.gather(
        _head_count("profiles"),
        _head_count("profiles", {"plan": "pro"}),
        _head_count("profiles", {"plan": "elite"}),
        _head_count("profiles", {"is_suspended": True}),
        _head_count("bot_settings"),
        _head_count("bot_settings", {"status": "running"}),
        _head_count("accounts", {"status": "connected"}),
        _head_count("trades", {"status": "open"}),
        _head_count("trades", gte_filters={"opened_at": since_24h}),
        _head_count("subscriptions", {"status": "active"}),
        platform_config.get_platform_settings(),
        mt5.get_account_info(""),
    )

    terminal_login = str((terminal_info or {}).get("login") or "")
    mt5_connected = bool(terminal_login)

    return {
        "metrics": {
            "total_users": total_users,
            "pro_users": pro_users,
            "elite_users": elite_users,
            "suspended_users": suspended_users,
            "total_bots": total_bots,
            "running_bots_db": running_bots_db,
            "running_bots_memory": len(bot_engine._running_bots),
            "connected_accounts": connected_accounts,
            "open_trades": open_trades,
            "trades_24h": trades_24h,
            "active_subscriptions": active_subs,
        },
        "terminal": {
            "connected": mt5_connected,
            "login": terminal_login or None,
            "server": (terminal_info or {}).get("server"),
            "balance": float((terminal_info or {}).get("balance") or 0.0),
            "equity": float((terminal_info or {}).get("equity") or 0.0),
            "trade_allowed": bool((terminal_info or {}).get("trade_allowed", False)),
        },
        "platform_settings": cfg,
    }


@router.get("/api/admin/platform-settings")
async def get_admin_platform_settings(user=Depends(require_admin)):
    return await platform_config.get_platform_settings(force_refresh=True)


@router.patch("/api/admin/platform-settings")
async def patch_admin_platform_settings(
    data: PlatformSettingsUpdate,
    request: Request,
    user=Depends(require_admin),
):
    patch = {
        k: v for k, v in data.model_dump(exclude={"reason"}).items() if v is not None
    }
    if not patch:
        raise HTTPException(status_code=400, detail="No platform settings fields provided")

    updated = await platform_config.update_platform_settings(patch, actor_id=user.get("sub"))
    await platform_config.record_admin_audit(
        actor_id=user.get("sub"),
        actor_email=user.get("email") or user.get("sub"),
        action="UPDATE_PLATFORM_CONFIG",
        target_type="platform_settings",
        target_id="global",
        reason=data.reason or "Updated platform control-plane settings",
        details=patch,
        ip_address=get_client_ip(request),
    )
    return {"success": True, "platform_settings": updated}


@router.post("/api/admin/kill-switch")
async def trigger_kill_switch(
    data: KillSwitchRequest,
    request: Request,
    user=Depends(require_admin),
):
    """Emergency Kill Switch: stops ALL running bots in memory + DB and blocks new executions."""
    if data.active and data.confirm_text.strip().upper() != "STOP ALL":
        raise HTTPException(
            status_code=400,
            detail="Type 'STOP ALL' to confirm enabling the emergency Kill Switch.",
        )

    stopped_db = 0
    stopped_tasks = len(bot_engine._running_bots)

    if data.active:
        await bot_engine.stop_all_bots()
        try:
            now_iso = datetime.now(timezone.utc).isoformat()
            res = await asyncio.to_thread(
                lambda: supabase.table("bot_settings")
                .update({"status": "stopped", "updated_at": now_iso})
                .eq("status", "running")
                .execute()
            )
            stopped_db = len(res.data or [])
        except Exception as e:
            logger.error(f"Kill switch DB update error: {e}")

    updated = await platform_config.update_platform_settings(
        {"kill_switch_active": data.active},
        actor_id=user.get("sub"),
    )

    await platform_config.record_admin_audit(
        actor_id=user.get("sub"),
        actor_email=user.get("email") or user.get("sub"),
        action="KILL_SWITCH_ON" if data.active else "KILL_SWITCH_OFF",
        target_type="platform",
        target_id="global",
        reason=data.reason or ("Emergency halt triggered" if data.active else "Trading resumed"),
        details={"stopped_tasks": stopped_tasks, "stopped_db_rows": stopped_db},
        ip_address=get_client_ip(request),
    )

    return {
        "success": True,
        "kill_switch_active": updated["kill_switch_active"],
        "stopped_tasks": stopped_tasks,
        "stopped_db_rows": stopped_db,
    }


# ---------------------------------------------------------------------------
# Paginated User & RBAC Management
# ---------------------------------------------------------------------------

@router.get("/api/admin/users")
async def admin_list_users(
    user=Depends(require_admin),
    search: str = Query("", max_length=100),
    plan: str = Query("", max_length=20),
    suspended: str = Query("", max_length=10),
    page: int = Query(1, ge=1, le=10000),
    page_size: int = Query(25, ge=5, le=100),
):
    offset = (page - 1) * page_size
    end = offset + page_size - 1
    clean_search = search.strip().replace("%", "").replace(",", "")

    def _query():
        q = supabase.table("profiles").select("*", count="exact")
        if clean_search:
            q = q.or_(f"email.ilike.%{clean_search}%,name.ilike.%{clean_search}%")
        if plan and plan.lower() in ("free", "pro", "elite"):
            q = q.eq("plan", plan.lower())
        if suspended.lower() == "true":
            q = q.eq("is_suspended", True)
        elif suspended.lower() == "false":
            q = q.eq("is_suspended", False)
        return q.order("created_at", desc=True).range(offset, end).execute()

    try:
        res = await asyncio.to_thread(_query)
        rows = res.data or []
        total = int(res.count or len(rows))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to query users: {e}")

    return {"items": rows, "total": total, "page": page, "page_size": page_size}


@router.patch("/api/admin/users/{target_user_id}/plan")
async def admin_update_user_plan(
    target_user_id: str,
    data: UserPlanUpdate,
    request: Request,
    user=Depends(require_admin),
):
    if not _is_valid_uuid(target_user_id):
        raise HTTPException(status_code=400, detail="Invalid user UUID")

    now_iso = datetime.now(timezone.utc).isoformat()
    res = await asyncio.to_thread(
        lambda: supabase.table("profiles")
        .update({"plan": data.plan, "updated_at": now_iso})
        .eq("id", target_user_id)
        .execute()
    )
    if not res.data:
        raise HTTPException(status_code=404, detail="User profile not found")

    platform_config.invalidate_user_access_cache(target_user_id)
    await platform_config.record_admin_audit(
        actor_id=user.get("sub"),
        actor_email=user.get("email") or user.get("sub"),
        action="SET_USER_PLAN",
        target_type="profile",
        target_id=target_user_id,
        reason=data.reason or f"Plan changed to {data.plan}",
        details={"plan": data.plan, "target_email": res.data[0].get("email")},
        ip_address=get_client_ip(request),
    )
    return {"success": True, "user": res.data[0]}


@router.patch("/api/admin/users/{target_user_id}/role")
async def admin_update_user_role(
    target_user_id: str,
    data: UserRoleUpdate,
    request: Request,
    user=Depends(require_admin),
):
    if not _is_valid_uuid(target_user_id):
        raise HTTPException(status_code=400, detail="Invalid user UUID")
    if target_user_id == user.get("sub") and data.role == "user":
        raise HTTPException(status_code=400, detail="You cannot remove your own admin role")

    now_iso = datetime.now(timezone.utc).isoformat()
    try:
        res = await asyncio.to_thread(
            lambda: supabase.table("profiles")
            .update({"role": data.role, "updated_at": now_iso})
            .eq("id", target_user_id)
            .execute()
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Apply migration 008 to enable DB role column: {e}")

    if not res.data:
        raise HTTPException(status_code=404, detail="User profile not found")

    platform_config.invalidate_user_access_cache(target_user_id)
    await platform_config.record_admin_audit(
        actor_id=user.get("sub"),
        actor_email=user.get("email") or user.get("sub"),
        action="SET_USER_ROLE",
        target_type="profile",
        target_id=target_user_id,
        reason=data.reason or f"Role set to {data.role}",
        details={"role": data.role, "target_email": res.data[0].get("email")},
        ip_address=get_client_ip(request),
    )
    return {"success": True, "user": res.data[0]}


@router.patch("/api/admin/users/{target_user_id}/suspend")
async def admin_suspend_user(
    target_user_id: str,
    data: UserSuspendRequest,
    request: Request,
    user=Depends(require_admin),
):
    if not _is_valid_uuid(target_user_id):
        raise HTTPException(status_code=400, detail="Invalid user UUID")
    if target_user_id == user.get("sub"):
        raise HTTPException(status_code=400, detail="You cannot suspend your own account")

    now_iso = datetime.now(timezone.utc).isoformat()
    patch = {
        "is_suspended": data.suspended,
        "suspended_reason": data.reason.strip() if data.suspended else "",
        "suspended_at": now_iso if data.suspended else None,
        "updated_at": now_iso,
    }
    try:
        res = await asyncio.to_thread(
            lambda: supabase.table("profiles").update(patch).eq("id", target_user_id).execute()
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Apply migration 008 to enable suspension support: {e}")

    if not res.data:
        raise HTTPException(status_code=404, detail="User profile not found")

    stopped_bots = 0
    if data.suspended:
        try:
            running_res = await asyncio.to_thread(
                lambda: supabase.table("bot_settings")
                .select("id")
                .eq("user_id", target_user_id)
                .eq("status", "running")
                .execute()
            )
            for row in running_res.data or []:
                await bot_engine.stop_bot(row["id"])
                stopped_bots += 1
            if stopped_bots:
                await asyncio.to_thread(
                    lambda: supabase.table("bot_settings")
                    .update({"status": "stopped", "updated_at": now_iso})
                    .eq("user_id", target_user_id)
                    .eq("status", "running")
                    .execute()
                )
        except Exception as stop_err:
            logger.warning(f"Failed stopping suspended user's bots: {stop_err}")

    platform_config.invalidate_user_access_cache(target_user_id)
    await platform_config.record_admin_audit(
        actor_id=user.get("sub"),
        actor_email=user.get("email") or user.get("sub"),
        action="SUSPEND_USER" if data.suspended else "UNSUSPEND_USER",
        target_type="profile",
        target_id=target_user_id,
        reason=data.reason or ("Suspended by administrator" if data.suspended else "Reinstated"),
        details={"stopped_bots": stopped_bots, "target_email": res.data[0].get("email")},
        ip_address=get_client_ip(request),
    )
    return {"success": True, "user": res.data[0], "stopped_bots": stopped_bots}


# ---------------------------------------------------------------------------
# Paginated Cross-User Bots & Trades Monitors
# ---------------------------------------------------------------------------

@router.get("/api/admin/bots")
async def admin_list_bots(
    user=Depends(require_admin),
    status: str = Query("", max_length=20),
    strategy: str = Query("", max_length=60),
    page: int = Query(1, ge=1, le=10000),
    page_size: int = Query(25, ge=5, le=100),
):
    offset = (page - 1) * page_size
    end = offset + page_size - 1

    def _query():
        q = supabase.table("bot_settings").select("*", count="exact")
        if status and status.lower() in ("running", "stopped", "error"):
            q = q.eq("status", status.lower())
        if strategy:
            q = q.eq("strategy", strategy.strip().lower())
        return q.order("updated_at", desc=True).range(offset, end).execute()

    res = await asyncio.to_thread(_query)
    rows = res.data or []
    total = int(res.count or len(rows))
    prof_map = await _batch_profile_map([r.get("user_id") for r in rows])

    enriched = []
    for row in rows:
        cfg = row.get("config") or {}
        actual_strategy = (cfg.get("_actual_strategy") if isinstance(cfg, dict) else None) or row.get("strategy")
        owner = prof_map.get(str(row.get("user_id")), {})
        enriched.append({
            **row,
            "strategy": actual_strategy,
            "owner_email": owner.get("email") or str(row.get("user_id")),
            "owner_plan": owner.get("plan") or "free",
            "runtime": bot_engine.get_bot_runtime_status(row.get("id", "")),
        })

    return {"items": enriched, "total": total, "page": page, "page_size": page_size}


@router.post("/api/admin/bots/{bot_id}/stop")
async def admin_force_stop_bot(
    bot_id: str,
    request: Request,
    data: BotForceStopRequest | None = None,
    user=Depends(require_admin),
):
    if not _is_valid_uuid(bot_id):
        raise HTTPException(status_code=400, detail="Invalid bot UUID")

    await bot_engine.stop_bot(bot_id)
    now_iso = datetime.now(timezone.utc).isoformat()
    res = await asyncio.to_thread(
        lambda: supabase.table("bot_settings")
        .update({"status": "stopped", "updated_at": now_iso})
        .eq("id", bot_id)
        .execute()
    )
    if not res.data:
        raise HTTPException(status_code=404, detail="Bot not found")

    await platform_config.record_admin_audit(
        actor_id=user.get("sub"),
        actor_email=user.get("email") or user.get("sub"),
        action="FORCE_STOP_BOT",
        target_type="bot",
        target_id=bot_id,
        reason=(data.reason if data else "") or "Force stopped by administrator",
        details={"pair": res.data[0].get("pair"), "strategy": res.data[0].get("strategy")},
        ip_address=get_client_ip(request),
    )
    return {"success": True}


@router.get("/api/admin/trades")
async def admin_list_trades(
    user=Depends(require_admin),
    status: str = Query("", max_length=20),
    strategy: str = Query("", max_length=60),
    symbol: str = Query("", max_length=20),
    page: int = Query(1, ge=1, le=10000),
    page_size: int = Query(25, ge=5, le=100),
):
    offset = (page - 1) * page_size
    end = offset + page_size - 1

    def _query():
        q = supabase.table("trades").select("*", count="exact")
        if status and status.lower() in ("open", "closed", "cancelled"):
            q = q.eq("status", status.lower())
        if strategy:
            q = q.eq("strategy", strategy.strip().lower())
        if symbol:
            q = q.eq("symbol", symbol.strip().upper())
        return q.order("opened_at", desc=True).range(offset, end).execute()

    res = await asyncio.to_thread(_query)
    rows = res.data or []
    total = int(res.count or len(rows))
    prof_map = await _batch_profile_map([r.get("user_id") for r in rows])

    enriched = []
    for row in rows:
        owner = prof_map.get(str(row.get("user_id")), {})
        enriched.append({
            **row,
            "owner_email": owner.get("email") or str(row.get("user_id")),
        })

    return {"items": enriched, "total": total, "page": page, "page_size": page_size}


# ---------------------------------------------------------------------------
# Licenses & Subscriptions Control
# ---------------------------------------------------------------------------

@router.get("/api/admin/licenses")
async def admin_list_licenses(
    user=Depends(require_admin),
    status: str = Query("", max_length=20),
    page: int = Query(1, ge=1, le=10000),
    page_size: int = Query(25, ge=5, le=100),
):
    offset = (page - 1) * page_size
    end = offset + page_size - 1

    def _query():
        q = supabase.table("subscriptions").select("*", count="exact")
        if status and status.lower() in ("active", "expired", "cancelled"):
            q = q.eq("status", status.lower())
        return q.order("created_at", desc=True).range(offset, end).execute()

    res = await asyncio.to_thread(_query)
    rows = res.data or []
    total = int(res.count or len(rows))
    prof_map = await _batch_profile_map([r.get("user_id") for r in rows])

    enriched = []
    for row in rows:
        owner = prof_map.get(str(row.get("user_id")), {})
        enriched.append({
            **row,
            "owner_email": owner.get("email") or str(row.get("user_id")),
        })
    return {"items": enriched, "total": total, "page": page, "page_size": page_size}


@router.post("/api/admin/licenses/issue")
async def admin_issue_license(
    data: AdminLicenseIssueRequest,
    request: Request,
    user=Depends(require_admin),
):
    target_uid = user["sub"]
    target_email = (data.target_email or "").strip().lower()
    if target_email:
        target_res = await asyncio.to_thread(
            lambda: supabase.table("profiles").select("id, email").eq("email", target_email).limit(1).execute()
        )
        if not target_res.data:
            raise HTTPException(status_code=404, detail=f"User '{target_email}' not found in profiles")
        target_uid = target_res.data[0]["id"]
    else:
        target_email = user.get("email") or "owner"

    new_key = f"TAI-{data.plan.upper()}-{str(uuid4()).upper()[:18]}"
    now_iso = datetime.now(timezone.utc).isoformat()
    sub = {
        "id": str(uuid4()),
        "user_id": target_uid,
        "gumroad_license_key": new_key,
        "gumroad_product_id": "admin_issued",
        "plan": data.plan,
        "status": "active",
        "current_period_start": now_iso,
        "current_period_end": now_iso,
        "created_at": now_iso,
    }
    await asyncio.to_thread(lambda: supabase.table("subscriptions").insert(sub).execute())
    await asyncio.to_thread(
        lambda: supabase.table("profiles").update({"plan": data.plan, "updated_at": now_iso}).eq("id", target_uid).execute()
    )
    platform_config.invalidate_user_access_cache(target_uid)

    await platform_config.record_admin_audit(
        actor_id=user.get("sub"),
        actor_email=user.get("email") or user.get("sub"),
        action="ISSUE_LICENSE",
        target_type="subscription",
        target_id=new_key,
        reason=data.reason or f"Issued {data.plan} license to {target_email}",
        details={"plan": data.plan, "target_user_id": target_uid, "target_email": target_email},
        ip_address=get_client_ip(request),
    )
    return {"success": True, "license_key": new_key, "plan": data.plan, "subscription": sub}


@router.post("/api/admin/licenses/{sub_id}/revoke")
async def admin_revoke_license(
    sub_id: str,
    request: Request,
    data: AdminLicenseRevokeRequest | None = None,
    user=Depends(require_admin),
):
    if not _is_valid_uuid(sub_id):
        raise HTTPException(status_code=400, detail="Invalid subscription UUID")

    sub_res = await asyncio.to_thread(
        lambda: supabase.table("subscriptions").select("*").eq("id", sub_id).limit(1).execute()
    )
    if not sub_res.data:
        raise HTTPException(status_code=404, detail="Subscription not found")

    sub_row = sub_res.data[0]
    uid = sub_row["user_id"]
    now_iso = datetime.now(timezone.utc).isoformat()

    await asyncio.to_thread(
        lambda: supabase.table("subscriptions").update({"status": "cancelled"}).eq("id", sub_id).execute()
    )

    # Downgrade profile only if user has no remaining active paid subscriptions
    other_active = await asyncio.to_thread(
        lambda: supabase.table("subscriptions")
        .select("plan")
        .eq("user_id", uid)
        .eq("status", "active")
        .limit(1)
        .execute()
    )
    next_plan = other_active.data[0]["plan"] if other_active.data else "free"
    await asyncio.to_thread(
        lambda: supabase.table("profiles").update({"plan": next_plan, "updated_at": now_iso}).eq("id", uid).execute()
    )
    platform_config.invalidate_user_access_cache(uid)

    await platform_config.record_admin_audit(
        actor_id=user.get("sub"),
        actor_email=user.get("email") or user.get("sub"),
        action="REVOKE_LICENSE",
        target_type="subscription",
        target_id=sub_row.get("gumroad_license_key") or sub_id,
        reason=(data.reason if data else "") or "License revoked by administrator",
        details={"subscription_id": sub_id, "user_id": uid, "next_plan": next_plan},
        ip_address=get_client_ip(request),
    )
    return {"success": True, "next_plan": next_plan}


# ---------------------------------------------------------------------------
# Strategy Admin + Sandbox Dry-Run Tester + Toggle
# ---------------------------------------------------------------------------

@router.get("/api/admin/strategies")
async def admin_list_strategies(user=Depends(require_admin)):
    """Full list for the admin panel; custom entries include pasted code + live disabled state."""
    cfg = await platform_config.get_platform_settings()
    disabled = set(cfg.get("disabled_strategies") or [])
    items = strategy_store.list_all()
    custom = {c["id"]: c for c in strategy_store.list_custom()}
    for it in items:
        it["disabled"] = it["name"].lower() in disabled
        if it["source"] == "custom" and it.get("id") in custom:
            it["code"] = custom[it["id"]]["code"]
    return items


@router.post("/api/admin/strategies/test")
async def admin_test_strategy(data: StrategyDryRunRequest, user=Depends(require_admin)):
    """Dry-run custom strategy code inside the isolated `python -I` sandbox before saving."""
    candles = None
    used_live = False
    if data.use_live_candles:
        try:
            clean_pair = data.pair.replace("/", "").replace(" ", "").strip().upper()
            candles = await mt5.get_candles(clean_pair, data.timeframe, count=120)
            used_live = bool(candles)
        except Exception:
            candles = None

    result = await strategy_store.sandbox_test_strategy(
        code=data.code,
        pair=data.pair,
        candles=candles,
        config=data.config,
    )
    result["used_live_candles"] = used_live
    return result


@router.post("/api/admin/strategies/{strategy_name}/toggle")
async def admin_toggle_strategy(
    strategy_name: str,
    data: StrategyToggleRequest,
    request: Request,
    user=Depends(require_admin),
):
    clean = strategy_name.strip().lower()
    known = {s["name"].lower() for s in strategy_store.list_all()}
    if clean not in known:
        raise HTTPException(status_code=404, detail=f"Strategy '{clean}' not found")

    cfg = await platform_config.get_platform_settings(force_refresh=True)
    disabled = set(cfg.get("disabled_strategies") or [])
    if data.enabled:
        disabled.discard(clean)
    else:
        disabled.add(clean)

    updated = await platform_config.update_platform_settings(
        {"disabled_strategies": sorted(disabled)},
        actor_id=user.get("sub"),
    )
    await platform_config.record_admin_audit(
        actor_id=user.get("sub"),
        actor_email=user.get("email") or user.get("sub"),
        action="ENABLE_STRATEGY" if data.enabled else "DISABLE_STRATEGY",
        target_type="strategy",
        target_id=clean,
        reason=data.reason or (f"Enabled {clean}" if data.enabled else f"Disabled {clean}"),
        details={"disabled_strategies": updated["disabled_strategies"]},
        ip_address=get_client_ip(request),
    )
    return {"success": True, "strategy": clean, "enabled": data.enabled, "disabled_strategies": updated["disabled_strategies"]}


@router.post("/api/admin/strategies")
async def admin_add_strategy(data: StrategyCreate, request: Request, user=Depends(require_admin)):
    try:
        operator = user.get("email") or user.get("sub") or "admin"
        created = strategy_store.add_strategy(data.name, data.code, operator=operator)
        await platform_config.record_admin_audit(
            actor_id=user.get("sub"),
            actor_email=operator,
            action="ADD_STRATEGY",
            target_type="strategy",
            target_id=created["name"],
            reason=f"Added custom strategy '{created['name']}'",
            details={"strategy_id": created["id"]},
            ip_address=get_client_ip(request),
        )
        return created
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/api/admin/strategies/{strategy_id}")
async def admin_remove_strategy(strategy_id: str, request: Request, user=Depends(require_admin)):
    try:
        removed = strategy_store.remove_strategy(strategy_id)
        await platform_config.record_admin_audit(
            actor_id=user.get("sub"),
            actor_email=user.get("email") or user.get("sub") or "admin",
            action="REMOVE_STRATEGY",
            target_type="strategy",
            target_id=removed["name"],
            reason=f"Removed custom strategy '{removed['name']}'",
            details={"strategy_id": strategy_id},
            ip_address=get_client_ip(request),
        )
        return {"success": True, "removed": removed}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/api/admin/audit")
async def admin_audit(
    user=Depends(require_admin),
    action: str = Query("", max_length=60),
    page: int = Query(1, ge=1, le=10000),
    page_size: int = Query(50, ge=10, le=100),
):
    return await platform_config.query_admin_audit(
        action=action.strip() or None,
        page=page,
        page_size=page_size,
    )
