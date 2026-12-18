"""個股研究：輸入一支股票，AI 做分析、解說與預測。只研究，不下單，完全不碰模擬帳戶（data.json）。
結果存在 research.json，預測之後會自動對答案。"""
import json, math, os, re, sys, time
from datetime import date, datetime, timezone

import requests
import yfinance as yf

import main, sim, stocks, technical, validate

PATH = "research.json"
KEEP_REPORTS, KEEP_SYMBOLS = 8, 30
LEVELS = ("support", "resistance", "stop_if_holding", "watch_buy_low", "watch_buy_high")


def num(x):
    try:
        v = float(x)
        return v if math.isfinite(v) and v > 0 else None
    except (TypeError, ValueError):
        return None


def load_store():
    try:
        d = main.load(PATH, {})
    except ValueError:
        d = {}
    d.setdefault("items", {})
    return d


def save_store(d):
    with open(PATH + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, allow_nan=False)
    os.replace(PATH + ".tmp", PATH)


def resolve(text):
    text = re.sub(r"\s+", " ", text or "").strip()[:30]
    if not text:
        return None
    listed = {} if re.fullmatch(r"[A-Za-z.\-]{1,6}", text) else stocks.tw_list()
    return stocks.lookup(text, listed)


def fundamentals(sym):
    try:
        info = yf.Ticker(sym).info or {}
    except Exception:
        return {}
    out = {}
    for k, label in (("longName", "名稱"), ("sector", "產業"), ("industry", "細分產業"), ("marketCap", "市值"),
                     ("trailingPE", "本益比"), ("forwardPE", "預估本益比"), ("trailingEps", "EPS"), ("beta", "Beta"),
                     ("fiftyTwoWeekHigh", "52週高"), ("fiftyTwoWeekLow", "52週低")):
        if info.get(k) is not None:
            out[label] = info[k]
    for k, label in (("revenueGrowth", "營收年增%"), ("profitMargins", "淨利率%")):
        if isinstance(info.get(k), (int, float)):
            out[label] = round(info[k] * 100, 1)
    return out


def _hit(key, text):
    if key.isascii() and len(key) <= 5:
        return re.search(rf"\b{re.escape(key)}\b", text, re.I) is not None
    return key.lower() in text.lower()


def related_news(cfg, name, sym):
    keys = {k for k in (name, sym.split(".")[0], sym) if k and len(k) >= 2}
    try:
        items, _ = main.get_news(cfg["feeds"])
    except Exception as e:
        print(f"新聞抓取失敗: {e}", file=sys.stderr)
        items = []
    out = [{"source": n["source"], "title": n["title"], "body": n["body"][:600]}
           for n in items if any(_hit(k, n["title"] + " " + n["body"]) for k in keys)][:6]
    try:
        for x in (yf.Ticker(sym).news or [])[:5]:
            title = x.get("title") or (x.get("content") or {}).get("title")
            if title:
                out.append({"source": "Yahoo Finance", "title": str(title)[:200], "body": ""})
    except Exception:
        pass
    return out[:10]


def build_prompt(market, name, sym, t, bars, fund, news, past, now):
    recent = [[b["date"], round(b["open"], 2), round(b["high"], 2), round(b["low"], 2), round(b["close"], 2), int(b.get("volume") or 0)]
              for b in bars[-15:]]
    return f"""你是一位謹慎、誠實的投資研究員，為使用者撰寫「{name}（{sym}，{'台股' if market == 'TW' else '美股'}）」的研究報告。
這是研究，不是下單：不要叫使用者買進或賣出，只描述現況、情境與要觀察的訊號，可以給「觀察價位」。不確定的事要說不確定，不要編造數字或新聞。
今天是 {now:%Y-%m-%d}。價格資料截至 {bars[-1]['date']} 收盤。

{technical.GUIDE}

技術面（程式計算）：{json.dumps(technical.describe(t), ensure_ascii=False)}
最近 15 根日 K [日期,開,高,低,收,量]：{json.dumps(recent)}
基本面數字（來源 Yahoo，可能缺漏；沒有的就說沒有）：{json.dumps(fund, ensure_ascii=False)}
相關新聞（只有這些；沒有就說沒有相關新聞）：{json.dumps(news, ensure_ascii=False)}
你過去對這檔的預測與實際結果（檢討哪裡猜錯）：{json.dumps(past, ensure_ascii=False)}

只輸出 JSON：
{{"stance": "偏多 或 中性 或 偏空", "stance_reason": "為什麼", "summary": "一句話結論",
 "plain": "新手版：不用術語、國中生也聽得懂，3 到 5 句，用生活化比喻",
 "company": "這是什麼公司或標的、靠什麼賺錢（憑你的知識，不確定就說不確定）",
 "trend": "趨勢判斷與依據", "technical": "K線與指標解讀，引用型態白話意義，說明什麼情況失效",
 "fundamental": "基本面簡述（只用上面提供的數字）", "news_view": "相關新聞對股價可能的影響",
 "levels": {{"support": 支撐價, "resistance": 壓力價, "stop_if_holding": "若已持有，跌破哪裡代表看錯", "watch_buy_low": 觀察區下緣, "watch_buy_high": 觀察區上緣}},
 "scenarios": [{{"name": "樂觀 或 基本 或 悲觀", "prob": 機率0到1, "price_low": 一個月後價位下緣, "price_high": 上緣, "condition": "需要什麼條件"}}],
 "forecast": {{"next_day": {{"direction": "漲 或 跌", "low": 預測最低價, "high": 預測最高價, "confidence": "低 或 中 或 高"}},
              "week": {{"direction": "漲 或 跌", "low": 五個交易日後收盤價下緣, "high": 上緣, "confidence": "低 或 中 或 高"}}}},
 "risks": ["主要風險"], "catalysts": ["可能的上漲催化劑"], "watch": "接下來要觀察哪些訊號",
 "confidence_note": "誠實說明這份預測有多不可靠"}}
scenarios 固定 3 個（樂觀、基本、悲觀），機率加總約 1。短線漲跌很難預測，confidence 不要輕易給高。"""


