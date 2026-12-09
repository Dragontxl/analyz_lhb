"""生成龙虎榜分析报告：依据抓取数据(含三日趋势) + 模板，调用模型生成 analyz_lhb.txt。"""
import os
import re

import agnes
import config
import date_utils


def _read_template() -> str:
    with open(config.EXAMPLE_TEMPLATE, "r", encoding="utf-8") as f:
        return f.read()


def run(date8: str, llm_input_text: str, out_dir: str = None) -> str:
    out_dir = out_dir or config.WORK_DIR
    os.makedirs(out_dir, exist_ok=True)
    template = _read_template()
    cn_date = date_utils.cn_date_from_8(date8)

    system = (
        "你是专业的 A 股龙虎榜分析助手。请严格依据提供的龙虎榜数据（含当日及前三交易日趋势素材），"
        "撰写一份结构化分析报告，覆盖以下板块：\n"
        "1. 龙虎榜整体概况（市场情绪、资金结构、主要战场）。\n"
        "2. 净买入/卖出前十（当日榜）：净买入前十只包含净买入额为正的股票；净卖出前十只包含净额为负（净卖出）的股票，"
        "金额以净卖出额（正值）列示。两个榜单互斥，同一只股票不得同时出现在净买入与净卖出榜中。\n"
        "3. 机构动向及活跃度：机构净买入前十（机构净额为正）与机构净卖出前十（机构净额为负），两者互斥；"
        "并归纳进攻型配置与逆势布局特征。\n"
        "4. 游资与知名席位动向及活跃度：活跃席位、协同作战、游资卖出案例。\n"
        "5. 资金共振方向：科技/农业/次新股等，代表个股与共振表现。\n"
        "6. 三日趋势对比：基于提供的多日素材，对比市场情绪、机构动向、游资动向、主要热点的演变。\n"
        "7. 异动原因统计分类。\n"
        "8. 龙虎榜总结与操作建议。\n"
        "输出中不出现文件名；严格参照模板示例的版式与风格，仅参考版式，不要照搬其日期与内容。\n"
        "所有榜单与数值必须严格来自下方提供的数据，数据中未提供的榜单不得臆造；"
        "净买入榜与净卖出榜按净额正负互斥，禁止把同一只股票同时列入两个榜单。\n"
        "严禁任何客套/寒暄开场白（如「好的，我们来根据您提供的数据，进行深入分析。」「以下是分析结果：」"
        "「根据您的数据，我们……」「首先，感谢您……」等）。正文必须直接以「日期 龙虎榜数据分析报告」标题开头，"
        "标题之前不允许出现任何文字。"
    )
    user = f"""# 任务
依据下方「龙虎榜数据（含三日趋势素材）」，严格按照「模板示例」的版式，撰写 {cn_date} 的龙虎榜数据分析报告。

# 标题日期硬性要求（最重要）
- 首行标题必须为「{cn_date} 龙虎榜数据分析报告」，日期严禁使用其它任何日期。
- 若提供了多日素材，三日趋势对比段须覆盖素材中最早的日期至 {cn_date}。

# 榜单口径硬性要求
- 净买入前十：仅取「净买入额」为正的股票，按净买入额降序。
- 净卖出前十：仅取净额为负的股票，按净卖出额降序，金额用正值列示。
- 净买入榜与净卖出榜互斥，同一只股票不得同时出现在两个榜单中；机构净买入/净卖出前十同理。
- 只能使用下方给出的榜单与数值，禁止自行推测、补充或编造任何榜单。
- 「机构净卖出」是机构专用席位口径，与「净卖出前十」的总净额口径不同，不得混用或互相替代。

# 模板示例（严格参照其结构与风格，仅参考版式，不要照搬其日期与内容）
{template}

# 龙虎榜数据（含三日趋势素材）
{llm_input_text}

请直接输出完整分析正文（必须以「{cn_date} 龙虎榜数据分析报告」作为首行标题），
不要有任何「好的/我们根据您/以下是/接下来」之类的客套开场白，标题之前不允许出现任何内容。"""

    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    text = agnes.agnes_chat(messages, temperature=0.3, max_tokens=12000, retries=3)

    # 强制规范化标题日期为运行日
    text = re.sub(r"\d{1,2}月\d{1,2}日\s*龙虎榜数据分析报告",
                  f"{cn_date} 龙虎榜数据分析报告", text)

    # 兜底清理：剔除标题之前的任何客套/寒暄开场白及空行，确保正文以标题开头
    lines = text.splitlines()
    keep_from = 0
    for i, line in enumerate(lines):
        if "龙虎榜数据分析报告" in line:
            keep_from = i
            break
    lines = lines[keep_from:]
    while lines and not lines[0].strip():
        lines.pop(0)

    # 兜底清理：全文移除零散的客套/寒暄句（如「好的，我们来根据您提供的…进行深入分析。」）
    lines = [ln for ln in lines
             if not re.match(r"\s*(好的|您好|感谢您的|以下是|接下来|首先，感谢您)[^。\n]{0,40}(分析|报告|数据)", ln)]
    lines = [ln for ln in lines
             if not re.search(r"好的[，,].{0,30}(龙虎榜|数据).{0,20}(深入分析|分析)", ln)]
    text = "\n".join(lines)

    # 在文档末尾追加 AI 免责声明
    disclaimer = (
        "\n\n---\n"
        "AI 免责声明\n"
        "本报告由 AI 模型基于公开龙虎榜数据自动生成，仅供学习与参考，不构成任何投资建议。\n"
        "股市有风险，投资需谨慎，请投资者独立判断并自担风险。"
    )
    text = text.rstrip() + disclaimer

    out_path = os.path.join(out_dir, f"{date8}_analyz_lhb.txt")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"[GEN] 龙虎榜分析已生成: {out_path} ({len(text)} 字符)")
    return out_path


if __name__ == "__main__":
    d = date_utils.date8()
    # 本地快速预览（不调用模型）：仅打印数据占位
    print("generate.run 需配合 lhb_fetch.build_llm_input 使用")
