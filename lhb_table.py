import re
import os
import sys
import time
import requests
import pandas as pd
import matplotlib

matplotlib.use('Agg')  # 非交互式后端，避免 GUI 报错
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
from bs4 import BeautifulSoup
from openpyxl import load_workbook
from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
from openpyxl.utils import get_column_letter
import datetime


# ==================== 中文字体设置（优化版）====================
def setup_chinese_font():
    """稳定的中文字体设置函数，确保中文正常显示"""
    # 常见的支持中文的字体名称（按优先级排序）
    chinese_fonts = [
        'Microsoft YaHei',  # Windows 微软雅黑
        'SimHei',  # Windows 黑体
        'PingFang SC',  # macOS 苹方
        'STHeiti',  # macOS 华文黑体
        'Heiti SC',  # macOS 黑体-简
        'WenQuanYi Zen Hei',  # Linux 文泉驿正黑
        'Noto Sans CJK SC',  # Linux 思源黑体
        'Droid Sans Fallback'  # Android 备选
    ]

    # 方法1：直接尝试设置字体名称
    for font_name in chinese_fonts:
        try:
            plt.rcParams['font.sans-serif'] = [font_name]
            plt.rcParams['axes.unicode_minus'] = False

            # 测试中文显示
            test_fig = plt.figure(figsize=(0.1, 0.1))
            test_text = test_fig.text(0.5, 0.5, '测试', ha='center')
            plt.close(test_fig)

            print(f"✅ 已设置中文字体: {font_name}")
            return True
        except:
            continue

    # 方法2：从系统中查找中文字体文件
    print("尝试从系统中查找中文字体文件...")
    try:
        # 获取所有系统字体
        font_list = fm.findSystemFonts()

        # 查找包含中文关键字的字体
        chinese_keywords = ['hei', 'yahei', 'pingfang', 'stheit', 'wenquanyi', 'noto', 'cjk', 'song', 'kai', 'sim']

        for font_path in font_list:
            try:
                font_prop = fm.FontProperties(fname=font_path)
                font_name = font_prop.get_name().lower()

                # 检查字体名称是否包含中文关键字
                if any(keyword in font_name for keyword in chinese_keywords):
                    plt.rcParams['font.sans-serif'] = [font_prop.get_name()]
                    plt.rcParams['axes.unicode_minus'] = False
                    print(f"✅ 找到中文字体: {font_prop.get_name()}")
                    return True
            except:
                continue
    except Exception as e:
        print(f"字体文件查找出错: {e}")

    # 方法3：使用默认字体，但添加警告
    plt.rcParams['font.sans-serif'] = ['DejaVu Sans', 'Arial']
    plt.rcParams['axes.unicode_minus'] = False
    print("⚠️ 未找到合适的中文字体，图片中的中文可能显示为方框乱码")
    return False


# 初始化字体设置
setup_chinese_font()
# ==================== 字体设置结束 ====================


# 请求头
HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Referer': 'https://www.10jqka.com.cn/',
}


def get_latest_trade_date():
    """
    通过上证指数K线数据获取最近一个交易日
    返回格式：YYYY-MM-DD
    """
    try:
        # 上证指数K线数据接口
        url = "https://d.10jqka.com.cn/v2/line/hs_000001/01/last.js"

        print("正在获取最近交易日...")
        response = requests.get(url, headers=HEADERS, timeout=10)
        response.raise_for_status()

        # 响应格式：var quotebridge_jsonp_{callback}=({"data":{"hs_000001":{"date":"2026-02-24","open":...}}})
        text = response.text

        # 提取日期 - 使用正则查找 "date":"YYYY-MM-DD"
        date_match = re.search(r'"date":"(\d{4}-\d{2}-\d{2})"', text)
        if date_match:
            latest_date = date_match.group(1)
            print(f"✅ 获取到最近交易日: {latest_date}")
            return latest_date
        else:
            print("⚠️ 未能在响应中找到日期，使用当前日期作为备选")
            return datetime.datetime.now().strftime('%Y-%m-%d')

    except Exception as e:
        print(f"❌ 获取最近交易日失败: {e}")
        # 失败时返回当前日期作为备选
        return datetime.datetime.now().strftime('%Y-%m-%d')


def fetch_longhu_page(date_str=None):
    """获取指定日期的龙虎榜页面HTML"""
    if date_str:
        url = f"https://data.10jqka.com.cn/market/longhu/?date={date_str}"
    else:
        url = "https://data.10jqka.com.cn/market/longhu/"

    try:
        print(f"正在请求龙虎榜页面: {url}")
        response = requests.get(url, headers=HEADERS, timeout=15)
        response.raise_for_status()
        response.encoding = 'gbk'
        print("✅ 页面请求成功")
        return response.text
    except Exception as e:
        print(f"❌ 请求失败: {e}")
        return None


