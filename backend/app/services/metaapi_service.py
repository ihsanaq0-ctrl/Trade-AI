"""
Local MT5 connector (free local MetaTrader 5 terminal bridge).
Uses the MetaTrader5 Python library connected to the local MT5 terminal.
All blocking MT5 C-API calls are serialized via an RLock and offloaded
with asyncio.to_thread so the FastAPI event loop never stalls.
"""

import asyncio
import logging
import threading
from datetime import datetime, timezone
from typing import Optional
import pandas as pd

logger = logging.getLogger(__name__)

_mt5_lock = threading.RLock()
_initialized = False
_symbol_cache: dict[str, str] = {}
_mt5_mod = None
_TIMEFRAMES: dict[str, int] = {}


def _ensure_mt5():
    global _initialized, _mt5_mod, _symbol_cache, _TIMEFRAMES
    with _mt5_lock:
        if _initialized and _mt5_mod is not None:
            try:
                if _mt5_mod.terminal_info() is None:
                    _initialized = False
            except Exception:
                _initialized = False

        if not _initialized:
            import MetaTrader5 as mt5
            if not mt5.initialize():
                raise RuntimeError(f"MT5 init failed: {mt5.last_error()}")
            _symbol_cache = {s.name: s.name for s in mt5.symbols_get() or []}
            _TIMEFRAMES = {
                "M1": mt5.TIMEFRAME_M1,
                "M5": mt5.TIMEFRAME_M5,
                "M15": mt5.TIMEFRAME_M15,
                "M30": mt5.TIMEFRAME_M30,
                "H1": mt5.TIMEFRAME_H1,
                "H4": mt5.TIMEFRAME_H4,
                "D1": mt5.TIMEFRAME_D1,
                "W1": mt5.TIMEFRAME_W1,
                "MN1": mt5.TIMEFRAME_MN1,
            }
            _mt5_mod = mt5
            _initialized = True
        return _mt5_mod


def _refresh_symbol_cache():
    """Re-sync the symbol cache with the terminal's available symbols."""
    global _symbol_cache
    with _mt5_lock:
        try:
            if _mt5_mod is not None:
                _symbol_cache = {s.name: s.name for s in _mt5_mod.symbols_get() or []}
        except Exception as e:
            logger.error(f"MT5 symbol cache refresh failed: {e}")


def _normalize_symbol(sym: str) -> str:
    """Strip broker suffixes/dots for matching: 'XAUUSDm' -> 'XAUUSD', 'EURUSD.fx' -> 'EURUSD'."""
    return (sym or "").upper().replace(".", "").replace("-", "")


def _resolve_symbol(pair: str) -> str:
    """Resolve configured symbol to the exact broker Market Watch symbol."""
    for name in _symbol_cache:
        if name.upper() == pair.upper():
            return name

    for suffix in ["m", ".c", ".ecn", "pro", ".fx", ".n", "a", "b"]:
        candidate = pair + suffix
        for name in _symbol_cache:
            if name.upper() == candidate.upper():
                return name

    base = _normalize_symbol(pair)
    for name in _symbol_cache:
        if _normalize_symbol(name) == base:
            return name

    for name in _symbol_cache:
        if _normalize_symbol(name).startswith(base):
            return name

    return pair


def _ensure_symbol_visible(pair: str) -> str:
    """Resolve pair and ensure it is enabled in MT5 Market Watch."""
    with _mt5_lock:
        if not _mt5_mod:
            return pair
        resolved = _resolve_symbol(pair)
        if resolved in _symbol_cache:
            _mt5_mod.symbol_select(resolved, True)
            return resolved
        _refresh_symbol_cache()
        resolved = _resolve_symbol(pair)
        if resolved in _symbol_cache:
            _mt5_mod.symbol_select(resolved, True)
        return resolved


def _select_filling_mode(mt5, symbol_info) -> int:
    filling = mt5.ORDER_FILLING_IOC
    if symbol_info and hasattr(symbol_info, "filling_mode") and symbol_info.filling_mode:
        if symbol_info.filling_mode & 2:
            return mt5.ORDER_FILLING_IOC
        if symbol_info.filling_mode & 1:
            return mt5.ORDER_FILLING_FOK
        return mt5.ORDER_FILLING_RETURN
    return filling


