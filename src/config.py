"""配置与常量：全部凭据经环境变量（GitHub Secrets）注入，禁止硬编码。"""
import os

# 仓库根（src 的上级目录），用于定位 lhb_table.py 与 templates/
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


# ---------- Agnes AI（回退模型） ----------
AGNES_API_KEY = _env("AGNES_API_KEY")
AGNES_BASE_URL = _env("AGNES_BASE_URL", "https://apihub.agnes-ai.com/v1")
AGNES_MODEL = _env("AGNES_MODEL", "agnes-2.5-flash")
AGNES_TIMEOUT = int(_env("AGNES_TIMEOUT", "180"))

# ---------- Google Gemini（优先模型） ----------
GEMINI_API_KEY = _env("GEMINI_API_KEY")
GEMINI_MODEL = _env("GEMINI_MODEL", "gemini-3.6-flash")
GEMINI_BASE_URL = _env("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta")

# ---------- Cloudflare R2 ----------
R2_ACCOUNT_ID = _env("R2_ACCOUNT_ID")
R2_ACCESS_KEY_ID = _env("R2_ACCESS_KEY_ID")
R2_SECRET_ACCESS_KEY = _env("R2_SECRET_ACCESS_KEY")
R2_BUCKET_NAME = _env("R2_BUCKET_NAME", "ashare")
R2_ENDPOINT_URL = f"https://{R2_ACCOUNT_ID}.r2.cloudflarestorage.com"

# R2 路径前缀
LHB_PREFIX = "lhb/"                       # 龙虎榜产物目录 ashare/lhb/
LHB_RAW_PREFIX = "lhb/raw/"               # 每日过程文件目录 ashare/lhb/raw/<YYYYMMDD>/

# 异动原因库（板块列来源：V 列「概念关键词1」）
YD_REASON_URL = _env("YD_REASON_URL", "https://ashare.ldragon.xyz/yd_reason/yd_reason.csv")

# 本地模板路径（相对于仓库根）
TEMPLATE_DIR = os.path.join(REPO_ROOT, "templates")
EXAMPLE_TEMPLATE = os.path.join(TEMPLATE_DIR, "example_lhb.txt")

# 本地落盘目录（运行日过程文件）
WORK_DIR = os.path.join(REPO_ROOT, "lhb")

# 调试开关：跳过「东方财富早餐存在性」校验，强制跑全流程（仅用于手动验证）
FORCE_RUN = _env("FORCE_RUN", "false").lower() in ("1", "true", "yes", "on")

# ---------- 企业微信 webhook ----------
WECOM_WEBHOOK_URL = _env("WECOM_WEBHOOK_URL")
