import os, sys, unittest
from datetime import datetime, timezone
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import sim, technical, validate, review, arbitrage


def bars(n=120, start=100.0, step=0.003):
    out, p = [], start
    for i in range(n):
        p *= 1 + step * (1 if i % 3 else -0.8)
        out.append({"date": f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}", "open": p, "high": p * 1.004, "low": p * 0.996,
                    "close": p, "volume": 1e6, "dividend": 0, "split": 0})
    return out


NOW = datetime(2026, 5, 10, tzinfo=timezone.utc)


class Core(unittest.TestCase):
    def test_plan_is_sane(self):
        t = technical.analyze(bars())
        p = technical.plan(t)
        self.assertLess(p["stop"], t["close"])
        self.assertGreater(p["target"], t["close"])
        self.assertLessEqual(p["buy_low"], p["buy_high"])

    def test_fee_tw_etf_cheaper_tax(self):
        self.assertLess(sim.fee("TW", "0050.TW", "sell", 100000), sim.fee("TW", "2330.TW", "sell", 100000))
        self.assertEqual(sim.fee("TW", "2330.TW", "buy", 1000), 20)

    def _acct_with_pos(self):
        a = sim.new_account(1_000_000, "2026-01-01")
        o = {"symbol": "X", "action": "buy", "weight": 0.2, "levels": {"stop": 90, "target": 130}, "thesis": "t"}
        self.assertTrue(sim.fill(a, "TW", o, 100, "2026-02-01", 0.25, {}))
        return a

    def test_buy_respects_max_position(self):
        a = self._acct_with_pos()
        total = a["cash"] + a["positions"]["X"]["shares"] * 100
        self.assertLessEqual(a["positions"]["X"]["shares"] * 100, total * 0.25 + 1)
        self.assertEqual(a["positions"]["X"]["thesis"], "t")

    def test_stop_and_take_profit(self):
        a = self._acct_with_pos()
        a["positions"]["X"]["last"] = 89
        self.assertEqual(sim.exit_orders(a, {"X": bars()})[0]["kind"], "自動停損")
        a["positions"]["X"]["last"] = 131
        e = sim.exit_orders(a, {"X": bars()})
        self.assertEqual((e[0]["kind"], e[0]["weight"]), ("自動停利", 0.5))

    def test_us_dividend_tax(self):
        a = self._acct_with_pos()
        a["last_date"] = "2026-02-01"
        h = {"X": [dict(b, split=0) for b in bars(60)], "BM": bars(60)}
        h["X"][-1]["dividend"] = 1.0
        h["X"][-1]["date"] = h["BM"][-1]["date"] = "2026-12-30"
        shares, cash = a["positions"]["X"]["shares"], a["cash"]
        sim.advance(a, "US", h, "BM", 0.25)
        self.assertAlmostEqual(a["cash"] - cash, shares * 0.7, places=2)

    def test_validate_flags_jump_and_passes_clean(self):
        good = bars()
        self.assertEqual(validate.problems("TW", good, NOW), [])
        bad = bars()
        bad[-5]["close"] *= 3
        bad[-5]["high"] = bad[-5]["close"]
        self.assertTrue(validate.problems("TW", bad, NOW))
        clean, issues = validate.screen("TW", {"A": good, "B": bad}, NOW)
        self.assertEqual(clean["B"], [])
        self.assertEqual([i["symbol"] for i in issues], ["B"])

    def test_review_sample_warning(self):
        a = sim.new_account(1000, "2026-01-01")
        self.assertIn("樣本不足", review.report(a)["level"])

    def test_brake_and_regime(self):
        a = sim.new_account(100, "2026-01-01")
        a["equity"] = [{"date": "2026-01-02", "value": 85, "bench": 1}]
        self.assertEqual(sim.brake(a)[0], 0.0)
        down = [dict(b, close=300 - i) for i, b in enumerate(bars(100))]
        self.assertEqual(sim.regime(down)[0], "偏空")

    def test_limit_orders_blocks_chasing_and_bear_weakness(self):
        import main
        a = sim.new_account(1_000_000, "2026-01-01")
        a["equity"] = [{"date": "2026-01-02", "value": 1_000_000, "bench": 1}]
        ctx = {"reg": ("偏空", 0.4, 0.4), "brk": (1.0, ""), "events": {}, "fund": {}, "use_fund": False}
        r = {"orders": [{"symbol": "X", "action": "buy", "weight": 0.2, "levels": {"rr": 1.6}}], "rejected": []}
        main.limit_orders(a, r, {"X": bars()}, ctx)
        self.assertEqual(r["orders"], [])
        self.assertTrue(r["rejected"])

    def test_arbitrage_premium(self):
        tsm = [dict(b, close=b["close"] * 5 / 32) for b in bars(80)]   # ADR 價 = 台股價 × 5 / 匯率
        tw = bars(80)
        fx = [{"date": b["date"], "close": 32.0} for b in tw]
        r = arbitrage.adr_premium(tsm, tw, fx)
        self.assertAlmostEqual(r["premium"], 0.0, places=1)
        self.assertIsNone(arbitrage.adr_premium(tsm[:10], tw[:10], fx[:10]))

    def test_monthly_summary(self):
        a = sim.new_account(1000, "2026-01-01")
        a["equity"] = [{"date": "2026-01-02", "value": 1000, "bench": 100}, {"date": "2026-01-30", "value": 1100, "bench": 105},
                       {"date": "2026-02-27", "value": 1100, "bench": 100}]
        m = review.monthly(a)
        self.assertEqual([r["month"] for r in m], ["2026-01", "2026-02"])
        self.assertAlmostEqual(m[0]["ret"], 10.0)


if __name__ == "__main__":
    unittest.main()
