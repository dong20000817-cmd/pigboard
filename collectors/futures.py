# -*- coding: utf-8 -*-
"""期货：大商所生猪全部活跃合约 + 主力日线。

双源：东方财富（合约发现/OHLC/持仓） + 新浪（交易日/结算价/收盘价互校）。
日线：新浪 InnerFuturesNewService.getDailyKLine，换月也能拿到新主力历史。
"""

import json
import re

from collectors.http import get_json, request
from config import EM_FUT_LIST, SINA_FUT

FIELDS = "dm,sc,name,p,zde,zdf,zjsj,vol,ccl,o,h,l"
SINA_DAILY = (
    "https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20_{c}=/"
    "InnerFuturesNewService.getDailyKLine?symbol={c}"
)
HDR_SINA = {"Referer": "https://finance.sina.com.cn"}


def _is_real_contract(code):
    return bool(re.fullmatch(r"lh\d{4}", code))


def fetch_em_contracts():
    url = f"{EM_FUT_LIST}?orderBy=dm&sort=asc&pageSize=500&pageIndex=0&field={FIELDS}&_=1"
    js = get_json(url, headers={"Referer": "https://quote.eastmoney.com/"})
    rows = {}
    for x in js.get("list", []):
        if "生猪" not in x.get("name", ""):
            continue
        code = str(x.get("dm", "")).lower()
        if not _is_real_contract(code):
            continue
        rows[code.upper()] = {
            "code": code.upper(),
            "name": x["name"],
            "close": float(x["p"]),
            "prev_settle": float(x["zjsj"]),
            "change_abs": round(float(x["zde"]), 2),
            "change_pct": round(float(x["zdf"]), 2),
            "open": float(x["o"]),
            "high": float(x["h"]),
            "low": float(x["l"]),
            "volume": int(x["vol"]),
            "open_interest": int(x["ccl"]),
        }
    if not rows:
        raise RuntimeError("未取到生猪合约，东方财富字段可能变更")
    return rows


def fetch_sina(codes):
    if not codes:
        return {}
    url = SINA_FUT + ",".join(f"nf_{c}" for c in codes)
    status, raw = request(url, headers=HDR_SINA)
    if status != 200:
        return {}
    out = {}
    for line in raw.decode("gbk", "replace").splitlines():
        if '="' not in line:
            continue
        code = line.split("=")[0].strip().split("_")[-1].upper()
        parts = line.split('="', 1)[1].rstrip('";\r\n').split(",")
        if len(parts) < 18 or not parts[8]:
            continue
        try:
            out[code] = {
                "close": float(parts[8]),
                "settle": float(parts[9]) if parts[9] else None,
                "prev_settle": float(parts[10]) if parts[10] else None,
                "trade_date": parts[17] or None,
            }
        except (ValueError, IndexError):
            continue
    return out


def fetch_daily(code, limit=60):
    """新浪日线：返回 [[date, close], ...] 升序；失败返回 []。"""
    url = SINA_DAILY.format(c=code)
    status, raw = request(url, headers=HDR_SINA)
    if status != 200:
        return []
    text = raw.decode("utf-8", "replace")
    try:
        body = text[text.index("([") + 1: text.rindex("])") + 1]
        rows = json.loads(body)
    except (ValueError, json.JSONDecodeError):
        return []
    out = []
    for r in rows[-limit:]:
        try:
            out.append([r["d"], float(r["c"])])
        except (KeyError, TypeError, ValueError):
            continue
    return out


def fetch_dce_hogs():
    em = fetch_em_contracts()
    codes = sorted(em)
    sina = fetch_sina(codes)

    contracts, conflicts = [], []
    trade_date = None
    for code in codes:
        row = em[code]
        s = sina.get(code)
        if s:
            if s.get("trade_date"):
                trade_date = max(trade_date or "", s["trade_date"])
            row["settle"] = s.get("settle")
            if abs(s["close"] - row["close"]) > 0.5:
                conflicts.append({"code": code, "em": row["close"], "sina": s["close"]})
                row["close"] = s["close"]
                row["change_abs"] = round(row["close"] - row["prev_settle"], 2)
                row["change_pct"] = (
                    round(row["change_abs"] / row["prev_settle"] * 100, 2) if row["prev_settle"] else None
                )
        else:
            row["settle"] = None
        contracts.append(row)

    contracts = [c for c in contracts if c["open_interest"] > 0]
    if not contracts:
        raise RuntimeError("全部生猪合约持仓为 0")
    main = max(contracts, key=lambda r: r["open_interest"])
    return {
        "trade_date": trade_date,
        "contracts": contracts,
        "main": main["code"],
        "total_oi": sum(c["open_interest"] for c in contracts),
        "total_vol": sum(c["volume"] for c in contracts),
        "conflicts": conflicts,
    }


def build(prev=None):
    d = fetch_dce_hogs()
    main = next(c for c in d["contracts"] if c["code"] == d["main"])
    daily = fetch_daily(d["main"], 60)
    if not daily:
        daily = [[c[0], c[1]] for c in (prev or {}).get("daily", [])]
        if d["trade_date"] and (not daily or daily[-1][0] != d["trade_date"]):
            daily.append([d["trade_date"], main["close"]])
        daily = daily[-60:]

    module = {
        "id": "dce_futures",
        "name": "生猪期货",
        "unit": "元/吨",
        "kind": "market",
        "publisher": "大连商品交易所（东财 + 新浪双源）",
        "freq": "交易日；盘中浏览器直连",
        "trade_date": d["trade_date"],
        "main": d["main"],
        "price": main["close"],
        "prev": main["prev_settle"],
        "chg": round(main["close"] - main["prev_settle"], 2),
        "pct": round((main["close"] - main["prev_settle"]) / main["prev_settle"] * 100, 2)
        if main["prev_settle"]
        else None,
        "open": main["open"],
        "high": main["high"],
        "low": main["low"],
        "contracts": d["contracts"],
        "total_oi": d["total_oi"],
        "total_vol": d["total_vol"],
        "daily": daily,
        "cross_check": {"matched": len(d["contracts"]) - len(d["conflicts"]), "conflicts": d["conflicts"]},
    }
    return module, {"status": "ok", "contracts": len(d["contracts"]), "conflicts": len(d["conflicts"])}
