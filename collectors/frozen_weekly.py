# -*- coding: utf-8 -*-
"""冻品库容率（第三方周度，多机构分开存）。

没有官方口径，也没有免费结构化 API。可稳定拿到的是券商/期货日报里引用
第三方机构（钢联 / 涌益 / 卓创）的周度数值。策略：

1. 东财全站搜索按关键词找近 14 天文章；
2. 抓正文，只认「(冷冻猪肉)库容率 … NN.NN%」明确表述；
3. 机构归属只认同句（前 60 字）出现的名字，不做跨段推断；认不出就归 unknown；
4. 每个机构单独一条序列，绝不平均、不互相替换；头部取最新一条。
"""

import datetime as _dt
import html
import json
import re
import urllib.parse

from collectors.http import request
from config import PUBLISHERS

SEARCH = "https://search-api-web.eastmoney.com/search/jsonp?cb=cz&param="
QUERIES = ["冻品库容率", "冻品库存 生猪", "生猪周报 库容率", "库容率 屠企"]
HDR = {"Referer": "https://so.eastmoney.com/"}
VAL_RE = re.compile(r"(?:冻品|冷冻猪肉|猪肉)?\s*库容率[^0-9%]{0,12}(\d{1,2}(?:\.\d{1,2})?)\s*%")
DATE_RE = re.compile(r"(\d{1,2})月(\d{1,2})日")
CST = _dt.timezone(_dt.timedelta(hours=8))

# 首次部署的种子值（来自历史看板已核实的公开披露），之后由采集器滚动更新
SEED = [
    {"pid": "yongyi", "value": 21.16, "date": "2026-11-29", "url": ""},
    {"pid": "mysteel", "value": 31.23, "date": "2026-11-08", "url": ""},
    {"pid": "sci", "value": 26.49, "date": "2026-10-29", "url": ""},
]


def _search(kw, size=20):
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
                "sort": "time",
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


def _article_text(url):
    status, raw = request(url, headers=HDR, timeout=25)
    if status != 200:
        return ""
    t = raw.decode("utf-8", "ignore")
    t = re.sub(r"<script.*?</script>|<style.*?</style>", "", t, flags=re.S)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", html.unescape(t))


def _publisher(ctx):
    for pid, label, words in PUBLISHERS:
        if any(w in ctx for w in words):
            return pid, label
    return "unknown", "未标注机构"


def _parse(text, pub_date):
    out = []
    for m in VAL_RE.finditer(text):
        try:
            val = float(m.group(1))
        except ValueError:
            continue
        if not 5 <= val <= 60:
            continue
        pid, label = _publisher(text[max(0, m.start() - 60): m.start()])
        dm = DATE_RE.search(text[max(0, m.start() - 40): m.start()])
        date = pub_date
        if dm:
            try:
                d = _dt.date(pub_date.year, int(dm.group(1)), int(dm.group(2)))
                if 0 <= (pub_date - d).days <= 20:
                    date = d
            except ValueError:
                pass
        out.append({"pid": pid, "label": label, "value": val, "date": date.isoformat()})
    return out


def build(prev=None, today=None):
    today = today or _dt.datetime.now(CST).date()

    # 1) 继承上一期（含各机构序列）
    sources = {}
    for s in (prev or {}).get("sources", []):
        sources[s["id"]] = {
            "id": s["id"],
            "label": s["label"],
            "series": [[x[0], x[1]] for x in s.get("series", [])],
        }
    if not sources:
        labels = dict((p[0], p[1]) for p in PUBLISHERS)
        for s in SEED:
            sources[s["pid"]] = {"id": s["pid"], "label": labels[s["pid"]], "series": [[s["date"], s["value"]]]}

    # 2) 抓新数据
    seen_urls, records, latest_article = set(), [], None
    for kw in QUERIES:
        for it in _search(kw):
            url = it.get("url") or ""
            pub = (it.get("date") or "")[:10]
            if not url or url in seen_urls or not pub:
                continue
            try:
                pub_date = _dt.date.fromisoformat(pub)
            except ValueError:
                continue
            if abs((pub_date - today).days) > 14:
                continue
            seen_urls.add(url)
            text = _article_text(url)
            if "生猪" not in text and "猪肉" not in text:
                continue
            got = _parse(text, pub_date)
            if got:
                latest_article = {"title": it.get("title", ""), "url": url, "date": pub}
                for r in got:
                    r["url"] = url
                    r["title"] = it.get("title", "")
                    records.append(r)
            if len(seen_urls) >= 24:
                break

    # 3) 合并：同机构同日期取一条
    for r in records:
        s = sources.setdefault(r["pid"], {"id": r["pid"], "label": r["label"], "series": []})
        series = {x[0]: x[1] for x in s["series"]}
        series[r["date"]] = r["value"]
        s["series"] = [[d, v] for d, v in sorted(series.items())][-26:]
        s["url"] = r["url"]
        s["title"] = r["title"]

    live = [s for s in sources.values() if s["series"]]
    if not live:
        raise RuntimeError("没有任何冻品库容率数据")

    out = []
    for s in live:
        last = s["series"][-1]
        prev_val = s["series"][-2][1] if len(s["series"]) > 1 else None
        out.append(
            {
                "id": s["id"],
                "label": s["label"],
                "value": last[1],
                "prev": prev_val,
                "date": last[0],
                "series": s["series"],
                "url": s.get("url", ""),
                "title": s.get("title", ""),
            }
        )
    out.sort(key=lambda s: (s["date"], s["id"] != "unknown"), reverse=True)
    primary = next((s for s in out if s["id"] != "unknown"), out[0])

    module = {
        "id": "frozen_inventory",
        "name": "冻品库容率",
        "unit": "%",
        "kind": "third_party",
        "publisher": primary["label"],
        "freq": "周度（底层为周度样本调研）",
        "date": primary["date"],
        "value": primary["value"],
        "prev": primary["prev"],
        "series": primary["series"],
        "sources": out,
        "article": latest_article,
    }
    return module, {"status": "ok", "publishers": len(out), "new_records": len(records)}
