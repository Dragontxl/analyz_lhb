"""
DeepSeek 聊天自动化脚本（龙虎榜分析专用版）
功能：
1. 使用 akshare 获取最近三个交易日日期
2. 打开 https://chat.deepseek.com/
3. 首次手动登录，后续使用 cookies 自动登录
4. 上传三个交易日的龙虎榜数据文件
5. 发送龙虎榜分析提示词
6. 获取完整输出结果并保存到 analyz_lhb.txt
"""

from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout
import os
import time
import akshare as ak
from datetime import datetime, timedelta

# ==================== 配置项 ====================
DEEPSEEK_URL = "https://chat.deepseek.com/"
COOKIES_FILE = "deepseek_cookies.json"
BASE_FILE_PATH = r"E:\二级\idea"  # 龙虎榜文件基础路径
OUTPUT_FILE = "analyz_lhb.txt"  # 输出文件名

# 提示词模板【修改】
PROMPT_TEMPLATE = """根据附件{file1}、{file2}、{file3}的内容，重点分析{file1}，{file2}和{file3}的内容为辅助，分析龙虎榜数据,内容包括但不限于：
1.龙虎榜整体概况：
2.净买入/卖出前十：
净买入前十：
净卖出前十：
机构净买入前十：
机构净卖出前十：
3.机构动向及活跃度：
4.游资与知名席位动向及活跃度：
5.资金共振方向：
6.三日趋势对比：
7.异动原因统计分类：
8.龙虎榜总结：
"""

# 登录状态检测 XPath
LOGIN_CHECK_XPATH = '//*[@id="root"]/div/div/div[2]/div[1]/div/div[2]/div[2]/div/div[2]/span'
TIMEOUT = 60000


# ==================== 交易日获取功能 ====================
def get_recent_trading_days(num_days=3):
    """
    使用 akshare 获取最近 N 个交易日日期
    :param num_days: 需要获取的交易日数量
    :return: 交易日日期列表（格式：YYYYMMDD）
    """
    print("\n" + "=" * 60)
    print(f"📅 获取最近 {num_days} 个交易日日期")
    print("=" * 60)

    try:
        # 获取 A 股交易日历
        stock_info = ak.stock_info_a_code_name()

        # 获取当前日期之前的交易日（通过查询股票历史数据来判断交易日）
        # 使用上证指数历史数据来获取交易日
        index_df = ak.stock_zh_index_daily(symbol="sh000001")

        # 获取最近 num_days 个交易日的日期
        trading_days = []
        dates = index_df['date'].tolist()

        # 从后往前取 num_days 个交易日
        for i in range(len(dates) - 1, -1, -1):
            if len(trading_days) >= num_days:
                break
            date_str = dates[i]
            # 转换为 YYYYMMDD 格式
            date_obj = datetime.strptime(str(date_str), '%Y-%m-%d')
            trading_days.append(date_obj.strftime('%Y%m%d'))

        print(f"✅ 获取到 {len(trading_days)} 个交易日：{trading_days}")
        return trading_days

    except Exception as e:
        print(f"❌ 获取交易日失败：{e}")
        print("💡 尝试使用备用方法（基于当前日期推算）...")

        # 备用方法：从当前日期往前推算（跳过周末）
        trading_days = []
        current_date = datetime.now()
        days_back = 0

        while len(trading_days) < num_days and days_back < 20:
            check_date = current_date - timedelta(days=days_back)
            # 跳过周末
            if check_date.weekday() < 5:  # 0-4 是周一到周五
                trading_days.append(check_date.strftime('%Y%m%d'))
            days_back += 1

        print(f"⚠️ 备用方法获取到 {len(trading_days)} 个交易日：{trading_days}")
        return trading_days


def get_lhb_file_paths(trading_days):
    """
    根据交易日生成龙虎榜文件路径
    :param trading_days: 交易日列表
    :return: 文件路径列表
    """
    file_paths = []
    for day in trading_days:
        file_path = os.path.join(BASE_FILE_PATH, f"{day}_lhb_table.xlsx")
        file_paths.append(file_path)

    return file_paths


def check_lhb_files(file_paths):
    """
    检查龙虎榜文件是否存在
    :param file_paths: 文件路径列表
    :return: 存在的文件路径列表
    """
    existing_files = []
    for path in file_paths:
        if os.path.exists(path):
            print(f"✅ 找到文件：{path}")
            existing_files.append(path)
        else:
            print(f"❌ 文件不存在：{path}")

    return existing_files