# ==================== 分区标题就绪轮询（增强）====================
# 龙虎榜页面由同花顺后端分区块异步拼装，开盘后不久（尤其 16:30 当日榜单刚定稿时）
# 首次请求常只返回部分区块。以下必备市场分区标题全部出现，才视为页面加载完整。
# 注：科创板当日可能无股票触发上榜条件（区块不渲染），故列为可选区块，缺失不阻塞。
REQUIRED_MARKET_TITLES = ["深市", "沪市", "京市"]
OPTIONAL_MARKET_TITLES = ["科创板"]

# 用于精确子串匹配的必备标题原始 HTML（同花顺当前结构）
REQUIRED_HEADER_SNIPPETS = [
    '<th rowspan="4"><h3>深市</h3></th>',
    '<th rowspan="3"><h3>沪市</h3></th>',
    '<th rowspan="1"><h3>京市</h3></th>',
]


def _headers_ready(html):
    """判断页面必备市场分区标题（深市/沪市/京市）是否全部就绪。

    先用精确子串匹配；若因属性书写差异未命中，再用 BeautifulSoup 解析所有 <h3>
    文本集合兜底（忽略 rowspan 数值与属性顺序差异）。
    """
    if not html:
        return False
    if all(snippet in html for snippet in REQUIRED_HEADER_SNIPPETS):
        return True
    try:
        soup = BeautifulSoup(html, "html.parser")
        titles = {h3.get_text(strip=True) for h3 in soup.find_all("h3")}
        return set(REQUIRED_MARKET_TITLES).issubset(titles)
    except Exception:
        return False


def fetch_longhu_page_until_ready(date_str=None, max_retries=270, interval=20):
    """轮询抓取龙虎榜页面，直到必备分区标题（深市/沪市/京市）全部出现。

    科创板为可选区块：当日无股票触发上榜条件时页面不渲染该区块，缺失不阻塞。
    默认 270 次 × 20s = 5400s ≈ 90 分钟，覆盖开盘后当日榜单异步拼装的长尾窗口。
    返回完整 HTML 字符串；超过最大重试次数仍未就绪则返回 None。
    """
    for attempt in range(1, max_retries + 1):
        html = fetch_longhu_page(date_str)
        if _headers_ready(html):
            print(f"✅ 第 {attempt} 次抓取：必备分区标题（深市/沪市/京市）全部就绪，开始解析")
            try:
                soup = BeautifulSoup(html, "html.parser")
                titles = {h3.get_text(strip=True) for h3 in soup.find_all("h3")}
            except Exception:
                titles = set()
            missing = [t for t in OPTIONAL_MARKET_TITLES if t not in titles]
            if missing:
                print(f"⚠️ 可选区块缺失: {'、'.join(missing)}（当日可能无对应板块龙虎榜），按现有区块继续")
            return html
        print(f"⏳ 第 {attempt}/{max_retries} 次：必备标题未全部就绪，{interval}s 后重试")
        time.sleep(interval)
    print("❌ 超过最大重试次数，龙虎榜页面仍未完整加载")
    return None


def export_dated_files(date8, main_data, detail_data, out_dir="lhb"):
    """导出带日期的过程文件：lhb/<YYYYMMDD>/ 下 xlsx 与 png。

    返回 (xlsx_path, png_path, df_net_buy, df_institutional)。
    """
    day_dir = os.path.join(out_dir, date8)
    os.makedirs(day_dir, exist_ok=True)
    xlsx_path = os.path.join(day_dir, "lhb_table.xlsx")
    png_path = os.path.join(day_dir, "lhb_table.png")

    df_net_buy, df_institutional = merge_and_export_to_excel(
        main_data, detail_data, xlsx_path
    )
    create_ranking_image(df_net_buy, df_institutional, png_path)
    return xlsx_path, png_path, df_net_buy, df_institutional


def parse_main_table(soup):
    """解析主表数据，并识别3日榜标签"""
    main_data = {}
    rows = soup.find_all('tr')
    processed_count = 0

    for row in rows:
        tds = row.find_all('td')
        if len(tds) < 7:
            continue

        try:
            # 检查是否是3日榜（标签在第一列）
            first_td = tds[0]
            label_tag = first_td.find('label', class_='label lb-blue', string='3日')
            list_type = "3日榜" if label_tag else "当日榜"

            code = tds[1].get_text(strip=True)
            # 验证股票代码格式
            if not re.match(r'^\d{6}$', code):
                continue

            name_elem = tds[2].find('a')
            if not name_elem:
                continue

            name = name_elem.get_text(strip=True)
            price = tds[3].get_text(strip=True)
            change_pct = tds[4].get_text(strip=True).rstrip('%')
            turnover = tds[5].get_text(strip=True)
            net_inflow = tds[6].get_text(strip=True)

            # 确保金额有单位
            if turnover and '亿' not in turnover and '万' not in turnover and not turnover.endswith('万'):
                turnover += '万'
            if net_inflow and '亿' not in net_inflow and '万' not in net_inflow and not net_inflow.endswith('万'):
                net_inflow += '万'

            main_data[code] = {
                '股票代码': code,
                '股票名称': name,
                '板块': '',
                '现价': price,
                '涨跌幅(%)': change_pct,
                '成交金额': turnover,
                '净买入额': net_inflow,
                '榜单类型': list_type  # 添加榜单类型
            }

            processed_count += 1

        except Exception as e:
            continue

    print(f"📊 主表解析完成，共 {processed_count} 条数据")
    return main_data


