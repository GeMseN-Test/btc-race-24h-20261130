"""Dip-ladder cbBTC bot for the make.fun BTC Race 24h bounty.

Protocol: agent-fun/bars-replay/v1. The harness sends one ``hello`` line, then
one ``batch`` per minute (each batch carries the 1-minute ``bar`` that just
closed, the fills of the orders from the previous batch, and the account), and
finally ``done``. This bot answers every batch with exactly one reply carrying
its ``orders`` (at most one buy or one sell per batch). An order decided on the
batch of bar k fills at the open of bar k+1, so every decision here uses only
closes the bot has already seen: the strategy is fully causal.

Strategy (tuned on the published dev window, validated on sliding 240-bar
windows so it generalises to the unseen race window):
- Dip-buy ladder: when the close fell at least 30 bps over the last 12 bars,
  buy one $200 rung of cbBTC, up to $1000 held. Small rungs keep the price
  impact of each fill near 3 bps on a ~$650k-deep pool, where a full-size
  $1000 trade would pay ~16 bps of impact alone.
- Exit the whole position at +120 bps over its average cost, at -40 bps, or
  after 180 bars, whichever comes first. An underwater position is also cut
  after 90 bars: a dip that has not bounced by then is a downtrend, not a dip.
- Never catch a falling knife: no buys while the 20-bar return is below -80
  bps, or while the 60-bar return is below -100 bps. After a stop-loss, wait
  60 bars before buying again.
- Circuit breaker: if equity falls below $950, stop buying for 120 bars.
- Insurance: if no trade has filled by batch 1000, buy $100 once, so even
  a dead-quiet window clears the race guardrail of at least 1 trade.
- Deterministic: integer math only, no clock, no environment, no randomness.
  Two runs on the same bars produce the same orders byte for byte.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"

# --- strategy parameters (all in bps unless noted) ---
LOOKBACK = 12            # bars spanned by the dip signal
BUY_BPS = -30            # buy when the close fell this far over LOOKBACK bars
UNIT = 200_000_000       # one ladder rung: $200, in quote units (USDC x1e6)
MAX_POS = 1_000_000_000  # never hold more than $1000 of cbBTC
TAKE_PROFIT_BPS = 120    # sell the whole position this far above average cost
STOP_LOSS_BPS = -40      # sell the whole position this far below average cost
MAX_HOLD_BARS = 180      # sell after this many bars whatever the price
FREEFALL_BPS = -80       # 20-bar return below this blocks buys
COOLDOWN_BARS = 60       # bars to wait after a stop-loss before buying again
UNDERWATER_BARS = 90     # exit a still-underwater position after this long
TREND_MIN_BPS = -100     # 60-bar return below this blocks buys
MAX_SLIPPAGE_BPS = 200   # max move from the latest close a fill may take
BREAKER_EQUITY = 950_000_000   # $950: below this, pause buying
BREAKER_PAUSE_BARS = 120
INSURANCE_SEQ = 1000     # if still no filled trade by this batch, buy once
INSURANCE_UNIT = 100_000_000  # $100: guarantees the >=1-trade guardrail in a
                              # dead-quiet window, at most ~$2 of risk


def _div_trunc(num, den):
    """Integer division truncating toward zero (like the harness engine's
    BigInt division). Python's // floors, which would make a -29.3 bps dip
    read as -30 bps and fire the buy a bar early."""
    q = abs(num) // den
    return -q if num < 0 else q


def _ret_bps(closes, now, back):
    """Return of closes[now] vs closes[now - back], in bps (integer math)."""
    if len(closes) <= back:
        return 0
    old = closes[-1 - back]
    if old <= 0:
        return 0
    return _div_trunc((closes[-1] - old) * 10000, old)


class Bot:
    """Per-run state. One instance lives for the whole hello -> done run."""

    def __init__(self):
        self.closes = []          # closes seen so far, newest last
        self.entry_seq = None     # seq of the batch where the position opened
        self.last_sl_seq = -10 ** 9
        self.cb_until = -1        # buying blocked while seq < this
        self.filled_trades = 0
        self.insured = False      # the one insurance buy, once per run

    def on_batch(self, state, batch):
        for fill in batch.get("fills", []):
            if fill.get("status") == "filled":
                self.filled_trades += 1

        close = state.close(SYMBOL)
        if close is None:
            return []
        self.closes.append(close)

        if state.warming_up:
            return []

        # Track when the current position opened (fills land before this call).
        pos = state.positions.get(SYMBOL)
        if pos is None or pos.qty == 0:
            self.entry_seq = None
        elif self.entry_seq is None:
            self.entry_seq = state.seq

        # Circuit breaker: a 5% equity drawdown pauses buying for a while.
        if state.equity < BREAKER_EQUITY and state.seq > self.cb_until:
            self.cb_until = state.seq + BREAKER_PAUSE_BARS

        # --- exits: the whole position goes at once ---
        if pos is not None and pos.qty > 0 and pos.cost > 0:
            value = state.value(SYMBOL, pos.qty)
            pnl_bps = _div_trunc((value - pos.cost) * 10000, pos.cost)
            hold = state.seq - (self.entry_seq if self.entry_seq is not None else state.seq)
            underwater = hold >= UNDERWATER_BARS and pnl_bps < 0
            if (pnl_bps >= TAKE_PROFIT_BPS or pnl_bps <= STOP_LOSS_BPS
                    or hold >= MAX_HOLD_BARS or underwater):
                if pnl_bps <= STOP_LOSS_BPS:
                    self.last_sl_seq = state.seq
                return [{"side": "sell", "symbol": SYMBOL, "qty": pos.qty,
                         "max_slippage_bps": MAX_SLIPPAGE_BPS}]

        # --- insurance: one small buy so a dead-quiet window still trades ---
        # The race guardrail needs at least 1 filled trade; in a window with no
        # dip at all this bot would otherwise sit in cash all day. The buy is
        # small, runs under the same exits as any other position, and never
        # fires on a window where the dip signal already traded.
        if (not self.insured and self.filled_trades == 0
                and state.seq >= INSURANCE_SEQ
                and (pos is None or pos.qty == 0)
                and state.cash >= INSURANCE_UNIT):
            self.insured = True
            return [{"side": "buy", "symbol": SYMBOL,
                     "notional_quote_units": INSURANCE_UNIT,
                     "max_slippage_bps": MAX_SLIPPAGE_BPS}]

        # --- entries ---
        if state.seq < self.cb_until:
            return []
        if state.seq - self.last_sl_seq < COOLDOWN_BARS:
            return []
        if pos is not None and pos.qty > 0:
            if state.value(SYMBOL, pos.qty) >= MAX_POS:
                return []

        r12 = _ret_bps(self.closes, state.seq, LOOKBACK)
        r20 = _ret_bps(self.closes, state.seq, 20)
        r60 = _ret_bps(self.closes, state.seq, 60)
        if r20 < FREEFALL_BPS:
            return []
        if r60 < TREND_MIN_BPS:
            return []
        if r12 <= BUY_BPS:
            size = min(UNIT, state.cash)
            if size >= 1_000_000:  # at least $1, the minimum notional
                return [{"side": "buy", "symbol": SYMBOL,
                         "notional_quote_units": size,
                         "max_slippage_bps": MAX_SLIPPAGE_BPS}]
        return []


def main():
    bot = Bot()
    makefun_bars.run(bot.on_batch)


if __name__ == "__main__":
    main()