def call_ai(cfg, key, prompt):
    body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3}}
    for model in cfg["gemini_models"]:
        for _ in range(2):
            try:
                r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                                  headers={"x-goog-api-key": key}, json=body, timeout=180)
                r.raise_for_status()
                parts = r.json()["candidates"][0]["content"]["parts"]
                text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
                return json.loads(re.sub(r"^```(json)?|```$", "", text.strip())), model
            except Exception as e:
                print(f"AI {model} 失敗: {e}", file=sys.stderr)
                time.sleep(15)
    return None, None


def clean(res, close):
    s = lambda k, n=1500: str(res.get(k) or "")[:n]
    ok = lambda v: v is not None and 0.3 * close <= v <= 3 * close
    lv = {k: v for k in LEVELS if ok(v := num((res.get("levels") or {}).get(k)))}
    scen = []
    for x in (res.get("scenarios") or [])[:3]:
        if not isinstance(x, dict):
            continue
        lo, hi = num(x.get("price_low")), num(x.get("price_high"))
        if ok(lo) and ok(hi):
            scen.append({"name": str(x.get("name", ""))[:10], "prob": min(1.0, max(0.0, num(x.get("prob")) or 0)),
                         "low": min(lo, hi), "high": max(lo, hi), "condition": str(x.get("condition", ""))[:300]})
    total = sum(x["prob"] for x in scen)
    for x in scen:
        x["prob"] = round(x["prob"] / total, 2) if total else round(1 / len(scen), 2)
    fc = {}
    for k in ("next_day", "week"):
        p = (res.get("forecast") or {}).get(k)
        p = p if isinstance(p, dict) else {}
        lo, hi = num(p.get("low")), num(p.get("high"))
        if p.get("direction") in ("漲", "跌") and ok(lo) and ok(hi):
            fc[k] = {"direction": p["direction"], "low": min(lo, hi), "high": max(lo, hi),
                     "confidence": p.get("confidence") if p.get("confidence") in ("低", "中", "高") else "低"}
    lst = lambda k: [str(x)[:200] for x in (res.get(k) or []) if x][:5]
    return {"stance": res.get("stance") if res.get("stance") in ("偏多", "中性", "偏空") else "中性",
            **{k: s(k) for k in ("stance_reason", "summary", "plain", "company", "trend", "technical", "fundamental",
                                 "news_view", "watch", "confidence_note")},
            "levels": lv, "scenarios": scen, "forecast": fc, "risks": lst("risks"), "catalysts": lst("catalysts")}


def score(item, bars):
    """用實際走勢對答案。預測是在隔天開盤之後才做的，作廢不計分。"""
    market = item["market"]
    for rep in item["reports"]:
        for key, n in (("next_day", 1), ("week", 5)):
            p = (rep.get("forecast") or {}).get(key)
            if not p or p.get("result"):
                continue
            i = next((i for i, b in enumerate(bars) if b["date"] > rep["base_date"]), None)
            if i is None or i + n > len(bars):
                continue
            end = bars[i + n - 1]
            opened = datetime.combine(date.fromisoformat(bars[i]["date"]), sim.OPEN[market], sim.ZONES[market])
            if datetime.fromisoformat(rep["created"]) >= opened or any(b.get("split") for b in bars[i:i + n]):
                p["result"] = {"void": True}
                continue
            chg = (end["close"] / rep["close"] - 1) * 100
            p["result"] = {"date": end["date"], "close": round(end["close"], 2), "chg": round(chg, 2),
                           "hit": None if chg == 0 else (chg > 0) == (p["direction"] == "漲"),
                           "in_range": p["low"] <= end["close"] <= p["high"]}