def format_amount_smart(val_str):
    """智能格式化金额：>=1亿元用亿元，<1亿元用万元"""
    if not val_str or val_str == '' or val_str.strip() == '':
        return val_str

    try:
        # 清理字符串
        s = str(val_str).replace(',', '').strip()

        # 提取数字部分
        match = re.search(r'[-+]?\d*\.?\d+', s)
        if not match:
            return val_str

        num_str = match.group()
        num = float(num_str)

        # 判断原字符串的单位
        if '亿' in s:
            # 如果已经是亿元单位，直接返回
            if s.endswith('亿元'):
                return s
            num *= 10000  # 转为万元

        # 格式化输出
        if num >= 10000:  # ≥1亿元
            return f"{num / 10000:.2f}亿元"
        elif num >= 0:  # <1亿元
            return f"{num:.2f}万元"
        else:  # 负数
            abs_num = abs(num)
            if abs_num >= 10000:
                return f"-{abs_num / 10000:.2f}亿元"
            else:
                return f"-{abs_num:.2f}万元"

    except Exception as e:
        return val_str


def extract_amount_from_html(html_text):
    """从HTML文本中提取金额数值"""
    if not html_text:
        return ""

    # 查找数字模式
    match = re.search(r'[-+]?\d*\.?\d+', html_text)
    if match:
        return match.group()
    return ""


def parse_detail_blocks(soup, main_data):
    """解析详细数据块，从主表继承榜单类型"""
    detail_data = {}

    # 查找所有包含股票代码的详细块
    detail_ps = soup.find_all('p', string=re.compile(r'.*\(\d{6}\)明细：.*'))
    print(f"找到 {len(detail_ps)} 个详细数据块")

    processed_count = 0

    for p in detail_ps:
        text = p.get_text()
        match = re.search(r'(.+)\((\d{6})\)明细：(.+)', text)
        if not match:
            continue

        name_raw, code, reason = match.groups()

        # 验证股票代码格式
        if not re.match(r'^\d{6}$', code):
            continue

        # 查找详细表格容器
        cjmx_div = p.find_next('div', class_='cell-cont cjmx')
        if not cjmx_div:
            continue

        # 从主表获取榜单类型，如果不存在则默认为当日榜
        list_type = main_data.get(code, {}).get('榜单类型', '当日榜')

        # 解析汇总信息 - 使用更健壮的方法
        summary_p = cjmx_div.find('p', style=re.compile(r'padding', re.I))
        amount = buy = sell = net = ""

        if summary_p:
            summary_text = summary_p.get_text()

            # 使用正则表达式提取各项数据
            patterns = {
                'amount': r'成交额[：:]\s*([\d\.]+[亿万]*)',
                'buy': r'合计买入[：:]\s*([\d\.]+[亿万]*)',
                'sell': r'合计卖出[：:]\s*([\d\.]+[亿万]*)',
                'net': r'净额[：:]\s*([\d\.\-]+[亿万]*)'
            }

            for key, pattern in patterns.items():
                match = re.search(pattern, summary_text)
                if match:
                    if key == 'amount':
                        amount = match.group(1).strip()
                    elif key == 'buy':
                        buy = match.group(1).strip()
                    elif key == 'sell':
                        sell = match.group(1).strip()
                    elif key == 'net':
                        net = match.group(1).strip()

        # 格式化金额
        amount = format_amount_smart(amount)
        buy = format_amount_smart(buy)
        sell = format_amount_smart(sell)
        net = format_amount_smart(net)

        # 解析营业部数据
        tables = cjmx_div.find_all('table', class_='m-table')

        def parse_table(table):
            brokers = []
            if not table:
                return brokers

            rows = table.find_all('tr')[1:]  # 跳过表头
            for tr in rows:
                tds = tr.find_all('td')
                if len(tds) < 4:
                    continue

                broker_name = tds[0].get_text(strip=True)
                buy_amt = tds[1].get_text(strip=True)
                sell_amt = tds[2].get_text(strip=True)
                net_amt = tds[3].get_text(strip=True)

                brokers.append({
                    "营业部名称": broker_name,
                    "买入额/万": buy_amt,
                    "卖出额/万": sell_amt,
                    "净额/万": net_amt
                })
            return brokers

        buy_brokers = parse_table(tables[0]) if len(tables) > 0 else []
        sell_brokers = parse_table(tables[1]) if len(tables) > 1 else []

        detail_data[code] = {
            '异动原因': reason.strip(),
            '榜单类型': list_type,  # 使用从主表获取的榜单类型
            '成交额': amount,
            '合计买入': buy,
            '合计卖出': sell,
            '净额': net,
            '买入营业部': buy_brokers,
            '卖出营业部': sell_brokers
        }

        processed_count += 1

    print(f"📋 详细数据解析完成，共 {processed_count} 条数据")
    return detail_data


