"""Conservative hourly rotation bot. Cash is the default position;
it only rents a symbol after an oversold washout starts to flatten,
and hands it back on strength, a stop, or a time limit."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

PARAMS = {
    "fast": 8,
    "slow": 12,
    "buy_rsi": 35.0,
    "sell_rsi": 75.0,
    "weight": 0.20,
    "stop": 0.02,
    "take": 0.06,
    "cooldown": 6,
    "max_positions": 4,
    "max_hold": 48,
    # never let one reply spend more than this share of remaining cash
    "cash_share": 0.9,
    "min_spend_units": 50_000_000,
}

closes_by_symbol = {}
opened_at = {}
opened_price = {}
closed_at = {}


def relative_strength(closes, period=14):
    if len(closes) <= period:
        return 50.0
    up = down = 0.0
    for prev, cur in zip(closes[-period - 1:-1], closes[-period:]):
        delta = cur - prev
        up += delta if delta > 0 else 0.0
        down += -delta if delta < 0 else 0.0
    return 100.0 if down == 0 else 100.0 - 100.0 / (1.0 + up / down)


def average(values):
    return sum(values) / len(values)


def decide(state, batch):
    seq = batch["seq"]
    for bar in batch["bars"]:
        closes_by_symbol.setdefault(bar["symbol"], []).append(int(bar["c"]))
    if state.warming_up:
        return []
    orders = []
    for symbol in sorted(state.positions):
        closes = closes_by_symbol.get(symbol, [])
        if not closes:
            continue
        change = closes[-1] / opened_price.get(symbol, closes[-1]) - 1.0
        expired = seq - opened_at.get(symbol, seq) >= PARAMS["max_hold"]
        if (change <= -PARAMS["stop"] or change >= PARAMS["take"]
                or relative_strength(closes) >= PARAMS["sell_rsi"] or expired):
            orders.append({
                "side": "sell",
                "symbol": symbol,
                "qty": state.positions[symbol].qty,
                "max_slippage_bps": 200,
            })
            closed_at[symbol] = seq
    room = PARAMS["max_positions"] - (len(state.positions) - len(orders))
    for symbol in sorted(closes_by_symbol):
        if room <= 0:
            break
        closes = closes_by_symbol[symbol]
        if symbol in state.positions or len(closes) < PARAMS["slow"] + 2:
            continue
        if seq - closed_at.get(symbol, -999) < PARAMS["cooldown"]:
            continue
        flattening = average(closes[-PARAMS["fast"]:]) > \
            average(closes[-PARAMS["slow"]:]) * 0.995
        not_crashing = closes[-1] / closes[-7] - 1.0 > -0.02
        if relative_strength(closes) < PARAMS["buy_rsi"] and flattening and not_crashing:
            spend = int(min(state.cash * PARAMS["cash_share"],
                            state.equity * PARAMS["weight"],
                            state.weight_room(symbol)))
            if spend > PARAMS["min_spend_units"]:
                orders.append({
                    "side": "buy",
                    "symbol": symbol,
                    "notional_quote_units": spend,
                    "max_slippage_bps": 200,
                })
                opened_at[symbol] = seq
                opened_price[symbol] = closes[-1]
                room -= 1
    return orders


if __name__ == "__main__":
    makefun_bars.run(decide)
