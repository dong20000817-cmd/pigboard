# -*- coding: utf-8 -*-
"""采集编排：本地命令行与云函数共用。

设计要点
--------
* 每个模块独立 try/except：失败就沿用上一期，并把失败写进 health，
  绝不因为一个源挂掉就整页报警或清空数据。
* 输出单一 JSON（web/data/latest.json），前端只依赖这一个文件 + 盘中直连行情。
"""

import datetime as _dt
import json
import os
import traceback

from collectors import cull_sow, frozen_weekly, futures, news, spot

CST = _dt.timezone(_dt.timedelta(hours=8))
SCHEMA_VERSION = 2


def _now():
    return _dt.datetime.now(CST)


def _health(status, **kw):
    d = {"status": status, "checked_at": _now().isoformat(timespec="seconds")}
    d.update(kw)
    return d


def _fallback(prev_module, err, source):
    m = dict(prev_module or {})
    m["stale"] = True
    return m, _health(
        "stale",
        source=source,
        error=f"{type(err).__name__}: {err}",
        last_value_date=(prev_module or {}).get("date") or (prev_module or {}).get("stat_date"),
    )


def run(prev=None, job="all", with_news=True):
    prev = prev or {}
    prev_modules = prev.get("modules", {})
    modules, health = {}, {}

    # 1) 现货
    try:
        modules["hog_spot"], health["hog_spot"] = spot.build(prev_modules.get("hog_spot"))
    except Exception as e:  # noqa: BLE001
        modules["hog_spot"], health["hog_spot"] = _fallback(prev_modules.get("hog_spot"), e, "玄田数据")

    # 2) 期货
    try:
        modules["dce_futures"], health["dce_futures"] = futures.build(prev_modules.get("dce_futures"))
    except Exception as e:  # noqa: BLE001
        modules["dce_futures"], health["dce_futures"] = _fallback(prev_modules.get("dce_futures"), e, "东财/新浪")

    # 3) 淘汰母猪比（依赖当日全国均价）
    spot_value = (modules.get("hog_spot") or {}).get("value") or (prev_modules.get("hog_spot") or {}).get("value")
    try:
        modules["cull_sow_ratio"], health["cull_sow_ratio"] = cull_sow.build(
            prev_modules.get("cull_sow_ratio"), spot_value=spot_value
        )
    except Exception as e:  # noqa: BLE001
        modules["cull_sow_ratio"], health["cull_sow_ratio"] = _fallback(
            prev_modules.get("cull_sow_ratio"), e, "Mysteel 猪业快讯"
        )

    # 4) 冻品
    try:
        modules["frozen_inventory"], health["frozen_inventory"] = frozen_weekly.build(
            prev_modules.get("frozen_inventory")
        )
    except Exception as e:  # noqa: BLE001
        modules["frozen_inventory"], health["frozen_inventory"] = _fallback(
            prev_modules.get("frozen_inventory"), e, "第三方周度"
        )

    # 5) 能繁：官方季度，直接沿用上一期
    sow = prev_modules.get("sow_inventory")
    if sow:
        modules["sow_inventory"] = sow
        health["sow_inventory"] = _health("ok", note="季度发布，沿用上一期")

    if not sow:
        # 首次部署：用随包种子，避免首页缺一块
        try:
            with open(os.path.join(os.path.dirname(__file__), "seed", "sow.json"), encoding="utf-8") as f:
                modules["sow_inventory"] = json.load(f)
            health["sow_inventory"] = _health("ok", note="官方季度数据（种子）")
        except OSError:
            pass

    # 6) 新闻（每天 07:00 生成一次）
    news_block = prev.get("news") or {}
    if with_news:
        try:
            news_block = news.collect()
            health["news"] = _health("ok", items=news_block["counts"]["total"])
        except Exception as e:  # noqa: BLE001
            health["news"] = _health("error", source="东财/新浪", error=f"{type(e).__name__}: {e}")

    for _k, _v in health.items():
        _v.setdefault("checked_at", _now().isoformat(timespec="seconds"))

    return {
        "schema": SCHEMA_VERSION,
        "generated_at": _now().isoformat(timespec="seconds"),
        "job": job,
        "modules": modules,
        "news": news_block,
        "health": health,
        "version": _now().strftime("%Y%m%d%H%M"),
    }


def main(argv=None):
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--job", default="all")
    ap.add_argument("--prev", default=os.path.join(os.path.dirname(__file__), "data", "latest.json"))
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "web", "data", "latest.json"))
    ap.add_argument("--no-news", action="store_true")
    args = ap.parse_args(argv)

    prev = {}
    if os.path.exists(args.prev):
        with open(args.prev, "r", encoding="utf-8") as f:
            prev = json.load(f)

    data = run(prev, args.job, with_news=not args.no_news)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: v.get("status") for k, v in data["health"].items()}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