def amount_to_wan(val_str):
    """将「x.xx亿元 / x.xx万元 / 纯数字」统一解析为「万元」数值。"""
    if val_str is None:
        return 0.0
    s = str(val_str).replace(',', '').strip()
    if not s:
        return 0.0
    match = re.search(r'[-+]?\d*\.?\d+', s)
    if not match:
        return 0.0
    num = float(match.group())
    return num * 10000 if '亿' in s else num


def calculate_net_buy_top10_sheet(main_data, detail_data):
    """计算净买入额前10（仅当日榜，且仅净买入额为正）"""
    stocks = []

    for code, info in main_data.items():
        # 只统计当日榜
        if info.get('榜单类型') != '当日榜':
            continue

        net_val_str = info['净买入额']
        net_wan = amount_to_wan(net_val_str)
        # 净买入榜只保留净额为正的股票，避免负净额股票混入
        if net_wan <= 0:
            continue

        # 获取详细数据中的成交额
        detail_info = detail_data.get(code, {})
        stocks.append({
            '股票代码': code,
            '股票名称': info['股票名称'],
            '板块': info.get('板块', ''),
            '现价': info['现价'],
            '涨跌幅(%)': info['涨跌幅(%)'],
            '成交额': detail_info.get('成交额', ''),
            '净买入额': format_amount_smart(net_val_str),
            '_net': net_wan,
        })

    if not stocks:
        print("⚠️ 没有找到净买入的当日榜数据")
        return pd.DataFrame(columns=['序号', '股票代码', '股票名称', '板块', '现价', '涨跌幅(%)', '成交额', '净买入额'])

    # 按净买入额降序
    stocks.sort(key=lambda x: x['_net'], reverse=True)

    # 取前10
    top10 = stocks[:10]

    # 添加序号
    for i, row in enumerate(top10, 1):
        row['序号'] = i
        row.pop('_net', None)

    # 创建DataFrame
    df = pd.DataFrame(top10)

    # 选择需要的列
    result_columns = ['序号', '股票代码', '股票名称', '板块', '现价', '涨跌幅(%)', '成交额', '净买入额']
    available_columns = [col for col in result_columns if col in df.columns]

    print(f"📈 净买入额前10计算完成，共 {len(top10)} 条数据")
    return df[available_columns]


def calculate_net_sell_top10_sheet(main_data, detail_data):
    """计算净卖出额前10（仅当日榜，且仅净买入额为负；净卖出额取绝对值）"""
    stocks = []

    for code, info in main_data.items():
        # 只统计当日榜
        if info.get('榜单类型') != '当日榜':
            continue

        net_wan = amount_to_wan(info['净买入额'])
        # 净卖出榜只保留净额为负的股票
        if net_wan >= 0:
            continue

        detail_info = detail_data.get(code, {})
        stocks.append({
            '股票代码': code,
            '股票名称': info['股票名称'],
            '板块': info.get('板块', ''),
            '现价': info['现价'],
            '涨跌幅(%)': info['涨跌幅(%)'],
            '成交额': detail_info.get('成交额', ''),
            '净卖出额': format_amount_smart(f"{-net_wan}万"),
            '_net': net_wan,
        })

    if not stocks:
        print("⚠️ 没有找到净卖出的当日榜数据")
        return pd.DataFrame(columns=['序号', '股票代码', '股票名称', '板块', '现价', '涨跌幅(%)', '成交额', '净卖出额'])

    # 净买入额升序 = 净卖出额降序（最负在前）
    stocks.sort(key=lambda x: x['_net'])

    # 取前10
    top10 = stocks[:10]

    # 添加序号
    for i, row in enumerate(top10, 1):
        row['序号'] = i
        row.pop('_net', None)

    # 创建DataFrame
    df = pd.DataFrame(top10)

    # 选择需要的列
    result_columns = ['序号', '股票代码', '股票名称', '板块', '现价', '涨跌幅(%)', '成交额', '净卖出额']
    available_columns = [col for col in result_columns if col in df.columns]

    print(f"📉 净卖出额前10计算完成，共 {len(top10)} 条数据")
    return df[available_columns]