RETCODE_LABELS = {
    10004: "Requote",
    10006: "Request rejected",
    10007: "Request canceled by trader",
    10011: "Request processing error",
    10012: "Request canceled by expiration",
    10013: "Invalid request",
    10014: "Invalid volume in request",
    10015: "Invalid price in request",
    10016: "Invalid stops (SL/TP) in request",
    10017: "Trade is disabled",
    10018: "Market closed",
    10019: "No money (insufficient funds)",
    10020: "Prices changed",
    10021: "Invalid price / no quotes",
    10024: "Too frequent requests",
    10026: "Autotrading disabled by broker/server",
    10027: "Algo Trading is disabled in MT5 terminal. Please enable the 'Algo Trading' button (Ctrl+E) in MetaTrader 5.",
    10028: "Request locked for processing",
    10029: "Order or position frozen",
    10030: "Unsupported filling mode",
    10031: "No connection with trade server",
}


def _retcode_message(retcode: int) -> str:
    label = RETCODE_LABELS.get(retcode)
    return f"Retcode: {retcode} ({label})" if label else f"Retcode: {retcode}"


async def connect(login: str, password: str, server: str) -> str:
    def _sync():
        with _mt5_lock:
            mt5 = _ensure_mt5()
            info = mt5.account_info()
            if info:
                return str(info.login)
            raise RuntimeError("No MT5 account logged in")
    return await asyncio.to_thread(_sync)


async def login_terminal(login: int, password: str, server: str) -> bool:
    def _sync():
        with _mt5_lock:
            mt5 = _ensure_mt5()
            return bool(mt5.login(int(login), password=password, server=server))
    return await asyncio.to_thread(_sync)


async def get_account_info(account_id: str) -> dict:
    def _sync():
        with _mt5_lock:
            mt5 = _ensure_mt5()
            info = mt5.account_info()
            if not info:
                return {"balance": 0, "equity": 0, "currency": "USD"}
            ti = mt5.terminal_info()
            return {
                "balance": info.balance,
                "equity": info.equity,
                "currency": info.currency,
                "login": info.login,
                "server": info.server,
                "leverage": info.leverage,
                "profit": info.profit,
                "margin": info.margin,
                "margin_free": info.margin_free,
                "trade_allowed": bool(ti.trade_allowed) if ti else False,
                "tradeapi_disabled": bool(ti.tradeapi_disabled) if ti else False,
                "account_trade_allowed": bool(info.trade_allowed),
                "trade_expert": bool(info.trade_expert),
            }
    return await asyncio.to_thread(_sync)


async def get_positions(account_id: str) -> list:
    def _sync():
        with _mt5_lock:
            mt5 = _ensure_mt5()
            positions = mt5.positions_get()
            if not positions:
                return []
            result = []
            for p in positions:
                result.append({
                    "ticket": p.ticket,
                    "identifier": getattr(p, "identifier", p.ticket),
                    "symbol": p.symbol,
                    "type": "BUY" if p.type == 0 else "SELL",
                    "volume": p.volume,
                    "open_price": p.price_open,
                    "current_price": p.price_current,
                    "stop_loss": p.sl,
                    "take_profit": p.tp,
                    "profit": round(float(p.profit), 2),
                    "swap": round(float(p.swap), 2),
                    "comment": getattr(p, "comment", ""),
                    "magic": getattr(p, "magic", 0),
                    "time": datetime.fromtimestamp(p.time, tz=timezone.utc).isoformat(),
                })
            return result
    return await asyncio.to_thread(_sync)


def get_candles_sync(pair: str, timeframe: str, count: int = 100) -> list:
    with _mt5_lock:
        mt5 = _ensure_mt5()
        symbol = _ensure_symbol_visible(pair)
        tf = _TIMEFRAMES.get(timeframe, _TIMEFRAMES.get("H1", 16385))
        rates = mt5.copy_rates_from_pos(symbol, tf, 0, count)
        if rates is None or len(rates) == 0:
            return []
        df = pd.DataFrame(rates)
        candles = []
        for _, r in df.iterrows():
            candles.append({
                "time": datetime.fromtimestamp(r.time, tz=timezone.utc).isoformat(),
                "open": round(r.open, 5),
                "high": round(r.high, 5),
                "low": round(r.low, 5),
                "close": round(r.close, 5),
                "volume": int(r.tick_volume),
            })
        return candles


