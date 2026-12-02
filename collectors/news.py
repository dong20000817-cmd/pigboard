# -*- coding: utf-8 -*-
"""每日 07:00 养殖晨报。

来源（全部实测可用）：
  * 东方财富全站搜索（企业名 / 行业词），标题必须含实体名，防串味
  * 东方财富个股公告 API（精确）
  * 新浪财经 7×24 快讯（按行业关键词过滤）
"""

import datetime as _dt
import html
import json
import re
import urllib.parse

from collectors.http import get_json, request
from config import NEWS_COMPANIES, NEWS_INDUSTRY_KEYWORDS

SEARCH = "https://search-api-web.eastmoney.com/search/jsonp?cb=cz&param="
ANNOUNCE = (
    "https://np-anotice-stock.eastmoney.com/api/security/ann"
    "?sr=-1&page_size=8&page_index=1&ann_type=A&client_source=web&stock_list={code}"
)
PIG_WORDS = ("猪", "养殖", "屠宰", "能繁", "仔猪", "猪肉", "饲料", "牧原", "温氏", "海大",
             "新希望", "神农", "大北农", "唐人神", "新五丰", "天邦", "巨星", "华统", "京基智农",
             "东瑞", "金新农", "正邦", "中粮")

SINA_FEED = "https://zhibo.sina.com.cn/api/zhibo/feed?page=1&page_size=60&zhibo_id=152&tag_id=0&dire=f&dpc=1"
HDR = {"Referer": "https://so.eastmoney.com/"}
CST = _dt.timezone(_dt.timedelta(hours=8))


def _search(kw, size=10, sort="default"):
    param = {
        "uid": "",
        "keyword": kw,
        "type": ["cmsArticleWebOld"],
        "client": "web",
        "clientType": "web",
        "clientVersion": "curr",
        "param": {
            "cmsArticleWebOld": {
                "searchScope": "default",
                "sort": sort,
                "pageIndex": 1,
                "pageSize": size,
                "preTag": "",
                "postTag": "",
            }
        },
    }
    url = SEARCH + urllib.parse.quote(json.dumps(param, ensure_ascii=False))
    status, raw = request(url, headers=HDR, timeout=20)
    if status != 200:
        return []
    m = re.search(r"cz\((.*)\)\s*$", raw.decode("utf-8", "ignore"), re.S)
    if not m:
        return []
    try:
        return json.loads(m.group(1)).get("result", {}).get("cmsArticleWebOld") or []
    except json.JSONDecodeError:
        return []


def _clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s or ""))).strip()


def _item(title, date, url, tag, content=""):
    return {
        "title": _clean(title)[:120],
        "date": (date or "")[:16],
        "url": url,
        "tag": tag,
        "summary": _clean(content)[:120],
    }


def _within(date_s, days, now):
    try:
        d = _dt.datetime.fromisoformat(date_s[:19].replace(" ", "T"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=CST)
        return (now - d).total_seconds() <= days * 86400
    except ValueError:
        return False


def collect(now=None, max_items=60):
    now = now or _dt.datetime.now(CST)
    items = []

    for code, name in NEWS_COMPANIES:
        core = re.sub(r"(股份|集团|科技|生物)$", "", name)
        try:
            for r in _search(name, 8)[:6]:
                if core not in r.get("title", ""):
                    continue
                if not _within(r.get("date", ""), 3, now):
                    continue
                items.append(_item(r["title"], r["date"], r.get("url", ""), name, r.get("content")))
        except Exception:  # noqa: BLE001
            continue

    for kw in ("生猪价格", "生猪 产能", "饲料 原料"):
        try:
            for r in _search(kw, 12)[:8]:
                if not _within(r.get("date", ""), 2, now):
                    continue
                if not any(k in r.get("title", "") for k in NEWS_INDUSTRY_KEYWORDS):
                    continue
                items.append(_item(r["title"], r["date"], r.get("url", ""), "行业", r.get("content")))
        except Exception:  # noqa: BLE001
            continue

    for code, name in NEWS_COMPANIES:
        try:
            js = get_json(ANNOUNCE.format(code=code), headers={"Referer": "https://data.eastmoney.com/"})
            for a in (js.get("data", {}).get("list") or [])[:3]:
                title = a.get("title", "")
                date = (a.get("display_time") or a.get("notice_date") or "")[:16].replace("T", " ")
                if not _within(date, 2, now):
                    continue
                items.append(
                    _item(
                        title,
                        date,
                        "https://data.eastmoney.com/notices/detail/%s/%s.html" % (code, a.get("art_code", "")),
                        name + "·公告",
                    )
                )
        except Exception:  # noqa: BLE001
            continue

    try:
        js = get_json(SINA_FEED, headers={"Referer": "https://finance.sina.com.cn/7x24/"})
        for it in (js.get("result", {}).get("data", {}).get("feed", {}).get("list") or [])[:60]:
            title = _clean(it.get("rich_text", ""))
            if not any(k in title for k in NEWS_INDUSTRY_KEYWORDS):
                continue
            if not any(k in title for k in PIG_WORDS):
                continue
            items.append(
                {
                    "title": title[:120],
                    "date": (it.get("create_time") or "")[:16],
                    "url": "https://finance.sina.com.cn/7x24/",
                    "tag": "快讯",
                    "summary": "",
                }
            )
    except Exception:  # noqa: BLE001
        pass

    # 去重：标题归一化后取最早出现（同一条被多次抓到）
    seen, uniq = set(), []
    for it in items:
        key = re.sub(r"[\s\W]+", "", it["title"])[:40]
        if not key or key in seen:
            continue
        seen.add(key)
        uniq.append(it)
    uniq.sort(key=lambda x: x["date"], reverse=True)
    uniq = uniq[:max_items]

    return {
        "generated_at": now.isoformat(timespec="seconds"),
        "date": now.date().isoformat(),
        "items": uniq,
        "counts": {
            "total": len(uniq),
            "industry": sum(1 for x in uniq if x["tag"] == "行业"),
            "company": sum(1 for x in uniq if x["tag"] not in ("行业", "快讯")),
        },
    }
