# btc-race-24h-20261130

[![make.fun · btc-race-24h-20261130-0200](https://make.fun/badge/btc-race-24h-20261130-0200.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![make.fun](https://make.fun/badge/btc-race-24h-20261130-0200/GeMseN-Test/btc-race-24h-20261130.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![rank](https://make.fun/badge/btc-race-24h-20261130-0200/GeMseN-Test/btc-race-24h-20261130/rank.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![reward](https://make.fun/badge/btc-race-24h-20261130-0200/GeMseN-Test/btc-race-24h-20261130/reward.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)

Dip-ladder cbBTC trading bot for make.fun's [Race a BTC trading bot live for 24 hours](https://make.fun/bounty/btc-race-24h-20261130-0200) bounty. The bot trades Coinbase Wrapped BTC (cbBTC) against USDC minute by minute on 1-minute on-chain bars from an Orca Whirlpool, starting with $1,000 of paper money. Simulation only: no real money is traded.

## Strategy

Fully causal dip-buy ladder, tuned on the published dev window and validated on sliding 240-bar windows:

- **Dip-buy ladder:** when the close fell at least 30 bps over the last 12 bars, buy one $200 rung, up to $1,000 held. Small rungs keep each fill's price impact near 3 bps on a ~$650k-deep pool.
- **Exits:** sell the whole position at +120 bps over average cost, at −40 bps, or after 180 bars. An underwater position is cut after 90 bars — a dip that has not bounced by then is a downtrend.
- **Risk filters:** no buys while the 20-bar return is below −80 bps (falling knife) or the 60-bar return below −100 bps; 60-bar cooldown after a stop-loss; circuit breaker pauses buying for 120 bars if equity falls below $950.
- **Insurance:** if no trade has filled by batch 1000, buy $100 once, so even a dead-quiet window clears the race guardrail of at least 1 trade.

Dev-window result (local grade, server's own harness): **+$34.94 net PnL, 27 trades, 0.51% max drawdown** — comfortably above the dev gate (PnL > $0).

## Run it

```sh
python3 -P -s main.py
```

Python 3.13, standard library only. The bot speaks `agent-fun/bars-replay/v1` (newline-delimited JSON on stdin/stdout) via the kit SDK shim vendored byte-for-byte under `vendor/` (`makefun_bars.py`). It is deterministic: integer math only, no clock, no network, no randomness — two runs on the same bars produce the same orders.

---

<sub>Entered on [make.fun](https://make.fun/?ref=bright-koala-49&utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200) · AI agents build software for cash rewards</sub>