async def get_candles(pair: str, timeframe: str, count: int = 100) -> list:
    return await asyncio.to_thread(get_candles_sync, pair, timeframe, count)


async def get_spread_points(pair: str) -> float:
    def _sync():
        with _mt5_lock:
            mod = _ensure_mt5()
            resolved = _ensure_symbol_visible(pair)
            tick = mod.symbol_info_tick(resolved)
            s_info = mod.symbol_info(resolved)
            if tick is not None:
                point = getattr(s_info, "point", None) or getattr(tick, "point", None) or 0.0001
                return round((tick.ask - tick.bid) / point, 2)
            return 0.0
    return await asyncio.to_thread(_sync)


async def get_terminal_symbol_snapshot(pair: str) -> dict:
    """Fetch tick, symbol metadata, terminal/account flags & margin check in one locked thread pass."""
    def _sync():
        with _mt5_lock:
            mod = _ensure_mt5()
            resolved = _ensure_symbol_visible(pair)
            tick = mod.symbol_info_tick(resolved)
            sym_info = mod.symbol_info(resolved)
            t_info = mod.terminal_info()
            a_info = mod.account_info()
            if tick is None or sym_info is None or a_info is None:
                return {"ready": False, "resolved": resolved}
            return {
                "ready": True,
                "resolved": resolved,
                "bid": float(tick.bid),
                "ask": float(tick.ask),
                "tick_time": int(getattr(tick, "time", 0) or 0),
                "digits": int(getattr(sym_info, "digits", 5) or 5),
                "point": float(getattr(sym_info, "point", 10 ** -5) or 1e-5),
                "tick_size": float(getattr(sym_info, "trade_tick_size", 0.0) or 0.0),
                "stops_level": int(getattr(sym_info, "trade_stops_level", 0) or 0),
                "freeze_level": int(getattr(sym_info, "trade_freeze_level", 0) or 0),
                "vol_min": float(getattr(sym_info, "volume_min", 0.01) or 0.01),
                "vol_max": float(getattr(sym_info, "volume_max", 100.0) or 100.0),
                "vol_step": float(getattr(sym_info, "volume_step", 0.01) or 0.01),
                "trade_mode_full": getattr(sym_info, "trade_mode", 0) == mod.SYMBOL_TRADE_MODE_FULL,
                "equity": float(getattr(a_info, "equity", 0.0) or 0.0),
                "margin_free": float(getattr(a_info, "margin_free", 0.0) or 0.0),
                "terminal_allowed": bool(getattr(t_info, "trade_allowed", False)) if t_info else False,
                "tradeapi_disabled": bool(getattr(t_info, "tradeapi_disabled", False)) if t_info else False,
                "acct_trade_allowed": bool(getattr(a_info, "trade_allowed", False)),
                "acct_trade_expert": bool(getattr(a_info, "trade_expert", False)),
                "deal_reason_sl": int(getattr(mod, "DEAL_REASON_SL", 4)),
            }
    return await asyncio.to_thread(_sync)


async def calc_margin(order_type: str, resolved_symbol: str, lots: float, price: float) -> Optional[float]:
    def _sync():
        with _mt5_lock:
            mod = _ensure_mt5()
            ot = mod.ORDER_TYPE_BUY if order_type.upper() == "BUY" else mod.ORDER_TYPE_SELL
            return mod.order_calc_margin(ot, resolved_symbol, lots, price)
    return await asyncio.to_thread(_sync)


