"""K 線型態與技術指標：全部由程式計算，AI 只負責解讀與判斷。"""

GUIDE = """【K 線與技術分析的讀法（你必須照這個方法解讀，不能只丟數字）】
1. 先看趨勢：均線排列。5 日 > 20 日 > 60 日且收盤在 20 日線上方是多頭排列；反過來是空頭排列；其餘算盤整。逆著趨勢的訊號要打折。
2. 再看位置：離 20 日、60 日高低點多遠，布林位置（0% 在下軌、100% 在上軌）。高檔的看多訊號與低檔的看多訊號意義不同。
3. 再看今日 K 棒：實體是開收價的差，代表多空誰贏；上影線是上方賣壓，下影線是下方買盤承接。型態的白話意義已附在資料裡，請引用。
4. 用量能確認：量比 = 今日量 / 前 20 日均量。突破或長陽線搭配量比 1.5 以上較可信；上漲量縮要小心。盤中量還沒收完，量比會偏低。
5. 指標只是輔助：RSI 高於 70 過熱、低於 30 超賣，但強勢股可以長時間高於 70；KD 在 20 以下黃金交叉、80 以上死亡交叉才較有意義；MACD 柱狀體由負翻正代表動能轉強。
6. 單一型態的勝率不高，要和趨勢、位置、量能互相印證；多數反轉型態都要等隔天確認。今天的 K 棒如果還沒收完，結論可能改變。
7. 每次都要說出停損位：通常設在型態低點或關鍵均線下方。訊號互相矛盾時，要明說矛盾並降低比重。"""

NOTES = {
    "長陽線": ("偏多", "實體很大的上漲 K 棒，代表買盤從開盤一路主導；搭配放量更可信，之後若跌破這根的低點就轉弱。"),
    "長陰線": ("偏空", "實體很大的下跌 K 棒，代表賣壓一路主導；搭配放量更可信，之後若漲回這根的高點才算解除。"),
    "十字線": ("中性", "開盤與收盤幾乎相同，代表多空僵持。出現在連漲或連跌之後才有轉折的意義，需看隔天方向確認。"),
    "錘子線": ("偏多", "下跌後出現長下影線，代表低檔有人承接，可能止跌；要等隔天收高才算確認。"),
    "吊人線": ("偏空", "上漲後出現長下影線，代表高檔開始有人出貨；隔天收低才算確認。"),
    "流星線": ("偏空", "上漲後出現長上影線，代表衝高被賣壓打回；隔天收低會更確認。"),
    "倒狀錘": ("偏多", "下跌後出現長上影線，買盤試探但尚未確認；需隔天收高。"),
    "多頭吞噬": ("偏多", "下跌後，今天的陽線實體完整包住昨天的陰線，代表買盤一口氣吃掉昨天的賣壓，是常見的止跌訊號。"),
    "空頭吞噬": ("偏空", "上漲後，今天的陰線實體完整包住昨天的陽線，代表賣壓吃掉昨天的買盤，是常見的見頂訊號。"),
    "晨星": ("偏多", "長陰、小實體、長陽的三根組合，代表下跌動能衰竭後買盤接手，是止跌回升訊號。"),
    "夜星": ("偏空", "長陽、小實體、長陰的三根組合，代表上漲動能衰竭後賣壓接手，是見頂回落訊號。"),
    "紅三兵": ("偏多", "連續三根實體飽滿的陽線且收盤逐步墊高，代表買盤穩定推升；若第三根上影線很長要小心力竭。"),
    "黑三兵": ("偏空", "連續三根實體飽滿的陰線且收盤逐步下移，代表賣壓持續；若第三根下影線很長可能接近短線底部。"),
    "向上跳空": ("偏多", "今天最低價高於昨天最高價，留下向上缺口，缺口常是支撐；若很快被回補，代表假突破。"),
    "向下跳空": ("偏空", "今天最高價低於昨天最低價，留下向下缺口，缺口常是壓力；若很快被回補，代表恐慌過度。"),
    "突破20日高點": ("偏多", "收盤站上近 20 日最高價，代表突破整理區；需要量能配合，否則容易假突破。"),
    "跌破20日低點": ("偏空", "收盤跌破近 20 日最低價，代表跌破整理區；若量縮跌破，殺傷力較小。"),
}


def _sma(v, n):
    return sum(v[-n:]) / n if len(v) >= n else None


def _r(x, d=2):
    return None if x is None else round(x, d)