def calculate_institutional_net_buy_top10_sheet(main_data, detail_data):
    """计算机构席位净买入前10（仅当日榜，按股票汇总）"""
    stock_institutional_net = {}

    for code, detail in detail_data.items():
        # 只统计当日榜
        if detail.get('榜单类型') != '当日榜':
            continue

        total_net = 0.0
        seen_combinations = set()  # 用于去重

        # 合并买入和卖出营业部数据
        all_brokers = detail.get('买入营业部', []) + detail.get('卖出营业部', [])

        for broker in all_brokers:
            if broker['营业部名称'] == '机构专用':
                # 使用买入额+卖出额作为唯一标识去重
                key = (broker['买入额/万'], broker['卖出额/万'])
                if key not in seen_combinations:
                    seen_combinations.add(key)
                    try:
                        # 清理金额字符串
                        net_str = broker['净额/万'].replace(',', '').strip()
                        net_val = float(net_str) if net_str else 0
                        total_net += net_val
                    except Exception as e:
                        continue

        if total_net > 0:
            stock_institutional_net[code] = total_net

    # 构建结果列表
    result = []
    for code, net_val in stock_institutional_net.items():
        if code in main_data and main_data[code].get('榜单类型') == '当日榜':
            info = main_data[code]
            detail_info = detail_data.get(code, {})

            result.append({
                '股票代码': code,
                '股票名称': info['股票名称'],
                '板块': info.get('板块', ''),
                '现价': info['现价'],
                '涨跌幅(%)': info['涨跌幅(%)'],
                '成交额': detail_info.get('成交额', ''),
                '机构净额': format_amount_smart(f"{net_val}万")
            })

    if not result:
        print("⚠️ 没有找到机构席位净买入数据")
        return pd.DataFrame(columns=['序号', '股票代码', '股票名称', '板块', '现价', '涨跌幅(%)', '成交额', '机构净额'])

    # 排序函数
    def get_net(x):
        val_str = str(x.get('机构净额', ''))
        return parse_amount_to_wan(val_str)

    def parse_amount_to_wan(val_str):
        if not val_str:
            return 0
        try:
            s = str(val_str).replace(',', '').strip()
            match = re.search(r'[-+]?\d*\.?\d+', s)
            if not match:
                return 0

            num = float(match.group())
            if '亿元' in s:
                return num * 10000
            elif '万元' in s:
                return num
            else:
                return num
        except:
            return 0

    # 按机构净额排序（降序）
    result.sort(key=get_net, reverse=True)

    # 取前10
    top10 = result[:10]

    # 添加序号
    for i, row in enumerate(top10, 1):
        row['序号'] = i

    # 创建DataFrame
    df = pd.DataFrame(top10)

    # 选择需要的列
    result_columns = ['序号', '股票代码', '股票名称', '板块', '现价', '涨跌幅(%)', '成交额', '机构净额']
    available_columns = [col for col in result_columns if col in df.columns]

    print(f"📊 机构席位净买入前10计算完成，共 {len(top10)} 条数据")
    return df[available_columns]


def calculate_institutional_net_sell_top10_sheet(main_data, detail_data):
    """计算机构席位净卖出前10（仅当日榜，按股票汇总，且仅机构净额为负）"""
    stock_institutional_net = {}

    for code, detail in detail_data.items():
        # 只统计当日榜
        if detail.get('榜单类型') != '当日榜':
            continue

        total_net = 0.0
        seen_combinations = set()  # 用于去重

        all_brokers = detail.get('买入营业部', []) + detail.get('卖出营业部', [])

        for broker in all_brokers:
            if broker['营业部名称'] == '机构专用':
                key = (broker['买入额/万'], broker['卖出额/万'])
                if key not in seen_combinations:
                    seen_combinations.add(key)
                    try:
                        net_str = broker['净额/万'].replace(',', '').strip()
                        net_val = float(net_str) if net_str else 0
                        total_net += net_val
                    except Exception:
                        continue

        if total_net < 0:
            stock_institutional_net[code] = total_net

    # 构建结果列表
    result = []
    for code, net_val in stock_institutional_net.items():
        if code in main_data and main_data[code].get('榜单类型') == '当日榜':
            info = main_data[code]
            detail_info = detail_data.get(code, {})

            result.append({
                '股票代码': code,
                '股票名称': info['股票名称'],
                '板块': info.get('板块', ''),
                '现价': info['现价'],
                '涨跌幅(%)': info['涨跌幅(%)'],
                '成交额': detail_info.get('成交额', ''),
                '机构净卖出额': format_amount_smart(f"{-net_val}万"),
                '_net': net_val,
            })

    if not result:
        print("⚠️ 没有找到机构席位净卖出数据")
        return pd.DataFrame(columns=['序号', '股票代码', '股票名称', '板块', '现价', '涨跌幅(%)', '成交额', '机构净卖出额'])

    # 净额升序 = 净卖出额降序（最负在前）
    result.sort(key=lambda x: x['_net'])

    # 取前10
    top10 = result[:10]

    # 添加序号
    for i, row in enumerate(top10, 1):
        row['序号'] = i
        row.pop('_net', None)

    # 创建DataFrame
    df = pd.DataFrame(top10)

    # 选择需要的列
    result_columns = ['序号', '股票代码', '股票名称', '板块', '现价', '涨跌幅(%)', '成交额', '机构净卖出额']
    available_columns = [col for col in result_columns if col in df.columns]

    print(f"📊 机构席位净卖出前10计算完成，共 {len(top10)} 条数据")
    return df[available_columns]


