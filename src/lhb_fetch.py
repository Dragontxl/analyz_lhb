"""龙虎榜抓取与数据处理：封装 lhb_table.py 的抓取(轮询分区标题)+解析+导出+三日趋势组装。

设计要点（对应需求 2 的细化）：
- 抓取层调用 lhb_table.fetch_longhu_page_until_ready，确保深市/沪市/京市三必备标题齐备（科创板可选）。
- 当日过程文件统一落盘到 lhb/<YYYYMMDD>/，并上传 R2 的 lhb/raw/<YYYYMMDD>/。
- 三日趋势对比：从 R2 下载运行日之前最近 2 个交易日的 lhb_table.xlsx，与本日合并喂给模型。
"""
import os
import sys
import re
import json

# 让本模块能 import 仓库根的 lhb_table.py
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
import date_utils
import r2_client
import alert
import lhb_table
import board_map


# ---------- 抓取 + 解析 ----------
def fetch_and_parse(date8):
    """轮询抓取并解析，返回 (main_data, detail_data, html)。"""
    date_str = f"{date8[:4]}-{date8[4:6]}-{date8[6:]}"
    html = lhb_table.fetch_longhu_page_until_ready(date_str)
    if not html:
        return None, None, None
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    titles = {h3.get_text(strip=True) for h3 in soup.find_all("h3")}
    if "科创板" not in titles:
        alert.send_source_alert(
            "科创板龙虎榜区块缺失",
            "页面仅含 深市/沪市/京市 区块，当日可能无科创板龙虎榜（无股票触发上榜条件或数据未发布）；已按现有区块继续生成。",
            date8,
        )
    main_data = lhb_table.parse_main_table(soup)
    if not main_data:
        return None, None, html
    detail_data = lhb_table.parse_detail_blocks(soup, main_data)
    return main_data, detail_data, html


# ---------- 当日导出 ----------
def export_local(date8, main_data, detail_data):
    """导出当日 xlsx/png 到 lhb/<YYYYMMDD>/，返回 (xlsx_path, png_path)。"""
    xlsx_path, png_path, _, _ = lhb_table.export_dated_files(
        date8, main_data, detail_data, out_dir=config.WORK_DIR
    )
    return xlsx_path, png_path


def save_structured_json(date8, main_data, detail_data):
    """将当日解析结果序列化为 lhb/<YYYYMMDD>/lhb_data.json（供 LLM 与跨日复用）。"""
    import re

    def parse_wan(val):
        if not val:
            return 0.0
        s = str(val).replace(",", "").strip()
        m = re.search(r"[-+]?\d*\.?\d+", s)
        if not m:
            return 0.0
        num = float(m.group())
        if "亿" in s:
            num *= 10000
        return num

    records = []
    for code, info in main_data.items():
        det = detail_data.get(code, {})
        records.append({
            "代码": code,
            "名称": info.get("股票名称", ""),
            "板块": info.get("板块", ""),
            "现价": info.get("现价", ""),
            "涨跌幅": info.get("涨跌幅(%)", ""),
            "成交金额": info.get("成交金额", ""),
            "净买入额": info.get("净买入额", ""),
            "榜单类型": info.get("榜单类型", "当日榜"),
            "异动原因": det.get("异动原因", ""),
            "买入营业部": [
                {"名称": b["营业部名称"], "净额": b["净额/万"]}
                for b in det.get("买入营业部", [])
            ],
            "卖出营业部": [
                {"名称": b["营业部名称"], "净额": b["净额/万"]}
                for b in det.get("卖出营业部", [])
            ],
        })
    out_dir = os.path.join(config.WORK_DIR, date8)
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "lhb_data.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)
    print(f"[LHB] 结构化数据已写出: {path}")
    return path