def stats(data):
    out = {}
    for key in ("next_day", "week"):
        rs = [p["result"] for it in data["items"].values() for r in it["reports"]
              if (p := (r.get("forecast") or {}).get(key)) and p.get("result") and not p["result"].get("void")]
        hits = [r for r in rs if r.get("hit") is not None]
        if hits:
            out[key] = {"count": len(hits), "hit_rate": round(sum(r["hit"] for r in hits) / len(hits) * 100, 1),
                        "always_up": round(sum(r["chg"] > 0 for r in hits) / len(hits) * 100, 1),
                        "in_range": round(sum(bool(r["in_range"]) for r in hits) / len(hits) * 100, 1)}
    return out


def analyze(text, cfg, data, now):
    """回傳狀態（會顯示在網頁上）。任何失敗都回報原因，不丟例外。"""
    st = lambda ok, msg, sym=None: {"ok": ok, "message": msg, "symbol": sym, "time": now.isoformat(), "query": text[:30]}
    found = resolve(text)
    if not found:
        return st(False, f"找不到「{text[:30]}」。請輸入股票代號（如 2330、AAPL）或完整名稱。")
    market, sym, name = found
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return st(False, "沒有設定 GEMINI_API_KEY，無法進行 AI 分析。", sym)
    today = now.date().isoformat()
    used = sum(1 for it in data["items"].values() for r in it["reports"] if r["created"][:10] == today)
    if used >= int(cfg.get("research_max_per_day", 10)):
        return st(False, "今天的研究次數已達上限（避免用完免費 AI 額度），明天再試。", sym)
    raw = main.get_history(sym)
    bars = sim.complete_bars(market, raw, now) if raw else []
    problems = validate.problems(market, bars, now) if bars else ["沒有價格資料"]
    if len(bars) < 61 or problems:
        return st(False, f"{name}（{sym}）的價格資料不足或異常：{problems[0] if problems else '歷史資料少於 61 天（新上市股票無法分析）'}。", sym)
    t = technical.analyze(bars)
    fund, news = fundamentals(sym), related_news(cfg, name, sym)
    item = data["items"].get(sym, {"name": name, "market": market, "reports": []})
    past = [{"日期": r["base_date"], "立場": r["ai"]["stance"], "預測": r.get("forecast"), "收盤": r["close"]}
            for r in item["reports"][-4:]]
    res, model = call_ai(cfg, key, build_prompt(market, name, sym, t, bars, fund, news, past, now))
    if not res:
        return st(False, "AI 暫時沒有回應（額度用完或模型名稱不對），請稍後再試。", sym)
    ai = clean(res, t["close"])
    item.update(name=name, market=market)
    item["reports"].append({"created": now.isoformat(), "base_date": bars[-1]["date"], "close": round(t["close"], 2),
                            "model": model, "ai": ai, "forecast": ai["forecast"], "tech": t, "plan": technical.plan(t),
                            "fundamentals": fund, "news": [{"source": n["source"], "title": n["title"]} for n in news],
                            "bars": [[b["date"], round(b["open"], 2), round(b["high"], 2), round(b["low"], 2), round(b["close"], 2)]
                                     for b in bars[-90:]]})
    del item["reports"][:-KEEP_REPORTS]
    data["items"][sym] = item
    for old in sorted(data["items"], key=lambda s: data["items"][s]["reports"][-1]["created"])[:-KEEP_SYMBOLS]:
        del data["items"][old]
    return st(True, f"{name}（{sym}）研究完成。", sym)


def run(now=None):
    now = now or datetime.now(timezone.utc)
    cfg = main.load("config.json", None)
    data = load_store()
    text = os.environ.get("SYMBOL", "").strip()
    if text:
        data["status"] = analyze(text, cfg, data, now)
        print(data["status"]["message"])
    for sym, item in data["items"].items():  # 對答案（有未結算的預測才下載）
        if any(not (r.get("forecast") or {}).get(k, {}).get("result") for r in item["reports"] for k in (r.get("forecast") or {})):
            bars = main.get_history(sym)
            if bars:
                score(item, sim.complete_bars(item["market"], bars, now))
    data["stats"], data["updated"] = stats(data), now.isoformat()
    save_store(data)


if __name__ == "__main__":
    run()
