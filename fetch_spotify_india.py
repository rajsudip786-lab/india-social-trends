"""Fetch the latest live Spotify Daily Chart Top 10 for India from Kworb."""

from __future__ import annotations

import argparse
import html as html_mod
import json
import re
import sys
import urllib.error
import urllib.request
from typing import Any

KWORB_IN_DAILY_URL = "https://kworb.net/spotify/country/in_daily.html"


def clean_cell(raw_html: str) -> str:
    """Strip HTML tags and decode entities in a table cell."""
    text = re.sub(r"<[^>]+>", "", raw_html)
    return html_mod.unescape(re.sub(r"\s+", " ", text)).strip()


def split_artist_title(combined: str) -> tuple[str, str]:
    """Split Kworb's 'Artist - Title' string cleanly into (title, artist)."""
    if " - " in combined:
        artist, title = combined.split(" - ", 1)
        return title.strip(), artist.strip()
    return combined.strip(), "Various Artists"


def fetch_spotify_india_top10(limit: int = 10) -> dict[str, Any]:
    """Download and parse the latest Spotify Daily Chart (India) top tracks."""
    req = urllib.request.Request(
        KWORB_IN_DAILY_URL,
        headers={"User-Agent": "Mozilla/5.0 (compatible; IndiaTrendIntel/1.0)"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        doc = resp.read().decode("utf-8", "ignore")

    title_match = re.search(r'<span class="pagetitle">(.*?)</span>', doc, re.S)
    page_title = clean_cell(title_match.group(1)) if title_match else "Spotify Daily Chart - India"
    date_match = re.search(r"(\d{4}/\d{2}/\d{2})", page_title)
    chart_date = date_match.group(1).replace("/", "-") if date_match else None

    rows: list[dict[str, Any]] = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", doc, re.S):
        cols = [clean_cell(td) for td in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
        if len(cols) < 5 or not cols[0].isdigit():
            continue
        rank = int(cols[0])
        move = cols[1]
        title, artist = split_artist_title(cols[2])
        days = cols[3]
        peak = cols[4]
        peak_x = cols[5] if len(cols) > 5 else ""
        streams = cols[6] if len(cols) > 6 else ""
        note_parts = [f"Move: {move}", f"Days: {days}", f"Peak: #{peak}{(' ' + peak_x) if peak_x else ''}"]
        if streams and streams != "0":
            note_parts.append(f"Daily Streams: {streams}")
        rows.append(
            {
                "rank": rank,
                "title": title,
                "artist": artist,
                "move": move,
                "days": days,
                "peak": peak,
                "note": " · ".join(note_parts),
                "url": KWORB_IN_DAILY_URL,
            }
        )
        if len(rows) >= limit:
            break

    return {
        "source": "Kworb Spotify Daily Chart (India)",
        "source_url": KWORB_IN_DAILY_URL,
        "chart_title": page_title,
        "chart_date": chart_date,
        "top_songs": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch live Spotify India Top 10 daily chart as JSON.")
    parser.add_argument("--limit", type=int, default=10, help="Number of top songs to return (default: 10)")
    args = parser.parse_args()

    try:
        payload = fetch_spotify_india_top10(limit=max(1, min(args.limit, 50)))
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        print(json.dumps({"error": str(exc), "source_url": KWORB_IN_DAILY_URL, "top_songs": []}, indent=2))
        return 1

    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
