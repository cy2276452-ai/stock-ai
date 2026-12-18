"""把使用者輸入的代號或名稱轉成 Yahoo 股票代號。"""
import re, sys
import requests
import yfinance as yf

ALIASES = {"蘋果": "AAPL", "微軟": "MSFT", "輝達": "NVDA", "特斯拉": "TSLA", "超微": "AMD", "亞馬遜": "AMZN",
           "谷歌": "GOOGL", "臉書": "META", "博通": "AVGO", "英特爾": "INTC", "美光": "MU", "網飛": "NFLX",
           "台積電ADR": "TSM", "APPLE": "AAPL", "NVIDIA": "NVDA", "TESLA": "TSLA", "GOOGLE": "GOOGL",
           "AMAZON": "AMZN", "MICROSOFT": "MSFT"}
SOURCES = [("https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL", "Code", "Name", ".TW"),
           ("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes", "SecuritiesCompanyCode", "CompanyName", ".TWO")]


def tw_list():
    """回傳 {代號: (Yahoo代號, 名稱)}，抓不到就回傳空的。"""
    out = {}
    for url, code, name, suffix in SOURCES:
        try:
            for row in requests.get(url, timeout=30).json():
                out.setdefault(row[code].strip(), (row[code].strip() + suffix, row[name].strip()))
        except Exception as e:
            print(f"台股清單抓取失敗: {e}", file=sys.stderr)
    return out


def tw_hot(n):
    """上市櫃成交金額最大的 n 檔個股（不含 ETF、權證），回傳 {Yahoo代號: 名稱}。"""
    rows = []
    for url, code, name, suffix in SOURCES:
        try:
            for r in requests.get(url, timeout=30).json():
                c = r[code].strip()
                if len(c) == 4 and c.isdigit() and not c.startswith("00"):
                    value = str(r.get("TradeValue") or r.get("TransactionAmount") or "0").replace(",", "")
                    rows.append((float(value or 0), c + suffix, r[name].strip()))
        except Exception as e:
            print(f"台股掃描失敗: {e}", file=sys.stderr)
    return {s: nm for v, s, nm in sorted(rows, reverse=True)[:n] if v > 0}


def exists(symbol):
    try:
        return not yf.Ticker(symbol).history(period="5d").empty
    except Exception:
        return False


def lookup(text, listed):
    """回傳 (市場, 代號, 名稱)，認不出來回傳 None。"""
    t = text.replace("臺", "台").strip()
    key = t.upper()
    if key in ALIASES:
        return "US", ALIASES[key], t
    if re.fullmatch(r"\d{4,6}[A-Z]?(\.TWO?)?", key):
        code = key.split(".")[0]
        if code in listed:
            return ("TW",) + listed[code]
        for symbol in ([key] if "." in key else [code + ".TW", code + ".TWO"]):
            if exists(symbol):
                return "TW", symbol, code
        return None
    if re.search(r"[\u4e00-\u9fff]", t):
        norm = [(s, n, n.replace("臺", "台")) for s, n in listed.values()]
        hits = [x for x in norm if x[2] == t] or [x for x in norm if x[2].startswith(t)]
        return ("TW", hits[0][0], hits[0][1]) if len(hits) == 1 else None
    if re.fullmatch(r"[A-Z][A-Z.\-]{0,5}", key) and exists(key):
        return "US", key, key
    try:
        for q in yf.Search(t, max_results=5).quotes:
            if q.get("quoteType") in ("EQUITY", "ETF") and "." not in q["symbol"]:
                return "US", q["symbol"], q.get("shortname", q["symbol"])
    except Exception as e:
        print(f"搜尋 {t} 失敗: {e}", file=sys.stderr)
    return None


def watchlist(path, cache):
    """讀清單檔。認過的項目存在 cache，之後不用再查。"""
    with open(path, encoding="utf-8-sig") as f:
        lines = [x.split("#")[0].strip() for x in f]
    lines = [x for x in lines if x]
    listed = tw_list() if any(x not in cache for x in lines) else {}
    result, unknown = {"TW": {}, "US": {}}, []
    for text in lines:
        found = cache.get(text) or lookup(text, listed)
        if found:
            cache[text] = list(found)
            result[found[0]][found[1]] = found[2]
        else:
            unknown.append(text)
    return result, unknown
