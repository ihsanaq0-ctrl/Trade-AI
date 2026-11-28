"""
File-backed store for admin-added (custom) strategies + audit journal.

Custom strategies persist in backend/data/strategies.json so cards and
execution survive refreshes and restarts. Every add/remove is appended to
backend/data/admin_audit.json with a timestamp.

Security model (defense-in-depth):
  1. Strict AST allowlist validation at upload AND load time.
  2. Restricted builtins namespace (no open/exec/eval/getattr/type/etc.).
  3. Execution isolated in a fresh Python (`-I`) child process with stripped
     environment (no .env secrets), synthetic `app.services.strategies.base`
     shim (real `app` package unreachable), and a hard wall-clock timeout.
"""

import ast
import asyncio
import json
import logging
import os
import re
import sys
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from typing import Optional

from app.services.strategies.base import Signal

logger = logging.getLogger(__name__)

DATA_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "data",
)
STRATEGIES_FILE = os.path.join(DATA_DIR, "strategies.json")
AUDIT_FILE = os.path.join(DATA_DIR, "admin_audit.json")

NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,49}$")
MAX_CODE_BYTES = 200 * 1024
EXEC_TIMEOUT_SEC = 5.0

BUILTIN_STRATEGIES = [
    {"name": "smart_money", "title": "Smart Money Mode", "risk": "Medium"},
    {"name": "mmc_mirror", "title": "MMC Mirror", "description": "50% equilibrium continuation strategy, XAUUSD M5", "risk": "Medium"},
    {"name": "classic", "title": "Classic Mode", "risk": "Low"},
    {"name": "full_confluence", "title": "Full Confluence", "risk": "Low"},
    {"name": "scalp_pyramid", "title": "Scalp Pyramid", "risk": "High"},
    {"name": "scalp_fvg", "title": "Scalp (FVG)", "risk": "High"},
    {"name": "signal_strength_hedge", "title": "Signal Strength Hedge", "risk": "High"},
    {"name": "nyao_scalper", "title": "Nyao Scalper (Trade Mgmt)", "risk": "Medium"},
    {
        "name": "trading_agents",
        "title": "TradingAgents Committee",
        "description": "Multi-agent quantitative committee (Technical, Macro, Sentiment, Bull vs Bear, Risk Officer)",
        "risk": "Adaptive",
    },
    {
        "name": "pipstep_reversal",
        "title": "PipStep Reversal EA",
        "description": "BuyStop/SellStop straddle pair, step trailing SL & instant reversal on SL hit",
        "risk": "Medium",
    },
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read_json(path: str, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Error reading {path}: {e}")
        return default


def _write_json(path: str, data) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def _audit(action: str, strategy_id: str, strategy_name: str) -> None:
    entries = _read_json(AUDIT_FILE, [])
    entries.append({
        "id": str(uuid.uuid4()),
        "action": action,
        "strategy_id": strategy_id,
        "strategy_name": strategy_name,
        "created_at": _now(),
    })
    _write_json(AUDIT_FILE, entries)


# ---------------------------------------------------------------- queries

def list_custom() -> list:
    """Raw custom strategy entries (with code)."""
    return _read_json(STRATEGIES_FILE, [])


def list_all() -> list:
    """Built-ins + custom entries, shaped for the bots page cards."""
    out = []
    for b in BUILTIN_STRATEGIES:
        out.append({
            "name": b["name"],
            "title": b["title"],
            "risk": b["risk"],
            "description": b.get("description"),
            "source": "builtin",
        })
    for c in list_custom():
        out.append({
            "name": c["name"],
            "title": c["title"],
            "risk": "Custom",
            "source": "custom",
            "id": c["id"],
            "created_at": c["created_at"],
        })
    return out


def get_custom(name: str):
    return next((e for e in list_custom() if e["name"] == name), None)


def list_audit(limit: int = 200) -> list:
    entries = _read_json(AUDIT_FILE, [])
    return entries[-limit:][::-1]


# ---------------------------------------------------------------- security validation

FORBIDDEN_MODULES = {
    "os", "sys", "subprocess", "shutil", "socket", "urllib", "requests", "http",
    "ftplib", "builtins", "__builtin__", "importlib", "ctypes", "pty", "commands",
    "pickle", "shelve", "posix", "nt", "threading", "multiprocessing", "asyncio",
    "inspect", "gc", "weakref", "types", "code", "codeop", "operator", "pathlib",
    "io", "tempfile", "glob", "signal", "resource",
}

FORBIDDEN_CALLS = {
    "eval", "exec", "open", "compile", "__import__", "globals", "locals",
    "vars", "dir", "getattr", "setattr", "delattr", "hasattr", "system",
    "popen", "spawn", "breakpoint", "input", "memoryview", "type", "object",
    "super", "classmethod", "staticmethod", "property", "format", "format_map",
}

FORBIDDEN_ATTRS = {
    "gi_frame", "gi_code", "gi_yieldfrom",
    "cr_frame", "cr_code", "cr_await",
    "ag_frame", "ag_code", "ag_await",
    "f_globals", "f_locals", "f_builtins", "f_back", "f_code",
    "tb_frame", "tb_next",
    "func_globals", "func_code", "func_closure", "func_defaults",
    "im_func", "im_self", "im_class",
    "mro", "subclasses", "format", "format_map",
}

ALLOWED_ROOT_MODULES = {
    "math", "numpy", "pandas", "typing", "datetime", "dataclasses",
    "json", "random", "scipy",
}

ALLOWED_APP_IMPORTS = {"app.services.strategies.base"}


def validate_strategy_ast(code: str) -> None:
    """Validate strategy code against malicious AST constructs and ensure class structure."""
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        raise ValueError(f"Strategy code has a syntax error: {e}")

    has_strategy_class = False

    for node in ast.walk(tree):
        # 1. Check imports strictly
        if isinstance(node, ast.Import):
            for alias in node.names:
                name = alias.name
                root_pkg = name.split(".")[0]
                if root_pkg in FORBIDDEN_MODULES:
                    raise ValueError(f"Security error: Forbidden module import '{name}'")
                if name in ALLOWED_APP_IMPORTS:
                    continue
                if root_pkg not in ALLOWED_ROOT_MODULES:
                    raise ValueError(f"Security error: Module '{name}' is not in allowed strategy libraries")
        elif isinstance(node, ast.ImportFrom):
            if getattr(node, "level", 0):
                raise ValueError("Security error: Relative imports are prohibited in custom strategies")
            mod = node.module or ""
            root_pkg = mod.split(".")[0] if mod else ""
            if root_pkg in FORBIDDEN_MODULES:
                raise ValueError(f"Security error: Forbidden module import '{mod}'")
            if mod in ALLOWED_APP_IMPORTS:
                for alias in node.names:
                    if alias.name not in ("Signal", "BaseStrategy"):
                        raise ValueError(f"Security error: Cannot import '{alias.name}' from '{mod}'")
                continue
            if root_pkg not in ALLOWED_ROOT_MODULES:
                raise ValueError(f"Security error: Module '{mod}' is not in allowed strategy libraries")

        # 2. Check forbidden calls (both direct Name calls and method attr calls like .format())
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                raise ValueError(f"Security error: Call to forbidden function '{node.func.id}()' is prohibited")
            if isinstance(node.func, ast.Attribute) and node.func.attr in FORBIDDEN_CALLS:
                raise ValueError(f"Security error: Call to forbidden method '.{node.func.attr}()' is prohibited")

        # 3. Block private/dunder/frame/format attribute access completely
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("_") or node.attr in FORBIDDEN_ATTRS:
                raise ValueError(f"Security error: Access to restricted attribute '{node.attr}' is prohibited")

        # 4. Check for strategy class with analyze or generate_signal
        elif isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name in ("analyze", "generate_signal"):
                    has_strategy_class = True

    if not has_strategy_class:
        raise ValueError("Strategy code must define a class with an 'analyze' or 'generate_signal' method")


# ---------------------------------------------------------------- mutations

def add_strategy(name: str, code: str, operator: str = "admin") -> dict:
    name = name.strip().lower()
    if not NAME_RE.match(name):
        raise ValueError(
            "Strategy name must start with a letter and contain only "
            "lowercase letters, numbers, underscores (2-50 chars)"
        )
    if not code or not code.strip():
        raise ValueError("Strategy code cannot be empty")
    if len(code.encode("utf-8")) > MAX_CODE_BYTES:
        raise ValueError("Strategy code is too large (max 200 KB)")
    if any(b["name"] == name for b in BUILTIN_STRATEGIES):
        raise ValueError(f"'{name}' is a built-in strategy and cannot be replaced")

    validate_strategy_ast(code)

    entries = list_custom()
    if any(e["name"] == name for e in entries):
        raise ValueError(f"Strategy '{name}' already exists")
    entry = {
        "id": str(uuid.uuid4()),
        "name": name,
        "title": name.replace("_", " ").title(),
        "code": code,
        "created_at": _now(),
        "updated_at": _now(),
    }
    entries.append(entry)
    _write_json(STRATEGIES_FILE, entries)
    _audit(f"add ({operator})", entry["id"], name)
    return entry


def remove_strategy(strategy_id: str) -> dict:
    entries = list_custom()
    entry = next((e for e in entries if e["id"] == strategy_id), None)
    if not entry:
        raise ValueError("Strategy not found")
    entries = [e for e in entries if e["id"] != strategy_id]
    _write_json(STRATEGIES_FILE, entries)
    _audit("remove", strategy_id, entry["name"])
    return entry


# ---------------------------------------------------------------- isolated subprocess execution

_SANDBOX_RUNNER_SCRIPT = r'''
import asyncio
import dataclasses
import json
import sys
import types

@dataclasses.dataclass
class Signal:
    action: str
    pair: str
    lot_size: float
    stop_loss: float
    take_profit: float
    confidence: float
    reason: str

class BaseStrategy:
    name: str = ""
    description: str = ""
    timeframe: str = "H1"

    def __init__(self, **kwargs):
        pass

    def calculate_sl_tp(self, entry: float, direction: str, sl_pips: float, tp_pips: float, pip_value: float = 0.0001):
        if direction == "buy":
            return round(entry - (sl_pips * pip_value), 5), round(entry + (tp_pips * pip_value), 5)
        return round(entry + (sl_pips * pip_value), 5), round(entry - (tp_pips * pip_value), 5)

# Provide synthetic app.services.strategies.base shim only — real `app` package is never loaded.
for mod_name in ("app", "app.services", "app.services.strategies", "app.services.strategies.base"):
    m = types.ModuleType(mod_name)
    m.__path__ = []
    sys.modules[mod_name] = m
sys.modules["app.services.strategies.base"].Signal = Signal
sys.modules["app.services.strategies.base"].BaseStrategy = BaseStrategy

ALLOWED_IMPORTS = {
    "math", "numpy", "pandas", "typing", "datetime", "dataclasses",
    "json", "random", "scipy", "app.services.strategies.base",
}

real_import = __import__
def restricted_import(name, globals=None, locals=None, fromlist=(), level=0):
    if level != 0:
        raise ImportError("Relative imports prohibited")
    root = name.split(".")[0]
    if name == "app.services.strategies.base":
        return sys.modules["app.services.strategies.base"]
    if name in ALLOWED_IMPORTS or root in ALLOWED_IMPORTS:
        if root == "app":
            raise ImportError(f"Module '{name}' is prohibited")
        return real_import(name, globals, locals, fromlist, level)
    raise ImportError(f"Module '{name}' is not permitted in strategy sandbox")

SAFE_BUILTINS = {
    "__build_class__": __build_class__,
    "__import__": restricted_import,
    "abs": abs, "all": all, "any": any, "bin": bin, "bool": bool, "dict": dict,
    "enumerate": enumerate, "filter": filter, "float": float, "hex": hex,
    "int": int, "isinstance": isinstance, "issubclass": issubclass, "len": len,
    "list": list, "map": map, "max": max, "min": min, "oct": oct, "pow": pow,
    "range": range, "reversed": reversed, "round": round, "set": set,
    "sorted": sorted, "str": str, "sum": sum, "tuple": tuple, "zip": zip,
    "Exception": Exception, "ValueError": ValueError, "TypeError": TypeError,
    "KeyError": KeyError, "IndexError": IndexError, "True": True, "False": False, "None": None,
}

async def _run():
    payload = json.loads(sys.stdin.read())
    name = payload["name"]
    code = payload["code"]
    pair = payload["pair"]
    candles = payload["candles"]
    config = payload["config"]

    mod_name = f"custom_strategy_{name}"
    ns = {"__name__": mod_name, "__builtins__": SAFE_BUILTINS, "Signal": Signal}
    exec(compile(code, f"<strategy:{name}>", "exec"), ns)

    cls = ns.get("STRATEGY_CLASS")
    if cls is None:
        for val in ns.values():
            if isinstance(val, type) and getattr(val, "__module__", None) == mod_name:
                if hasattr(val, "analyze") or hasattr(val, "generate_signal"):
                    cls = val
                    break
    if cls is None:
        print(json.dumps({"signal": None}))
        return

    inst = cls()
    sig = None
    if hasattr(inst, "analyze"):
        sig = await inst.analyze(pair, candles, config)
    elif hasattr(inst, "generate_signal"):
        import pandas as pd
        res = inst.generate_signal(pd.DataFrame(candles))
        if isinstance(res, dict) and res.get("action"):
            sig = Signal(
                action=str(res["action"]).lower(),
                pair=pair,
                lot_size=float(config.get("lot_size", 0.01)),
                stop_loss=float(res.get("stop_loss", res.get("sl", 0)) or 0),
                take_profit=float(res.get("take_profit", res.get("tp", 0)) or 0),
                confidence=float(res.get("confidence", 0.5)),
                reason=str(res.get("reason", f"custom: {name}")),
            )

    if sig is None:
        print(json.dumps({"signal": None}))
    elif dataclasses.is_dataclass(sig):
        print(json.dumps({"signal": dataclasses.asdict(sig)}))
    elif isinstance(sig, dict):
        print(json.dumps({"signal": sig}))
    else:
        print(json.dumps({"signal": None}))

asyncio.run(_run())
'''


def _minimal_sandbox_env() -> dict:
    """Keep only minimal OS variables needed by Python/DLL loader; strip all secrets."""
    allowed = ("SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "COMSPEC")
    return {k: v for k in allowed if (v := os.environ.get(k))}


class _SandboxedCustomStrategy:
    """Async proxy that runs a validated custom strategy inside an isolated subprocess."""

    def __init__(self, name: str, code: str):
        self.name = name
        self._code = code

    async def analyze(self, pair: str, candles: list, config: dict) -> Optional[Signal]:
        payload = json.dumps({
            "name": self.name,
            "code": self._code,
            "pair": pair,
            "candles": candles,
            "config": config,
        }).encode("utf-8")

        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            "-c",
            _SANDBOX_RUNNER_SCRIPT,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=_minimal_sandbox_env(),
        )
        try:
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(input=payload),
                timeout=EXEC_TIMEOUT_SEC,
            )
        except asyncio.TimeoutError:
            proc.kill()
            await proc.communicate()
            logger.error(f"Custom strategy '{self.name}' timed out after {EXEC_TIMEOUT_SEC}s and was terminated")
            return None

        if proc.returncode != 0:
            err_txt = stderr.decode("utf-8", errors="replace").strip()
            logger.error(f"Custom strategy '{self.name}' sandbox error: {err_txt}")
            return None

        out_txt = stdout.decode("utf-8", errors="replace").strip()
        if not out_txt:
            return None
        try:
            data = json.loads(out_txt.splitlines()[-1])
        except Exception as e:
            logger.error(f"Custom strategy '{self.name}' returned invalid output: {e}")
            return None

        sig_data = data.get("signal")
        if not sig_data or not isinstance(sig_data, dict):
            return None
        return Signal(
            action=str(sig_data.get("action", "")).lower(),
            pair=str(sig_data.get("pair") or pair),
            lot_size=float(sig_data.get("lot_size", config.get("lot_size", 0.01))),
            stop_loss=float(sig_data.get("stop_loss", 0) or 0),
            take_profit=float(sig_data.get("take_profit", 0) or 0),
            confidence=float(sig_data.get("confidence", 0.5)),
            reason=str(sig_data.get("reason", f"custom: {self.name}")),
        )


def load_dynamic_class(name: str):
    """
    Validate custom strategy AST and return a zero-argument factory returning
    an isolated subprocess strategy proxy. Returns None if missing or unsafe.
    """
    entry = get_custom(name)
    if not entry:
        return None

    try:
        validate_strategy_ast(entry["code"])
    except Exception as e:
        logger.error(f"Strategy validation failed for {name}: {e}")
        return None

    code = entry["code"]
    return lambda: _SandboxedCustomStrategy(name, code)


def build_synthetic_candles(pair: str = "EURUSD", count: int = 80) -> list[dict]:
    """Generate deterministic OHLCV bars for sandbox dry-run verification."""
    import math
    base = 154.5 if "JPY" in pair else (2650.0 if "XAU" in pair else (68500.0 if "BTC" in pair else 1.1000))
    step = base * 0.0008
    bars = []
    start_ts = 1735689600
    for i in range(count):
        wave = math.sin(i * 0.25) * step * 2.5 + (i * step * 0.15)
        o = base + wave
        c = o + math.cos(i * 0.35) * step
        h = max(o, c) + step * 0.6
        l = min(o, c) - step * 0.6
        bars.append({
            "time": start_ts + i * 3600,
            "open": round(o, 5),
            "high": round(h, 5),
            "low": round(l, 5),
            "close": round(c, 5),
            "volume": 100 + (i % 50),
        })
    return bars


async def sandbox_test_strategy(
    code: str,
    pair: str = "EURUSD",
    candles: list[dict] | None = None,
    config: dict | None = None,
) -> dict:
    """Validate AST and execute custom strategy once inside the isolated sandbox subprocess."""
    import time as _time

    if not code or not code.strip():
        return {"valid": False, "ast_passed": False, "error": "Strategy code cannot be empty"}
    if len(code.encode("utf-8")) > MAX_CODE_BYTES:
        return {"valid": False, "ast_passed": False, "error": "Strategy code exceeds 200 KB limit"}

    try:
        validate_strategy_ast(code)
    except Exception as e:
        return {"valid": False, "ast_passed": False, "error": str(e)}

    bars = candles if candles else build_synthetic_candles(pair=pair)
    cfg = config if isinstance(config, dict) else {"lot_size": 0.01, "stop_loss": 25, "take_profit": 50}
    started = _time.perf_counter()
    proxy = _SandboxedCustomStrategy("dry_run", code)
    try:
        sig = await proxy.analyze(pair.upper(), bars, cfg)
        elapsed_ms = round((_time.perf_counter() - started) * 1000, 1)
        return {
            "valid": True,
            "ast_passed": True,
            "candles_tested": len(bars),
            "elapsed_ms": elapsed_ms,
            "signal": asdict(sig) if sig is not None else None,
        }
    except Exception as e:
        elapsed_ms = round((_time.perf_counter() - started) * 1000, 1)
        return {
            "valid": False,
            "ast_passed": True,
            "candles_tested": len(bars),
            "elapsed_ms": elapsed_ms,
            "error": str(e),
        }
