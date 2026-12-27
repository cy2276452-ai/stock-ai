"""模擬交易核心：成交、手續費、統計、規則策略與歷史回測。不連網路，可單獨測試。"""
from datetime import datetime, time
import technical
from zoneinfo import ZoneInfo

DIV_TAX = {"TW": 0.0, "US": 0.30}  # 美股現金股利對非美國居民預扣 30%
ZONES = {"TW": ZoneInfo("Asia/Taipei"), "US": ZoneInfo("America/New_York")}
OPEN = {"TW": time(9, 0), "US": time(9, 30)}
# 收盤後多留緩衝，避免把盤中價格當收盤價
DONE = {"TW": time(14, 0), "US": time(16, 30)}


def complete_bars(market, bars, now):
    """去掉尚未收盤的當日資料。"""
    local = now.astimezone(ZONES[market])
    today = local.date().isoformat()
    return [b for b in bars if b["date"] < today or (b["date"] == today and local.time() >= DONE[market])]


def fee(market, symbol, side, amount):
    if market == "TW":
        commission = max(20, amount * 0.001425)
        tax = amount * (0.001 if symbol.startswith("00") else 0.003) if side == "sell" else 0
        return round(commission + tax)
    return round(amount * 0.0005, 2)  # 美股以 0.05% 估計滑價


def new_account(cash, start):
    return {"cash": cash, "initial": cash, "positions": {}, "pending": [], "trades": [],
            "equity": [], "last_date": start, "decided": None}


SESSION_END = {"TW": time(13, 30), "US": time(16, 0)}


def is_open(market, now, index_bars):
    """現在是不是交易時段。指數今天有資料才算（避開假日）。"""
    local = now.astimezone(ZONES[market])
    return (local.weekday() < 5 and OPEN[market] <= local.time() < SESSION_END[market]
            and bool(index_bars) and index_bars[-1]["date"] == local.date().isoformat())


def with_today(history, raw):
    """把尚未收完的今日 K 棒接到歷史資料後面（盤中判斷用）。"""
    out = {}
    for s, h in history.items():
        r = raw.get(s) or []
        out[s] = (h + [r[-1]]) if h and r and r[-1]["date"] > h[-1]["date"] else h
    return out