# ---------- 三日趋势：历史日获取 ----------
def list_prev_trading_days(date8, n=2):
    """从 R2 lhb/raw/ 下列出运行日之前最近的 n 个历史交易日（即既往产物日期）。"""
    keys = r2_client.list_objects(config.LHB_RAW_PREFIX)
    dates = set()
    for k in keys:
        # 形如 lhb/raw/20260828/lhb_table.xlsx
        parts = k.split("/")
        if len(parts) >= 3:
            d = parts[2]
            if re.match(r"^\d{8}$", d):
                dates.add(d)
    dates.discard(date8)
    return sorted(d for d in dates if d < date8)[-n:][::-1]  # 最近的 n 个，倒序(新->旧)


def load_prev_xlsx(date8):
    """从 R2 下载指定历史日的 lhb_table.xlsx 到本地临时目录，返回 (date8, local_path)。"""
    key = f"{config.LHB_RAW_PREFIX}{date8}/lhb_table.xlsx"
    local_dir = os.path.join(config.WORK_DIR, "_history")
    os.makedirs(local_dir, exist_ok=True)
    local_path = os.path.join(local_dir, f"{date8}_lhb_table.xlsx")
    r2_client.download_file(key, local_path)
    return date8, local_path


def read_day_sheets(xlsx_path, board_map_data=None):
    """读取 xlsx 的关键 sheet；历史日若缺「板块」列则按代码用当前映射补齐。"""
    import pandas as pd
    out = {}
    for sheet in ("净买入额前10", "净卖出额前10", "机构席位净买入前10", "机构席位净卖出前10", "汇总表"):
        try:
            df = pd.read_excel(xlsx_path, sheet_name=sheet)
        except Exception:
            df = pd.DataFrame()
        if board_map_data:
            df = board_map.enrich_dataframe(df, board_map_data)
        out[sheet] = df
    return out


# ---------- 结构化文本（喂给模型） ----------
def _df_text(df, title, max_rows=12):
    if df is None or df.empty:
        return f"【{title}】\n（无数据）\n"
    lines = [f"【{title}】", "列：" + " | ".join(str(c) for c in df.columns)]
    for i, (_, row) in enumerate(df.iterrows(), 1):
        cells = [str(row.get(c, "")) for c in df.columns]
        lines.append(f"{i}. " + " | ".join(cells))
        if i >= max_rows:
            break
    return "\n".join(lines) + "\n"


