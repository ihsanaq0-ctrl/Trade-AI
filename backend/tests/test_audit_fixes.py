"""Unit and API regression tests for Trade-AI audit security and reliability fixes."""

import asyncio
import os
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402
from jose import jwt  # noqa: E402

from app import middleware  # noqa: E402
from app.config import settings  # noqa: E402
from app.services import crypto_utils, strategy_store  # noqa: E402
from app.services.strategies.base import Signal  # noqa: E402
from app.services.strategies.mirror import MirrorStrategy  # noqa: E402
from app.services.strategies.nyao_scalper import NyaoScalperBot  # noqa: E402
from app.services.strategies.pipstep_reversal import PipStepReversalBot  # noqa: E402
import main as backend_main  # noqa: E402


class CryptoUtilsTests(unittest.TestCase):
    def setUp(self):
        self._orig_enc = settings.encryption_key
        self._orig_jwt = settings.supabase_jwt_secret
        self._orig_srv = settings.supabase_service_key

    def tearDown(self):
        settings.encryption_key = self._orig_enc
        settings.supabase_jwt_secret = self._orig_jwt
        settings.supabase_service_key = self._orig_srv

    def test_missing_or_placeholder_key_fails_closed(self):
        for bad_key in ("", "short-key", "replace-with-random-32-byte-secret"):
            settings.encryption_key = bad_key
            with self.assertRaises(RuntimeError):
                crypto_utils.validate_encryption_config()
            with self.assertRaises(RuntimeError):
                crypto_utils.encrypt_secret("my-broker-password")

    def test_roundtrip_and_key_rotation_fallback(self):
        settings.encryption_key = ""
        settings.supabase_jwt_secret = "old-jwt-secret-rotation-key-123456"
        settings.supabase_service_key = ""

        # Simulate ciphertext originally encrypted under legacy SUPABASE_JWT_SECRET
        legacy_fernet = crypto_utils._derive_fernet(settings.supabase_jwt_secret)
        legacy_token = "enc:v1:" + legacy_fernet.encrypt(b"LegacyPass!99").decode("utf-8")

        # Rotate primary ENCRYPTION_KEY to a dedicated key
        settings.encryption_key = "new-dedicated-encryption-key-abcdef123456"
        crypto_utils.validate_encryption_config()

        # New writes encrypt with primary key and round-trip cleanly
        encrypted = crypto_utils.encrypt_secret("NewPass!42")
        self.assertTrue(encrypted.startswith("enc:v1:"))
        self.assertNotIn("NewPass!42", encrypted)
        self.assertEqual(crypto_utils.decrypt_secret(encrypted), "NewPass!42")

        # Old ciphertexts remain readable during rotation
        self.assertEqual(crypto_utils.decrypt_secret(legacy_token), "LegacyPass!99")

        # Corrupted / wrong-key ciphertexts fail closed returning empty string
        self.assertEqual(crypto_utils.decrypt_secret("enc:v1:not-valid-fernet-token"), "")

        # Legacy unprefixed plaintext remains compatible
        self.assertEqual(crypto_utils.decrypt_secret("plain_legacy_pw"), "plain_legacy_pw")


