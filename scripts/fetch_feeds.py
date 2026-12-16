#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
考研外刊云端聚合脚本（仅用标准库，GitHub Actions 每天运行）。

在 GitHub 云端抓取各外刊的公开 RSS（云端不受国内网络限制），
合并成一份 feeds.json，供「考研外刊」App 的「云端精选」源读取。

只聚合 RSS 原生提供的标题 / 链接 / 摘要 / RSS 自带正文片段，
不抓取、不存储任何付费内容或完整网页。
"""
import sys
import json
import re
import html
import time
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone

# (显示名, RSS 地址, 难度, 来源主页)
FEEDS = [
    # --- 考研经典题源 ---
    ("BBC Learning English", "https://podcasts.files.bbci.co.uk/p02pc9tn.rss", "easy", "https://www.bbc.co.uk/learningenglish/"),
    ("BBC News · World", "https://feeds.bbci.co.uk/news/world/rss.xml", "medium", "https://www.bbc.com/news/world"),
    ("BBC News · Business", "https://feeds.bbci.co.uk/news/business/rss.xml", "medium", "https://www.bbc.com/news/business"),
    ("BBC News · Science", "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml", "medium", "https://www.bbc.com/news/science_and_environment"),
    ("The Economist · Leaders", "https://www.economist.com/leaders/rss.xml", "hard", "https://www.economist.com/leaders"),
    ("The Economist · Science", "https://www.economist.com/science-and-technology/rss.xml", "hard", "https://www.economist.com/science-and-technology"),
    ("The Guardian · World", "https://www.theguardian.com/world/rss", "medium", "https://www.theguardian.com/world"),
    ("The Guardian · Education", "https://www.theguardian.com/education/rss", "medium", "https://www.theguardian.com/education"),
    ("The Guardian · Environment", "https://www.theguardian.com/environment/rss", "medium", "https://www.theguardian.com/environment"),
    ("The Conversation", "https://theconversation.com/us/articles.atom", "hard", "https://theconversation.com/us"),
    ("The Atlantic", "https://www.theatlantic.com/feed/all/", "hard", "https://www.theatlantic.com/"),
    ("The New York Times · World", "https://rss.nytimes.com/services/xml/rss/nyt/World.xml", "hard", "https://www.nytimes.com/section/world"),
    ("The Washington Post · World", "https://feeds.washingtonpost.com/rss/world", "hard", "https://www.washingtonpost.com/world/"),
    ("Newsweek", "https://www.newsweek.com/rss", "medium", "https://www.newsweek.com/"),
    ("TIME", "https://time.com/feed/", "medium", "https://time.com/"),
    ("Project Syndicate", "https://www.project-syndicate.org/rss", "hard", "https://www.project-syndicate.org/"),
    # --- 科技 / 科学（考研阅读常考题材） ---
    ("Scientific American", "http://rss.sciam.com/ScientificAmerican-Global", "hard", "https://www.scientificamerican.com/"),
    ("Nature", "https://www.nature.com/nature.rss", "hard", "https://www.nature.com/"),
    ("New Scientist", "https://www.newscientist.com/feed/", "hard", "https://www.newscientist.com/"),
    ("MIT Technology Review", "https://www.technologyreview.com/feed/", "medium", "https://www.technologyreview.com/"),
    ("WIRED", "https://www.wired.com/feed/rss", "medium", "https://www.wired.com/"),
    ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/index", "medium", "https://arstechnica.com/"),
    ("Science Daily", "https://www.sciencedaily.com/rss/top/science.xml", "medium", "https://www.sciencedaily.com/"),
    ("Smithsonian Magazine", "https://www.smithsonianmag.com/rss/latest_articles/", "hard", "https://www.smithsonianmag.com/"),
    ("NPR News", "https://feeds.npr.org/1001/rss.xml", "medium", "https://www.npr.org/"),
    ("NPR Science", "https://feeds.npr.org/1007/rss.xml", "medium", "https://www.npr.org/sections/science/"),
    ("Aeon", "https://aeon.co/feed.rss", "hard", "https://aeon.co/"),
]

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
MAX_PER_FEED = 6
MAX_TOTAL = 240
SUMMARY_MAX = 260
PARAS_MAX_CHARS = 1600
MIN_WORDS = 8  # 总词数低于此值的条目算垃圾（如图注/专栏小标题）

# 优惠码/带货类垃圾标题（WIRED 等站点的 RSS 会混入）
JUNK_TITLE = re.compile(
    r"(?i)promo\s*codes?|coupon|voucher|\d{2}%\s*off|best\s+deals|our favorite deals"
)


def fetch(url, timeout=25):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    return raw


def local(tag):
    return tag.split("}")[-1].lower() if isinstance(tag, str) else ""


def clean_text(s):
    if not s:
        return ""
    # 块级标签变成换行，行内标签去掉
    s = re.sub(r"(?i)<\s*br\s*/?\s*>", "\n", s)
    s = re.sub(r"(?i)</\s*(p|div|li|h[1-6]|blockquote)\s*>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in s.split("\n")]
    return "\n".join(ln for ln in lines if ln)


def to_paragraphs(text):
    """HTML 文本 -> 纯文本段落列表（保留原始分段，过滤过短碎片）"""
    if not text:
        return []
    raw = re.sub(r"(?i)<\s*br\s*/?\s*>", "\n", text)
    raw = re.sub(r"(?i)</\s*(p|div|li|h[1-6]|blockquote)\s*>", "\n", raw)
    raw = re.sub(r"<[^>]+>", " ", raw)
    raw = html.unescape(raw)
    out = []
    total = 0
    for line in raw.split("\n"):
        line = re.sub(r"\s+", " ", line).strip()
        if len(line) < 30:
            continue
        if total + len(line) > PARAS_MAX_CHARS:
            if not out:
                out.append(line[:PARAS_MAX_CHARS])
            break
        out.append(line)
        total += len(line)
    return out


def parse_date(raw):
    raw = (raw or "").strip()
    if not raw:
        return int(time.time() * 1000)
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    except Exception:
        pass
    try:
        iso = raw.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return int(dt.timestamp() * 1000)
    except Exception:
        return int(time.time() * 1000)


def parse_feed(xml_bytes):
    """解析 RSS2.0 / Atom，返回 [{title, link, description, content, publishedAt}]"""
    root = ET.fromstring(xml_bytes)
    items = []
    for elem in root.iter():
        if local(elem.tag) not in ("item", "entry"):
            continue
        title = link = guid = desc = content = date = ""
        for c in list(elem):
            t = local(c.tag)
            text = (c.text or "").strip()
            if t == "title" and not title:
                title = text
            elif t == "link" and not link:
                href = c.attrib.get("href")
                if href and not text:
                    # Atom: 优先 alternate，其次任意非 self 链接
                    rel = c.attrib.get("rel", "alternate")
                    if rel in ("alternate", "") or not link:
                        link = href.strip()
                else:
                    link = text
            elif t == "guid" and not guid:
                guid = text
            elif t in ("description", "summary") and not desc:
                desc = text
            elif t in ("encoded", "content") and not content:
                content = text
            elif t in ("pubdate", "published", "updated") and not date:
                date = text
        if not link:
            link = guid
        body = content or desc
        summary = clean_text(desc or content)[:SUMMARY_MAX]
        paragraphs = to_paragraphs(body)
        if not paragraphs and summary:
            paragraphs = [summary]
        title = re.sub(r"\s+", " ", clean_text(title))[:220]
        if not title or not link or not link.startswith("http"):
            continue
        if JUNK_TITLE.search(title):
            continue
        if sum(len(p.split()) for p in paragraphs) < MIN_WORDS:
            continue
        items.append({
            "title": title,
            "link": link.strip(),
            "summary": summary,
            "paragraphs": paragraphs,
            "publishedAt": parse_date(date),
        })
    return items


def main():
    out_path = sys.argv[1] if len(sys.argv) > 1 else "feeds.json"
    all_items = []
    seen_links = set()
    ok_feeds = []
    fail_feeds = 0

    for name, url, difficulty, source_url in FEEDS:
        try:
            raw = fetch(url)
            items = parse_feed(raw)
            if not items:
                print(f"EMPTY  {name} ({len(raw)} bytes)")
                fail_feeds += 1
                continue
            items.sort(key=lambda x: x["publishedAt"], reverse=True)
            items = items[:MAX_PER_FEED]
            added = 0
            for it in items:
                if it["link"] in seen_links:
                    continue
                seen_links.add(it["link"])
                all_items.append({
                    "title": it["title"],
                    "link": it["link"],
                    "source": name,
                    "sourceUrl": source_url,
                    "difficulty": difficulty,
                    "publishedAt": it["publishedAt"],
                    "summary": it["summary"],
                    "paragraphs": it["paragraphs"],
                })
                added += 1
            ok_feeds.append(name)
            print(f"OK     {name}: {added} items")
        except (urllib.error.URLError, ET.ParseError, Exception) as e:
            fail_feeds += 1
            print(f"FAIL   {name}: {type(e).__name__}: {str(e)[:120]}")

    all_items.sort(key=lambda x: x["publishedAt"], reverse=True)
    all_items = all_items[:MAX_TOTAL]

    payload = {
        "version": 1,
        "generatedAt": int(time.time() * 1000),
        "sources": ok_feeds,
        "items": all_items,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))

    print(f"\nDONE feeds_ok={len(ok_feeds)} feeds_fail={fail_feeds} items={len(all_items)}")
    if not ok_feeds:
        sys.exit(1)


if __name__ == "__main__":
    main()