def fill(acct, market, order, price, date, max_pct, prices, extra=None):
    """依比重下單。buy 的 weight 是目標投入占總資產比例；sell 的 weight 是賣出持股比例。成交回傳 True。"""
    sym = order["symbol"]
    pos = acct["positions"].get(sym)
    weight = max(0.0, min(1.0, float(order.get("weight", 0))))
    if order["action"] == "buy":
        total = acct["cash"] + sum(p["shares"] * prices.get(s, p["last"]) for s, p in acct["positions"].items())
        held = pos["shares"] * price if pos else 0
        budget = min(total * min(weight, max_pct), total * max_pct - held, acct["cash"] * 0.995)
        shares = int(budget // price)  # 允許零股
        if shares <= 0:
            return False
        amount = shares * price
        cost = amount + fee(market, sym, "buy", amount)
        if cost > acct["cash"]:
            return False
        acct["cash"] -= cost
        if pos:
            pos["shares"] += shares
            pos["cost"] += cost
            pos["opened"] = date
        else:
            acct["positions"][sym] = {"shares": shares, "cost": cost, "last": price, "opened": date}
        lv, cur = order.get("levels") or {}, acct["positions"][sym]
        old_stop = cur.get("stop") or 0
        cur.update({k: lv[k] for k in ("stop", "target") if lv.get(k)})
        if old_stop > (cur.get("stop") or 0):
            cur["stop"] = old_stop  # 加碼時停損只能往上移，不能往下放寬
        cur.pop("half", None)
        cur.setdefault("first", date)
        cur["peak"] = max(cur.get("peak", 0), price)
        if order.get("thesis"):
            cur["thesis"] = order["thesis"][:200]
        cur["why"] = (order.get("plain") or order.get("reason", ""))[:300]
        pnl = None
    else:
        if not pos or weight <= 0:
            return False
        shares = pos["shares"] if weight >= 0.999 else int(pos["shares"] * weight)
        if shares <= 0:
            return False
        amount = shares * price
        f = fee(market, sym, "sell", amount)
        part = pos["cost"] * shares / pos["shares"]
        pnl = round(amount - f - part, 2)
        acct["cash"] += amount - f
        pos["shares"] -= shares
        pos["cost"] -= part
        if pos["shares"] <= 1e-9:
            del acct["positions"][sym]
        else:
            pos["half"] = True  # 已經先賣過一部分（停利）
    trade = {"date": date, "symbol": sym, "action": order["action"], "shares": shares,
             "price": round(price, 2), "pnl": pnl, "reason": order.get("reason", ""), "kind": order.get("kind"), "type": order.get("kind") or order.get("sell_type")}
    trade.update(extra or {})
    acct["trades"].append(trade)
    return True


def fill_pending(acct, market, today, date, max_pct):
    """以當天開盤價成交待辦單。只有「下單時間早於開盤」的單才會成交，避免偷看未來。"""
    opened = datetime.combine(datetime.fromisoformat(date).date(), OPEN[market], ZONES[market])
    opens = {s: b["open"] for s, b in today.items()}
    waiting = []
    for order in sorted(acct["pending"], key=lambda o: o["action"] != "sell"):  # 先賣後買
        b = today.get(order["symbol"])
        pv = b.get("prev") if b else None
        if (market == "TW" and pv and b["high"] == b["low"] and abs(b["open"] / pv - 1) >= 0.095
                and (b["open"] < pv) == (order["action"] == "sell")):  # 漲停買不到、跌停賣不掉
            order["status"] = "漲跌停鎖死，無法成交，順延到下一個交易日"
            waiting.append(order)
        elif datetime.fromisoformat(order["created"]) < opened and b:
            fill(acct, market, order, b["open"], date, max_pct, opens)
        else:
            waiting.append(order)
    acct["pending"] = waiting


def advance(acct, market, history, benchmark, max_pct, calendar=None):
    """逐日處理新的 K 棒：股利/分割 -> 以開盤價成交待辦單 -> 以收盤價計算資產。

    calendar 是備用的交易日來源（指數），基準 ETF 少一天資料時不會跳過那一天。
    """
    index = {s: {b["date"]: b for b in bars} for s, bars in history.items()}
    prev = {s: {b["date"]: a["close"] for a, b in zip(bars, bars[1:])} for s, bars in history.items()}
    dates = {b["date"] for b in history.get(benchmark, [])}
    if calendar:
        dates |= {b["date"] for b in history.get(calendar, [])}
    for date in sorted(d for d in dates if d > acct["last_date"]):
        today = {s: dict(d[date], prev=prev[s].get(date)) for s, d in index.items() if date in d}
        bench_bar = today.get(benchmark)
        split = bench_bar.get("split") if bench_bar else 0
        if split:  # 大盤 ETF 分割時，同步調整已記錄的基準價
            for e in acct["equity"]:
                e["bench"] /= split
        for sym, pos in list(acct["positions"].items()):
            bar = today.get(sym)
            if bar:
                if bar.get("split"):
                    pos["shares"] *= bar["split"]
                    pos["last"] /= bar["split"]
                    for k in ("stop", "target", "peak"):  # 價位也要跟著分割調整，否則會誤觸停損
                        if pos.get(k):
                            pos[k] = round(pos[k] / bar["split"], 2)
                acct["cash"] += pos["shares"] * bar.get("dividend", 0) * (1 - DIV_TAX[market])
        fill_pending(acct, market, today, date, max_pct)
        for sym, pos in acct["positions"].items():
            if sym in today:
                pos["last"] = today[sym]["close"]
                pos["peak"] = max(pos.get("peak", 0), pos["last"])
        value = acct["cash"] + sum(p["shares"] * p["last"] for p in acct["positions"].values())
        bench_close = bench_bar["close"] if bench_bar else (acct["equity"][-1]["bench"] if acct["equity"] else None)
        if bench_close is not None:
            acct["equity"].append({"date": date, "value": round(value, 2), "bench": bench_close})
        acct["last_date"] = date


def score_forecasts(market, forecasts, history):
    """用預測日之後的第一根 K 棒對答案。開盤後才做出的預測作廢。"""
    for f in forecasts:
        if f.get("result"):
            continue
        bars = history.get(f["symbol"], [])
        i = next((i for i, b in enumerate(bars) if b["date"] > f["base_date"]), None)
        if i is None:
            continue
        bar = bars[i]
        opened = datetime.combine(datetime.fromisoformat(bar["date"]).date(), OPEN[market], ZONES[market])
        # 分割或開盤後才預測：不計分
        if bar.get("split") or i == 0 or datetime.fromisoformat(f["created"]) >= opened:
            f["result"] = {"void": True}
            continue
        prev = bars[i - 1]
        chg = (bar["close"] / prev["close"] - 1) * 100
        err = lambda low, high: (abs(low - bar["low"]) + abs(high - bar["high"])) / 2 / bar["close"] * 100
        f["result"] = {"date": bar["date"], "chg": round(chg, 2), "high": round(bar["high"], 2), "low": round(bar["low"], 2),
                       "hit": None if chg == 0 else (chg > 0) == (f["direction"] == "漲"),
                       "range_err": round(err(f["low"], f["high"]), 2),
                       # 對照組：直接拿前一天的高低點當預測
                       "naive_err": round(err(prev["low"], prev["high"]), 2)}


def forecast_stats(forecasts):
    done = [f["result"] for f in forecasts if f.get("result") and not f["result"].get("void")]
    hits = [r for r in done if r["hit"] is not None]
    if not hits:
        return None
    avg = lambda key: round(sum(r[key] for r in done) / len(done), 2)
    share = lambda n: round(n / len(hits) * 100, 1)
    return {"count": len(hits), "hit_rate": share(sum(r["hit"] for r in hits)),
            "always_up": share(sum(r["chg"] > 0 for r in hits)),
            "range_err": avg("range_err"), "naive_err": avg("naive_err")}


def indicators(bars):
    closes = [b["close"] for b in bars]
    if len(closes) < 61:
        return None
    pct = lambda n: round((closes[-1] / closes[-1 - n] - 1) * 100, 2)
    return {"close": round(closes[-1], 2), "chg_1d": pct(1), "chg_5d": pct(5), "chg_20d": pct(20),
            "chg_60d": pct(60), "ma20": round(sum(closes[-20:]) / 20, 2), "ma60": round(sum(closes[-60:]) / 60, 2)}


def rule_orders(acct, history, names, max_pct):
    """均線趨勢規則：站上月線且月線高於季線就買，跌破季線就賣。"""
    orders = []
    for sym in names:
        ind = indicators(history.get(sym, []))
        if not ind:
            continue
        if sym in acct["positions"] and ind["close"] < ind["ma60"]:
            orders.append({"symbol": sym, "action": "sell", "weight": 1,
                           "reason": f"收盤 {ind['close']} 跌破 60 日均線 {ind['ma60']}，趨勢轉弱，全部出場。"})
        elif sym not in acct["positions"] and ind["close"] > ind["ma20"] > ind["ma60"]:
            orders.append({"symbol": sym, "action": "buy", "weight": max_pct,
                           "reason": f"收盤 {ind['close']} 高於 20 日均線 {ind['ma20']}，且 20 日線在 60 日線之上，順勢買進。"})
    return orders


def stats(acct):
    eq = acct["equity"]
    if not eq:
        return {}
    values = [acct["initial"]] + [e["value"] for e in eq]
    peak, mdd = values[0], 0
    for v in values:
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    closed = [t["pnl"] for t in acct["trades"] if t["pnl"] is not None]
    rets = [b / a - 1 for a, b in zip(values, values[1:])]
    sharpe = None
    if len(rets) >= 20:
        mean = sum(rets) / len(rets)
        sd = (sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)) ** 0.5
        sharpe = round(mean / sd * 252 ** 0.5, 2) if sd else None
    return {"value": values[-1], "total_return": round((values[-1] / acct["initial"] - 1) * 100, 2),
            "bench_return": round((eq[-1]["bench"] / eq[0]["bench"] - 1) * 100, 2),
            "max_drawdown": round(mdd * 100, 2), "trades": len(acct["trades"]), "closed": len(closed),
            "win_rate": round(sum(p > 0 for p in closed) / len(closed) * 100, 1) if closed else None,
            "realized": round(sum(closed), 2), "sharpe": sharpe, "days": len(eq)}


