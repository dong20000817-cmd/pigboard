# 生猪看板 v2

手机打开即看：现货 / 期货盘中 / 冻品 / 淘汰母猪 / 能繁 / 每日晨报。

## 结构

```
collectors/        采集器（只用标准库）
  http.py            带重试的请求封装
  spot.py            全国外三元均价（玄田数据）
  futures.py         大商所生猪（东财镜像 + 新浪日线）
  cull_sow.py        淘汰母猪/商品猪（Mysteel 区域快讯）
  frozen_weekly.py   冻品库容率（券商周报 / 机构口径）
  news.py            行业 + 16 家上市公司新闻
job.py            采集编排：单模块失败只降级，不整页报错
seed/sow.json     能繁母猪种子数据（官方季度，首次部署用）
cloud/
  handler.py        腾讯云 SCF 入口
  publish.py        写回 GitHub（web/data/latest.json）
  build_zip.sh      打部署包
deploy/deploy.py   SCF 一次性部署脚本
web/
  app_template.html 页面模板（接真实数据的版本）
  build_web.py      模板 + 数据 → index.html
  index.html        发布的页面（内联一份数据作离线兜底）
  data/latest.json  唯一数据文件，云端每次覆盖
```

## 数据怎么流

```
腾讯云 SCF（07:00 / 17:30 定时，国内 IP）
   └─ 采集 → web/data/latest.json → push 到 GitHub
GitHub Actions → 发布 web/ 到 Pages
手机浏览器
   ├─ 打开：读 data/latest.json（现货/库存/产能/晨报）
   └─ 盘中 09:00–11:30、13:30–15:00：每 5 秒直连东方财富，不经过服务器
```

## 一次性配置

### 1. GitHub

- 新建/复用仓库，把本目录作为仓库根目录（`web/` 必须在根下）。
- Settings → Pages → Source 选 **GitHub Actions**。
- 建一个 **fine-grained token**，只给这个仓库 `Contents: Read and write`。

### 2. 腾讯云 SCF

控制台做的事只有三件（其余交给脚本）：

1. 注册并实名认证；
2. 开通「云函数 SCF」（选上海地域）；
3. 访问管理 → API 密钥管理 → 新建密钥，拿到 SecretId / SecretKey。

然后在本机：

```bash
python3 deploy/deploy.py env        # 生成 ~/.config/pigboard/tencent.json
# 填 secret_id / secret_key / repo / github_token
python3 deploy/deploy.py check      # 验证密钥
python3 cloud/build_zip.sh          # 打包
python3 deploy/deploy.py deploy     # 上传代码 + 环境变量 + 两个定时触发器
python3 deploy/deploy.py invoke     # 云端跑一次，看返回
```

触发器：`daily-0700`（晨报 + 全量）和 `daily-1730`（盘后校准）。

### 3. 验证

- `https://<user>.github.io/<repo>/` 能打开，时间戳是当天的；
- 早上 07:05 后刷新，晨报条数 > 0；
- 交易时段卡片右上角出现「盘中」，价格 5 秒一跳。

## 本地跑

```bash
python3 job.py --job all --prev data/latest.json --out web/data/latest.json
python3 web/build_web.py
python3 -m http.server 8765 --directory web
# http://127.0.0.1:8765/
```

## 更新节奏（实测）

| 指标 | 底层频率 | 最短间隔 | 谁在更 |
| --- | --- | --- | --- |
| 生猪均价 | 日 | 1 天 | 玄田数据，每天早上出前一日 |
| 生猪期货 | 实时 | 5 秒 | 东方财富镜像，交易时段 |
| 淘汰母猪比 | 日 | 1 天 | Mysteel 10:00–14:00 陆续发 |
| 冻品库容率 | 周 | 7 天 | 涌益/钢联/卓创，券商周报转载 |
| 能繁母猪 | 季 | 3 个月 | 五部委季度数据 |
| 新闻 | 实时 | 每天 07:00 汇总 | 东财 + 新浪 |

## 运维

| 场景 | 怎么做 |
| --- | --- |
| 看采集日志 | 腾讯云控制台 → 函数服务 → `pigboard-collect` → 日志查询；或本地 `python3 deploy/deploy.py invoke` |
| 手动补跑一次 | 本地 `python3 deploy/deploy.py invoke`（等价于控制台「测试」传 `{"job":"all"}`） |
| 只跑新闻 | 控制台「测试」传 `{"job":"news"}` |
| 改了采集规则 | 本地 `python3 job.py --out /tmp/x.json` 验证 → `bash cloud/build_zip.sh` → `python3 deploy/deploy.py deploy` |
| 页面回滚到旧版 | `git checkout pre-v2`（旧版静态页与旧 pipeline 都在这个标签里） |
| GitHub token 到期 | 重新生成 fine-grained token（只勾 pigboard 仓库 Contents 读写），改 `~/.config/pigboard/tencent.json` 后重跑 `deploy` |
| 数据看起来停了 | 打开站内「数据源」页看哪个模块 stale，再按上面看日志 |

**费用**：256MB × 每次约 30 秒 × 每天 2 次，远低于腾讯云免费额度（每月 40 万 GBs），实际基本为 0。

**已知风险**：`github.io` 在国内网络偶尔慢或解析不稳。若手机上加载吃力，可把 `web/` 挂到腾讯云 COS / EdgeOne 静态托管（同一个仓库，改部署目标即可，页面代码不用动）。
