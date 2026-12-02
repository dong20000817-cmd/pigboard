# -*- coding: utf-8 -*-
"""腾讯云 SCF 入口。

定时器触发，event 形如 {"job": "all"}（也可在控制台手动测试）。
流程：读上一期 → 采集 → 写回 GitHub。失败不抛异常，返回结构化结果供告警使用。
"""

import json
import traceback

import job
import publish


def main_handler(event, context):
    event = event or {}
    if isinstance(event, str):
        try:
            event = json.loads(event)
        except json.JSONDecodeError:
            event = {}
    job_name = event.get("job", "all")
    dry_run = bool(event.get("dry_run"))

    result = {"job": job_name, "ok": False}
    try:
        prev = publish.fetch_prev()
        data = job.run(prev, job=job_name, with_news=job_name in ("all", "news"))
        result["generated_at"] = data["generated_at"]
        result["health"] = {k: v.get("status") for k, v in data["health"].items()}
        if dry_run:
            result["ok"] = True
            result["dry_run"] = True
            return result
        result["pushed"] = publish.push(data)
        result["ok"] = bool(result["pushed"])
    except Exception as e:  # noqa: BLE001 - 定时任务必须返回而不是崩
        result["error"] = f"{type(e).__name__}: {e}"
        result["trace"] = traceback.format_exc()[-1200:]
    return result
