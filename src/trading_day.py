"""交易日判定：复用 analyz_panzh 的「东方财富财经早餐存在性」逻辑，page_size 扩大到 150。

盘后 16:30 运行时盘中新闻较多，早餐链接会被挤到列表靠后，故检查范围需扩大到 150 条。
"""
import json
import uuid

import requests

import config
import alert
import date_utils

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    ),
    "Accept-Language": "zh-CN,zh;q=0.9",
}

_EASTMONEY_BREAKFAST_API = (
    "https://np-listapi.eastmoney.com/comm/web/getNewsByColumns"
    "?client=web&biz=web_news_col&column=344&order=1&needInteractData=0"
    "&page_index={page_index}&page_size={page_size}&req_trace={trace}&"
    "fields=code,showTime,title,mediaName,summary,image,url,uniqueUrl,Np_dst"
    "&types=1,20&callback=_emcb"
)
_EASTMONEY_BREAKFAST_HEADERS = dict(HEADERS)
_EASTMONEY_BREAKFAST_HEADERS.update({"Referer": "https://finance.eastmoney.com/a/ccjdd.html"})

PAGE_SIZE = 150  # 盘后扩大到 150 条，避免盘中新闻淹没当日早餐链接
MAX_PAGES = 3    # 仍取不到时最多再翻 2 页兜底


def _parse_response(text: str) -> list:
    t = text.strip()
    if t.startswith("_emcb("):
        t = t[6:]
    if t.endswith(");"):
        t = t[:-2]
    elif t.endswith(")"):
        t = t[:-1]
    data = json.loads(t)
    return (data.get("data") or {}).get("list", []) or []


def _first_breakfast(items: list, cn_date: str):
    """在条目列表中找「东方财富财经早餐 {cn_date}」，返回 (title, href) 或 None。"""
    target = f"东方财富财经早餐 {cn_date}"
    for it in items:
        title = it.get("title", "") or ""
        if target in title:
            href = it.get("url") or it.get("uniqueUrl") or ""
            if href.startswith("//"):
                href = "https:" + href
            elif href.startswith("/"):
                from urllib.parse import urljoin
                href = urljoin("https://finance.eastmoney.com", href)
            return title, href
    return None


def find_eastmoney_breakfast(cn_date: str):
    """东方财富财经早餐存在性校验。命中返回 (title, href)，否则 None。"""
    for page in range(1, MAX_PAGES + 1):
        api = _EASTMONEY_BREAKFAST_API.format(
            page_index=page, page_size=PAGE_SIZE, trace=uuid.uuid4()
        )
        try:
            resp = requests.get(api, headers=_EASTMONEY_BREAKFAST_HEADERS, timeout=15)
            items = _parse_response(resp.text)
        except Exception as e:  # noqa: BLE001
            print(f"[TRADING] 东方财富早餐接口解析失败(第{page}页): {e}")
            continue
        found = _first_breakfast(items, cn_date)
        if found:
            return found
        if len(items) < PAGE_SIZE:
            # 已到末页仍无命中，无需继续翻页
            break
    return None


def is_trading_day(cn_date: str = None) -> bool:
    """是否存在「东方财富财经早餐 {m}月{dd}日」即代表为交易日。"""
    cn_date = cn_date or date_utils.cn_date()
    try:
        found = find_eastmoney_breakfast(cn_date)
    except Exception as e:  # noqa: BLE001
        alert.send_source_alert("东方财富财经早餐判定", str(e), date_utils.date8())
        return False
    return found is not None


if __name__ == "__main__":
    print("交易日判定:", is_trading_day())