def backtest(market, cfg, history, max_pct):
    """用規則策略跑過去的資料（不含 AI，避免 AI 早就知道結果）。"""
    bench = cfg["benchmark"]
    bars = history.get(bench, [])
    if len(bars) < 80:
        return None
    acct = new_account(cfg["cash"], bars[60]["date"])
    history = {s: [dict(b, split=0) for b in bars_] for s, bars_ in history.items()}  # 歷史價已做分割調整
    seen = {s: 0 for s in history}
    for i in range(60, len(bars)):
        date = bars[i]["date"]
        upto = {}
        for s, b in history.items():
            while seen[s] < len(b) and b[seen[s]]["date"] <= date:
                seen[s] += 1
            upto[s] = b[max(0, seen[s] - 61):seen[s]]
        advance(acct, market, upto, bench, max_pct)  # 只會處理比 last_date 新的那一天
        created = datetime.combine(datetime.fromisoformat(date).date(), DONE[market], ZONES[market]).isoformat()
        queued = {o["symbol"] for o in acct["pending"]}
        acct["pending"] += [dict(o, created=created) for o in rule_orders(acct, upto, cfg["stocks"], max_pct)
                            if o["symbol"] not in queued]
    return {"stats": stats(acct), "equity": acct["equity"]}


def was_above_ma60(bars, first):
    """買進前一天到現在，收盤是否曾站上 60 日均線。從沒站上過的持股只看停損，避免一買進就被「跌破季線」賣掉。"""
    if not first:
        return True
    start = next((i for i, b in enumerate(bars) if b["date"] >= first), len(bars))
    closes = [b["close"] for b in bars]
    return any(closes[i] >= sum(closes[i - 59:i + 1]) / 60 for i in range(max(59, start - 1), len(bars)))


