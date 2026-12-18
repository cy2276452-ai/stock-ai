"""資料檢查層：價格資料看起來不對時，整檔排除，避免被錯誤資料觸發停損或下單。"""
from datetime import date

JUMP = {"TW": 0.20, "US": 0.50}  # 單日漲跌超過這個幅度（且不是分割）視為可疑


def problems(market, bars, now):
    if len(bars) < 2:
        return ["資料不足"]
    out = []
    if any(b["date"] <= a["date"] for a, b in zip(bars, bars[1:])):
        out.append("日期順序錯誤或重複")
    for b in bars[-120:]:
        if b["high"] < b["low"] * 0.999 or b["close"] > b["high"] * 1.005 or b["close"] < b["low"] * 0.995:
            out.append(f"{b['date']} 高低收價互相矛盾")
            break
    w = bars[-121:]
    for a, b in zip(w, w[1:]):
        if not (a.get("split") or b.get("split")) and abs(b["close"] / a["close"] - 1) > JUMP[market]:
            out.append(f"{b['date']} 單日變動 {(b['close'] / a['close'] - 1) * 100:.0f}% 且不是分割，疑似資料錯誤")
            break
    if (now.date() - date.fromisoformat(bars[-1]["date"])).days > 10:
        out.append(f"最後一筆資料是 {bars[-1]['date']}，已經過舊")
    return out


def screen(market, history, now):
    """回傳 (清理後的資料, 異常清單)。異常的股票資料清空，等同沒抓到。"""
    clean, bad = {}, []
    for sym, bars in history.items():
        p = problems(market, bars, now) if bars else []
        clean[sym] = [] if p else bars
        if p:
            bad.append({"symbol": sym, "why": p[0]})
    return clean, bad
