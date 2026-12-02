# -*- coding: utf-8 -*-
"""现货：全国外三元均价（玄田数据），带重试与降级。

云函数跑在上海，直连该站正常；若失败，调用方保留上一期并标记滞后，
不再整页报警（告警收敛到 health）。
"""

from collectors.http import get_json, post_json
from config import SPOT_API, SPOT_HISTORY_API, SPOT_REFERER

HDR = {"Referer": SPOT_REFERER, "X-Requested-With": "XMLHttpRequest"}


def fetch_national_spot():
    js = post_json(SPOT_API, {"ptype": 1, "areano": -1}, headers=HDR)
    if js.get("code") != 200:
        raise RuntimeError(f"玄田接口异常: {js.get('msg')}")
    d = js["data"]
    cur = float(d["pigprice"])
    chg = float(d["pigprice_ud"])
    prev = round(cur - chg, 4)
    return {
        "stat_date": d["pricedate"],
        "value": cur,
        "prev_value": prev,
        "change_abs": round(chg, 2),
        "change_pct": round(chg / prev * 100, 2) if prev else None,
        "yoy": d.get("pigprice_tb"),
        "mom": d.get("pigprice_hb"),
        "extras": {
            "内三元": {"value": float(d["pig_in"]), "change": float(d["pig_in_ud"])},
            "土杂猪": {"value": float(d["pig_local"]), "change": float(d["pig_local_ud"])},
            "玉米": {"value": float(d["maizeprice"]), "change": float(d["maizeprice_ud"]), "unit": "元/吨"},
            "豆粕": {"value": float(d["bean"]), "change": float(d["bean_ud"]), "unit": "元/吨"},
            "猪粮比": {"value": d.get("pigfoodratio")},
        },
    }


def fetch_spot_history():
    """近 12 个月日度序列（同发行人同口径）。"""
    js = post_json(SPOT_HISTORY_API, {"ptype": 1, "areano": -1, "datetype": 0}, headers=HDR)
    if js.get("code") != 200:
        raise RuntimeError(f"玄田历史接口异常: {js.get('msg')}")
    rows, seen = [], set()
    for x in js.get("data") or []:
        d = str(x.get("pricedate") or "").strip()
        try:
            v = float(x.get("pigprice"))
        except (TypeError, ValueError):
            continue
        if not d or d in seen or v <= 0:
            continue
        seen.add(d)
        rows.append({"date": d, "value": v})
    rows.sort(key=lambda r: r["date"])
    if len(rows) < 30:
        raise RuntimeError(f"历史序列过短（{len(rows)} 条）")
    return rows


def window_stats(series, windows=(7, 30, 90)):
    from datetime import date as _date

    if not series:
        return {}
    pts = [(r["date"], r["value"]) for r in series]
    by_date = dict(pts)
    last_date_s, last_val = pts[-1]
    last_date = _date.fromisoformat(last_date_s)
    out = {}
    for n in windows:
        target_s = _date.fromordinal(last_date.toordinal() - n).isoformat()
        earlier = [d for d, _ in pts if d <= target_s]
        if not earlier:
            out[str(n)] = {"window": n, "available": False}
            continue
        base_date = earlier[-1]
        base_val = by_date[base_date]
        span = [v for d, v in pts if d >= base_date]
        diff = round(last_val - base_val, 4)
        out[str(n)] = {
            "window": n,
            "available": True,
            "start_date": base_date,
            "start_value": base_val,
            "end_date": last_date_s,
            "end_value": last_val,
            "change_abs": diff,
            "change_pct": round(diff / base_val * 100, 2) if base_val else None,
            "high": max(span),
            "low": min(span),
            "points": len(span),
        }
    return out


def build(prev=None):
    """返回 (module, health)。失败时抛异常，由调用方决定保留旧值。"""
    d = fetch_national_spot()
    series, hist_err = [], None
    try:
        series = [[r["date"], r["value"]] for r in fetch_spot_history()]
    except Exception as e:  # noqa: BLE001
        hist_err = f"{type(e).__name__}: {e}"
        if prev and prev.get("series"):
            series = [[r[0], r[1]] for r in prev["series"]]
            if not any(r[0] == d["stat_date"] for r in series):
                series.append([d["stat_date"], d["value"]])
            series = series[-120:]

    windows = window_stats([{"date": r[0], "value": r[1]} for r in series] if series else [])
    module = {
        "id": "hog_spot",
        "name": "全国外三元生猪均价",
        "unit": "元/公斤",
        "kind": "market",
        "publisher": "中国养猪网（玄田数据）",
        "freq": "日度",
        "stat_date": d["stat_date"],
        "value": d["value"],
        "prev": d["prev_value"],
        "chg": d["change_abs"],
        "pct": d["change_pct"],
        "yoy": d.get("yoy"),
        "mom": d.get("mom"),
        "pig_feed_ratio": float(d["extras"]["猪粮比"]["value"] or 0),
        "extras": d["extras"],
        "series": series[-120:],
        "windows": windows,
        "history_error": hist_err,
    }
    return module, {"status": "ok", "series_points": len(series)}
