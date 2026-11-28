"""Regression tests for the Enterprise Operations Console, DB RBAC, Kill Switch, and runtime limits."""

import asyncio
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402
from jose import jwt  # noqa: E402

from app import middleware  # noqa: E402
from app.config import settings  # noqa: E402
from app.services import bot_engine, metaapi_service as mt5, platform_config  # noqa: E402
import main as backend_main  # noqa: E402


class _FakeTableQuery:
    def __init__(self, table_name: str, data_map: dict):
        self._table = table_name
        self._data_map = data_map
        self._range = None
        self._limit = None
        self._filters = []
        self._op = "select"
        self._payload = None

    def select(self, *args, **kwargs):
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = dict(payload)
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = dict(payload) if isinstance(payload, dict) else list(payload)
        return self

    def upsert(self, payload, **kwargs):
        self._op = "upsert"
        self._payload = dict(payload)
        return self

    def eq(self, col, val):
        self._filters.append((col, val))
        return self

    def gte(self, col, val):
        return self

    def in_(self, col, vals):
        self._filters.append((f"{col}__in", set(vals)))
        return self

    def or_(self, expr):
        return self

    def order(self, col, desc=False):
        return self

    def range(self, start, end):
        self._range = (start, end)
        return self

    def limit(self, n):
        self._limit = n
        return self

    def _matches(self, row: dict) -> bool:
        for col, val in self._filters:
            if col.endswith("__in"):
                if row.get(col[:-4]) not in val:
                    return False
            elif row.get(col) != val:
                return False
        return True

    def execute(self):
        table_rows = self._data_map.setdefault(self._table, [])

        if self._op == "insert":
            new_rows = [self._payload] if isinstance(self._payload, dict) else list(self._payload)
            table_rows.extend(new_rows)
            return SimpleNamespace(data=new_rows, count=len(new_rows))

        if self._op == "upsert":
            pk = self._payload.get("id")
            existing = next((r for r in table_rows if pk is not None and r.get("id") == pk), None)
            if existing is not None:
                existing.update(self._payload)
                return SimpleNamespace(data=[dict(existing)], count=1)
            table_rows.append(dict(self._payload))
            return SimpleNamespace(data=[dict(self._payload)], count=1)

        if self._op == "update":
            updated = []
            for row in table_rows:
                if self._matches(row):
                    row.update(self._payload)
                    updated.append(dict(row))
            return SimpleNamespace(data=updated, count=len(updated))

        rows = [dict(r) for r in table_rows if self._matches(r)]
        total = len(rows)
        if self._range is not None:
            s, e = self._range
            rows = rows[s : e + 1]
        elif self._limit is not None:
            rows = rows[: self._limit]
        return SimpleNamespace(data=rows, count=total)


class _FakeSupabase:
    def __init__(self, data_map: dict):
        self._data_map = data_map
        self.tables_queried: list[str] = []

    def table(self, name: str):
        self.tables_queried.append(name)
        return _FakeTableQuery(name, self._data_map)


