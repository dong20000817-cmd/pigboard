# -*- coding: utf-8 -*-
"""把采集结果写回 GitHub（Pages 的数据源）。

只用一个文件：web/data/latest.json。手机端读 raw.githubusercontent.com，
盘中行情由浏览器直连东方财富，不经过这里。
"""

import base64
import json
import os
import urllib.error
import urllib.request

REPO = os.environ.get("PIGBOARD_REPO", "")
BRANCH = os.environ.get("PIGBOARD_BRANCH", "main")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
PATH = "web/data/latest.json"
API = "https://api.github.com/repos/{repo}/contents/{path}"
RAW = "https://raw.githubusercontent.com/{repo}/{branch}/{path}"
UA = {"User-Agent": "pigboard-bot"}


def _req(url, token=None, method="GET", payload=None):
    headers = dict(UA)
    headers["Accept"] = "application/vnd.github+json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, r.read().decode("utf-8", "ignore")


def fetch_prev():
    if not REPO:
        return {}
    url = RAW.format(repo=REPO, branch=BRANCH, path=PATH)
    try:
        status, body = _req(url + f"?t={os.urandom(4).hex()}")
        if status == 200:
            return json.loads(body)
    except Exception:  # noqa: BLE001 - 首次部署没有文件是正常的
        pass
    return {}


def push(data, message=None):
    if not (REPO and TOKEN):
        raise RuntimeError("缺少 PIGBOARD_REPO / GITHUB_TOKEN")
    url = API.format(repo=REPO, path=PATH)
    sha = None
    try:
        status, body = _req(url, token=TOKEN)
        if status == 200:
            sha = json.loads(body).get("sha")
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise

    content = base64.b64encode(json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")).decode()
    payload = {"message": message or f"data: {data.get('version', '')}", "content": content, "branch": BRANCH}
    if sha:
        payload["sha"] = sha
    status, body = _req(url, token=TOKEN, method="PUT", payload=payload)
    return status == 200 or status == 201