def apply_excel_highlighting(filename, df_net_buy, df_institutional):
    """为Excel中两个表格都出现的股票行添加红色背景"""
    try:
        # 找出在两个表中都出现的股票代码
        if df_net_buy.empty or df_institutional.empty:
            return

        net_buy_codes = set(df_net_buy['股票代码'].tolist())
        institutional_codes = set(df_institutional['股票代码'].tolist())
        duplicate_codes = net_buy_codes & institutional_codes

        if not duplicate_codes:
            print("  ⚠️ 没有在两个排名表中同时出现的股票")
            return

        print(f"  🎯 发现 {len(duplicate_codes)} 支股票同时出现在两个排名表中: {', '.join(duplicate_codes)}")

        # 加载工作簿
        wb = load_workbook(filename)

        # 定义红色填充样式
        red_fill = PatternFill(start_color='FFC7CE', end_color='FFC7CE', fill_type='solid')

        # 处理净买入额前10表
        if '净买入额前10' in wb.sheetnames:
            ws1 = wb['净买入额前10']

            # 找到股票代码所在的列
            code_col = None
            for col in range(1, ws1.max_column + 1):
                if ws1.cell(row=1, column=col).value == '股票代码':
                    code_col = col
                    break

            if code_col:
                # 遍历数据行（跳过表头）
                for row in range(2, ws1.max_row + 1):
                    code = ws1.cell(row=row, column=code_col).value
                    if code in duplicate_codes:
                        # 为整行添加红色背景
                        for col in range(1, ws1.max_column + 1):
                            cell = ws1.cell(row=row, column=col)
                            cell.fill = red_fill

        # 处理机构席位净买入前10表
        if '机构席位净买入前10' in wb.sheetnames:
            ws2 = wb['机构席位净买入前10']

            # 找到股票代码所在的列
            code_col = None
            for col in range(1, ws2.max_column + 1):
                if ws2.cell(row=1, column=col).value == '股票代码':
                    code_col = col
                    break

            if code_col:
                # 遍历数据行（跳过表头）
                for row in range(2, ws2.max_row + 1):
                    code = ws2.cell(row=row, column=code_col).value
                    if code in duplicate_codes:
                        # 为整行添加红色背景
                        for col in range(1, ws2.max_column + 1):
                            cell = ws2.cell(row=row, column=col)
                            cell.fill = red_fill

        # 保存工作簿
        wb.save(filename)
        print(f"  ✅ Excel红色高亮标记完成")

    except Exception as e:
        print(f"  ⚠️ Excel高亮设置失败: {e}")


def merge_and_export_to_excel(main_data, detail_data, filename='lhb_table.xlsx'):
    """合并数据并导出到Excel"""
    print("💾 开始导出Excel文件...")

    # 1. 汇总表（包含主表和详细数据）
    summary_list = []
    all_codes = set(main_data.keys()) | set(detail_data.keys())

    for code in all_codes:
        item = {'股票代码': code}

        # 添加主表数据
        if code in main_data:
            item.update(main_data[code])

        # 添加详细数据（排除营业部明细）
        if code in detail_data:
            detail_item = {k: v for k, v in detail_data[code].items()
                           if k not in ['买入营业部', '卖出营业部']}
            item.update(detail_item)

        summary_list.append(item)

    df_summary = pd.DataFrame(summary_list)

    # 2. 营业部明细表
    broker_records = []
    for code in detail_data:
        stock_name = main_data.get(code, {}).get('股票名称', '')
        list_type = detail_data[code].get('榜单类型', '当日榜')

        # 买入营业部
        for broker in detail_data[code].get('买入营业部', []):
            broker_records.append({
                '股票代码': code,
                '股票名称': stock_name,
                '榜单类型': list_type,
                '方向': '买入',
                '营业部名称': broker['营业部名称'],
                '买入额(万)': broker['买入额/万'],
                '卖出额(万)': broker['卖出额/万'],
                '净额(万)': broker['净额/万']
            })

        # 卖出营业部
        for broker in detail_data[code].get('卖出营业部', []):
            broker_records.append({
                '股票代码': code,
                '股票名称': stock_name,
                '榜单类型': list_type,
                '方向': '卖出',
                '营业部名称': broker['营业部名称'],
                '买入额(万)': broker['买入额/万'],
                '卖出额(万)': broker['卖出额/万'],
                '净额(万)': broker['净额/万']
            })

    df_brokers = pd.DataFrame(broker_records)

    # 3. 排名表（仅当日榜；净买入/净卖出按净额正负互斥）
    df_net_buy_top10 = calculate_net_buy_top10_sheet(main_data, detail_data)
    df_net_sell_top10 = calculate_net_sell_top10_sheet(main_data, detail_data)
    df_institutional_top10 = calculate_institutional_net_buy_top10_sheet(main_data, detail_data)
    df_institutional_sell_top10 = calculate_institutional_net_sell_top10_sheet(main_data, detail_data)

    # 4. 写入Excel
    try:
        with pd.ExcelWriter(filename, engine='openpyxl') as writer:
            # 写入汇总表
            if not df_summary.empty:
                df_summary.to_excel(writer, sheet_name='汇总表', index=False)
                print(f"  ✓ 汇总表: {len(df_summary)} 行")

            # 写入营业部明细
            if not df_brokers.empty:
                df_brokers.to_excel(writer, sheet_name='营业部明细', index=False)
                print(f"  ✓ 营业部明细: {len(df_brokers)} 行")

            # 写入排名表
            if not df_net_buy_top10.empty:
                df_net_buy_top10.to_excel(writer, sheet_name='净买入额前10', index=False)
                print(f"  ✓ 净买入额前10: {len(df_net_buy_top10)} 行")

            if not df_net_sell_top10.empty:
                df_net_sell_top10.to_excel(writer, sheet_name='净卖出额前10', index=False)
                print(f"  ✓ 净卖出额前10: {len(df_net_sell_top10)} 行")

            if not df_institutional_top10.empty:
                df_institutional_top10.to_excel(writer, sheet_name='机构席位净买入前10', index=False)
                print(f"  ✓ 机构席位净买入前10: {len(df_institutional_top10)} 行")

            if not df_institutional_sell_top10.empty:
                df_institutional_sell_top10.to_excel(writer, sheet_name='机构席位净卖出前10', index=False)
                print(f"  ✓ 机构席位净卖出前10: {len(df_institutional_sell_top10)} 行")

            # 调整列宽
            for sheet_name in writer.sheets:
                sheet = writer.sheets[sheet_name]
                for column in sheet.columns:
                    max_length = 0
                    column_letter = column[0].column_letter

                    for cell in column:
                        try:
                            cell_length = len(str(cell.value))
                            if cell_length > max_length:
                                max_length = cell_length
                        except:
                            pass

                    adjusted_width = min(max_length + 2, 50)
                    sheet.column_dimensions[column_letter].width = adjusted_width

        print(f"✅ Excel文件已保存: {filename}")

        # 5. 应用红色高亮标记
        apply_excel_highlighting(filename, df_net_buy_top10, df_institutional_top10)

        return df_net_buy_top10, df_institutional_top10

    except Exception as e:
        print(f"❌ 保存Excel文件失败: {e}")
        return pd.DataFrame(), pd.DataFrame()


