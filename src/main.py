"""主流程编排：交易日判定 → 抓取(分区标题轮询) → 解析/导出 → 三日趋势 → LLM 报告 → 上传 R2。"""
import os
import sys
import traceback

import config
import date_utils
import trading_day
import lhb_fetch
import board_map
import generate
import r2_client
import alert
import wecom


def _wecom_success(cn_date_val: str, r2_key: str) -> None:
    """成功推送：运行摘要 + R2 预签名链接。"""
    lines = [
        f"✅ 龙虎榜分析已生成 · {cn_date_val}",
        f"[查看分析报告]({r2_client.presigned_url(r2_key) if hasattr(r2_client, 'presigned_url') else ''})",
    ]
    wecom.send("\n".join(lines))


def _wecom_failure(cn_date_val: str, err: str) -> None:
    """失败推送。"""
    wecom.send(
        f"❌ 龙虎榜分析生成失败 · {cn_date_val}\n"
        f"错误: {err[:200]}"
    )


def main():
    date8_val = date_utils.date8()
    cn_date_val = date_utils.cn_date()
    print(f"==== 龙虎榜分析 运行日期: {date8_val} ({cn_date_val}) ====")

    # ① 交易日判定（东方财富财经早餐存在性）
    if not trading_day.is_trading_day(cn_date_val):
        if config.FORCE_RUN:
            print(f"[MAIN] 未命中「东方财富财经早餐 {cn_date_val}」，但 FORCE_RUN 已启用，强制继续。")
        else:
            print(f"[MAIN] 未命中「东方财富财经早餐 {cn_date_val}」，判定为非交易日，正常退出。")
            return 0

    # ② 抓取 + 解析（轮询直到四标题就绪）
    main_data, detail_data, _ = lhb_fetch.fetch_and_parse(date8_val)
    if not main_data:
        alert.send_source_alert("龙虎榜页面加载/解析", "页面未就绪或主表为空", date8_val)
        return 1

    # ②.5 附加板块列（yd_reason.csv V列 概念关键词1；缺失留空）
    board_map_data = board_map.load_board_map()
    board_map.attach_boards(main_data, board_map_data)

    # ③ 导出当日 xlsx/png + 结构化 json（本地 lhb/<YYYYMMDD>/）
    xlsx_path, png_path = lhb_fetch.export_local(date8_val, main_data, detail_data)
    json_path = lhb_fetch.save_structured_json(date8_val, main_data, detail_data)

    # ④ 三日趋势：从 R2 取前两交易日 xlsx
    prev_dates = lhb_fetch.list_prev_trading_days(date8_val, n=2)
    prev_days = []
    for d in prev_dates:
        try:
            prev_days.append(lhb_fetch.load_prev_xlsx(d))
            print(f"[MAIN] 已获取历史交易日数据: {d}")
        except Exception as e:  # noqa: BLE001
            print(f"[MAIN] 历史日 {d} 下载失败（降级处理）: {e}")
    print(f"[MAIN] 参与三日趋势的交易日: 当日 {date8_val} + 历史 {prev_dates}")

    # ⑤ 组装喂给模型的结构化文本
    llm_input = lhb_fetch.build_llm_input(
        date8_val, main_data, detail_data, prev_days, board_map_data=board_map_data
    )

    # ⑥ 生成报告
    out_path = generate.run(date8_val, llm_input, out_dir=config.WORK_DIR)

    # ⑦ 上传 R2
    r2_client.upload_file(out_path, f"{config.LHB_PREFIX}{date8_val}_analyz_lhb.txt")
    r2_client.upload_file(xlsx_path, f"{config.LHB_RAW_PREFIX}{date8_val}/lhb_table.xlsx")
    r2_client.upload_file(png_path, f"{config.LHB_RAW_PREFIX}{date8_val}/lhb_table.png")
    r2_client.upload_file(json_path, f"{config.LHB_RAW_PREFIX}{date8_val}/lhb_data.json")

    print(f"==== 完成：{out_path} ====")
    r2_key = f"{config.LHB_PREFIX}{date8_val}_analyz_lhb.txt"
    _wecom_success(cn_date_val, r2_key)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        alert.send_fatal_alert(str(e), date_utils.date8())
        _wecom_failure(date_utils.cn_date(), str(e))
        sys.exit(1)
