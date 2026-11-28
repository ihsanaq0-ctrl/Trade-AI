"""
Bot 6: Nyao Scalper Bot (Trade Management & Risk Framework)
Uses non-blocking asyncio.to_thread calls / metaapi_service wrapper so MT5 I/O
never blocks the FastAPI event loop.
"""

import asyncio
import logging
from typing import Tuple, Optional, Dict
import MetaTrader5 as mt5
from app.services import metaapi_service as mt5_svc
from .base import BaseStrategy, Signal

logger = logging.getLogger(__name__)


class NyaoScalperBot(BaseStrategy):
    name = "nyao_scalper"
    description = "Nyao Scalper (Trade Mgmt & Position Health)"
    timeframe = "M1"

    def __init__(self, magic_number: int = 6926268, **kwargs):
        super().__init__()
        self.magic_number = magic_number
        # Format: { ticket_id: {"level": 0, "initial_score": 8.5} }
        self.position_state: Dict[int, Dict] = {}

    def _normalize_volume_sync(self, symbol: str, volume: float) -> float:
        with mt5_svc._mt5_lock:
            info = mt5.symbol_info(symbol)
            if info is None:
                logger.error(f"Symbol info not found for {symbol}")
                return 0.01
            min_vol = info.volume_min
            max_vol = info.volume_max
            step = info.volume_step or 0.01
            normalized = round(volume / step) * step
            normalized = max(min_vol, min(normalized, max_vol))
            return round(normalized, 2)

    async def _execute_close(self, position, volume_to_close: float, reason: str) -> bool:
        """Close full or partial position asynchronously through the locked MT5 service wrapper."""
        if isinstance(position, dict):
            ticket = position["ticket"]
            cur_vol = float(position["volume"])
        else:
            ticket = position.ticket
            cur_vol = float(position.volume)

        if cur_vol <= 0:
            return False

        close_pct = min(1.0, max(0.01, float(volume_to_close) / cur_vol))
        if close_pct >= 0.99:
            res = await mt5_svc.close_position("", str(ticket))
        else:
            res = await mt5_svc.partial_close_position(
                "",
                str(ticket),
                close_pct,
                comment=f"Nyao {reason}",
                magic=self.magic_number,
            )
        if res.get("success"):
            logger.info(f"[{ticket}] {reason} successful.")
            return True
        logger.error(f"Close failed for {ticket}: {res.get('error', 'unknown')}")
        return False

    async def manage_partial_closes(self, position, current_signal_score: float, initial_signal_score: float) -> None:
        if initial_signal_score <= 0:
            return

        ticket = position["ticket"] if isinstance(position, dict) else position.ticket
        current_vol = float(position["volume"] if isinstance(position, dict) else position.volume)

        if ticket not in self.position_state:
            self.position_state[ticket] = {"level": 0, "initial_score": initial_signal_score}

        state = self.position_state[ticket]
        if state["level"] == 3:
            return

        signal_ratio = current_signal_score / initial_signal_score

        if signal_ratio <= 0.75 and state["level"] == 0:
            if await self._execute_close(position, current_vol * 0.25, "L1 Partial Close"):
                state["level"] = 1
        elif signal_ratio <= 0.50 and state["level"] == 1:
            if await self._execute_close(position, current_vol * 0.50, "L2 Partial Close"):
                state["level"] = 2
        elif signal_ratio <= 0.25 and state["level"] == 2:
            if await self._execute_close(position, current_vol, "L3 Full Exit"):
                state["level"] = 3

    async def evaluate_position_health(self, position, current_atr: float, current_rsi: float, ema_fast: float, ema_slow: float) -> float:
        is_dict = isinstance(position, dict)
        symbol = position["symbol"] if is_dict else position.symbol
        ticket = position["ticket"] if is_dict else position.ticket
        entry_price = float(position["open_price"] if is_dict else position.price_open)
        cur_vol = float(position["volume"] if is_dict else position.volume)
        is_buy = (position.get("type", "BUY").upper() == "BUY") if is_dict else (position.type == mt5.POSITION_TYPE_BUY)

        def _get_tick_price():
            with mt5_svc._mt5_lock:
                mt5_svc._ensure_mt5()
                tick = mt5.symbol_info_tick(symbol)
                if not tick:
                    return None
                return float(tick.bid if is_buy else tick.ask)

        current_price = await asyncio.to_thread(_get_tick_price)
        if current_price is None or current_atr <= 0:
            return 1.0

        score = 0.0
        if (ema_fast > ema_slow) if is_buy else (ema_fast < ema_slow):
            score += 0.4

        if (is_buy and 40.0 <= current_rsi <= 70.0) or (not is_buy and 30.0 <= current_rsi <= 60.0):
            score += 0.3

        adverse_move = (entry_price - current_price) if is_buy else (current_price - entry_price)
        adverse_atr_ratio = adverse_move / current_atr
        if adverse_atr_ratio <= 0:
            score += 0.3
        elif adverse_atr_ratio <= 1.5:
            score += 0.3 * (1.0 - (adverse_atr_ratio / 1.5))

        score = max(0.0, min(1.0, score))

        if score < 0.40:
            logger.warning(f"[{ticket}] Health decayed to {score:.2f}. Executing Virtual SL (Full Close).")
            await self._execute_close(position, cur_vol, "Virtual SL (Health Decay)")
            if ticket in self.position_state:
                self.position_state[ticket]["level"] = 3

        return score

    async def check_virtual_sl_reentry(self, closed_position, current_signal_score: float, initial_signal_score: float) -> Tuple[bool, Optional[dict]]:
        if initial_signal_score <= 0:
            return False, None

        reentry_threshold = initial_signal_score * 0.75
        if current_signal_score < reentry_threshold:
            return False, None

        is_dict = isinstance(closed_position, dict)
        symbol = closed_position["symbol"] if is_dict else closed_position.symbol
        raw_vol = float(closed_position["volume"] if is_dict else closed_position.volume)
        is_buy = (closed_position.get("type", "BUY").upper() == "BUY") if is_dict else (closed_position.type == mt5.POSITION_TYPE_BUY)

        logger.info(f"Virtual SL Re-entry triggered. Current Score: {current_signal_score:.2f} >= Threshold: {reentry_threshold:.2f}")

        def _prep_reentry():
            with mt5_svc._mt5_lock:
                mt5_svc._ensure_mt5()
                tick = mt5.symbol_info_tick(symbol)
                if not tick:
                    return None
                norm_vol = self._normalize_volume_sync(symbol, raw_vol)
                return {
                    "symbol": symbol,
                    "direction": "BUY" if is_buy else "SELL",
                    "order_type": mt5.ORDER_TYPE_BUY if is_buy else mt5.ORDER_TYPE_SELL,
                    "price": float(tick.ask if is_buy else tick.bid),
                    "volume": norm_vol,
                    "signal_score": current_signal_score,
                }

        params = await asyncio.to_thread(_prep_reentry)
        return (True, params) if params else (False, None)

    def cleanup_state(self, ticket: int):
        self.position_state.pop(ticket, None)

    def generate_signal(self, df) -> Optional[dict]:
        return None

    async def analyze(self, pair: str, candles: list, config: dict) -> Optional[Signal]:
        return None