def build_llm_input(date8, main_data, detail_data, prev_days=None, board_map_data=None):
    """组装喂给模型的当日 + 前三日趋势结构化文本。

    prev_days: list of (date8, xlsx_path)，按从新到旧排列（最多 2 个历史日）。
    board_map_data: 股票代码 -> 板块（用于给历史日旧 xlsx 补齐板块列）。
    """
    board_map_data = board_map_data or {}
    cn_date = date_utils.cn_date_from_8(date8)
    parts = [f"# 运行日：{cn_date}（{date8}）"]

    def _board_of(code, info=None):
        b = (info or {}).get("板块", "")
        if not b:
            b = board_map_data.get(board_map.normalize_code(code), "")
        return b

    # 当日榜单（直接由 main_data/detail_data 计算 top10，复用 lhb_table 的算法）
    from collections import defaultdict
    import re

    def parse_wan(val):
        if not val:
            return 0.0
        s = str(val).replace(",", "").strip()
        m = re.search(r"[-+]?\d*\.?\d+", s)
        if not m:
            return 0.0
        num = float(m.group())
        return num * 10000 if "亿" in s else num

    # 当日榜：净买入前10（仅净额>0）与净卖出前10（仅净额<0，取绝对值）
    day_stocks = [(code, info) for code, info in main_data.items()
                  if info.get("榜单类型") == "当日榜"]

    def _fmt_wan(wan):
        """把万元数值格式化为「亿元/万元」字符串。"""
        return f"{wan / 10000:.2f}亿元" if abs(wan) >= 10000 else f"{wan:.2f}万元"

    buy_stocks = [x for x in day_stocks if parse_wan(x[1]["净买入额"]) > 0]
    buy_stocks.sort(key=lambda x: parse_wan(x[1]["净买入额"]), reverse=True)
    today_net = []
    for code, info in buy_stocks[:10]:
        det = detail_data.get(code, {})
        today_net.append({
            "序号": len(today_net) + 1,
            "股票代码": code,
            "股票名称": info["股票名称"],
            "板块": _board_of(code, info),
            "现价": info["现价"],
            "涨跌幅(%)": info["涨跌幅(%)"],
            "成交额": det.get("成交额", ""),
            "净买入额": info["净买入额"],
        })

    sell_stocks = [x for x in day_stocks if parse_wan(x[1]["净买入额"]) < 0]
    sell_stocks.sort(key=lambda x: parse_wan(x[1]["净买入额"]))  # 最负在前
    today_sell = []
    for code, info in sell_stocks[:10]:
        det = detail_data.get(code, {})
        net_wan = parse_wan(info["净买入额"])
        today_sell.append({
            "序号": len(today_sell) + 1,
            "股票代码": code,
            "股票名称": info["股票名称"],
            "板块": _board_of(code, info),
            "现价": info["现价"],
            "涨跌幅(%)": info["涨跌幅(%)"],
            "成交额": det.get("成交额", ""),
            "净卖出额": _fmt_wan(-net_wan),
        })

    # 当日机构前10：净买入（净额>0）与净卖出（净额<0）
    inst_net = defaultdict(float)
    for code, det in detail_data.items():
        if det.get("榜单类型") != "当日榜":
            continue
        for b in det.get("买入营业部", []) + det.get("卖出营业部", []):
            if b["营业部名称"] == "机构专用":
                try:
                    inst_net[code] += float(str(b["净额/万"]).replace(",", "").strip() or 0)
                except Exception:
                    pass

    def _inst_row(code, net, field):
        info = main_data[code]
        return {
            "序号": 0,
            "股票代码": code,
            "股票名称": info["股票名称"],
            "板块": _board_of(code, info),
            "现价": info["现价"],
            "涨跌幅(%)": info["涨跌幅(%)"],
            "成交额": detail_data.get(code, {}).get("成交额", ""),
            field: _fmt_wan(abs(net)),
        }

    inst_buy = [(code, net) for code, net in inst_net.items() if net > 0 and code in main_data]
    inst_buy.sort(key=lambda x: x[1], reverse=True)
    inst_buy_rows = [_inst_row(code, net, "机构净额") for code, net in inst_buy[:10]]
    for i, r in enumerate(inst_buy_rows, 1):
        r["序号"] = i

    inst_sell = [(code, net) for code, net in inst_net.items() if net < 0 and code in main_data]
    inst_sell.sort(key=lambda x: x[1])  # 最负在前
    inst_sell_rows = [_inst_row(code, net, "机构净卖出额") for code, net in inst_sell[:10]]
    for i, r in enumerate(inst_sell_rows, 1):
        r["序号"] = i

    parts.append(_df_text(_dicts_to_df(today_net), f"当日 净买入额前10（{cn_date}）"))
    parts.append(_df_text(_dicts_to_df(today_sell), f"当日 净卖出额前10（{cn_date}）"))
    parts.append(_df_text(_dicts_to_df(inst_buy_rows), f"当日 机构席位净买入前10（{cn_date}）"))
    parts.append(_df_text(_dicts_to_df(inst_sell_rows), f"当日 机构席位净卖出前10（{cn_date}）"))

    # 异动原因统计
    reason_counter = defaultdict(int)
    for det in detail_data.values():
        r = det.get("异动原因", "").strip()
        if r:
            reason_counter[r] += 1
    if reason_counter:
        parts.append("【当日 异动原因分类统计】")
        for r, c in sorted(reason_counter.items(), key=lambda x: -x[1]):
            parts.append(f"  {r}：{c} 次")

    # 当日板块分布统计（严格按板块列；空板块不做归类）
    board_stats = defaultdict(lambda: {"count": 0, "net": 0.0, "names": []})
    blank_board_count = 0
    for code, info in day_stocks:
        board = _board_of(code, info).strip()
        if not board:
            blank_board_count += 1
            continue
        board_stats[board]["count"] += 1
        board_stats[board]["net"] += parse_wan(info.get("净买入额", ""))
        board_stats[board]["names"].append(info["股票名称"])
    if board_stats:
        parts.append("【当日 板块分布统计（当日榜，按板块列）】")
        for board, st in sorted(
            board_stats.items(), key=lambda x: (-x[1]["count"], -x[1]["net"])
        ):
            names = "、".join(st["names"][:10])
            if len(st["names"]) > 10:
                names += "等"
            parts.append(
                f"  {board}：上榜 {st['count']} 只，净买入合计 {_fmt_wan(st['net'])}，代表个股：{names}"
            )
        if blank_board_count:
            parts.append(f"  （板块为空：{blank_board_count} 只，未做板块归类）")

    # 重点个股营业部明细（当日净买入前5）
    parts.append("【当日 重点个股买卖营业部明细（净买入前5）】")
    for code, info in buy_stocks[:5]:
        det = detail_data.get(code, {})
        parts.append(
            f"◆ {info['股票名称']}({code}) 板块：{_board_of(code, info)} "
            f"异动原因：{det.get('异动原因','')}"
        )
        for b in det.get("买入营业部", [])[:5]:
            parts.append(f"    买：{b['营业部名称']} 净额 {b['净额/万']}")
        for b in det.get("卖出营业部", [])[:5]:
            parts.append(f"    卖：{b['营业部名称']} 净额 {b['净额/万']}")

    # 三日趋势素材
    if prev_days:
        parts.append("\n# 三日趋势对比素材（含当日与历史交易日）")
        day_blocks = []
        # 历史日
        for d8, xlsx in prev_days:
            try:
                sheets = read_day_sheets(xlsx, board_map_data)
            except Exception as e:
                parts.append(f"（历史日 {d8} 读取失败：{e}）")
                continue
            cn = date_utils.cn_date_from_8(d8)
            day_blocks.append((cn, sheets))
        # 当日
        day_blocks.append((cn_date, {
            "净买入额前10": _dicts_to_df(today_net),
            "净卖出额前10": _dicts_to_df(today_sell),
            "机构席位净买入前10": _dicts_to_df(inst_buy_rows),
            "机构席位净卖出前10": _dicts_to_df(inst_sell_rows),
        }))

        for cn, sheets in day_blocks:
            for sheet_name in ("净买入额前10", "净卖出额前10",
                               "机构席位净买入前10", "机构席位净卖出前10"):
                parts.append(_df_text(sheets.get(sheet_name), f"{cn} {sheet_name}"))

        # 连续多日重复出现的个股（资金持续共振）
        code_days = defaultdict(list)
        all_blocks = [b for _, b in day_blocks]
        for idx, (cn, sheets) in enumerate(day_blocks):
            for sheet_name in ("净买入额前10", "机构席位净买入前10"):
                df = sheets.get(sheet_name)
                if df is None or df.empty:
                    continue
                for code in df.get("股票代码", []).tolist():
                    code_days[code].append(cn)
        repeat = {c: ds for c, ds in code_days.items() if len(set(ds)) >= 2}
        if repeat:
            parts.append("【连续多个交易日重复上榜个股（资金持续共振方向）】")
            for c, ds in repeat.items():
                parts.append(f"  {c}：{', '.join(sorted(set(ds)))}")

    return "\n".join(parts)


def _dicts_to_df(rows):
    import pandas as pd
    return pd.DataFrame(rows)


if __name__ == "__main__":
    d = date_utils.date8()
    m, det, _ = fetch_and_parse(d)
    if m:
        bm = board_map.load_board_map()
        board_map.attach_boards(m, bm)
        print(build_llm_input(d, m, det, board_map_data=bm))
