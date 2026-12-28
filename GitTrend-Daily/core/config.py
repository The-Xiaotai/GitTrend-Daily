"""全局配置、路径常量和设置校验函数。

把“魔法值”集中在这里，方便统一修改。设置校验也放在这里，
这样界面、推荐器和测试可以共用同一套规则。
"""
import os
import re
import sys
from urllib.parse import urlparse

# 应用名称
APP_NAME = "GitTrend-Daily"

# 运行方式：
# - 源码运行：BASE_DIR 是 main.py 所在目录，数据放在旁边的 data/ 中。
# - PyInstaller 打包后：数据放到 %LOCALAPPDATA%，资源则从临时解包目录读取。
#   这样即使 EXE 位于只读目录，也能正常写数据库。
IS_FROZEN = bool(getattr(sys, "frozen", False))
if IS_FROZEN:
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
    RESOURCE_DIR = getattr(sys, "_MEIPASS", BASE_DIR)
    _local_app_data = os.environ.get("LOCALAPPDATA") or BASE_DIR
    _default_data_dir = os.path.join(_local_app_data, APP_NAME, "data")
else:
    # 本文件位于 core/ 下，向上两级就是项目根目录
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    RESOURCE_DIR = BASE_DIR
    _default_data_dir = os.path.join(BASE_DIR, "data")

# 测试或便携运行可用 GITTREND_DATA_DIR 指定独立的数据目录。
DATA_DIR = os.path.abspath(os.environ.get("GITTREND_DATA_DIR") or _default_data_dir)
CACHE_DIR = os.path.join(DATA_DIR, "cache")
DB_PATH = os.path.join(DATA_DIR, "gittrend.db")

# 资源目录（目前托盘图标在代码里生成，此处保留备用）
ASSETS_DIR = os.path.join(RESOURCE_DIR, "assets")

# GitHub Trending 地址（每周榜单）
TRENDING_URL = "https://github.com/trending?since=weekly"

# 默认使用 DeepSeek 官方 API（OpenAI 兼容格式）。
# 模型名以 DeepSeek 文档为准：https://api-docs.deepseek.com/zh-cn/
DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-flash"

# 推荐规则默认值：总榜前 3 名 + 兴趣方向 2 个 = 5 个
DEFAULT_TOP_COUNT = 3
DEFAULT_INTEREST_COUNT = 2
MIN_RECOMMEND_COUNT = 0
MAX_RECOMMEND_COUNT = 20

# 兴趣方向选项（首次使用弹窗展示）
INTEREST_OPTIONS = [
    "AI", "Rust", "Python", "前端", "工具", "系统编程", "Go", "数据库",
]

# 每天定时抓取时间（24 小时制，HH:MM）
DEFAULT_FETCH_TIME = "09:00"
_FETCH_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def ensure_dirs() -> None:
    """确保 data / cache / assets 等目录存在。"""
    for d in (DATA_DIR, CACHE_DIR, ASSETS_DIR):
        os.makedirs(d, exist_ok=True)


def validate_fetch_time(value) -> str:
    """校验抓取时间，只接受 24 小时制的 HH:MM。"""
    text = str(value or "").strip()
    if not _FETCH_TIME_RE.fullmatch(text):
        raise ValueError("抓取时间格式应为 HH:MM，例如 09:00")
    return text


def validate_recommend_count(value, label: str = "推荐数量") -> int:
    """把界面输入转换为整数，并限制在合理范围内。

    验证放在保存之前，避免负数或极大的数进入数据库。
    """
    if isinstance(value, bool):
        raise ValueError(f"{label}必须是整数")
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label}必须是整数") from exc
    if not MIN_RECOMMEND_COUNT <= number <= MAX_RECOMMEND_COUNT:
        raise ValueError(
            f"{label}应在 {MIN_RECOMMEND_COUNT} 到 {MAX_RECOMMEND_COUNT} 之间"
        )
    return number


def normalize_recommend_counts(top_value, interest_value) -> tuple[int, int]:
    """读取旧配置时使用：非法的单项退回默认值，而不是让推荐崩溃。"""
    try:
        top = validate_recommend_count(top_value, "总榜数量")
    except ValueError:
        top = DEFAULT_TOP_COUNT
    try:
        interest = validate_recommend_count(interest_value, "兴趣数量")
    except ValueError:
        interest = DEFAULT_INTEREST_COUNT
    return top, interest


def validate_base_url(value) -> str:
    """校验 OpenAI 兼容服务的 Base URL，并去掉末尾多余的斜杠。"""
    text = str(value or "").strip().rstrip("/")
    if not text:
        return DEFAULT_BASE_URL
    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Base URL 应以 http:// 或 https:// 开头，并包含主机名")
    return text
