# SPDX-License-Identifier: MIT
"""Clean Pump.fun 6H paper bot: stricter, smaller, quicker to leave.

Only coins with deep real reserves, broad distinct-buyer demand, and a
confirmed but not exhausted rise qualify. Clips are smaller than a
momentum sprint bot would use, the stop is tighter, and the trailing
exit keeps most of a move instead of hoping for a second leg. One shot
per mint, deterministic, stdlib only, no network.
"""
import json
import sys

LAMPORTS = 1_000_000_000
CLIP_LAMPORTS = 250_000_000          # 0.25 SOL per entry
MIN_REAL_RESERVE = 3 * LAMPORTS
MIN_BUYERS = 7
MIN_RISE = 1.40
MAX_RISE = 3.0
BUY_SELL_RATIO = 2.0
TAKE_PROFIT = 1.45
STOP_LOSS = 0.82
TRAIL = 0.86                         # exit 14% below the peak
MAX_HOLD_SLOTS = 4000
MAX_AGE_SLOTS = 15000
MAX_POSITIONS = 6
SLIPPAGE_BPS = 600
MIN_CLIP_LAMPORTS = 40_000_000


def as_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class Coin:
    __slots__ = ("first_price", "price", "real_sol", "buy_vol", "sell_vol",
                 "buyers", "born_slot", "complete")

    def __init__(self, slot):
        self.first_price = None
        self.price = None
        self.real_sol = 0
        self.buy_vol = 0
        self.sell_vol = 0
        self.buyers = set()
        self.born_slot = slot
        self.complete = False

    def update(self, event):
        # Accept both field generations: *_sol_reserves / sol_amount on
        # raw events and *_quote_reserves / quote_amount on marks.
        vsol = as_int(event.get("virtual_sol_reserves")
                      or event.get("virtual_quote_reserves"))
        vtok = as_int(event.get("virtual_token_reserves"))
        if vsol > 0 and vtok > 0:
            self.price = vsol / vtok
            if self.first_price is None:
                self.first_price = self.price
        self.real_sol = as_int(event.get("real_sol_reserves")
                               or event.get("real_quote_reserves"),
                               self.real_sol)
        if event.get("event") == "TradeEvent":
            amount = as_int(event.get("sol_amount")
                            or event.get("quote_amount"))
            if event.get("is_buy"):
                self.buy_vol += amount
                if event.get("user"):
                    self.buyers.add(event["user"])
            else:
                self.sell_vol += amount
        if event.get("event") == "CompleteEvent":
            self.complete = True


