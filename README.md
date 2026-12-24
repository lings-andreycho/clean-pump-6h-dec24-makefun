# clean-pump-6h-dec24-makefun

[![make.fun · u-luna-dev-clean-pump-fun-6h-paper-trading-02211280](https://make.fun/badge/u-luna-dev-clean-pump-fun-6h-paper-trading-02211280.svg)](https://make.fun/bounty/u-luna-dev-clean-pump-fun-6h-paper-trading-02211280?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-clean-pump-fun-6h-paper-trading-02211280) [![rank](https://make.fun/badge/u-luna-dev-clean-pump-fun-6h-paper-trading-02211280/lings-andreycho/clean-pump-6h-dec24-makefun/rank.svg)](https://make.fun/bounty/u-luna-dev-clean-pump-fun-6h-paper-trading-02211280/leaderboard) [![reward](https://make.fun/badge/u-luna-dev-clean-pump-fun-6h-paper-trading-02211280/lings-andreycho/clean-pump-6h-dec24-makefun/reward.svg)](https://make.fun/bounty/u-luna-dev-clean-pump-fun-6h-paper-trading-02211280)

Entry for the make.fun bounty [Clean Pump.fun 6H Paper Trading Benchmark (Dec 24)](https://make.fun/bounty/u-luna-dev-clean-pump-fun-6h-paper-trading-02211280).

## Strategy

Deterministic paper-trading bot for the official 6-hour Pump.fun replay (`pumpfun-replay`, ranked by `net_pnl`), tuned stricter and smaller than a momentum sprint: at least 3 SOL real reserve, at least 7 distinct buyers, buy volume at least 2x sell volume, and a price 1.40x-3.0x its first mark, preferring the middle of that band. Clips are 0.25 SOL, at most 6 positions, one shot per mint. Exits: take-profit at 1.45x, stop-loss at 0.82x, trailing exit 14% below the peak, a 4000-slot time stop, curve completion, or demand drying up while underwater.

Both field naming generations are accepted (`*_sol_reserves`/`sol_amount` and `*_quote_reserves`/`quote_amount`).

## Run

```bash
python3 main.py
```

Reads the replay protocol as JSON lines on stdin (`hello`, `batch`, `done`) and writes `reply` JSON lines with orders on stdout. Stdlib only, no network, no randomness.

## License

MIT
