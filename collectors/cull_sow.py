# -*- coding: utf-8 -*-
"""淘汰母猪 / 商品猪 价格比（日度）。

来源：Mysteel 猪业频道首页 → 含「淘汰母猪」的快讯 → 正文价格。

口径（重要）：Mysteel 只在部分快讯里给「NN-NN 折」，其余日子只给价格。
为了做到**每日可更新**，主值按 淘汰母猪价 ÷ 当日全国外三元均价 计算；
快讯里出现「折」时，作为交叉校验一并展示，不参与主值计算，避免两种口径混用。
一篇文章同时给一胎/多胎价时，取多胎（真正的淘汰猪，一胎多作后备母猪）。
"""

import datetime as _dt
import html
import re
import statistics

from collectors.http import request
from config import MYSTEEL_HOG_HOME

HDR = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120 Safari/537.36",
    "Referer": MYSTEEL_HOG_HOME,
}
CST = _dt.timezone(_dt.timedelta(hours=8))


def _get(url, timeout=25):
    status, raw = request(url, headers=HDR, timeout=timeout)
    if status != 200:
        raise RuntimeError(f"HTTP {status} {url}")
    return raw.decode("utf-8", "replace")


def _text(h):
    h = re.sub(r"<script.*?</script>|<style.*?</style>", "", h, flags=re.S)
    h = re.sub(r"<br\s*/?>|</p>|</li>|</h\d>", "\n", h, flags=re.I)
    h = re.sub(r"<[^>]+>", "", h)
    return html.unescape(h)


def discover(limit=12):
    page = _get(MYSTEEL_HOG_HOME)
    seen, out = set(), []
    for m in re.finditer(r'href="(https://(?:ncp|zhuye)\.mysteel\.com/[^"]+)"[^>]*>([^<]{4,60})<', page):
        url, title = m.group(1), html.unescape(m.group(2)).strip()
        if "淘汰母猪" not in title or url in seen:
            continue
        seen.add(url)
        out.append((url, title))
        if len(out) >= limit:
            break
    return out


def _region(title):
    m = re.search(r"Mysteel[：:]\s*(\S{2,4}?)(?:市场|地区)", title)
    return m.group(1) if m else "全国"


def _price(seg):
    """优先多胎价，其次一胎价，最后正文中位数。"""
    multi = re.search(r"多胎[^0-9]{0,16}(\d{1,2}(?:\.\d{1,2})?)", seg)
    first = re.search(r"一胎[^0-9]{0,16}(\d{1,2}(?:\.\d{1,2})?)", seg)
    for m in (multi, first):
        if m:
            try:
                v = float(m.group(1))
                if 3 <= v <= 20:
                    return v
            except ValueError:
                pass
    vals = [float(x) for x in re.findall(r"(\d{1,2}(?:\.\d{1,2})?)\s*元/公斤", seg)]
    vals = [v for v in vals if 3 <= v <= 20]
    return round(statistics.median(vals), 2) if vals else None


def parse_article(url, title):
    txt = _text(_get(url))
    m = re.search(r"(\d{1,2}月\d{1,2}日[^。]{0,200})", txt)
    seg = m.group(1) if m else txt[:300]
    dm = re.search(r"(\d{1,2})月(\d{1,2})日", seg)

    disc = []
    for d in re.finditer(r"(\d{2})(?:\s*[-–~]\s*(\d{2}))?\s*折", seg):
        lo = float(d.group(1))
        hi = float(d.group(2)) if d.group(2) else lo
        if 40 <= lo <= 95 and 40 <= hi <= 95:
            disc.append((lo + hi) / 2)

    return {
        "region": _region(title),
        "price": _price(seg),
        "discount": round(statistics.mean(disc), 1) if disc else None,
        "md": (int(dm.group(1)), int(dm.group(2))) if dm else None,
        "title": title,
        "url": url,
    }


def build(prev=None, spot_value=None, today=None):
    today = today or _dt.datetime.now(CST).date()
    arts = discover()
    if not arts:
        raise RuntimeError("首页未发现淘汰母猪快讯")

    rows, dates = [], []
    for url, title in arts:
        try:
            r = parse_article(url, title)
        except Exception:  # noqa: BLE001
            continue
        if r["md"]:
            try:
                d = _dt.date(today.year, r["md"][0], r["md"][1])
                if abs((d - today).days) <= 10:
                    r["date"] = d.isoformat()
                    dates.append(r["date"])
            except ValueError:
                pass
        rows.append(r)
    if not rows:
        raise RuntimeError("淘汰母猪快讯全部解析失败")

    date_s = max(dates) if dates else today.isoformat()

    # 同一地区按发布时间只留最新一条（首页已是倒序）
    by_region, uniq = set(), []
    for r in rows:
        if r["region"] in by_region:
            continue
        by_region.add(r["region"])
        uniq.append(r)

    # 只用当天的价格，避免把昨天的价格算进今天
    fresh = [r for r in uniq if r.get("date") == date_s and r["price"]]
    use = fresh or [r for r in uniq if r["price"]][:4]
    prices = [r["price"] for r in use]
    if not prices or not spot_value:
        raise RuntimeError("无可用淘汰母猪价格")

    value = round(statistics.median(prices) / spot_value * 100, 1)
    discounts = [r["discount"] for r in uniq if r["discount"]]

    series = [[x[0], x[1]] for x in (prev or {}).get("series", [])]
    if series and series[-1][0] == date_s:
        series[-1][1] = value
    else:
        series.append([date_s, value])
    series = series[-90:]
    prev_val = series[-2][1] if len(series) > 1 else value

    module = {
        "id": "cull_sow_ratio",
        "name": "淘汰母猪 / 商品猪",
        "unit": "%",
        "kind": "third_party",
        "publisher": "上海钢联 Mysteel",
        "freq": "日度（10:00–14:00 陆续发布）",
        "date": date_s,
        "value": value,
        "prev": prev_val,
        "median_price": round(statistics.median(prices), 2),
        "spot_used": spot_value,
        "discount_ref": round(statistics.mean(discounts), 1) if discounts else None,
        "source_kind": "national_ratio",
        "regions": [
            {"name": r["region"], "price": r["price"], "discount": r["discount"], "date": r.get("date"), "title": r["title"], "url": r["url"]}
            for r in uniq
        ],
        "series": series,
    }
    return module, {"status": "ok", "articles": len(rows), "fresh": len(fresh), "regions": len(uniq)}
