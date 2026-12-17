from __future__ import annotations

import html
import json
import os
import re
import sys
import time
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "news_cache.json"
USER_AGENT = "MorningAlpha/1.1 (+https://dahlia-827.github.io/Morning-Alpha/)"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 官方 RSS 是主干；主题检索用于补充 AI、企业决策和跨市场线索。
# access=mainland 表示来源本身通常可在中国大陆直接访问；proxy 表示可能需要代理。
SOURCES = [
    {"kind": "rss", "category": "商业", "name": "36氪·商业科技", "url": "https://www.36kr.com/feed", "access": "mainland"},
    {"kind": "rss", "category": "商业", "name": "36氪·最新快讯", "url": "https://www.36kr.com/feed-newsflash", "access": "mainland"},
    {"kind": "rss", "category": "AI", "name": "36氪·科技文章", "url": "https://www.36kr.com/feed-article", "access": "mainland"},
    {"kind": "rss", "category": "中国", "name": "国家统计局", "url": "https://www.stats.gov.cn/sj/zxfb/rss.xml", "access": "mainland"},
    {"kind": "rss", "category": "中国", "name": "国家统计局·数据解读", "url": "https://www.stats.gov.cn/sj/sjjd/rss.xml", "access": "mainland"},
    {"kind": "rss", "category": "美国", "name": "Federal Reserve", "url": "https://www.federalreserve.gov/feeds/press_all.xml", "access": "proxy"},
    {"kind": "rss", "category": "美国", "name": "U.S. SEC", "url": "https://www.sec.gov/rss/news/press.xml", "access": "proxy"},
    {"kind": "google", "category": "AI", "query": "人工智能 OR 大模型 OR DeepSeek OR 通义千问 OR 智能体", "access": "proxy"},
    {"kind": "google", "category": "AI", "query": "开源模型 OR 豆包 OR 混元 OR 文心 OR 算力", "access": "proxy"},
    {"kind": "google", "category": "美国", "query": "美股 OR 美联储 OR 纳斯达克", "access": "proxy"},
    {"kind": "google", "category": "美国", "query": "英伟达 OR 黄仁勋 OR 美股财报 OR 微软财报 OR OpenAI上市", "access": "proxy"},
    {"kind": "google", "category": "中国", "query": "A股 OR 证监会 OR 沪深 OR 中国金融监管", "access": "proxy"},
    {"kind": "google", "category": "商业", "query": "并购 OR 融资 OR IPO OR 财务造假 OR 企业家", "access": "proxy"},
    {"kind": "google", "category": "全球", "query": "全球股市 OR 欧洲央行 OR 日经指数 OR 全球市场", "access": "proxy"},
]

def clean(value: str | None) -> str:
    value = html.unescape(value or "")
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", value)).strip()