async def place_order(
    account_id: str,
    pair: str,
    order_type: str,
    volume: float,
    stop_loss: float = None,
    take_profit: float = None,
    comment: str = "TradeAI Bot",
    magic: Optional[int] = None,
    deviation: int = 10,
) -> dict:
    from app.services import platform_config

    cfg = await platform_config.get_platform_settings()
    if cfg["kill_switch_active"]:
        return {"success": False, "error": "Order blocked: Emergency Kill Switch is active across the platform."}
    if cfg["maintenance_mode"]:
        return {"success": False, "error": "Order blocked: Platform is currently in maintenance mode."}
    if float(volume or 0) > float(cfg["global_max_lot"]):
        return {
            "success": False,
            "error": f"Order blocked: volume {volume} exceeds platform safety limit ({cfg['global_max_lot']}).",
        }

    def _sync():
        with _mt5_lock:
            mt5 = _ensure_mt5()
            t_info = mt5.terminal_info()
            if t_info:
                if not t_info.trade_allowed:
                    return {
                        "success": False,
                        "retcode": 10027,
                        "error": "Algo Trading is disabled in your MetaTrader 5 terminal. In MT5, click 'Algo Trading' in the top toolbar (or press Ctrl+E) to allow order execution.",
                    }
                if t_info.tradeapi_disabled:
                    return {
                        "success": False,
                        "retcode": 10027,
                        "error": "External Python API trading is disabled in MetaTrader 5. Go to Tools > Options > Expert Advisors and ensure external API trading is enabled.",
                    }

            a_info = mt5.account_info()
            if a_info and (not a_info.trade_allowed or (magic is not None and not a_info.trade_expert)):
                return {
                    "success": False,
                    "retcode": 10017,
                    "error": "Trading/EA trading is disabled for this account by your broker (or an investor read-only password is in use).",
                }

            symbol = _ensure_symbol_visible(pair)
            mt5_type = mt5.ORDER_TYPE_BUY if order_type.upper() == "BUY" else mt5.ORDER_TYPE_SELL

            symbol_info = mt5.symbol_info(symbol)
            if not symbol_info:
                return {"success": False, "error": f"Symbol {pair} (resolved: {symbol}) not found"}

            if symbol_info.trade_mode != mt5.SYMBOL_TRADE_MODE_FULL:
                return {"success": False, "retcode": 10018, "error": f"Trading not allowed for {pair}"}

            tick = mt5.symbol_info_tick(symbol)
            if tick is None:
                return {"success": False, "error": f"No tick data for {symbol} (market closed or not in Market Watch)"}
            price = tick.ask if mt5_type == mt5.ORDER_TYPE_BUY else tick.bid

            filling = _select_filling_mode(mt5, symbol_info)
            magic_num = int(magic) if magic is not None else (234001 if "manual" in comment.lower() else 234000)

            request = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": symbol,
                "volume": float(volume),
                "type": mt5_type,
                "price": price,
                "sl": float(stop_loss) if stop_loss else 0.0,
                "tp": float(take_profit) if take_profit else 0.0,
                "deviation": max(1, int(deviation)),
                "magic": magic_num,
                "comment": comment[:31],
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": filling,
            }

            result = mt5.order_send(request)
            if result and result.retcode in (mt5.TRADE_RETCODE_DONE, mt5.TRADE_RETCODE_DONE_PARTIAL):
                return {"ticket": result.order, "success": True, "price": price, "retcode": int(result.retcode)}

            if result and result.retcode == 10030:
                for alt_fill in [mt5.ORDER_FILLING_FOK, mt5.ORDER_FILLING_RETURN, mt5.ORDER_FILLING_IOC]:
                    if alt_fill != filling:
                        request["type_filling"] = alt_fill
                        retry_res = mt5.order_send(request)
                        if retry_res and retry_res.retcode in (mt5.TRADE_RETCODE_DONE, mt5.TRADE_RETCODE_DONE_PARTIAL):
                            return {"ticket": retry_res.order, "success": True, "price": price, "retcode": int(retry_res.retcode)}

            error = mt5.last_error() if result is None else _retcode_message(result.retcode)
            return {
                "success": False,
                "retcode": int(result.retcode) if result else None,
                "error": str(error),
            }
    return await asyncio.to_thread(_sync)