def exit_orders(acct, history, skip=()):
    """程式替持股盯賣點：觸及停損、達到停利、跌破季線就產生賣單，不靠 AI 記得。"""
    out = []
    for sym, p in acct["positions"].items():
        if sym in skip:
            continue
        px, avg = p["last"], p["cost"] / p["shares"]
        stop, target = p.get("stop"), p.get("target")
        if stop and stop < avg and px >= avg + (avg - stop):
            p["stop"] = stop = round(avg, 2)  # 已賺到一倍風險，停損上移到成本價（保本）
        ind = indicators(history.get(sym, []))
        tech = technical.analyze(history.get(sym, []))
        peak = p["peak"] = max(p.get("peak") or px, px)
        if stop and tech and tech["atr_pct"] and peak >= avg * 1.06:  # 賺超過 6% 後，停損跟著高點上移：高點回落 2.5 個 ATR 才出場
            trail = round(peak - 2.5 * tech["atr_pct"] / 100 * tech["close"], 2)
            if stop < trail < px:
                p["stop"] = stop = trail
        lv = {k: p[k] for k in ("stop", "target") if p.get(k)}
        if stop and px <= stop:
            kind, w = "自動停損", 1
            why = f"股價 {px:.2f} 已跌到停損價 {stop}（買進均價 {avg:.2f}），{'停損已隨獲利上移，鎖住大部分獲利出場' if stop >= avg else '認賠出場'}。"
            plain = (f"這檔跌到我們買進時事先設好的底線 {stop} 了。守紀律先賣掉，避免小虧變大虧；"
                     "之後若重新站穩再找機會買回，不要因為不甘心而硬抱。")
            plan = f"賣在停損價 {stop} 附近：這是買進當天就決定好的最大可承受虧損。"
        elif target and px >= target and not p.get("half"):
            kind, w = "自動停利", 0.5
            why = f"股價 {px:.2f} 達到停利價 {target}（買進均價 {avg:.2f}），先賣一半鎖住獲利。"
            plain = (f"漲到事先設定的目標 {target}，先賣一半把賺到的錢收進口袋，另一半繼續抱；"
                     "如果之後跌回成本價就保本出場，最差也不會虧。")
            plan = "剩下一半的賣點：跌回成本價、或跌破 60 日均線就全部賣出。"
        elif ind and px < ind["ma60"] and was_above_ma60(history[sym], p.get("first") or p.get("opened")):
            kind, w = "趨勢轉弱", 1
            why = f"收盤 {px:.2f} 跌破 60 日均線 {ind['ma60']}，中期趨勢轉弱，全部出場。"
            plain = ("60 日均線代表最近三個月買家的平均成本。跌到它下面，表示多數人都在賠錢，"
                     "容易引發賣壓，所以先退場觀望。")
            plan = f"賣在目前價位附近 {px:.2f}；要等重新站回 60 日均線 {ind['ma60']} 之上才會再考慮。"
        else:
            continue
        out.append({"symbol": sym, "action": "sell", "weight": w, "reason": why, "plain": plain, "exit_plan": plan,
                    "technical": "", "levels": lv, "sources": [], "kind": kind})
    return out