def _rsi(closes, n=14):
    if len(closes) < n + 1:
        return None
    gain = loss = 0.0
    for i in range(1, n + 1):
        d = closes[i] - closes[i - 1]
        gain += max(d, 0)
        loss += max(-d, 0)
    ag, al = gain / n, loss / n
    for i in range(n + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        ag = (ag * (n - 1) + max(d, 0)) / n
        al = (al * (n - 1) + max(-d, 0)) / n
    if ag == 0 and al == 0:
        return 50.0
    return 100.0 if al == 0 else round(100 - 100 / (1 + ag / al), 1)


def _ema(vals, n):
    k, e, out = 2 / (n + 1), vals[0], [vals[0]]
    for v in vals[1:]:
        e = v * k + e * (1 - k)
        out.append(e)
    return out


def _macd(closes):
    dif = [a - b for a, b in zip(_ema(closes, 12), _ema(closes, 26))]
    hist = [a - b for a, b in zip(dif, _ema(dif, 9))]
    cross = "黃金交叉" if hist[-2] <= 0 < hist[-1] else "死亡交叉" if hist[-2] >= 0 > hist[-1] else ""
    return hist[-1], cross


def _kd(bars, n=9):
    k = d = 50.0
    pk = pd = 50.0
    for i in range(n - 1, len(bars)):
        w = bars[i - n + 1:i + 1]
        hi, lo = max(b["high"] for b in w), min(b["low"] for b in w)
        rsv = (bars[i]["close"] - lo) / (hi - lo) * 100 if hi > lo else 50.0
        pk, pd = k, d
        k = k * 2 / 3 + rsv / 3
        d = d * 2 / 3 + k / 3
    cross = "黃金交叉" if pk <= pd and k > d else "死亡交叉" if pk >= pd and k < d else ""
    return k, d, cross


def _atr(bars, n=14):
    trs = [max(b["high"] - b["low"], abs(b["high"] - p["close"]), abs(b["low"] - p["close"]))
           for p, b in zip(bars[-n - 1:-1], bars[-n:])]
    return sum(trs) / len(trs) if trs else None


def _parts(b):
    return (b["high"] - b["low"], abs(b["close"] - b["open"]),
            b["high"] - max(b["open"], b["close"]), min(b["open"], b["close"]) - b["low"])


def _patterns(bars, atr_v):
    if len(bars) < 25:
        return []
    t, p, pp = bars[-1], bars[-2], bars[-3]
    closes = [b["close"] for b in bars]
    down, up = closes[-2] < closes[-6], closes[-2] > closes[-6]
    rng, body, upper, lower = _parts(t)
    prng, pbody, _, _ = _parts(p)
    pprng, ppbody, _, _ = _parts(pp)
    bull, bear = t["close"] > t["open"], t["close"] < t["open"]
    out = []

    def add(name):
        out.append({"name": name, "bias": NOTES[name][0], "note": NOTES[name][1]})

    if rng > 0:
        if body >= 0.6 * rng and atr_v and body >= 1.2 * atr_v:
            if bull:
                add("長陽線")
            if bear:
                add("長陰線")
        if body <= 0.1 * rng:
            add("十字線")
        if lower >= 0.6 * rng and upper <= 0.15 * rng and body <= 0.3 * rng:
            if down:
                add("錘子線")
            elif up:
                add("吊人線")
        if upper >= 0.6 * rng and lower <= 0.15 * rng and body <= 0.3 * rng:
            if up:
                add("流星線")
            elif down:
                add("倒狀錘")
    if p["close"] < p["open"] and bull and t["open"] <= p["close"] and t["close"] >= p["open"] and body > pbody and down:
        add("多頭吞噬")
    if p["close"] > p["open"] and bear and t["open"] >= p["close"] and t["close"] <= p["open"] and body > pbody and up:
        add("空頭吞噬")
    if pprng > 0 and prng > 0:
        mid = (pp["open"] + pp["close"]) / 2
        if pp["close"] < pp["open"] and ppbody >= 0.5 * pprng and pbody <= 0.3 * prng \
                and max(p["open"], p["close"]) < pp["close"] and bull and t["close"] > mid:
            add("晨星")
        if pp["close"] > pp["open"] and ppbody >= 0.5 * pprng and pbody <= 0.3 * prng \
                and min(p["open"], p["close"]) > pp["close"] and bear and t["close"] < mid:
            add("夜星")
    last3 = bars[-3:]
    solid = lambda b: b["high"] > b["low"] and abs(b["close"] - b["open"]) >= 0.5 * (b["high"] - b["low"])
    if all(solid(b) and b["close"] > b["open"] for b in last3) and last3[0]["close"] < last3[1]["close"] < last3[2]["close"]:
        add("紅三兵")
    if all(solid(b) and b["close"] < b["open"] for b in last3) and last3[0]["close"] > last3[1]["close"] > last3[2]["close"]:
        add("黑三兵")
    if t["low"] > p["high"]:
        add("向上跳空")
    if t["high"] < p["low"]:
        add("向下跳空")
    if t["close"] > max(b["high"] for b in bars[-21:-1]):
        add("突破20日高點")
    if t["close"] < min(b["low"] for b in bars[-21:-1]):
        add("跌破20日低點")
    return out[:4]


def analyze(bars):
    """回傳技術面摘要；資料少於 61 根回傳 None。"""
    if len(bars) < 61:
        return None
    closes = [b["close"] for b in bars]
    highs, lows = [b["high"] for b in bars], [b["low"] for b in bars]
    vols = [b.get("volume") or 0 for b in bars]
    c = closes[-1]
    pct = lambda n: round((c / closes[-1 - n] - 1) * 100, 2)
    ma5, ma10, ma20, ma60 = (_sma(closes, n) for n in (5, 10, 20, 60))
    atr_v = _atr(bars)
    k, d, kd_cross = _kd(bars[-250:])
    macd_hist, macd_cross = _macd(closes[-250:])
    w = closes[-20:]
    mean = sum(w) / 20
    sd = (sum((x - mean) ** 2 for x in w) / 20) ** 0.5
    up_b, lo_b = mean + 2 * sd, mean - 2 * sd
    vol_avg = _sma(vols[:-1], 20)
    trend = "多頭排列" if ma5 > ma20 > ma60 and c > ma20 else "空頭排列" if ma5 < ma20 < ma60 and c < ma20 else "盤整"
    return {"close": round(c, 2), "chg_1d": pct(1), "chg_5d": pct(5), "chg_20d": pct(20), "chg_60d": pct(60),
            "ma5": _r(ma5), "ma10": _r(ma10), "ma20": _r(ma20), "ma60": _r(ma60), "trend": trend,
            "rsi": _rsi(closes), "k": round(k, 1), "d": round(d, 1), "kd_cross": kd_cross,
            "macd_hist": _r(macd_hist, 3), "macd_cross": macd_cross,
            "boll_pct": round((c - lo_b) / (up_b - lo_b) * 100, 1) if up_b > lo_b else 50.0,
            "atr_pct": _r(atr_v / c * 100) if atr_v else None,
            "vol_ratio": round(vols[-1] / vol_avg, 2) if vol_avg else None,
            "hi20": _r(max(highs[-21:-1])), "lo20": _r(min(lows[-21:-1])),
            "hi60": _r(max(highs[-61:-1])), "lo60": _r(min(lows[-61:-1])),
            "patterns": _patterns(bars, atr_v)}


def describe(t):
    """給 AI 看的完整技術面（中文欄位）。"""
    return {"收盤": t["close"], "趨勢": t["trend"], "均線": {"5": t["ma5"], "10": t["ma10"], "20": t["ma20"], "60": t["ma60"]},
            "RSI14": t["rsi"], "KD": f"K{t['k']}/D{t['d']}{t['kd_cross']}", "MACD柱": f"{t['macd_hist']}{t['macd_cross']}",
            "布林位置%": t["boll_pct"], "ATR%": t["atr_pct"], "量比": t["vol_ratio"],
            "20日高低": [t["hi20"], t["lo20"]], "60日高低": [t["hi60"], t["lo60"]],
            "今日K線型態": [f"{p['name']}（{p['bias']}）：{p['note']}" for p in t["patterns"]]}


def shortlist(techs, n):
    """程式先篩出值得細看的股票：有型態、放量、大波動、RSI 極端。"""
    def score(t):
        return (len(t["patterns"]) + (1 if (t["vol_ratio"] or 0) >= 1.5 else 0) + (1 if abs(t["chg_1d"]) >= 3 else 0)
                + (1 if t["rsi"] is not None and (t["rsi"] <= 30 or t["rsi"] >= 70) else 0))
    ranked = sorted(techs.items(), key=lambda kv: (-score(kv[1]), -(kv[1]["vol_ratio"] or 0)))
    return [s for s, _ in ranked[:n]]


def plan(t):
    """程式算的基準交易計畫（買進區間、停損、停利）。AI 給的價位不合理時用它。"""
    if not t or not t.get("atr_pct"):
        return None
    c = t["close"]
    atr = t["atr_pct"] / 100 * c
    stop = min(max(c - 2 * atr, (t["lo20"] or 0) - 0.5 * atr), c - atr)
    high = c * 1.005
    low = min(max(min(t["ma20"] or c, c), c - 1.5 * atr, stop + 0.5 * atr), high)
    return {"stop": round(stop, 2), "buy_low": round(low, 2), "buy_high": round(high, 2),
            "target": round(c + 2 * (c - stop), 2)}
