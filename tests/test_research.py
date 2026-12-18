import json, os, sys, tempfile, unittest
from datetime import datetime, timezone
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import research, sim
from test_core import bars

CFG = {"gemini_models": ["m"], "feeds": {}}
AI = {"stance": "偏多", "stance_reason": "r", "summary": "s", "plain": "p", "levels": {"support": 100, "resistance": 9999},
      "scenarios": [{"name": "樂觀", "prob": 3, "price_low": 140, "price_high": 120}, {"name": "悲觀", "prob": 1, "price_low": 90, "price_high": 100}],
      "forecast": {"next_day": {"direction": "漲", "low": 100, "high": 200, "confidence": "超高"}, "week": {"direction": "亂", "low": 1, "high": 2}},
      "risks": ["a"], "catalysts": []}


class Research(unittest.TestCase):
    def setUp(self):
        self.cwd = os.getcwd()
        os.chdir(tempfile.mkdtemp())
        self.all = bars(130)
        self.pending = {"bars": self.all[:120]}
        research.resolve = lambda text: ("US", "TST", "測試股") if text != "沒有這檔" else None
        research.main.get_history = lambda sym, period="2y": self.pending["bars"]
        research.fundamentals = lambda sym: {"本益比": 20}
        research.related_news = lambda cfg, name, sym: []
        research.call_ai = lambda cfg, key, prompt: (AI, "m")
        os.environ["GEMINI_API_KEY"] = "k"

    def tearDown(self):
        os.chdir(self.cwd)

    def test_clean_sanitizes_ai_output(self):
        c = research.clean(AI, 130.0)
        self.assertNotIn("resistance", c["levels"])          # 離譜價位被丟掉
        self.assertEqual(c["scenarios"][0]["low"], 120)      # 上下緣顛倒會對調
        self.assertAlmostEqual(sum(s["prob"] for s in c["scenarios"]), 1.0, places=1)
        self.assertEqual(c["forecast"]["next_day"]["confidence"], "低")
        self.assertNotIn("week", c["forecast"])              # 方向不是漲跌就不收

    def test_analyze_does_not_touch_account_and_scores_later(self):
        now = datetime(2026, 5, 8, 23, tzinfo=timezone.utc)
        data = {"items": {}}
        st = research.analyze("TST", CFG, data, now)
        self.assertTrue(st["ok"], st)
        item = data["items"]["TST"]
        self.assertEqual(item["reports"][0]["base_date"], self.all[119]["date"])
        self.assertFalse(os.path.exists("data.json"))
        self.pending["bars"] = self.all
        research.score(item, sim.complete_bars("US", self.all, datetime(2026, 5, 30, tzinfo=timezone.utc)))
        r = item["reports"][0]["forecast"]["next_day"]["result"]
        self.assertIn("chg", r)
        self.assertIsNotNone(research.stats({"items": data["items"]}).get("next_day"))

    def test_failures_are_reported_not_raised(self):
        now = datetime(2026, 5, 8, 23, tzinfo=timezone.utc)
        data = {"items": {}}
        self.assertFalse(research.analyze("沒有這檔", CFG, data, now)["ok"])
        os.environ["GEMINI_API_KEY"] = ""
        self.assertIn("GEMINI_API_KEY", research.analyze("TST", CFG, data, now)["message"])
        os.environ["GEMINI_API_KEY"] = "k"
        self.pending["bars"] = self.all[:30]
        self.assertFalse(research.analyze("TST", CFG, data, now)["ok"])
        self.assertEqual(data["items"], {})

    def test_daily_limit(self):
        now = datetime(2026, 5, 8, 23, tzinfo=timezone.utc)
        data = {"items": {}}
        cfg = dict(CFG, research_max_per_day=1)
        self.assertTrue(research.analyze("TST", cfg, data, now)["ok"])
        self.assertIn("上限", research.analyze("TST", cfg, data, now)["message"])


if __name__ == "__main__":
    unittest.main()
