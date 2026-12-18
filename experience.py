"""歷史經驗庫：用實際股價計算每個重大事件後，大盤與各類股的反應。"""
import hashlib, json

PROXIES = {"TW": {"大盤": "^TWII", "半導體(台積電)": "2330.TW", "航運(長榮)": "2603.TW", "金融(富邦金)": "2881.TW", "塑化(台塑)": "1301.TW"},
           "US": {"大盤": "^GSPC", "半導體": "^SOX", "能源(XOM)": "XOM", "金融(JPM)": "JPM", "防禦消費(WMT)": "WMT"}}


def reaction(bars, date):
    """事件日前最後收盤起算，之後 5、20、60 個交易日的漲跌%。資料不足回傳 None。"""
    before = [i for i, b in enumerate(bars) if b["date"] < date]
    if not before or before[-1] + 5 >= len(bars):
        return None
    i = before[-1]
    # 資料起點晚於事件（中間隔太久）不算
    if int(date[:4]) - int(bars[i]["date"][:4]) > 1:
        return None
    return {f"{n}日": round((bars[i + n]["close"] / bars[i]["close"] - 1) * 100, 1) if i + n < len(bars) else None
            for n in (5, 20, 60)}


def build(path, cache, get_history):
    """事件檔沒變就沿用快取。"""
    with open(path, encoding="utf-8-sig") as f:
        text = f.read()
    stamp = hashlib.sha256(text.encode()).hexdigest()
    if cache.get("stamp") == stamp and all(cache.get(m) for m in PROXIES):
        return cache
    out = {"stamp": stamp}
    for market, proxies in PROXIES.items():
        series = {name: get_history(sym, "max") for name, sym in proxies.items()}
        rows = []
        for e in json.loads(text):
            moves = {n: r for n, b in series.items() if (r := reaction(b, e["date"]))}
            if moves:
                rows.append({"date": e["date"], "event": e["event"], "note": e.get("lesson_hint", ""), "moves": moves})
        out[market] = rows if series["大盤"] else []
    return out