# ==================== 登录状态检测 ====================
def check_login_status(page):
    """检查登录状态"""
    try:
        page.wait_for_timeout(3000)
        try:
            element = page.locator(f'xpath={LOGIN_CHECK_XPATH}')
            element.wait_for(state='visible', timeout=5000)
            print("❌ 检测到未登录状态")
            return False
        except PlaywrightTimeout:
            print("✅ 检测到已登录状态")
            return True
    except Exception as e:
        print(f"⚠️ 登录状态检查异常：{e}")
        return True


def save_login_state(context, filepath=COOKIES_FILE):
    """保存登录状态到文件"""
    try:
        context.storage_state(path=filepath)
        print(f"✅ 登录状态已保存到：{filepath}")
    except Exception as e:
        print(f"❌ 保存登录状态失败：{e}")


def load_login_state(filepath=COOKIES_FILE):
    """从文件加载登录状态"""
    if os.path.exists(filepath):
        print(f"✅ 找到已保存的登录状态文件：{filepath}")
        return filepath
    else:
        print("⚠️ 未找到登录状态文件，需要手动登录")
        return None


# ==================== 文件上传功能 ====================
def upload_file(page, file_path):
    """上传单个文件到 DeepSeek"""
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"文件不存在：{file_path}")

    print(f"📎 准备上传文件：{file_path}")
    try:
        file_input = page.locator('input[type="file"]').first
        file_input.set_input_files(file_path)
        print(f"✅ 通过 input[type=file] 上传成功")
        return True

    except Exception as e:
        print(f"❌ 文件上传失败：{e}")
        return False

    # try:
    #     with page.expect_file_chooser(timeout=10000) as fc_info:
    #         upload_selectors = [
    #             # 'button[aria-label*="upload" i]',
    #             # 'button[aria-label*="上传" i]',
    #             # 'button[aria-label*="attach" i]',
    #             # 'button[aria-label*="附件" i]',
    #             # 'button[aria-label*="file" i]',
    #             # 'button[class*="upload"]',
    #             # 'button[class*="attach"]',
    #             # 'div[class*="upload"]',
    #             # 'svg[class*="upload"]',
    #             # 'i[class*="upload"]',
    #             # 'i[class*="attach"]',
    #             # 'i[class*="paperclip"]',
    #             # '[data-testid*="upload"]',
    #             # '[data-testid*="attach"]',
    #             # 'button:has-text("📎")',
    #             # 'button:has-text("📁")',
    #         ]
    #
    #         clicked = False
    #         for selector in upload_selectors:
    #             try:
    #                 element = page.locator(selector).first
    #                 if element.is_visible(timeout=1000):
    #                     element.click()
    #                     print(f"✅ 点击上传按钮：{selector}")
    #                     clicked = True
    #                     break
    #             except:
    #                 continue
    #
    #         if not clicked:
    #             print("⚠️ 未找到标准上传按钮，尝试在输入框附近查找...")
    #             try:
    #                 input_container = page.locator('textarea').first.locator('xpath=..').locator('xpath=..')
    #                 upload_btn = input_container.locator('button').first
    #                 if upload_btn.is_visible(timeout=1000):
    #                     upload_btn.click()
    #                     clicked = True
    #                     print("✅ 点击输入框附近的上传按钮")
    #             except:
    #                 pass
    #
    #         if not clicked:
    #             page.locator('textarea').first.click()
    #             page.wait_for_timeout(1000)
    #             page.keyboard.press('Control+u')
    #
    #     file_chooser = fc_info.value
    #     file_chooser.set_files(file_path)
    #     print(f"✅ 文件已选择：{file_path}")
    #
    #     page.wait_for_timeout(1000)
    #
    #     file_name = os.path.basename(file_path)
    #     try:
    #         page.locator(f'text="{file_name}"').wait_for(state='visible', timeout=1000)
    #         print(f"✅ 文件上传成功：{file_name}")
    #     except:
    #         print("⚠️ 未能确认文件显示，但继续执行...")
    #
    #     return True
    #
    # except PlaywrightTimeout:
    #     print("❌ 文件选择器超时，尝试备用方法...")
    #     try:
    #         file_input = page.locator('input[type="file"]').first
    #         file_input.set_input_files(file_path)
    #         print(f"✅ 通过 input[type=file] 上传成功")
    #         return True
    #     except Exception as e:
    #         print(f"❌ 备用方法也失败：{e}")
    #         return False
    # except Exception as e:
    #     print(f"❌ 文件上传失败：{e}")
    #     return False