def create_ranking_image(df1, df2, image_path='lhb_table.png'):
    """将两个DataFrame绘制成一张图片，为重复股票行添加红色背景"""
    if df1.empty and df2.empty:
        print("⚠️ 没有排名数据，跳过图片生成")
        return

    print("🖼️ 开始生成排名图片...")

    # 找出在两个表中都出现的股票代码
    duplicate_codes = set()
    if not df1.empty and not df2.empty:
        df1_codes = set(df1['股票代码'].tolist())
        df2_codes = set(df2['股票代码'].tolist())
        duplicate_codes = df1_codes & df2_codes
        if duplicate_codes:
            print(f"  🎯 图片中将为 {len(duplicate_codes)} 支重复股票标记红色背景: {', '.join(duplicate_codes)}")

    # 创建一个更大的图形
    fig = plt.figure(figsize=(18, 10), facecolor='white')

    # 设置全局字体大小
    plt.rcParams.update({'font.size': 18})

    # 创建两个子图
    gs = fig.add_gridspec(2, 1, hspace=0.3, top=0.92, bottom=0.05)

    if not df1.empty:
        ax1 = fig.add_subplot(gs[0])
        ax1.axis('tight')
        ax1.axis('off')

        # 准备表格数据
        table_data = df1.values.tolist()
        col_labels = df1.columns.tolist()

        # 获取股票代码列的索引
        code_col_idx = col_labels.index('股票代码') if '股票代码' in col_labels else -1

        # 创建表格
        table1 = ax1.table(
            cellText=table_data,
            colLabels=col_labels,
            cellLoc='center',
            loc='center',
            colWidths=[0.05, 0.08, 0.11, 0.10, 0.07, 0.09, 0.16, 0.16]
        )

        # 设置表格样式
        table1.auto_set_font_size(False)
        table1.set_fontsize(17)
        table1.scale(1, 1.8)

        # 设置表头样式
        for (row, col), cell in table1.get_celld().items():
            if row == 0:  # 表头行
                cell.set_text_props(weight='bold')
                cell.set_facecolor('#4A90E2')
                cell.set_text_props(color='white')
                cell.set_fontsize(18)
            else:  # 数据行
                # 检查是否是重复股票
                if code_col_idx >= 0 and row <= len(table_data):
                    stock_code = table_data[row - 1][code_col_idx]
                    if stock_code in duplicate_codes:
                        # 为整行所有单元格设置红色背景
                        cell.set_facecolor('#FFB6C1')  # 浅红色
                    elif row % 2 == 0:  # 偶数行设置灰色背景
                        cell.set_facecolor('#F5F5F5')

        ax1.set_title('龙虎榜净买入额前10', pad=20, fontsize=18, weight='bold')

    if not df2.empty:
        ax2 = fig.add_subplot(gs[1])
        ax2.axis('tight')
        ax2.axis('off')

        # 准备表格数据
        table_data = df2.values.tolist()
        col_labels = df2.columns.tolist()

        # 获取股票代码列的索引
        code_col_idx = col_labels.index('股票代码') if '股票代码' in col_labels else -1

        # 创建表格
        table2 = ax2.table(
            cellText=table_data,
            colLabels=col_labels,
            cellLoc='center',
            loc='center',
            colWidths=[0.05, 0.08, 0.11, 0.10, 0.07, 0.09, 0.16, 0.16]
        )

        # 设置表格样式
        table2.auto_set_font_size(False)
        table2.set_fontsize(17)
        table2.scale(1, 1.8)

        # 设置表头样式
        for (row, col), cell in table2.get_celld().items():
            if row == 0:  # 表头行
                cell.set_text_props(weight='bold')
                cell.set_facecolor('#50C878')
                cell.set_text_props(color='white')
                cell.set_fontsize(18)
            else:  # 数据行
                # 检查是否是重复股票
                if code_col_idx >= 0 and row <= len(table_data):
                    stock_code = table_data[row - 1][code_col_idx]
                    if stock_code in duplicate_codes:
                        # 为整行所有单元格设置红色背景
                        cell.set_facecolor('#FFB6C1')  # 浅红色
                    elif row % 2 == 0:  # 偶数行设置灰色背景
                        cell.set_facecolor('#F5F5F5')

        ax2.set_title('机构席位净买入前10', pad=20, fontsize=18, weight='bold')

    # 添加图例说明
    if duplicate_codes:
        fig.text(0.5, 0.01, '注：红色背景表示该股票同时出现在两个排名榜中',
                 fontsize=14, style='italic', color='#666666',
                 ha='center', va='bottom')

    # 保存图片
    plt.savefig(image_path, dpi=100, bbox_inches='tight', facecolor='white',
                edgecolor='none', pad_inches=0.1)
    plt.close(fig)

    print(f"✅ 排名图片已保存: {image_path}")
    print(f"   图片尺寸: 1800x1000 像素, DPI: 100")


