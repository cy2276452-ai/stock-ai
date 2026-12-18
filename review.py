"""績效檢討與可信度：用已結算的交易算勝率、賺賠比與各賣出原因的貢獻，並誠實標示樣本夠不夠。"""


def _mdd(values):
    peak, worst = values[0], 0.0
    for v in values:
        peak = max(peak, v)
        worst = min(worst, v / peak - 1)
    return worst * 100


def monthly(acct):
    """逐月成績單：阿智 vs 大盤 ETF。長期資料全部保留，不會只剩幾週。"""
    eq = acct["equity"]
    if not eq:
        return []
    months = {}
    for e in eq:
        months.setdefault(e["date"][:7], []).append(e)
    rows, pv, pb = [], acct["initial"], eq[0]["bench"]
    for m, es in months.items():
        v, b = es[-1]["value"], es[-1]["bench"]
        rows.append({"month": m, "ret": round((v / pv - 1) * 100, 2), "bench": round((b / pb - 1) * 100, 2),
                     "trades": sum(1 for t in acct["trades"] if t["date"][:7] == m)})
        pv, pb = v, b
    return rows


def report(acct, rule_stats=None, st=None):
    eq, closed = acct["equity"], [t for t in acct["trades"] if t.get("pnl") is not None]
    days, n = len(eq), len(closed)
    wins, losses = [t["pnl"] for t in closed if t["pnl"] > 0], [t["pnl"] for t in closed if t["pnl"] <= 0]
    if n >= 100 and days >= 250:
        level = "樣本較充足：結果有一定參考價值"
    elif n >= 30 and days >= 120:
        level = "樣本初步足夠：可以參考，但仍可能受運氣影響"
    else:
        level = "樣本不足：目前的成績多半是運氣，請不要據此下結論"
    notes, by = [], {}
    for t in closed:
        d = by.setdefault(t.get("type") or "其他", {"type": t.get("type") or "其他", "n": 0, "pnl": 0.0})
        d["n"] += 1
        d["pnl"] = round(d["pnl"] + t["pnl"], 2)
    out = {"days": days, "closed": n, "level": level, "notes": notes,
           "by": sorted(by.values(), key=lambda d: -d["n"]), "monthly": monthly(acct)}
    if n >= 5:
        win_rate = len(wins) / n * 100
        avg_win = sum(wins) / len(wins) if wins else 0
        avg_loss = abs(sum(losses) / len(losses)) if losses else 0
        payoff = avg_win / avg_loss if avg_loss else None
        out.update(win_rate=round(win_rate, 1), payoff=round(payoff, 2) if payoff else None)
        notes.append(f"勝率 {win_rate:.0f}%" + (f"，平均賺 {avg_win:,.0f}、平均賠 {avg_loss:,.0f}（賺賠比 {payoff:.2f}）" if payoff else ""))
        if payoff is not None and payoff < 1 and win_rate < 55:
            notes.append("賺賠比低於 1 且勝率不高：賺的時候賺不夠、賠的時候賠太多，需要檢討停利停損。")
        elif payoff is not None and payoff >= 1.5:
            notes.append("賺賠比不錯，即使勝率不高長期也可能有利。")
    early = [t for t in closed if t.get("after5") is not None]
    if len(early) >= 5:
        rate = sum(t["after5"] >= 3 for t in early) / len(early) * 100
        notes.append(f"賣出後 5 日又漲超過 3% 的比例 {rate:.0f}%" + ("：可能常賣太早。" if rate >= 40 else "：賣點大致合理。"))
    if st and "total_return" in st:
        diff = st["total_return"] - st["bench_return"]
        notes.append(f"累積報酬 {st['total_return']}%，同期大盤 ETF {st['bench_return']}%（{'領先' if diff >= 0 else '落後'} {abs(diff):.1f} 個百分點）。")
        notes.append("大盤 ETF 只是一把比較用的尺，代表「什麼都不做、買進抱著」的結果，它也會虧；重點是這套做法承擔的風險值不值得。")
        if len(eq) > 1:
            bench_dd = _mdd([e["bench"] for e in eq])
            notes.append(f"最大回撤 {st['max_drawdown']}%，大盤 ETF 同期 {bench_dd:.1f}%。回撤比大盤小，代表風控有發揮作用。" if st["max_drawdown"] > bench_dd
                         else f"最大回撤 {st['max_drawdown']}%，大盤 ETF 同期 {bench_dd:.1f}%，目前風控沒有比大盤更穩。")
    if rule_stats and st and rule_stats.get("days"):
        notes.append(f"對照組（純均線規則）報酬 {rule_stats['total_return']}%：" +
                     ("阿智目前領先，但要樣本夠多才算數。" if st["total_return"] > rule_stats["total_return"] else "阿智沒有贏過簡單規則，AI 的價值還沒被證明。"))
    return out
