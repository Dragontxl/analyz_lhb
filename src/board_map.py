"""板块映射：从 yd_reason.csv 的 V 列（概念关键词1）加载 股票代码 -> 板块。

口径：
- 严格取 V 列「概念关键词1」作为板块；该列为空则不收录（下游留空）。
- 股票代码统一规范为 6 位（修复前导零丢失、浮点串）。
- 同一代码多行时，保留文件顺序中第一条 V 非空的记录（与 anlyze_panq 的约定一致）。
- 下载/解析失败不阻断主流程：告警并返回空映射，所有股票板块留空。
"""
import csv
import io
import time

import requests

import alert
import config
import date_utils

CODE_COLUMN_NAME = "stock_code"
CODE_COLUMN_INDEX = 20          # U 列
BOARD_COLUMN_NAME = "概念关键词1"
BOARD_COLUMN_INDEX = 21         # V 列


def normalize_code(raw) -> str:
    """将代码规范为 6 位数字；无法识别时返回空串。"""
    if raw is None:
        return ""
    s = str(raw).strip()
    if not s:
        return ""
    if s.endswith(".0"):
        s = s[:-2]
    if not s.isdigit():
        try:
            f = float(s)
            if not f.is_integer():
                return ""
            s = str(int(f))
        except Exception:  # noqa: BLE001
            return ""
    if len(s) > 6:
        return ""
    return s.zfill(6)


def _download_csv(url: str, retries: int = 3, timeout: int = 30) -> str:
    last_err = None
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
    }
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(url, headers=headers, timeout=timeout)
            resp.raise_for_status()
            return resp.content.decode("utf-8-sig", errors="replace")
        except Exception as e:  # noqa: BLE001
            last_err = e
            print(f"[BOARD] 下载 yd_reason.csv 失败（第 {attempt}/{retries} 次）: {e}")
            if attempt < retries:
                time.sleep(attempt * 3)
    raise RuntimeError(f"下载失败: {last_err}")


def parse_board_map(text: str) -> dict:
    """解析 CSV 文本，返回 {6位股票代码: V列板块词}。"""
    rows = list(csv.reader(io.StringIO(text)))
    if len(rows) < 2:
        raise RuntimeError(f"CSV 行数不足: {len(rows)}")
    header = rows[0]

    def _col(name: str, fallback: int) -> int:
        try:
            return header.index(name)
        except ValueError:
            return fallback

    idx_code = _col(CODE_COLUMN_NAME, CODE_COLUMN_INDEX)
    idx_board = _col(BOARD_COLUMN_NAME, BOARD_COLUMN_INDEX)

    board_map = {}
    for r in rows[1:]:
        board = (r[idx_board] if len(r) > idx_board else "").strip()
        if not board:
            continue
        code = normalize_code(r[idx_code] if len(r) > idx_code else "")
        if not code:
            continue
        if code not in board_map:
            board_map[code] = board
    return board_map


def load_board_map(url: str = None) -> dict:
    """下载并解析 yd_reason.csv；失败时告警并返回空映射。"""
    url = url or getattr(config, "YD_REASON_URL", "")
    try:
        if not url:
            raise RuntimeError("未配置 YD_REASON_URL")
        text = _download_csv(url)
        board_map = parse_board_map(text)
        print(f"[BOARD] 板块映射加载成功: {len(board_map)} 只（来源 V 列概念关键词1）")
        return board_map
    except Exception as e:  # noqa: BLE001
        print(f"[BOARD] 板块映射加载失败，板块列将留空: {e}")
        alert.send_source_alert("异动原因库(yd_reason.csv)", str(e), date_utils.date8())
        return {}


def attach_boards(main_data: dict, board_map: dict) -> int:
    """给 main_data 中每只股票写入「板块」字段；未命中写空串。返回命中数。"""
    matched = 0
    for code, info in main_data.items():
        board = board_map.get(normalize_code(code), "")
        info["板块"] = board
        if board:
            matched += 1
    print(f"[BOARD] 龙虎榜股票板块匹配: {matched}/{len(main_data)}")
    return matched


def enrich_dataframe(df, board_map: dict):
    """给缺少「板块」列的表格（如历史日 xlsx 榜单）按股票代码补板块列。"""
    if df is None or df.empty or "板块" in df.columns or "股票代码" not in df.columns:
        return df
    boards = [
        board_map.get(normalize_code(code), "")
        for code in df["股票代码"].tolist()
    ]
    insert_at = list(df.columns).index("股票名称") + 1 if "股票名称" in df.columns else 1
    df.insert(insert_at, "板块", boards)
    return df
