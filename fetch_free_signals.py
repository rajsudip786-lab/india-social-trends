"""Fetch free public India trend & fact-check signals (Google Trends RSS, Fact-Check RSS, optional YouTube API v3)."""

from __future__ import annotations

import argparse
import html as html_mod
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any

GOOGLE_TRENDS_IN_RSS = "https://trends.google.com/trending/rss?geo=IN"
FACT_CHECK_FEEDS = (
    ("Alt News", "https://www.altnews.in/feed/"),
    ("Factly", "https://factly.in/feed/"),
    ("Vishvas News", "https://www.vishvasnews.com/feed/"),
)
USER_AGENT = "Mozilla/5.0 (compatible; NCEMU-I4C-TrendBot/1.0)"


def clean_text(value: str | None) -> str:
    """Normalize whitespace and decode HTML entities."""
    if not value:
        return ""
    stripped = re.sub(r"<[^>]+>", " ", value)
    return html_mod.unescape(re.sub(r"\s+", " ", stripped)).strip()


def fetch_bytes(url: str, timeout: int = 15) -> bytes:
    """Download URL bytes with standard User-Agent."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_google_trends_india(limit: int = 10) -> dict[str, Any]:
    """Parse Google Trends India real-time RSS feed."""
    ns = {"ht": "https://trends.google.com/trending/rss"}
    try:
        root = ET.fromstring(fetch_bytes(GOOGLE_TRENDS_IN_RSS))
    except (urllib.error.URLError, ET.ParseError, TimeoutError) as exc:
        return {"source_url": GOOGLE_TRENDS_IN_RSS, "error": str(exc), "items": []}

    items: list[dict[str, Any]] = []
    for item in root.findall("./channel/item")[:limit]:
        title = clean_text(item.findtext("title"))
        traffic = clean_text(item.findtext("ht:approx_traffic", "", ns))
        pub_date = clean_text(item.findtext("pubDate"))
        news_title = clean_text(item.findtext("ht:news_item/ht:news_item_title", "", ns))
        news_source = clean_text(item.findtext("ht:news_item/ht:news_item_source", "", ns))
        news_url = clean_text(item.findtext("ht:news_item/ht:news_item_url", "", ns))
        link = news_url or clean_text(item.findtext("link")) or GOOGLE_TRENDS_IN_RSS
        items.append(
            {
                "query": title,
                "traffic": traffic or "Trending",
                "pub_date": pub_date,
                "headline": news_title,
                "news_source": news_source,
                "url": link,
            }
        )
    return {"source_url": GOOGLE_TRENDS_IN_RSS, "items": items}


def fetch_fact_check_feeds(per_source: int = 3) -> dict[str, Any]:
    """Parse Indian fact-checkers' public RSS feeds."""
    items: list[dict[str, Any]] = []
    errors: list[str] = []
    for source_name, feed_url in FACT_CHECK_FEEDS:
        try:
            root = ET.fromstring(fetch_bytes(feed_url))
        except (urllib.error.URLError, ET.ParseError, TimeoutError) as exc:
            errors.append(f"{source_name}: {exc}")
            continue
        for item in root.findall("./channel/item")[:per_source]:
            items.append(
                {
                    "source": source_name,
                    "title": clean_text(item.findtext("title")),
                    "pub_date": clean_text(item.findtext("pubDate")),
                    "url": clean_text(item.findtext("link")) or feed_url,
                }
            )
    return {"items": items, "errors": errors}


def fetch_youtube_most_popular_in(limit: int = 10) -> dict[str, Any]:
    """Optionally fetch YouTube India Trending videos if YOUTUBE_API_KEY is set."""
    api_key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not api_key:
        return {"configured": False, "items": []}
    params = urllib.parse.urlencode(
        {
            "part": "snippet,statistics",
            "chart": "mostPopular",
            "regionCode": "IN",
            "maxResults": str(limit),
            "key": api_key,
        }
    )
    url = f"https://www.googleapis.com/youtube/v3/videos?{params}"
    try:
        payload = json.loads(fetch_bytes(url).decode("utf-8"))
    except (urllib.error.URLError, json.JSONDecodeError, TimeoutError) as exc:
        return {"configured": True, "error": str(exc), "items": []}

    items: list[dict[str, Any]] = []
    for rank, vid in enumerate(payload.get("items", []), start=1):
        snip = vid.get("snippet", {})
        stats = vid.get("statistics", {})
        vid_id = vid.get("id", "")
        items.append(
            {
                "rank": rank,
                "title": clean_text(snip.get("title")),
                "channel": clean_text(snip.get("channelTitle")),
                "views": stats.get("viewCount", ""),
                "url": f"https://www.youtube.com/watch?v={vid_id}" if vid_id else "",
            }
        )
    return {"configured": True, "items": items}


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch free public India trend & fact-check signals as JSON.")
    parser.add_argument("--trends-limit", type=int, default=10, help="Google Trends India items (default: 10)")
    parser.add_argument("--factchecks-per-source", type=int, default=3, help="Items per fact-check RSS (default: 3)")
    args = parser.parse_args()

    result = {
        "google_trends_india": fetch_google_trends_india(limit=max(1, min(args.trends_limit, 20))),
        "fact_check_radar": fetch_fact_check_feeds(per_source=max(1, min(args.factchecks_per_source, 10))),
        "youtube_api_india": fetch_youtube_most_popular_in(limit=10),
    }
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
