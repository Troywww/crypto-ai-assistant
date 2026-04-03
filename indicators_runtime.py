"""Minimal indicator computation for candle history."""

from __future__ import annotations

import math
from statistics import mean, pstdev


def _safe_float(value: object) -> float:
    return float(value)


def _sma(values: list[float], period: int) -> float | None:
    if len(values) < period:
        return None
    return sum(values[-period:]) / period


def _ema_series(values: list[float], period: int) -> list[float]:
    if not values:
        return []
    multiplier = 2 / (period + 1)
    result: list[float] = [values[0]]
    for price in values[1:]:
        result.append((price - result[-1]) * multiplier + result[-1])
    return result


def _rsi(values: list[float], period: int = 14) -> float | None:
    if len(values) <= period:
        return None
    gains: list[float] = []
    losses: list[float] = []
    for prev, curr in zip(values[:-1], values[1:]):
        delta = curr - prev
        gains.append(max(delta, 0.0))
        losses.append(abs(min(delta, 0.0)))
    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def _bollinger(values: list[float], period: int = 20, width: float = 2.0) -> tuple[float, float, float] | None:
    if len(values) < period:
        return None
    window = values[-period:]
    middle = mean(window)
    std = pstdev(window)
    return (middle + width * std, middle, middle - width * std)


def compute_indicator_snapshots(candles: list[dict[str, object]]) -> list[dict[str, object]]:
    closes: list[float] = []
    volumes: list[float] = []
    indicator_rows: list[dict[str, object]] = []

    for candle in candles:
        open_price = _safe_float(candle["open_price"])
        high_price = _safe_float(candle["high_price"])
        low_price = _safe_float(candle["low_price"])
        close_price = _safe_float(candle["close_price"])
        volume = _safe_float(candle["volume"])

        closes.append(close_price)
        volumes.append(volume)

        ma_5 = _sma(closes, 5)
        ma_10 = _sma(closes, 10)
        ma_20 = _sma(closes, 20)
        ma_60 = _sma(closes, 60)

        ema_12_series = _ema_series(closes, 12)
        ema_26_series = _ema_series(closes, 26)
        ema_12 = ema_12_series[-1] if ema_12_series else None
        ema_26 = ema_26_series[-1] if ema_26_series else None

        macd_dif = None
        macd_dea = None
        macd_hist = None
        macd_signal = None
        if ema_12 is not None and ema_26 is not None:
            dif_series = [a - b for a, b in zip(ema_12_series, ema_26_series)]
            dea_series = _ema_series(dif_series, 9)
            macd_dif = dif_series[-1]
            macd_dea = dea_series[-1]
            macd_hist = macd_dif - macd_dea
            macd_signal = "golden_cross" if macd_hist >= 0 else "dead_cross"

        rsi_14 = _rsi(closes, 14)
        if rsi_14 is None:
            rsi_state = None
        elif rsi_14 >= 70:
            rsi_state = "overbought"
        elif rsi_14 <= 30:
            rsi_state = "oversold"
        else:
            rsi_state = "neutral"

        boll = _bollinger(closes, 20)
        boll_upper = boll_middle = boll_lower = None
        boll_position = None
        if boll is not None:
            boll_upper, boll_middle, boll_lower = boll
            if close_price > boll_upper:
                boll_position = "above_upper"
            elif close_price < boll_lower:
                boll_position = "below_lower"
            elif close_price >= boll_middle:
                boll_position = "upper_half"
            else:
                boll_position = "lower_half"

        change_pct = None
        if open_price != 0:
            change_pct = ((close_price - open_price) / open_price) * 100

        amplitude_pct = None
        if open_price != 0:
            amplitude_pct = ((high_price - low_price) / open_price) * 100

        volume_ratio = None
        avg_volume_20 = _sma(volumes, 20)
        if avg_volume_20 and avg_volume_20 != 0:
            volume_ratio = volume / avg_volume_20

        trend_bias = "neutral"
        if ma_20 is not None:
            if close_price > ma_20:
                trend_bias = "bullish"
            elif close_price < ma_20:
                trend_bias = "bearish"

        warmup_ready = 1 if len(closes) >= 60 else 0

        indicator_rows.append(
            {
                "candle_id": int(candle["id"]),
                "change_pct": change_pct,
                "amplitude_pct": amplitude_pct,
                "volume_ratio": volume_ratio,
                "ma_5": ma_5,
                "ma_10": ma_10,
                "ma_20": ma_20,
                "ma_60": ma_60,
                "ema_12": ema_12,
                "ema_26": ema_26,
                "macd_dif": macd_dif,
                "macd_dea": macd_dea,
                "macd_hist": macd_hist,
                "macd_signal": macd_signal,
                "rsi_14": rsi_14,
                "rsi_state": rsi_state,
                "boll_upper": boll_upper,
                "boll_middle": boll_middle,
                "boll_lower": boll_lower,
                "boll_position": boll_position,
                "trend_bias": trend_bias,
                "warmup_ready": warmup_ready,
            }
        )

    return indicator_rows
