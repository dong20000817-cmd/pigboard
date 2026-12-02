#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""腾讯云 SCF 部署脚本（一次性配置，之后不用再碰控制台）。

用法：
  python3 deploy/deploy.py env          # 生成凭据文件模板
  python3 deploy/deploy.py check        # 检查凭据与函数是否存在
  python3 deploy/deploy.py deploy       # 上传代码 + 环境变量 + 定时触发器
  python3 deploy/deploy.py invoke       # 云端手动跑一次（dry_run）

凭据文件：~/.config/pigboard/tencent.json
  {
    "secret_id": "AKID...",
    "secret_key": "...",
    "region": "ap-shanghai",
    "repo": "owner/pigboard",
    "github_token": "github_pat_..."
  }
"""

import base64
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "libs"))

CONF = os.environ.get("PIGBOARD_CONF") or os.path.expanduser("~/.config/pigboard/tencent.json")
FUNC = os.environ.get("PIGBOARD_FUNC", "pigboard-collect")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_conf():
    if not os.path.exists(CONF):
        sys.exit(f"缺少凭据文件 {CONF}，先运行 deploy.py env")
    with open(CONF, encoding="utf-8") as f:
        c = json.load(f)
    missing = [k for k in ("secret_id", "secret_key", "repo", "github_token") if not c.get(k)]
    if missing:
        sys.exit(f"凭据文件缺字段: {', '.join(missing)}")
    c.setdefault("region", "ap-shanghai")
    return c


def client(conf):
    from tencentcloud.common import credential
    from tencentcloud.common.profile.client_profile import ClientProfile
    from tencentcloud.common.profile.http_profile import HttpProfile
    from tencentcloud.scf.v20180416 import scf_client

    hp = HttpProfile()
    hp.endpoint = "scf.tencentcloudapi.com"
    cp = ClientProfile()
    cp.httpProfile = hp
    return scf_client.ScfClient(credential.Credential(conf["secret_id"], conf["secret_key"]), conf["region"], cp)


def env_vars(conf):
    return [
        {"Key": "PIGBOARD_REPO", "Value": conf["repo"]},
        {"Key": "PIGBOARD_BRANCH", "Value": conf.get("branch", "main")},
        {"Key": "GITHUB_TOKEN", "Value": conf["github_token"]},
    ]


def cmd_env():
    os.makedirs(os.path.dirname(CONF), exist_ok=True)
    if not os.path.exists(CONF):
        with open(CONF, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "secret_id": "",
                    "secret_key": "",
                    "region": "ap-shanghai",
                    "repo": "",
                    "github_token": "",
                },
                f,
                indent=2,
            )
        os.chmod(CONF, 0o600)
    print(f"已生成 {CONF}，填好后运行 check")


def cmd_check(conf):
    from tencentcloud.common.exception.tencent_cloud_sdk_exception import TencentCloudSDKException
    from tencentcloud.scf.v20180416 import models

    c = client(conf)
    try:
        req = models.ListFunctionsRequest()
        req.Limit = 20
        resp = c.ListFunctions(req)
        names = [f.FunctionName for f in json.loads(resp.to_json_string()).get("Functions", [])]
        print("凭据可用。现有函数:", names or "（无）")
        print("目标函数", FUNC, "存在" if FUNC in names else "不存在（deploy 会创建）")
    except TencentCloudSDKException as e:
        sys.exit(f"调用失败: {e}")


def cmd_deploy(conf):
    from tencentcloud.common.exception.tencent_cloud_sdk_exception import TencentCloudSDKException
    from tencentcloud.scf.v20180416 import models

    c = client(conf)
    zip_path = os.path.join(ROOT, "pigboard-scf.zip")
    if not os.path.exists(zip_path):
        sys.exit("缺少 pigboard-scf.zip，先运行 cloud/build_zip.sh")
    with open(zip_path, "rb") as f:
        code = base64.b64encode(f.read()).decode()

    try:
        req = models.GetFunctionRequest()
        req.FunctionName = FUNC
        c.GetFunction(req)
        exists = True
    except TencentCloudSDKException:
        exists = False

    if not exists:
        req = models.CreateFunctionRequest()
        req.FunctionName = FUNC
        req.Runtime = "Python3.10"
        req.Handler = "handler.main_handler"
        req.MemorySize = 256
        req.Timeout = 300
        req.Description = "生猪看板数据采集（玄田/Mysteel/东财/大商所）"
        req.Code = {"ZipFile": code}
        req.Environment = {"Variables": env_vars(conf)}
        resp = c.CreateFunction(req)
        print("已创建函数:", resp.FunctionName)
    else:
        req = models.UpdateFunctionCodeRequest()
        req.FunctionName = FUNC
        req.Handler = "handler.main_handler"
        req.ZipFile = code
        c.UpdateFunctionCode(req)
        print("已更新代码")

    req = models.UpdateFunctionConfigurationRequest()
    req.FunctionName = FUNC
    req.MemorySize = 256
    req.Timeout = 300
    req.Environment = {"Variables": env_vars(conf)}
    c.UpdateFunctionConfiguration(req)
    print("已写入环境变量")

    # 定时触发器：07:00 与 17:30（CST）
    req = models.ListTriggersRequest()
    req.FunctionName = FUNC
    existing = {t.TriggerName for t in json.loads(c.ListTriggers(req).to_json_string()).get("Triggers", [])}
    for name, cron in (("daily-0700", "0 0 7 * * * *"), ("daily-1730", "0 30 17 * * * *")):
        if name in existing:
            print("触发器已存在:", name)
            continue
        req = models.CreateTriggerRequest()
        req.FunctionName = FUNC
        req.TriggerName = name
        req.Type = "timer"
        req.TriggerDesc = cron
        req.Enable = "1"
        c.CreateTrigger(req)
        print("已创建触发器:", name, cron)
    print("部署完成")


def cmd_invoke(conf):
    from tencentcloud.scf.v20180416 import models

    c = client(conf)
    req = models.InvokeFunctionRequest()
    req.FunctionName = FUNC
    req.InvocationType = "RequestResponse"
    req.ClientContext = json.dumps({"job": "all"})
    resp = c.InvokeFunction(req)
    print(resp.Result.RetMsg if hasattr(resp, "Result") else resp)


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "check"
    if action == "env":
        cmd_env()
        sys.exit(0)
    conf = load_conf()
    {"check": cmd_check, "deploy": cmd_deploy, "invoke": cmd_invoke}[action](conf)