class Bot:
    def __init__(self, hello):
        caps = hello.get("caps") or {}
        self.max_positions = min(
            MAX_POSITIONS,
            as_int(caps.get("max_open_positions"), MAX_POSITIONS)
            or MAX_POSITIONS)
        self.max_orders = as_int(caps.get("max_orders_per_batch"), 4) or 4
        self.reserve_bps = as_int(
            caps.get("max_order_bps_of_real_reserve"), 10000)
        self.cash = as_int((hello.get("capital") or {}).get("lamports"),
                           10 * LAMPORTS)
        self.coins = {}
        self.positions = {}
        self.pending = set()
        self.exited = set()
        self.counter = 0

    def coin(self, mint, slot):
        found = self.coins.get(mint)
        if found is None:
            found = self.coins[mint] = Coin(slot)
        return found

    def absorb_account(self, account):
        if not isinstance(account, dict):
            return
        if "cash_lamports" in account:
            self.cash = as_int(account.get("cash_lamports"), self.cash)
        for pos in account.get("positions") or []:
            if not isinstance(pos, dict):
                continue
            mint = pos.get("mint")
            tokens = as_int(pos.get("token_amount") or pos.get("qty")
                            or pos.get("amount"))
            if mint and tokens > 0 and mint in self.positions:
                self.positions[mint]["tokens"] = tokens

    def absorb_fills(self, fills):
        for fill in fills or []:
            if not isinstance(fill, dict):
                continue
            mint = fill.get("mint")
            if not mint:
                continue
            self.pending.discard(mint)
            tokens = as_int(fill.get("token_amount") or fill.get("qty")
                            or fill.get("amount"))
            if fill.get("side") == "buy" and tokens > 0 \
                    and mint in self.positions:
                self.positions[mint]["tokens"] = tokens
            if fill.get("side") == "sell" \
                    and fill.get("status") == "filled":
                self.positions.pop(mint, None)

    def _why_leave(self, coin, pos, slot):
        """Name the first exit trigger that fires, or None to stay in.

        Order matters only for readability: every trigger below ends the
        trade outright, so a completed curve, exhausted demand, the
        profit target, the stop, the trailing give-back and the time
        limit are all treated as equally final.
        """
        if coin.complete:
            return "curve-complete"
        gain = coin.price / pos["entry_price"]
        if coin.sell_vol > coin.buy_vol and gain < 1.0:
            # Sellers taking over while we are underwater means the
            # demand that justified entry has already left; waiting
            # for the wider stop only donates the difference.
            return "demand-gone"
        if gain >= TAKE_PROFIT:
            return "take-profit"
        if gain <= STOP_LOSS:
            return "stop-loss"
        if coin.price <= pos["peak"] * TRAIL:
            return "trailing-exit"
        if slot - pos["slot"] > MAX_HOLD_SLOTS:
            return "time-stop"
        return None

    def exits(self, slot):
        orders = []
        for mint in list(self.positions):
            pos = self.positions[mint]
            coin = self.coins.get(mint)
            if coin is None or coin.price is None or not pos.get("tokens"):
                continue
            if coin.price > pos["peak"]:
                pos["peak"] = coin.price
            if self._why_leave(coin, pos, slot) is None:
                continue
            self.counter += 1
            orders.append({
                "side": "sell",
                "client_id": f"s{self.counter}",
                "mint": mint,
                "token_amount": str(pos["tokens"]),
                "max_slippage_bps": SLIPPAGE_BPS,
            })
            # One shot per mint: a coin we have left is never re-entered,
            # however attractive a later dip might look.
            del self.positions[mint]
            self.exited.add(mint)
        return orders

    @staticmethod
    def _entry_score(rise):
        """Rank qualifying coins by how centred their rise is.

        A coin that has only just crossed the minimum rise is still
        unproven, while one near the maximum has little headroom left
        before the take-profit. Scoring by closeness to a doubling
        puts the proven-but-not-exhausted middle of the band first;
        the mint tiebreak in the caller keeps the order deterministic
        when two coins score alike.
        """
        return -abs(rise - 2.0)

    def entries(self, slot, budget):
        orders = []
        ranked = []
        for mint, coin in self.coins.items():
            if mint in self.positions or mint in self.pending \
                    or mint in self.exited or coin.complete:
                continue
            if coin.price is None or coin.first_price is None:
                continue
            if coin.real_sol < MIN_REAL_RESERVE \
                    or len(coin.buyers) < MIN_BUYERS:
                continue
            if coin.buy_vol < BUY_SELL_RATIO * max(1, coin.sell_vol):
                continue
            rise = coin.price / coin.first_price
            if rise < MIN_RISE or rise > MAX_RISE \
                    or slot - coin.born_slot > MAX_AGE_SLOTS:
                continue
            ranked.append((self._entry_score(rise), mint))
        ranked.sort(reverse=True)
        for _score, mint in ranked:
            if len(orders) >= budget:
                break
            if len(self.positions) + len(self.pending) \
                    >= self.max_positions:
                break
            coin = self.coins[mint]
            cap = coin.real_sol * self.reserve_bps // 10000 \
                if self.reserve_bps else CLIP_LAMPORTS
            amount = min(CLIP_LAMPORTS, cap, self.cash // 5)
            if amount < MIN_CLIP_LAMPORTS:
                continue
            self.counter += 1
            orders.append({
                "side": "buy",
                "client_id": f"b{self.counter}",
                "mint": mint,
                "quote_lamports": str(amount),
                "max_slippage_bps": SLIPPAGE_BPS,
            })
            self.pending.add(mint)
            self.positions[mint] = {
                "entry_price": coin.price,
                "peak": coin.price,
                "slot": slot,
                "tokens": int(amount / coin.price) if coin.price else 0,
            }
            self.cash -= amount
        return orders

    def on_batch(self, batch):
        slot = as_int(batch.get("slot"))
        for event in batch.get("events") or []:
            if isinstance(event, dict) and event.get("mint"):
                self.coin(event["mint"], slot).update(event)
        for mark in batch.get("marks") or []:
            if isinstance(mark, dict) and mark.get("mint"):
                self.coin(mark["mint"], slot).update(mark)
        self.absorb_fills(batch.get("fills"))
        self.absorb_account(batch.get("account"))
        orders = self.exits(slot)
        if len(orders) < self.max_orders:
            orders += self.entries(slot, self.max_orders - len(orders))
        return orders[:self.max_orders]


def main():
    bot = None
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        kind = msg.get("type")
        if kind == "hello":
            bot = Bot(msg)
        elif kind == "batch":
            if bot is None:
                bot = Bot({})
            try:
                orders = bot.on_batch(msg)
            except Exception:
                orders = []
            out.write(json.dumps(
                {"type": "reply", "seq": msg.get("seq", 0),
                 "orders": orders}) + "\n")
            out.flush()
        elif kind == "done":
            break


if __name__ == "__main__":
    main()