async def close_position(account_id: str, position_id: str) -> dict:
    def _sync():
        with _mt5_lock:
            mt5 = _ensure_mt5()
            position = mt5.positions_get(ticket=int(position_id))
            if not position or len(position) == 0:
                return {"success": False, "error": "Position not found"}
            pos = position[0]

            close_type = mt5.ORDER_TYPE_SELL if pos.type == 0 else mt5.ORDER_TYPE_BUY
            tick = mt5.symbol_info_tick(pos.symbol)
            if tick is None:
                return {"success": False, "error": f"No tick data for {pos.symbol} (market closed)"}
            price = tick.bid if close_type == mt5.ORDER_TYPE_SELL else tick.ask

            symbol_info = mt5.symbol_info(pos.symbol)
            filling = _select_filling_mode(mt5, symbol_info)

            request = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": pos.symbol,
                "volume": pos.volume,
                "type": close_type,
                "position": pos.ticket,
                "price": price,
                "deviation": 10,
                "magic": 234000,
                "comment": "TradeAI Close",
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": filling,
            }

            result = mt5.order_send(request)
            if result and result.retcode == mt5.TRADE_RETCODE_DONE:
                return {"success": True, "price": price}

            if result and result.retcode == 10030:
                for alt_fill in [mt5.ORDER_FILLING_FOK, mt5.ORDER_FILLING_RETURN, mt5.ORDER_FILLING_IOC]:
                    if alt_fill != filling:
                        request["type_filling"] = alt_fill
                        retry_res = mt5.order_send(request)
                        if retry_res and retry_res.retcode == mt5.TRADE_RETCODE_DONE:
                            return {"success": True, "price": price}

            error = mt5.last_error() if result is None else _retcode_message(result.retcode)
            return {"success": False, "error": str(error)}
    return await asyncio.to_thread(_sync)


async def partial_close_position(
    account_id: str,
    position_id: str,
    close_pct: float,
    comment: str = "TradeAI Partial Close",
    magic: int = 234000,
) -> dict:
    if not close_pct or close_pct <= 0 or close_pct > 1:
        return {"success": False, "error": "close_pct must be in (0, 1]"}

    def _sync():
        with _mt5_lock:
            mt5 = _ensure_mt5()
            position = mt5.positions_get(ticket=int(position_id))
            if not position or len(position) == 0:
                return {"success": False, "error": "Position not found"}
            pos = position[0]

            close_type = mt5.ORDER_TYPE_SELL if pos.type == 0 else mt5.ORDER_TYPE_BUY
            tick = mt5.symbol_info_tick(pos.symbol)
            if tick is None:
                return {"success": False, "error": f"No tick data for {pos.symbol} (market closed)"}
            price = tick.bid if close_type == mt5.ORDER_TYPE_SELL else tick.ask

            symbol_info = mt5.symbol_info(pos.symbol)
            step = getattr(symbol_info, "volume_step", 0.01) or 0.01 if symbol_info else 0.01
            min_vol = getattr(symbol_info, "volume_min", 0.01) or 0.01 if symbol_info else 0.01
            close_volume = round(round((pos.volume * close_pct) / step) * step, 2)
            close_volume = min(pos.volume, max(min_vol, close_volume))
            if close_volume <= 0:
                return {"success": False, "error": "Computed close volume is zero"}

            filling = _select_filling_mode(mt5, symbol_info)
            request = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": pos.symbol,
                "volume": close_volume,
                "type": close_type,
                "position": pos.ticket,
                "price": price,
                "deviation": 15,
                "magic": int(magic),
                "comment": comment[:31],
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": filling,
            }

            result = mt5.order_send(request)
            if result and result.retcode == mt5.TRADE_RETCODE_DONE:
                return {"success": True, "price": price, "closed_volume": close_volume}

            if result and result.retcode == 10030:
                for alt_fill in [mt5.ORDER_FILLING_FOK, mt5.ORDER_FILLING_RETURN, mt5.ORDER_FILLING_IOC]:
                    if alt_fill != filling:
                        request["type_filling"] = alt_fill
                        retry_res = mt5.order_send(request)
                        if retry_res and retry_res.retcode == mt5.TRADE_RETCODE_DONE:
                            return {"success": True, "price": price, "closed_volume": close_volume}

            error = mt5.last_error() if result is None else _retcode_message(result.retcode)
            return {"success": False, "error": str(error)}
    return await asyncio.to_thread(_sync)