def upload_multiple_files(page, file_paths):
    """
    上传多个文件到 DeepSeek
    :param page: Playwright page 对象
    :param file_paths: 文件路径列表
    :return: 成功上传的文件数量
    """
    print("\n" + "=" * 60)
    print("📎 开始上传多个文件")
    print("=" * 60)

    success_count = 0

    for i, file_path in enumerate(file_paths):
        print(f"\n--- 上传第 {i + 1}/{len(file_paths)} 个文件 ---")
        try:
            if upload_file(page, file_path):
                success_count += 1
                # 等待文件上传完成
                page.wait_for_timeout(3000)
            else:
                print(f"⚠️ 第 {i + 1} 个文件上传失败")
        except Exception as e:
            print(f"❌ 第 {i + 1} 个文件上传异常：{e}")

    print(f"\n📊 文件上传完成：{success_count}/{len(file_paths)} 成功")
    return success_count


# ==================== 消息发送功能 ====================
def send_message(page, message):
    """发送消息"""
    try:
        textarea = page.locator('textarea').first
        textarea.wait_for(state='visible', timeout=5000)

        textarea.fill('')
        textarea.fill(message)
        print(f"📝 已输入提示词（{len(message)} 字符）")

        page.wait_for_timeout(2000)

        textarea.press('Enter')
        print("📤 消息已发送")

        return True
    except Exception as e:
        print(f"❌ 发送消息失败：{e}")
        return False


# ==================== 响应等待与获取 ====================
def wait_for_response_complete(page, timeout=300000):
    """
    等待 AI 响应完全完成（流式输出结束）
    """
    print("⏳ 等待 AI 响应完成...")

    start_time = time.time()
    last_content = ""
    stable_count = 0
    required_stable = 3

    loading_selectors = [
        'div[class*="loading"]',
        'div[class*="spinner"]',
        'div[class*="thinking"]',
        'div[class*="typing"]',
        'div[class*="pulse"]',
        '[class*="animate"]',
        'div[class*="cursor"]',
    ]

    response_selectors = [
        'div[class*="message"]:last-child div[class*="content"]',
        'div[class*="assistant"]:last-child div[class*="content"]',
        'div[class*="response"]:last-child',
        'article:last-child div[class*="content"]',
        'div[class*="markdown"]:last-child',
        'div[class*="prose"]:last-child',
        'div[class*="message"]:last-child',
    ]

    while time.time() - start_time < timeout / 1000:
        has_loading = False
        for selector in loading_selectors:
            try:
                elements = page.locator(selector)
                if elements.count() > 0:
                    for i in range(min(elements.count(), 5)):
                        try:
                            if elements.nth(i).is_visible(timeout=1000):
                                has_loading = True
                                break
                        except:
                            continue
                if has_loading:
                    break
            except:
                continue

        current_content = ""
        for selector in response_selectors:
            try:
                elem = page.locator(selector).last
                if elem.is_visible(timeout=2000):
                    text = elem.inner_text()
                    if text and len(text.strip()) > 20:
                        current_content = text.strip()
                        break
            except:
                continue

        if current_content and current_content == last_content:
            stable_count += 1
            print(f"  📊 内容稳定计数：{stable_count}/{required_stable}")
        else:
            stable_count = 0
            if current_content:
                print(f"  📝 当前响应长度：{len(current_content)} 字符")

        last_content = current_content

        if stable_count >= required_stable and not has_loading and len(current_content) > 100:
            print("✅ 响应完成，内容已稳定")
            return current_content

        if not has_loading and len(current_content) > 500 and stable_count >= 2:
            print("✅ 响应基本完成")
            return current_content

        page.wait_for_timeout(2000)

    print("⚠️ 等待响应超时")
    return last_content if last_content else None


def get_full_response_text(page):
    """获取完整的响应文本（备用方法）"""
    try:
        message_containers = page.locator('div[class*="message"]')
        count = message_containers.count()

        if count > 0:
            last_message = message_containers.last
            try:
                content = last_message.inner_text()
                if content and len(content.strip()) > 50:
                    return content.strip()
            except:
                pass

        markdown_elems = page.locator('div[class*="markdown"]')
        if markdown_elems.count() > 0:
            content = markdown_elems.last.inner_text()
            if content and len(content.strip()) > 50:
                return content.strip()

        keywords = ["龙虎榜", "分析", "席位", "资金", "买入", "卖出", "涨停", "机构"]
        for keyword in keywords:
            try:
                elem = page.locator(f'text="{keyword}"').last
                parent = elem.locator('xpath=../..')
                content = parent.inner_text()
                if content and len(content.strip()) > 100:
                    return content.strip()
            except:
                continue

        return None

    except Exception as e:
        print(f"❌ 获取文本失败：{e}")
        return None