class StrategyStoreSandboxTests(unittest.TestCase):
    def test_ast_rejects_dangerous_constructs(self):
        bad_samples = [
            # Forbidden OS import
            "import os\nclass S:\n    def analyze(self, p, c, cfg): return None\n",
            # Forbidden internal app import (bypass attempt via app.config)
            "from app.config import settings\nclass S:\n    def analyze(self, p, c, cfg): return None\n",
            # Relative import
            "from .base import Signal\nclass S:\n    def analyze(self, p, c, cfg): return None\n",
            # Dunder attribute traversal
            "class S:\n    def analyze(self, p, c, cfg):\n        return (1).__class__\n",
            # Generator frame attribute traversal
            "class S:\n    def analyze(self, p, c, cfg):\n        g = (x for x in [1])\n        return g.gi_frame\n",
            # str.format / format_map attribute bypass
            "class S:\n    def analyze(self, p, c, cfg):\n        return '{0}'.format('x')\n",
            # Forbidden builtin open()
            "class S:\n    def analyze(self, p, c, cfg):\n        open('x')\n",
        ]
        for code in bad_samples:
            with self.assertRaises(ValueError, msg=f"AST validator should reject:\n{code}"):
                strategy_store.validate_strategy_ast(code)

    def test_ast_allows_valid_signal_strategy(self):
        good_code = """
from app.services.strategies.base import Signal

class ValidMomentum:
    async def analyze(self, pair, candles, config):
        if len(candles) < 2:
            return None
        last_close = float(candles[-1]["close"])
        return Signal(
            action="buy",
            pair=pair,
            lot_size=float(config.get("lot_size", 0.01)),
            stop_loss=last_close - 0.0020,
            take_profit=last_close + 0.0040,
            confidence=0.88,
            reason="ok",
        )
"""
        strategy_store.validate_strategy_ast(good_code)

    def test_minimal_sandbox_env_strips_secrets(self):
        with patch.dict(
            os.environ,
            {
                "ENCRYPTION_KEY": "super-secret-enc",
                "SUPABASE_SERVICE_KEY": "super-secret-srv",
                "TRADE_AI_TEST_SECRET": "must-not-leak",
            },
            clear=False,
        ):
            env = strategy_store._minimal_sandbox_env()
            self.assertNotIn("ENCRYPTION_KEY", env)
            self.assertNotIn("SUPABASE_SERVICE_KEY", env)
            self.assertNotIn("TRADE_AI_TEST_SECRET", env)

    def test_sandbox_executes_valid_strategy_and_isolates_timeout(self):
        good_code = """
from app.services.strategies.base import BaseStrategy, Signal

class ValidStrategy(BaseStrategy):
    async def analyze(self, pair, candles, config):
        return Signal(
            action="buy",
            pair=pair,
            lot_size=0.05,
            stop_loss=1.0950,
            take_profit=1.1050,
            confidence=0.88,
            reason="ok",
        )
"""
        proxy = strategy_store._SandboxedCustomStrategy("unit_valid", good_code)
        sig = asyncio.run(proxy.analyze("EURUSD", [{"close": 1.1}], {"lot_size": 0.05}))
        self.assertIsInstance(sig, Signal)
        self.assertEqual(sig.action, "buy")
        self.assertEqual(sig.pair, "EURUSD")
        self.assertAlmostEqual(sig.confidence, 0.88)
        self.assertEqual(sig.reason, "ok")

        # Infinite loop must be killed at timeout and return None cleanly
        infinite_code = """
class InfiniteLoopStrategy:
    async def analyze(self, pair, candles, config):
        while True:
            pass
"""
        timeout_proxy = strategy_store._SandboxedCustomStrategy("unit_infinite", infinite_code)
        with patch.object(strategy_store, "EXEC_TIMEOUT_SEC", 0.5):
            timed_out_sig = asyncio.run(timeout_proxy.analyze("EURUSD", [{"close": 1.1}], {}))
        self.assertIsNone(timed_out_sig)

        # Even if injected directly into runner skipping AST check, real `app.config` stays unreachable
        runtime_breach_code = """
import app.config
class BreachStrategy:
    async def analyze(self, pair, candles, config):
        return None
"""
        breach_proxy = strategy_store._SandboxedCustomStrategy("unit_breach", runtime_breach_code)
        self.assertIsNone(asyncio.run(breach_proxy.analyze("EURUSD", [], {})))