def held_days(acct, pos):
    """這檔持股已經過了幾個交易日。"""
    start = pos.get("first") or pos.get("opened") or ""
    return sum(1 for e in acct["equity"] if e["date"] > start)


def since_sell(acct, sym):
    """距離上次賣出這檔幾個交易日；沒賣過回傳 None。"""
    ds = [t["date"] for t in acct["trades"] if t["symbol"] == sym and t["action"] == "sell"]
    return sum(1 for e in acct["equity"] if e["date"] > max(ds)) if ds else None


def regime(bars):
    """大盤環境：回傳 (名稱, 買進比重倍數, 總持股上限)。"""
    ind = indicators(bars)
    if not ind:
        return "中性", 0.7, 0.6
    if ind["close"] < ind["ma60"]:
        return "偏空", 0.4, 0.4
    if ind["close"] > ind["ma20"] > ind["ma60"]:
        return "偏多", 1.0, 0.8
    return "中性", 0.7, 0.6


def brake(acct):
    """帳戶煞車：回撤太大停止新買進，連續虧損則減半。回傳 (倍數, 說明)。"""
    vals = [acct["initial"]] + [e["value"] for e in acct["equity"]]
    dd = vals[-1] / max(vals) - 1
    streak = 0
    for t in reversed([t for t in acct["trades"] if t["pnl"] is not None]):
        if t["pnl"] >= 0:
            break
        streak += 1
    if dd <= -0.10:
        return 0.0, f"帳戶從高點回撤 {dd * 100:.1f}%，暫停新買進，先保護本金。"
    if streak >= 3:
        return 0.5, f"已連續 {streak} 筆賣出虧損，新買進比重減半，先冷靜檢討。"
    return 1.0, ""