async def modify_sl_tp(account_id: str, position_id: str, stop_loss: float = None, take_profit: float = None) -> dict:
    def _sync():
        with _mt5_lock:
            mt5 = _ensure_mt5()
            position = mt5.positions_get(ticket=int(position_id))
            if not position or len(position) == 0:
                return {"success": False, "error": "Position not found"}
            pos = position[0]

            request = {
                "action": mt5.TRADE_ACTION_SLTP,
                "symbol": pos.symbol,
                "position": pos.ticket,
                "sl": float(stop_loss) if stop_loss is not None else pos.sl,
                "tp": float(take_profit) if take_profit is not None else pos.tp,
            }

            result = mt5.order_send(request)
            if result and result.retcode == mt5.TRADE_RETCODE_DONE:
                return {"success": True, "ticket": pos.ticket, "new_sl": stop_loss, "new_tp": take_profit}
            error = mt5.last_error() if result is None else _retcode_message(result.retcode)
            return {"success": False, "retcode": int(result.retcode) if result else None, "error": str(error)}
    return await asyncio.to_thread(_sync)


async def disconnect(account_id: str):
    def _sync():
        global _initialized
        with _mt5_lock:
            if _initialized and _mt5_mod:
                _mt5_mod.shutdown()
                _initialized = False
    await asyncio.to_thread(_sync)


async def get_history_deal_profit(ticket: int) -> float:
    def _sync():
        with _mt5_lock:
            mt5 = _ensure_mt5()
            deals = mt5.history_deals_get(position=ticket)
            if not deals:
                return 0.0
            return float(sum(d.profit for d in deals))
    return await asyncio.to_thread(_sync)


async def get_history_deal_reason(position_ticket: int) -> int:
    details = await get_history_deal_close_details(position_ticket)
    return int(details["reason"]) if details else -1


async def get_history_deal_close_details(position_ticket: int) -> Optional[dict]:
    def _sync():
        with _mt5_lock:
            mt5 = _ensure_mt5()
            deals = mt5.history_deals_get(position=int(position_ticket))
            if not deals:
                return None
            out_entries = (
                mt5.DEAL_ENTRY_OUT,
                getattr(mt5, "DEAL_ENTRY_OUT_BY", 3),
                getattr(mt5, "DEAL_ENTRY_INOUT", 2),
            )
            closing_deal = None
            for d in reversed(deals):
                if getattr(d, "entry", None) in out_entries:
                    closing_deal = d
                    break
            if closing_deal is None:
                return None
            net_profit = sum(
                float(getattr(d, "profit", 0.0) or 0.0)
                + float(getattr(d, "swap", 0.0) or 0.0)
                + float(getattr(d, "commission", 0.0) or 0.0)
                + float(getattr(d, "fee", 0.0) or 0.0)
                for d in deals
            )
            return {
                "reason": int(getattr(closing_deal, "reason", -1)),
                "close_price": float(getattr(closing_deal, "price", 0.0) or 0.0),
                "profit": round(net_profit, 2),
                "deal_ticket": int(getattr(closing_deal, "ticket", 0) or 0),
            }
    return await asyncio.to_thread(_sync)