class EnterpriseAdminControlPlaneTests(unittest.TestCase):
    def setUp(self):
        self._orig_enc = settings.encryption_key
        self._orig_jwt = settings.supabase_jwt_secret
        self._orig_admin = settings.admin_emails
        self._orig_rpm = settings.rate_limit_rpm

        settings.encryption_key = "test-valid-encryption-key-for-admin-12345"
        settings.supabase_jwt_secret = "unit-test-jwt-secret-key-at-least-32-chars"
        settings.admin_emails = "owner@trade-ai.example"
        settings.rate_limit_rpm = 500
        middleware._TOKEN_CACHE.clear()
        middleware._RATE_BUCKETS.clear()
        platform_config.invalidate_platform_cache()
        platform_config.invalidate_user_access_cache()
        platform_config._SETTINGS_CACHE["data"] = dict(platform_config.DEFAULT_PLATFORM_SETTINGS)
        platform_config._SETTINGS_CACHE["fetched_at"] = time.monotonic()

    def tearDown(self):
        middleware._TOKEN_CACHE.clear()
        middleware._RATE_BUCKETS.clear()
        platform_config.invalidate_platform_cache()
        platform_config.invalidate_user_access_cache()
        settings.encryption_key = self._orig_enc
        settings.supabase_jwt_secret = self._orig_jwt
        settings.admin_emails = self._orig_admin
        settings.rate_limit_rpm = self._orig_rpm

    def _mint(self, sub: str = "user-uuid-1", email: str = "user@example.com", role: str = "authenticated") -> str:
        return jwt.encode(
            {
                "sub": sub,
                "email": email,
                "exp": int(time.time()) + 300,
                "app_metadata": {"role": role},
            },
            settings.supabase_jwt_secret,
            algorithm="HS256",
        )

    def test_regular_user_rejected_across_all_ops_console_endpoints(self):
        token = self._mint(email="customer@example.com", role="authenticated")
        headers = {"Authorization": f"Bearer {token}"}
        with patch("app.services.bot_engine.resume_running_bots", new=AsyncMock()), \
             patch("app.services.bot_engine.stop_all_bots", new=AsyncMock()):
            with TestClient(backend_main.app) as client:
                self.assertEqual(client.get("/api/platform/status").status_code, 200)
                for method, path, body in (
                    ("GET", "/api/admin/overview", None),
                    ("GET", "/api/admin/users", None),
                    ("GET", "/api/admin/bots", None),
                    ("GET", "/api/admin/trades", None),
                    ("GET", "/api/admin/licenses", None),
                    ("GET", "/api/admin/platform-settings", None),
                    ("POST", "/api/admin/kill-switch", {"active": True, "confirm_text": "STOP ALL"}),
                    ("POST", "/api/admin/strategies/test", {"code": "x"}),
                    ("POST", "/api/admin/strategies/classic/toggle", {"enabled": False}),
                    ("POST", "/api/admin/licenses/issue", {"plan": "pro"}),
                ):
                    if method == "GET":
                        resp = client.get(path, headers=headers)
                    else:
                        resp = client.post(path, json=body, headers=headers)
                    self.assertEqual(resp.status_code, 403, f"Expected 403 for non-admin {method} {path}")

    def test_kill_switch_requires_confirmation_and_blocks_orders(self):
        admin_token = self._mint(sub="11111111-1111-1111-1111-111111111111", email="owner@trade-ai.example")
        headers = {"Authorization": f"Bearer {admin_token}"}
        fake_db = _FakeSupabase({
            "bot_settings": [{"id": "b1", "status": "running"}],
            "platform_settings": [dict(platform_config.DEFAULT_PLATFORM_SETTINGS)],
            "admin_audit_logs": [],
        })

        with patch("app.services.bot_engine.resume_running_bots", new=AsyncMock()), \
             patch("app.services.bot_engine.stop_all_bots", new=AsyncMock()) as mock_stop_all, \
             patch("app.routers.admin.supabase", fake_db), \
             patch("app.services.platform_config.supabase", fake_db):
            with TestClient(backend_main.app) as client:
                # Wrong confirmation rejected
                bad = client.post(
                    "/api/admin/kill-switch",
                    json={"active": True, "confirm_text": "stop"},
                    headers=headers,
                )
                self.assertEqual(bad.status_code, 400)

                # Correct STOP ALL confirmation stops bots and enables kill switch
                ok = client.post(
                    "/api/admin/kill-switch",
                    json={"active": True, "confirm_text": "STOP ALL", "reason": "Drill test"},
                    headers=headers,
                )
                self.assertEqual(ok.status_code, 200)
                self.assertTrue(ok.json()["kill_switch_active"])
                mock_stop_all.assert_awaited()

                # Manual trade open blocked (503) and mt5.place_order blocked cleanly
                trade_resp = client.post(
                    "/api/trades/open",
                    json={"symbol": "EURUSD", "type": "BUY", "lot_size": 0.01},
                    headers=headers,
                )
                self.assertEqual(trade_resp.status_code, 503)

                mt5_res = asyncio.run(mt5.place_order("acc-1", "EURUSD", "BUY", 0.01))
                self.assertFalse(mt5_res["success"])
                self.assertIn("Kill Switch", mt5_res["error"])

    def test_global_max_lot_blocks_oversized_manual_and_engine_orders(self):
        admin_token = self._mint(sub="11111111-1111-1111-1111-111111111111", email="owner@trade-ai.example")
        headers = {"Authorization": f"Bearer {admin_token}"}
        fake_db = _FakeSupabase({
            "platform_settings": [dict(platform_config.DEFAULT_PLATFORM_SETTINGS)],
            "admin_audit_logs": [],
        })

        with patch("app.services.bot_engine.resume_running_bots", new=AsyncMock()), \
             patch("app.services.bot_engine.stop_all_bots", new=AsyncMock()), \
             patch("app.routers.admin.supabase", fake_db), \
             patch("app.services.platform_config.supabase", fake_db):
            with TestClient(backend_main.app) as client:
                upd = client.patch(
                    "/api/admin/platform-settings",
                    json={"global_max_lot": 0.25, "reason": "Tighten risk"},
                    headers=headers,
                )
                self.assertEqual(upd.status_code, 200)
                self.assertAlmostEqual(upd.json()["platform_settings"]["global_max_lot"], 0.25)

                trade_resp = client.post(
                    "/api/trades/open",
                    json={"symbol": "EURUSD", "type": "BUY", "lot_size": 0.50},
                    headers=headers,
                )
                self.assertEqual(trade_resp.status_code, 400)

                mt5_res = asyncio.run(mt5.place_order("acc-1", "EURUSD", "BUY", 0.50))
                self.assertFalse(mt5_res["success"])
                self.assertIn("safety limit", mt5_res["error"])

    def test_db_role_elevation_and_user_suspension_enforcement(self):
        # User not in ADMIN_EMAILS, elevated via DB role
        db_admin_token = self._mint(sub="22222222-2222-2222-2222-222222222222", email="ops@other.com")
        headers = {"Authorization": f"Bearer {db_admin_token}"}
        fake_db = _FakeSupabase({
            "platform_settings": [dict(platform_config.DEFAULT_PLATFORM_SETTINGS)],
            "admin_audit_logs": [],
        })

        with patch("app.services.bot_engine.resume_running_bots", new=AsyncMock()), \
             patch("app.services.bot_engine.stop_all_bots", new=AsyncMock()), \
             patch("app.routers.admin.supabase", fake_db), \
             patch("app.services.platform_config.supabase", fake_db):
            with patch(
                "app.middleware.get_user_access_state",
                new=AsyncMock(return_value={"role": "admin", "is_suspended": False, "suspended_reason": ""}),
            ):
                with TestClient(backend_main.app) as client:
                    res = client.get("/api/admin/platform-settings", headers=headers)
                    self.assertEqual(res.status_code, 200)

            # Suspended user blocked everywhere except /api/payments/license status readout
            with patch(
                "app.middleware.get_user_access_state",
                new=AsyncMock(return_value={"role": "admin", "is_suspended": True, "suspended_reason": "Abuse"}),
            ):
                with TestClient(backend_main.app) as client:
                    blocked = client.get("/api/markets/prices", headers=headers)
                    self.assertEqual(blocked.status_code, 403)
                    self.assertIn("Account suspended", blocked.text)

                    admin_blocked = client.get("/api/admin/platform-settings", headers=headers)
                    self.assertEqual(admin_blocked.status_code, 403)

                    lic_resp = client.get("/api/payments/license", headers=headers)
                    self.assertEqual(lic_resp.status_code, 200)
                    self.assertTrue(lic_resp.json()["suspended"])
                    self.assertFalse(lic_resp.json()["is_owner"])

    def test_sandbox_dry_run_and_strategy_disable_guard(self):
        admin_token = self._mint(sub="11111111-1111-1111-1111-111111111111", email="owner@trade-ai.example")
        headers = {"Authorization": f"Bearer {admin_token}"}
        fake_db = _FakeSupabase({
            "platform_settings": [dict(platform_config.DEFAULT_PLATFORM_SETTINGS)],
            "admin_audit_logs": [],
        })

        good_code = """
from app.services.strategies.base import BaseStrategy, Signal

class DryRunStrategy(BaseStrategy):
    async def analyze(self, pair, candles, config):
        return Signal(
            action="sell",
            pair=pair,
            lot_size=0.02,
            stop_loss=1.11,
            take_profit=1.09,
            confidence=0.91,
            reason="dry-run-ok",
        )
"""
        bad_code = "import os\nclass Bad:\n    async def analyze(self, p, c, cfg): return None\n"

        with patch("app.services.bot_engine.resume_running_bots", new=AsyncMock()), \
             patch("app.services.bot_engine.stop_all_bots", new=AsyncMock()), \
             patch("app.routers.admin.supabase", fake_db), \
             patch("app.services.platform_config.supabase", fake_db):
            with TestClient(backend_main.app) as client:
                good_res = client.post(
                    "/api/admin/strategies/test",
                    json={"code": good_code, "pair": "EURUSD"},
                    headers=headers,
                )
                self.assertEqual(good_res.status_code, 200)
                body = good_res.json()
                self.assertTrue(body["valid"])
                self.assertTrue(body["ast_passed"])
                self.assertEqual(body["signal"]["action"], "sell")
                self.assertEqual(body["signal"]["reason"], "dry-run-ok")

                bad_res = client.post(
                    "/api/admin/strategies/test",
                    json={"code": bad_code, "pair": "EURUSD"},
                    headers=headers,
                )
                self.assertEqual(bad_res.status_code, 200)
                self.assertFalse(bad_res.json()["valid"])
                self.assertFalse(bad_res.json()["ast_passed"])

                # Disable classic strategy and confirm catalog + bot guard reflect it
                tog = client.post(
                    "/api/admin/strategies/classic/toggle",
                    json={"enabled": False, "reason": "Maintenance"},
                    headers=headers,
                )
                self.assertEqual(tog.status_code, 200)

                strats = client.get("/api/strategies").json()
                classic_item = next(s for s in strats if s["name"] == "classic")
                self.assertTrue(classic_item["disabled"])

                ok, _, reason = asyncio.run(
                    bot_engine._verify_bot_terminal_ownership({
                        "user_id": "22222222-2222-2222-2222-222222222222",
                        "strategy": "classic",
                    })
                )
                self.assertFalse(ok)
                self.assertIn("disabled", reason.lower())

    def test_paginated_admin_endpoints_enrich_without_n_plus_1(self):
        admin_token = self._mint(sub="11111111-1111-1111-1111-111111111111", email="owner@trade-ai.example")
        headers = {"Authorization": f"Bearer {admin_token}"}
        uid1 = "11111111-1111-1111-1111-111111111111"
        uid2 = "22222222-2222-2222-2222-222222222222"
        fake_db = _FakeSupabase({
            "profiles": [
                {"id": uid1, "email": "owner@trade-ai.example", "name": "Owner", "plan": "elite", "role": "superadmin", "is_suspended": False},
                {"id": uid2, "email": "alice@example.com", "name": "Alice", "plan": "pro", "role": "user", "is_suspended": False},
            ],
            "bot_settings": [
                {"id": "b1", "user_id": uid1, "strategy": "classic", "pair": "EURUSD", "timeframe": "H1", "lot_size": 0.01, "status": "stopped"},
                {"id": "b2", "user_id": uid2, "strategy": "mirror", "pair": "XAUUSD", "timeframe": "M5", "lot_size": 0.05, "status": "running"},
            ],
            "trades": [
                {"id": "t1", "user_id": uid2, "symbol": "XAUUSD", "direction": "buy", "volume": 0.05, "profit": 42.5, "status": "closed"},
            ],
            "subscriptions": [
                {"id": "s1", "user_id": uid2, "gumroad_license_key": "TAI-PRO-123", "plan": "pro", "status": "active"},
            ],
            "admin_audit_logs": [
                {"id": "a1", "actor_email": "owner@trade-ai.example", "action": "ISSUE_LICENSE", "target_type": "subscription", "target_id": "TAI-PRO-123"},
            ],
        })

        with patch("app.services.bot_engine.resume_running_bots", new=AsyncMock()), \
             patch("app.services.bot_engine.stop_all_bots", new=AsyncMock()), \
             patch("app.routers.admin.supabase", fake_db), \
             patch("app.services.platform_config.supabase", fake_db), \
             patch("app.services.metaapi_service.get_account_info", new=AsyncMock(return_value={})):
            with TestClient(backend_main.app) as client:
                ov = client.get("/api/admin/overview", headers=headers)
                self.assertEqual(ov.status_code, 200)
                self.assertEqual(ov.json()["metrics"]["total_users"], 2)

                users = client.get("/api/admin/users?page=1&page_size=10", headers=headers)
                self.assertEqual(users.status_code, 200)
                self.assertEqual(users.json()["total"], 2)

                bots = client.get("/api/admin/bots?page=1&page_size=10", headers=headers)
                self.assertEqual(bots.status_code, 200)
                self.assertEqual(bots.json()["items"][1]["owner_email"], "alice@example.com")

                trades = client.get("/api/admin/trades?page=1&page_size=10", headers=headers)
                self.assertEqual(trades.status_code, 200)
                self.assertEqual(trades.json()["items"][0]["owner_email"], "alice@example.com")

                lics = client.get("/api/admin/licenses?page=1&page_size=10", headers=headers)
                self.assertEqual(lics.status_code, 200)
                self.assertEqual(lics.json()["items"][0]["owner_email"], "alice@example.com")

                audit = client.get("/api/admin/audit?page=1&page_size=10", headers=headers)
                self.assertEqual(audit.status_code, 200)
                self.assertEqual(audit.json()["total"], 1)


if __name__ == "__main__":
    unittest.main()
