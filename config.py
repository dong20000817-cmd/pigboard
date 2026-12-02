# -*- coding: utf-8 -*-
"""v2 统一配置：数据源、口径、公司清单。

口径原则不变：同一指标一个主口径；第三方样本必须标注，不与官方并列。
"""

TIMEZONE = "Asia/Shanghai"

# ---------------- 1. 现货 ----------------
SPOT_API = "https://xt.yangzhu.vip/data/getzhujiatoday"
SPOT_HISTORY_API = "https://xt.yangzhu.vip/data/getzhujiahitsdata"
SPOT_REFERER = "https://xt.yangzhu.vip/manage/datamap/ptype/1/areano/-1.html"

# ---------------- 2. 期货 ----------------
EM_FUT_LIST = "https://futsseapi.eastmoney.com/list/114"
SINA_FUT = "https://hq.sinajs.cn/list="
DCE_VARIETY = "lh"

# ---------------- 3. 淘汰母猪（Mysteel 区域快讯） ----------------
MYSTEEL_HOG_HOME = "https://zhuye.mysteel.com/shengzhu/"

# ---------------- 4. 冻品（第三方周度） ----------------
# 搜索发现 -> 正文抽取；机构归属不明的不入库
FROZEN_SEARCH_KEYWORD = "冻品库容率"
PUBLISHERS = [
    ("mysteel", "上海钢联 Mysteel", ("钢联", "Mysteel", "mysteel")),
    ("yongyi", "涌益咨询", ("涌益",)),
    ("sci", "卓创资讯", ("卓创",)),
]

# ---------------- 5. 新闻 ----------------
NEWS_COMPANIES = [
    ("002714", "牧原股份"),
    ("300498", "温氏股份"),
    ("002311", "海大集团"),
    ("000876", "新希望"),
    ("605296", "神农集团"),
    ("603477", "巨星农牧"),
    ("002567", "唐人神"),
    ("002100", "天康生物"),
    ("002385", "大北农"),
    ("002840", "华统股份"),
    ("000048", "京基智农"),
    ("001201", "东瑞股份"),
    ("300761", "立华股份"),
    ("002458", "益生股份"),
    ("002234", "民和股份"),
    ("002548", "金新农"),
]
NEWS_INDUSTRY_KEYWORDS = ["生猪", "猪价", "猪肉", "饲料", "豆粕", "玉米", "能繁母猪", "收储"]

# ---------------- 6. 能繁（官方，季度） ----------------
SOW_BENCHMARK = 3750
SOW_BENCHMARK_NOTE = "农业农村部《生猪产能综合调控实施方案（2026年修订）》"

# 看板模块顺序
MODULE_ORDER = ["hog_spot", "dce_futures", "frozen_inventory", "cull_sow_ratio", "sow_inventory"]
