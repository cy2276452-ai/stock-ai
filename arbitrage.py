"""套利觀察：台積電 ADR（TSM）折算台幣後，相對台股 2330 的溢價。只做觀察，不自動下單。"""


def adr_premium(tsm, tw, fx, ratio=5):
    """1 張 ADR = 5 股台積電普通股。回傳目前溢價%、近 60 日平均與偏離程度（z 分數）。資料不足回傳 None。"""
    tw_by = {b["date"]: b["close"] for b in tw}
    fx_sorted = sorted((b["date"], b["close"]) for b in fx)
    rows, j, last = [], 0, None
    for b in tsm:
        d = b["date"]
        while j < len(fx_sorted) and fx_sorted[j][0] <= d:
            last = fx_sorted[j][1]
            j += 1
        if d in tw_by and tw_by[d] > 0 and last:
            rows.append((d, (b["close"] * last / (ratio * tw_by[d]) - 1) * 100))
    if len(rows) < 40:
        return None
    vals = [v for _, v in rows[-60:]]
    mean = sum(vals) / len(vals)
    sd = (sum((v - mean) ** 2 for v in vals) / (len(vals) - 1)) ** 0.5
    z = (vals[-1] - mean) / sd if sd else 0.0
    side = "ADR 比平常貴（美股較樂觀）" if z > 0 else "ADR 比平常便宜（美股較悲觀）"
    note = "落在正常範圍" if abs(z) < 1 else f"有點偏離：{side}" if abs(z) < 2 else f"明顯偏離：{side}"
    return {"asof": rows[-1][0], "premium": round(vals[-1], 2), "avg": round(mean, 2), "z": round(z, 2), "note": note}