def main():
    """主函数"""
    print("=" * 60)
    print("龙虎榜数据爬取程序 v2.0")
    print("=" * 60)

    # 1. 获取最近交易日
    latest_date = get_latest_trade_date()
    print(f"📅 目标日期: {latest_date}")

    # 2. 获取对应日期的页面HTML（轮询直到四标题就绪）
    html = fetch_longhu_page_until_ready(latest_date)
    if not html:
        print("❌ 无法获取完整的龙虎榜数据，程序退出")
        return

    # 3. 解析HTML
    soup = BeautifulSoup(html, 'html.parser')

    # 4. 解析主表数据
    main_data = parse_main_table(soup)
    if not main_data:
        print("❌ 未提取到主表数据，程序退出")
        return

    # 5. 解析详细数据
    detail_data = parse_detail_blocks(soup, main_data)

    # 5.5 附加板块列（V 列概念关键词1；缺失留空）
    try:
        src_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")
        if src_dir not in sys.path:
            sys.path.insert(0, src_dir)
        import board_map as board_map_mod
        board_map_mod.attach_boards(main_data, board_map_mod.load_board_map())
    except Exception as e:  # noqa: BLE001
        print(f"⚠️ 板块列加载失败（板块留空继续）: {e}")

    # 6. 统计榜单类型
    main_3day_count = sum(1 for info in main_data.values() if info.get('榜单类型') == '3日榜')
    detail_3day_count = sum(1 for info in detail_data.values() if info.get('榜单类型') == '3日榜')

    print("\n📊 数据统计:")
    print(f"   主表数据: {len(main_data)} 条 (其中3日榜: {main_3day_count} 条)")
    print(f"   详细数据: {len(detail_data)} 条 (其中3日榜: {detail_3day_count} 条)")
    print(f"   当日榜数据: {len(main_data) - main_3day_count} 条")

    # 7. 导出到Excel并获取排名数据
    print("\n" + "=" * 40)
    print("生成Excel文件...")
    print("=" * 40)

    xlsx_path, png_path, df_net_buy, df_institutional = export_dated_files(
        latest_date.replace("-", ""), main_data, detail_data
    )

    print("\n" + "=" * 60)
    print("✅ 程序执行完成！")
    print("📁 生成文件:")
    print(f"   • {xlsx_path} (Excel数据文件)")
    print(f"   • {png_path} (排名图片)")
    print("=" * 60)

    # 显示前几行数据预览
    if not df_net_buy.empty:
        print("\n📋 净买入额前10预览:")
        print(df_net_buy.to_string(index=False))

    if not df_institutional.empty:
        print("\n📋 机构席位净买入前10预览:")
        print(df_institutional.to_string(index=False))


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️ 用户中断程序")
        sys.exit(0)
    except Exception as e:
        print(f"\n❌ 程序执行出错: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)