# ==================== 主函数 ====================
def main():
    """主函数"""
    print("=" * 60)
    print("DeepSeek 聊天自动化脚本（龙虎榜分析专用版）")
    print("=" * 60)

    # 获取最近三个交易日
    trading_days = get_recent_trading_days(num_days=3)

    if len(trading_days) < 3:
        print(f"⚠️ 只获取到 {len(trading_days)} 个交易日，将继续执行")

    # 生成文件路径
    file_paths = get_lhb_file_paths(trading_days)

    # 检查文件是否存在
    existing_files = check_lhb_files(file_paths)

    if len(existing_files) == 0:
        print("❌ 没有找到任何龙虎榜文件，请检查文件路径")
        return

    # 构建提示词（使用文件名）
    file_names = [os.path.basename(f) for f in existing_files]

    # 确保至少有 3 个文件名用于提示词
    while len(file_names) < 3:
        file_names.append("（无数据）")

    full_prompt = PROMPT_TEMPLATE.format(
        file1=file_names[0],
        file2=file_names[1],
        file3=file_names[2]
    )

    print(f"\n📝 完整提示词：{full_prompt}")
    print(f"📊 提示词长度：{len(full_prompt)} 字符")

    with sync_playwright() as p:
        # 启动浏览器
        browser = p.chromium.launch(headless=False)

        # 检查是否有保存的登录状态
        storage_state = load_login_state(COOKIES_FILE)

        if storage_state:
            context = browser.new_context(storage_state=storage_state)
            page = context.new_page()
        else:
            context = browser.new_context()
            page = context.new_page()

        page.set_viewport_size({"width": 1920, "height": 1080})

        # 打开网站
        print(f"\n🌐 打开网站：{DEEPSEEK_URL}")
        page.goto(DEEPSEEK_URL, timeout=TIMEOUT)
        page.wait_for_load_state('networkidle')

        # 检查登录状态
        is_logged_in = check_login_status(page)

        if not is_logged_in:
            print("\n" + "=" * 60)
            print("⚠️  需要手动登录！")
            print("请在浏览器中完成登录操作...")
            print("登录完成后，按回车键继续...")
            print("=" * 60 + "\n")

            input("按回车键确认已完成登录...")

            page.reload()
            page.wait_for_load_state('networkidle')
            page.wait_for_timeout(3000)

            if check_login_status(page):
                save_login_state(context, COOKIES_FILE)
                print("✅ 登录状态已保存，下次运行将自动登录")
            else:
                print("❌ 登录失败，请重试")
                browser.close()
                return

        page.wait_for_timeout(3000)

        # 上传多个文件
        upload_success = upload_multiple_files(page, existing_files)

        if upload_success == 0:
            print("⚠️ 所有文件上传失败，但将继续尝试发送消息...")

        page.wait_for_timeout(3000)

        # 发送提示词
        print("\n" + "=" * 60)
        print("📝 发送提示词")
        print("=" * 60)
        send_message(page, full_prompt)

        # 等待并获取响应
        print("\n" + "=" * 60)
        print("⏳ 等待 AI 分析结果")
        print("=" * 60)
        response = wait_for_response_complete(page, timeout=50000)  # 2分钟超时（龙虎榜分析可能需要更长时间）

        # 如果主要方法失败，尝试备用方法
        if not response or len(response) < 100:
            print("⚠️ 主要方法获取内容过短，尝试备用方法...")
            page.wait_for_timeout(5000)
            response = get_full_response_text(page)

        if response:
            print("\n" + "=" * 60)
            print("✅ AI 分析结果")
            print("=" * 60)
            print(response)

            # 保存结果到文件
            with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
                f.write(response)
            print(f"\n💾 结果已保存到：{OUTPUT_FILE}")
            print(f"📊 结果长度：{len(response)} 字符")
        else:
            print("❌ 未能获取到 AI 响应")
            screenshot_file = "deepseek_debug_screenshot.png"
            page.screenshot(path=screenshot_file)
            print(f"📸 已保存调试截图：{screenshot_file}")

        # 保持浏览器打开以便查看
        print("\n" + "=" * 60)
        print("浏览器将在 2 秒后关闭...")
        print("=" * 60)
        page.wait_for_timeout(2000)

        browser.close()
        print("✅ 脚本执行完成")


if __name__ == "__main__":
    main()