def has_chinese(value: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", value))


def stamp(value: str | None) -> float:
    if not value:
        return 0
    try:
        return parsedate_to_datetime(value).timestamp()
    except (TypeError, ValueError, OverflowError):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except (TypeError, ValueError, OverflowError):
            return 0


def request_xml(url: str) -> ET.Element:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/rss+xml, application/xml, text/xml"})
    with urllib.request.urlopen(request, timeout=12) as response:
        return ET.fromstring(response.read())


def text_from(element: ET.Element, names: tuple[str, ...]) -> str:
    for name in names:
        node = element.find(name)
        if node is not None and node.text:
            return clean(node.text)
    return ""


def fetch_rss(source: dict) -> list[dict]:
    root = request_xml(source["url"])
    entries = root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry")
    rows = []
    for entry in entries[:15]:
        title = text_from(entry, ("title", "{http://www.w3.org/2005/Atom}title"))
        link = text_from(entry, ("link", "{http://www.w3.org/2005/Atom}link"))
        if not link:
            link_node = entry.find("{http://www.w3.org/2005/Atom}link")
            link = clean(link_node.attrib.get("href")) if link_node is not None else ""
        summary = text_from(entry, ("description", "summary", "{http://www.w3.org/2005/Atom}summary", "{http://purl.org/rss/1.0/modules/content/}encoded"))
        published = text_from(entry, ("pubDate", "published", "updated", "{http://www.w3.org/2005/Atom}published", "{http://www.w3.org/2005/Atom}updated"))
        if title and link and has_chinese(title):
            category = source["category"]
            if category == "AI" and not re.search(r"AI|人工智能|大模型|模型|芯片|机器人|智能体|量子|算力|开源|自动驾驶", title, re.I):
                category = "商业"
            rows.append({"category": category, "source": source["name"], "title": title, "summary": summary[:300], "link": link, "access": source["access"], "timestamp": stamp(published), "official": source["name"] in {"国家统计局", "国家统计局·数据解读", "Federal Reserve", "U.S. SEC"}})
    return rows


def fetch_google(source: dict) -> list[dict]:
    params = {"q": source["query"] + " when:1d", "hl": "zh-CN", "gl": "CN", "ceid": "CN:zh-Hans"}
    root = request_xml("https://news.google.com/rss/search?" + urllib.parse.urlencode(params))
    rows = []
    for item in root.findall(".//item")[:12]:
        title = text_from(item, ("title",))
        link = text_from(item, ("link",))
        summary = text_from(item, ("description",))
        if summary.startswith(title.split(" - ")[0]):
            summary = ""
        published = text_from(item, ("pubDate",))
        if not title or not link:
            continue
        match = re.search(r"\s-\s([^|]+)$", title)
        source_name = match.group(1).strip()[:50] if match else "公开资讯聚合"
        # 面向中文读者：英文标题不直接进入首页，优先等待国内中文转载或官方中文线索。
        if not has_chinese(title):
            continue
        rows.append({"category": source["category"], "source": source_name, "title": title, "summary": summary[:300], "link": link, "access": source["access"], "timestamp": stamp(published), "official": False})
    return rows


def importance(item: dict) -> int:
    text = f"{item.get('title', '')} {item.get('summary', '')}"
    keywords = ("造假", "处罚", "调查", "起诉", "破产", "裁员", "辞任", "任命", "上市", "IPO", "并购", "收购", "融资", "财报", "业绩", "开源", "发布", "重大", "监管")
    return sum(3 for keyword in keywords if keyword.lower() in text.lower()) + (1 if item.get("official") else 0)


def is_useful(item: dict) -> bool:
    text = f"{item.get('title', '')} {item.get('summary', '')}"
    macro_only = ("国民经济运行", "采购经理指数", "创新指数", "固定资产投资", "房地产市场", "能源生产", "社会消费品零售", "商品住宅", "工业生产者出厂价格", "居民消费价格", "CPI和PPI", "规模以上工业增加值", "价格变动", "国民经济和社会发展", "民生统计", "农业经济", "工业经济", "服务业平稳增长", "流通领域", "投资数据", "消费市场", "失业率", "大类资产", "全球利率")
    company_signals = ("公司", "企业", "上市", "并购", "收购", "融资", "财报", "公告", "产品", "模型", "开源", "CEO", "创始人", "董事长", "处罚", "造假")
    title = item.get("title", "")
    if item.get("source", "").startswith("国家统计局"):
        return False
    return not (any(word in title for word in macro_only) and not any(word in title for word in company_signals))


CST = timezone(timedelta(hours=8))
INTERVAL = 4 * 3600
RETRY = 15 * 60
CATEGORIES = ("AI", "美国", "中国", "商业", "全球")


def read_cache():
    try:
        data = json.loads(OUT.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            return data
    except (OSError, ValueError):
        pass
    return {"items": []}


def collect(source):
    try:
        return fetch_rss(source) if source["kind"] == "rss" else fetch_google(source)
    except Exception as exc:
        if sys.stdout:
            print("Unavailable:", source.get("name", source["category"]), type(exc).__name__)
        return []


def refresh():
    with ThreadPoolExecutor(max_workers=6) as pool:
        batches = list(pool.map(collect, SOURCES))
    now = time.time()
    recent = [row for batch in batches for row in batch
              if now - 86400 <= row["timestamp"] <= now + 300
              and row["link"].startswith(("https://", "http://")) and is_useful(row)]
    if not recent:
        return False

    # A failed feed should not remove the last day's items from another section.
    for row in read_cache()["items"]:
        if now - 86400 <= row.get("timestamp", 0) <= now + 300:
            recent.append(row)
    recent.sort(key=lambda row: (row["timestamp"] // 7200, importance(row), row["timestamp"]), reverse=True)
    seen = set()
    counts = dict.fromkeys(CATEGORIES, 0)
    items = []
    for row in recent:
        category = row["category"]
        key = re.sub(r"\W", "", row["title"].split(" - ")[0].lower())[:100]
        if not key or key in seen or counts.get(category, 12) >= 12:
            continue
        seen.add(key)
        counts[category] += 1
        row["time"] = datetime.fromtimestamp(row["timestamp"], CST).strftime("%m-%d %H:%M")
        items.append(row)
    if not items:
        return False
    result = {"updated_at": datetime.fromtimestamp(now, CST).strftime("%Y-%m-%d %H:%M"),
              "updated_epoch": int(now), "items": items,
              "source_count": sum(bool(batch) for batch in batches)}
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=OUT.parent, delete=False) as tmp:
        json.dump(result, tmp, ensure_ascii=False, indent=2)
    os.replace(tmp.name, OUT)
    return True


if __name__ == "__main__":
    if not refresh():
        sys.exit("No recent news available. Previous cache retained.")
    print("Updated:", read_cache()["updated_at"])