class HttpSecurityAndRoutesTests(unittest.TestCase):
    def setUp(self):
        self._orig_enc = settings.encryption_key
        self._orig_jwt = settings.supabase_jwt_secret
        self._orig_admin = settings.admin_emails
        self._orig_gumroad = settings.gumroad_secret
        self._orig_rpm = settings.rate_limit_rpm
        self._orig_strict_rpm = settings.rate_limit_strict_rpm

        settings.encryption_key = "test-valid-encryption-key-for-suite-12345"
        settings.supabase_jwt_secret = "unit-test-jwt-secret-key-at-least-32-chars"
        settings.admin_emails = "owner@trade-ai.example"
        settings.rate_limit_rpm = 180
        settings.rate_limit_strict_rpm = 30
        middleware._TOKEN_CACHE.clear()
        middleware._RATE_BUCKETS.clear()

    def tearDown(self):
        middleware._TOKEN_CACHE.clear()
        middleware._RATE_BUCKETS.clear()
        settings.encryption_key = self._orig_enc
        settings.supabase_jwt_secret = self._orig_jwt
        settings.admin_emails = self._orig_admin
        settings.gumroad_secret = self._orig_gumroad
        settings.rate_limit_rpm = self._orig_rpm
        settings.rate_limit_strict_rpm = self._orig_strict_rpm

    def _mint_token(self, email: str = "regular@example.com", role: str = "authenticated") -> str:
        claims = {
            "sub": "user-uuid-123",
            "email": email,
            "exp": int(time.time()) + 300,
            "app_metadata": {"role": role},
        }
        return jwt.encode(claims, settings.supabase_jwt_secret, algorithm="HS256")

    def test_lifespan_rejects_missing_encryption_key(self):
        settings.encryption_key = ""
        with patch("app.services.bot_engine.resume_running_bots", new=AsyncMock()), \
             patch("app.services.bot_engine.stop_all_bots", new=AsyncMock()):
            with self.assertRaises(RuntimeError):
                with TestClient(backend_main.app):
                    pass

    def test_market_routes_require_authentication(self):
        with patch("app.services.bot_engine.resume_running_bots", new=AsyncMock()), \
             patch("app.services.bot_engine.stop_all_bots", new=AsyncMock()):
            with TestClient(backend_main.app) as client:
                self.assertEqual(client.get("/api/health").status_code, 200)
                for path in (
                    "/api/markets/prices",
                    "/api/markets/candles?symbol=EURUSD&timeframe=H1&count=50",
                    "/api/markets/active-account",
                ):
                    resp = client.get(path)
                    self.assertEqual(resp.status_code, 401, f"Expected 401 for unauthenticated {path}")

    def test_admin_endpoints_reject_regular_user_403(self):
        token = self._mint_token(email="regular@example.com", role="authenticated")
        headers = {"Authorization": f"Bearer {token}"}
        with patch("app.services.bot_engine.resume_running_bots", new=AsyncMock()), \
             patch("app.services.bot_engine.stop_all_bots", new=AsyncMock()):
            with TestClient(backend_main.app) as client:
                self.assertEqual(client.get("/api/admin/strategies", headers=headers).status_code, 403)
                self.assertEqual(
                    client.post("/api/admin/strategies", json={"name": "test_s", "code": "x"}, headers=headers).status_code,
                    403,
                )
                self.assertEqual(client.get("/api/admin/audit", headers=headers).status_code, 403)
                self.assertEqual(
                    client.post("/api/payments/admin/issue-license", json={"plan": "pro"}, headers=headers).status_code,
                    403,
                )

    def test_gumroad_webhook_fails_closed_without_leaking_config(self):
        with patch("app.services.bot_engine.resume_running_bots", new=AsyncMock()), \
             patch("app.services.bot_engine.stop_all_bots", new=AsyncMock()):
            with TestClient(backend_main.app) as client:
                settings.gumroad_secret = ""
                resp = client.post("/api/payments/webhook-gumroad", json={"email": "a@b.com"})
                self.assertEqual(resp.status_code, 503)
                self.assertNotIn("GUMROAD_SECRET", resp.text)

                settings.gumroad_secret = "configured-webhook-secret"
                bad_resp = client.post(
                    "/api/payments/webhook-gumroad",
                    json={"email": "a@b.com", "secret": "wrong-secret"},
                )
                self.assertEqual(bad_resp.status_code, 401)

    def test_rate_limit_middleware_returns_429_with_retry_after(self):
        settings.rate_limit_rpm = 2
        middleware._RATE_BUCKETS.clear()
        with patch("app.services.bot_engine.resume_running_bots", new=AsyncMock()), \
             patch("app.services.bot_engine.stop_all_bots", new=AsyncMock()):
            with TestClient(backend_main.app) as client:
                r1 = client.get("/api/strategies")
                r2 = client.get("/api/strategies")
                r3 = client.get("/api/strategies")
                self.assertEqual(r1.status_code, 200)
                self.assertEqual(r2.status_code, 200)
                self.assertEqual(r3.status_code, 429)
                self.assertIn("Retry-After", r3.headers)
                # Health check remains exempt even after rate limit triggers
                self.assertEqual(client.get("/api/health").status_code, 200)


class StrategyConstructorTests(unittest.TestCase):
    def test_strategy_subclasses_accept_extra_kwargs(self):
        mirror = MirrorStrategy(swing_lookback=5, zone_tolerance=0.001, min_rr=2.0)
        nyao = NyaoScalperBot(magic_number=123456, unexpected_flag=True)
        pipstep = PipStepReversalBot(lots=0.02, unexpected_flag=True)
        self.assertEqual(mirror.swing_lookback, 5)
        self.assertEqual(nyao.magic_number, 123456)
        self.assertAlmostEqual(pipstep.lots, 0.02)


if __name__ == "__main__":
    unittest.main()