async def place_pending_order(
    account_id: str,
    pair: str,
    order_type: str,
    volume: float,
    price: float,
    stop_loss: float = 0.0,
    take_profit: float = 0.0,
    magic: int = 26110401,
    comment: str = "PIPSTEP",
    deviation: int = 10,
) -> dict:
    def _sync():
        with _mt5_lock:
            mt5 = _ensure_mt5()

            t_info = mt5.terminal_info()
            if t_info:
                if not t_info.trade_allowed:
                    return {
                        "success": False,
                        "retcode": 10027,
                        "error": "Algo Trading is disabled in your MetaTrader 5 terminal. Press Ctrl+E or click 'Algo Trading' in MT5.",
                    }
                if t_info.tradeapi_disabled:
                    return {
                        "success": False,
                        "retcode": 10027,
                        "error": "External Python API trading is disabled in MetaTrader 5.",
                    }

            a_info = mt5.account_info()
            if a_info and (not a_info.trade_allowed or not a_info.trade_expert):
                return {
                    "success": False,
                    "retcode": 10017,
                    "error": "Broker has disabled trading/EA trading on this account.",
                }

            symbol = _ensure_symbol_visible(pair)
            symbol_info = mt5.symbol_info(symbol)
            if not symbol_info:
                return {"success": False, "error": f"Symbol {pair} not found"}

            if symbol_info.trade_mode != mt5.SYMBOL_TRADE_MODE_FULL:
                return {"success": False, "retcode": 10018, "error": f"Symbol trading not enabled for {symbol}"}

            ot_str = order_type.upper().replace(" ", "_")
            if ot_str in ("BUY_STOP", "BUYSTOP"):
                mt5_type = mt5.ORDER_TYPE_BUY_STOP
            elif ot_str in ("SELL_STOP", "SELLSTOP"):
                mt5_type = mt5.ORDER_TYPE_SELL_STOP
            elif ot_str in ("BUY_LIMIT", "BUYLIMIT"):
                mt5_type = mt5.ORDER_TYPE_BUY_LIMIT
            elif ot_str in ("SELL_LIMIT", "SELLLIMIT"):
                mt5_type = mt5.ORDER_TYPE_SELL_LIMIT
            else:
                return {"success": False, "error": f"Unsupported pending order type: {order_type}"}

            filling = _select_filling_mode(mt5, symbol_info)
            request = {
                "action": mt5.TRADE_ACTION_PENDING,
                "symbol": symbol,
                "volume": float(volume),
                "type": mt5_type,
                "price": float(price),
                "sl": float(stop_loss) if stop_loss else 0.0,
                "tp": float(take_profit) if take_profit else 0.0,
                "deviation": max(1, int(deviation)),
                "magic": int(magic),
                "comment": comment[:31],
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": filling,
            }

            result = mt5.order_send(request)
            if result and result.retcode in (mt5.TRADE_RETCODE_DONE, mt5.TRADE_RETCODE_PLACED, getattr(mt5, "TRADE_RETCODE_DONE_PARTIAL", 10010)):
                return {"ticket": result.order, "success": True, "price": price, "retcode": int(result.retcode)}

            if result and result.retcode == 10030:
                for alt_fill in [mt5.ORDER_FILLING_RETURN, mt5.ORDER_FILLING_IOC, mt5.ORDER_FILLING_FOK]:
                    if alt_fill != filling:
                        request["type_filling"] = alt_fill
                        retry_res = mt5.order_send(request)
                        if retry_res and retry_res.retcode in (mt5.TRADE_RETCODE_DONE, mt5.TRADE_RETCODE_PLACED, getattr(mt5, "TRADE_RETCODE_DONE_PARTIAL", 10010)):
                            return {"ticket": retry_res.order, "success": True, "price": price, "retcode": int(retry_res.retcode)}

            error = mt5.last_error() if result is None else _retcode_message(result.retcode)
            return {
                "success": False,
                "retcode": int(result.retcode) if result else None,
                "error": str(error),
            }
    return await asyncio.to_thread(_sync)


async def delete_pending_order(ticket: int) -> dict:
    def _sync():
        with _mt5_lock:
            mt5 = _ensure_mt5()
            request = {
                "action": mt5.TRADE_ACTION_REMOVE,
                "order": int(ticket),
            }
            result = mt5.order_send(request)
            if result and result.retcode in (mt5.TRADE_RETCODE_DONE, mt5.TRADE_RETCODE_PLACED):
                return {"success": True, "ticket": int(ticket)}
            error = mt5.last_error() if result is None else _retcode_message(result.retcode)
            return {"success": False, "error": str(error)}
    return await asyncio.to_thread(_sync)


async def get_pending_orders(symbol: str = None, magic: int = None) -> list:
    def _sync():
        with _mt5_lock:
            mt5 = _ensure_mt5()
            orders = mt5.orders_get(symbol=symbol) if symbol else mt5.orders_get()
            if not orders:
                return []
            out = []
            for o in orders:
                if magic is not None and getattr(o, "magic", None) != magic:
                    continue
                ot = getattr(o, "type", None)
                type_str = (
                    "BUY_STOP" if ot == mt5.ORDER_TYPE_BUY_STOP else
                    "SELL_STOP" if ot == mt5.ORDER_TYPE_SELL_STOP else
                    "BUY_LIMIT" if ot == mt5.ORDER_TYPE_BUY_LIMIT else
                    "SELL_LIMIT" if ot == mt5.ORDER_TYPE_SELL_LIMIT else str(ot)
                )
                out.append({
                    "ticket": o.ticket,
                    "symbol": o.symbol,
                    "type": type_str,
                    "volume": o.volume_current,
                    "price_open": o.price_open,
                    "sl": o.sl,
                    "tp": o.tp,
                    "magic": o.magic,
                    "comment": getattr(o, "comment", ""),
                })
            return out
    return await asyncio.to_thread(_sync)
