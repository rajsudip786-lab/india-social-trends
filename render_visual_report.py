"""Generate interactive HTML dashboard, A4 PDF, and NCEMU/I4C archive web portal from daily India trend JSON."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import html
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

EDGE_CANDIDATES = (
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
)

DATE_DIR_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
STOP_WORDS = {
    "india", "indian", "viral", "today", "trend", "trends", "trending", "video",
    "videos", "clips", "clip", "news", "daily", "report", "social", "media",
    "reels", "reel", "audio", "songs", "song", "2026", "2027", "amid", "after",
    "over", "with", "from", "into", "around", "against", "under", "about",
    "more", "most", "top", "new", "major", "high", "updates", "update",
}

PLATFORM_META: dict[str, dict[str, str]] = {
    "x": {"name": "X (Twitter)", "short": "X", "color": "#0F172A", "soft": "#F1F5F9"},
    "youtube": {"name": "YouTube", "short": "YT", "color": "#DC2626", "soft": "#FEF2F2"},
    "public_app": {"name": "Public App", "short": "PUB", "color": "#EA580C", "soft": "#FFF7ED"},
    "sharechat": {"name": "ShareChat", "short": "SC", "color": "#D97706", "soft": "#FFFBEB"},
    "telegram": {"name": "Telegram", "short": "TG", "color": "#0284C7", "soft": "#F0F9FF"},
    "facebook": {"name": "Facebook", "short": "FB", "color": "#2563EB", "soft": "#EFF6FF"},
    "whatsapp": {"name": "WhatsApp", "short": "WA", "color": "#16A34A", "soft": "#F0FDF4"},
    "linkedin": {"name": "LinkedIn", "short": "LI", "color": "#0A66C2", "soft": "#EFF6FF"},
    "spotify": {"name": "Spotify India", "short": "SP", "color": "#1DB954", "soft": "#ECFDF5"},
    "instagram": {"name": "Instagram India", "short": "IG", "color": "#E1306C", "soft": "#FDF2F8"},
}

CATEGORY_COLORS: dict[str, str] = {
    "Tech & AI": "#2563EB",
    "Entertainment": "#DB2777",
    "Music & Audio": "#1DB954",
    "Sports": "#16A34A",
    "Policy & Civic": "#EA580C",
    "Markets & Business": "#0D9488",
    "Lifestyle & Culture": "#9333EA",
    "Education & Exams": "#0284C7",
    "Workplace & Careers": "#0A66C2",
}


def esc(value: Any) -> str:
    """Escape arbitrary values safely for HTML text and attributes."""
    return html.escape("" if value is None else str(value), quote=True)


def safe_url(url: str) -> str:
    """Allow only http(s) URLs in href attributes."""
    cleaned = (url or "").strip()
    if cleaned.startswith(("https://", "http://")):
        return esc(cleaned)
    return "#"


def extract_keywords(data: dict[str, Any]) -> list[str]:
    """Extract normalized descriptive tokens and tags from a day's dataset."""
    tokens: list[str] = []
    for p in data.get("platforms", []):
        for t in p.get("trends", []):
            for tg in t.get("tags", []):
                clean_tg = re.sub(r"[^a-zA-Z0-9]+", "", str(tg)).lower()
                if len(clean_tg) >= 3 and clean_tg not in STOP_WORDS:
                    tokens.append(str(tg).lstrip("#"))
            for word in re.findall(r"[A-Za-z0-9]{4,}", t.get("title", "")):
                lw = word.lower()
                if lw not in STOP_WORDS:
                    tokens.append(word)
    return tokens


def compute_day_delta(data: dict[str, Any], prev_data: dict[str, Any] | None) -> dict[str, Any] | None:
    """Compute factual day-over-day comparison metrics against the prior archived day."""
    if not prev_data:
        return None
    curr_plats = [p.get("key", "") for p in data.get("platforms", [])]
    prev_plats = {p.get("key", "") for p in prev_data.get("platforms", [])}
    new_plats = [
        PLATFORM_META.get(k, {}).get("name", k)
        for k in curr_plats
        if k and k not in prev_plats
    ]
    curr_count = sum(len(p.get("trends", [])) for p in data.get("platforms", []))
    prev_count = sum(len(p.get("trends", [])) for p in prev_data.get("platforms", []))

    curr_kw = extract_keywords(data)
    prev_kw_lower = {k.lower() for k in extract_keywords(prev_data)}
    shared_seen: set[str] = set()
    shared_themes: list[str] = []
    for kw in curr_kw:
        lk = kw.lower()
        if lk in prev_kw_lower and lk not in shared_seen:
            shared_seen.add(lk)
            shared_themes.append(kw)
        if len(shared_themes) >= 5:
            break

    return {
        "prev_date": prev_data.get("date", ""),
        "new_platforms": new_plats,
        "trend_diff": curr_count - prev_count,
        "shared_keywords": shared_themes,
    }


def load_previous_day_data(root_dir: Path, current_date: str) -> dict[str, Any] | None:
    """Find and load the immediately preceding archived date's trends.json."""
    if not DATE_DIR_RE.match(current_date):
        return None
    candidates = sorted(
        (
            child.name
            for child in root_dir.iterdir()
            if child.is_dir() and DATE_DIR_RE.match(child.name) and child.name < current_date and (child / "trends.json").exists()
        ),
        reverse=True,
    )
    if not candidates:
        return None
    try:
        return json.loads((root_dir / candidates[0] / "trends.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def platform_icon_svg(key: str, color: str) -> str:
    """Return a crisp 18x18 inline SVG icon for a platform."""
    icons = {
        "x": '<path d="M4 4l10 10M14 4L4 14" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
        "youtube": '<rect x="2" y="4" width="14" height="10" rx="3" fill="none" stroke="currentColor" stroke-width="1.7"/><polygon points="8,6.8 12,9 8,11.2" fill="currentColor"/>',
        "public_app": '<circle cx="9" cy="7.5" r="3" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="M4.5 14.5c1-2.2 8-2.2 9 0" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/>',
        "sharechat": '<circle cx="9" cy="9" r="6" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="M6.5 9.5c1.5 1.5 3.5 1.5 5 0M7 7h.01M11 7h.01" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>',
        "telegram": '<path d="M15 3.5L2.5 8.5l4.2 1.5 1.6 4.5 2.4-2.8 3.6 2.5L15 3.5z" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/>',
        "facebook": '<path d="M10.5 15V9.5h2l.4-2.3h-2.4V5.8c0-.7.3-1.1 1.2-1.1h1.3V2.7c-.2 0-1-.1-1.8-.1-1.9 0-3.1 1.1-3.1 3.2v1.4H6v2.3h2.1V15h2.4z" fill="currentColor"/>',
        "whatsapp": '<path d="M9 2.8a6.2 6.2 0 00-5.3 9.4L3 15.2l3.1-.7A6.2 6.2 0 109 2.8z" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M6.8 6.8c.2.9 1.5 2.5 3.4 3.4l.8-.7.9.4-.4 1c-.6.2-2-.1-3.4-1.5s-1.8-2.8-1.5-3.4l1-.4.4.9-.2.3z" fill="currentColor"/>',
        "linkedin": '<rect x="2.8" y="2.8" width="12.4" height="12.4" rx="2" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M6 8v4.5M6 5.6v.2M8.8 12.5V8.2c0-.9.6-1.5 1.5-1.5s1.4.6 1.4 1.5v4.3" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>',
        "spotify": '<circle cx="9" cy="9" r="6.5" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M5.5 7.4c2.4-.7 5-.5 7 .5M6 9.6c2-.5 4.2-.4 5.8.4M6.6 11.7c1.5-.4 3.2-.3 4.5.3" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>',
        "instagram": '<rect x="3" y="3" width="12" height="12" rx="3.4" fill="none" stroke="currentColor" stroke-width="1.6"/><circle cx="9" cy="9" r="2.7" fill="none" stroke="currentColor" stroke-width="1.5"/><circle cx="12.3" cy="5.7" r=".8" fill="currentColor"/>',
    }
    body = icons.get(key, '<circle cx="9" cy="9" r="5" fill="currentColor"/>')
    return (
        f'<svg width="18" height="18" viewBox="0 0 18 18" '
        f'style="color:{esc(color)};flex-shrink:0" aria-hidden="true">{body}</svg>'
    )


def build_category_svg(category_counts: list[tuple[str, int]]) -> str:
    """Build a crisp inline SVG horizontal bar chart from real trend category counts."""
    if not category_counts:
        return "<p class='muted'>No category data available.</p>"
    max_count = max(c for _, c in category_counts) or 1
    row_h = 24
    height = len(category_counts) * row_h + 6
    rows_svg: list[str] = []
    for idx, (cat, count) in enumerate(category_counts):
        y = idx * row_h + 4
        bar_w = max(14, int((count / max_count) * 160))
        color = CATEGORY_COLORS.get(cat, "#475569")
        rows_svg.append(
            f'<text x="0" y="{y + 13}" class="svg-label">{esc(cat)}</text>'
            f'<rect x="148" y="{y + 2}" width="160" height="13" rx="6.5" class="svg-track"/>'
            f'<rect x="148" y="{y + 2}" width="{bar_w}" height="13" rx="6.5" fill="{esc(color)}"/>'
            f'<text x="318" y="{y + 13}" class="svg-count">{count}</text>'
        )
    return (
        f'<svg viewBox="0 0 345 {height}" width="100%" class="cat-svg" '
        f'role="img" aria-label="Trend counts by topic category">{"".join(rows_svg)}</svg>'
    )


def build_overlap_matrix(overlap_topics: list[dict[str, Any]], platform_keys: list[str]) -> str:
    """Render the Cross-Platform Overlap Matrix table."""
    if not overlap_topics:
        return "<p class='muted'>No cross-platform overlaps recorded today.</p>"
    headers = "".join(
        f'<th title="{esc(PLATFORM_META[k]["name"])}">{esc(PLATFORM_META[k]["short"])}</th>'
        for k in platform_keys
    )
    rows: list[str] = []
    for item in overlap_topics:
        present = set(item.get("platforms", []))
        cells = []
        for k in platform_keys:
            if k in present:
                color = PLATFORM_META[k]["color"]
                cells.append(
                    f'<td><span class="dot active" style="background:{esc(color)}" '
                    f'title="{esc(PLATFORM_META[k]["name"])}"></span></td>'
                )
            else:
                cells.append('<td><span class="dot"></span></td>')
        rows.append(
            f'<tr><td class="topic-cell">{esc(item.get("topic", ""))}</td>{"".join(cells)}</tr>'
        )
    return (
        '<table class="matrix-table"><thead><tr><th>Cross-Platform Theme</th>'
        f'{headers}</tr></thead><tbody>{"".join(rows)}</tbody></table>'
    )


def confidence_badge(level: str) -> str:
    """Render signal confidence badge with visual meter."""
    norm = (level or "Medium").strip().lower()
    if norm.startswith("high"):
        cls, bars, label = "conf-high", 3, "High Signal"
    elif norm.startswith("low"):
        cls, bars, label = "conf-low", 1, "Low Proxy"
    else:
        cls, bars, label = "conf-med", 2, "Medium Signal"
    meter = "".join(
        f'<span class="mbar {"on" if i < bars else ""}"></span>' for i in range(3)
    )
    return f'<span class="conf-badge {cls}">{meter}<span>{esc(label)}</span></span>'


def parse_move_badge(track: dict[str, Any]) -> str:
    """Extract rank movement pill (+N, -N, =, NEW) from track metadata."""
    raw_move = str(track.get("move", "")).strip()
    if not raw_move:
        m = re.search(r"Move:\s*([^\s·]+)", str(track.get("note", "")))
        raw_move = m.group(1) if m else ""
    if not raw_move:
        return ""
    upper = raw_move.upper()
    if upper == "NEW":
        return '<span class="move-pill move-new">NEW</span>'
    if raw_move.startswith("+"):
        return f'<span class="move-pill move-up">▲ {esc(raw_move)}</span>'
    if raw_move.startswith("-"):
        return f'<span class="move-pill move-dn">▼ {esc(raw_move)}</span>'
    if raw_move == "=":
        return '<span class="move-pill move-eq">=</span>'
    return f'<span class="move-pill move-eq">{esc(raw_move)}</span>'


def render_music_list(
    title: str,
    badge_text: str,
    platform_key: str,
    tracks: list[dict[str, Any]],
    source_obj: dict[str, Any] | None,
) -> str:
    """Render one Top-10 music chart panel (Spotify India or Instagram Reels)."""
    meta = PLATFORM_META[platform_key]
    rows: list[str] = []
    for idx, track in enumerate(tracks[:10], start=1):
        rank = track.get("rank", idx)
        song = track.get("title", "")
        artist = track.get("artist", "")
        note = track.get("note") or track.get("vibe") or ""
        url = track.get("url", "")
        move_html = parse_move_badge(track)
        link_html = (
            f'<a class="src-chip" href="{safe_url(url)}" target="_blank" rel="noopener noreferrer">Chart ↗</a>'
            if url
            else ""
        )
        note_div = f'<div class="track-note">{esc(note)}</div>' if note else ""
        rows.append(
            f'<li class="track-row">'
            f'  <span class="track-rank">#{esc(rank)}</span>'
            f'  {move_html}'
            f'  <div class="track-main">'
            f'    <div class="track-title-line">'
            f'      <span class="track-name">{esc(song)}</span>'
            f'      <span class="track-artist">— {esc(artist)}</span>'
            f'    </div>'
            f'    {note_div}'
            f'  </div>'
            f'  {link_html}'
            f'</li>'
        )
    if not rows:
        rows.append('<li class="track-empty">No songs recorded for this date.</li>')

    src_html = ""
    if source_obj and source_obj.get("url"):
        src_html = (
            f'<a class="src-chip" href="{safe_url(source_obj.get("url", ""))}" '
            f'target="_blank" rel="noopener noreferrer">{esc(source_obj.get("label", "Source"))} ↗</a>'
        )

    return (
        f'<article class="music-card" style="--brand:{esc(meta["color"])};--brand-soft:{esc(meta["soft"])}">'
        f'  <header class="plat-header">'
        f'    <div class="plat-id">{platform_icon_svg(platform_key, meta["color"])}<h3>{esc(title)}</h3></div>'
        f'    <div class="music-head-right"><span class="music-badge">{esc(badge_text)}</span>{src_html}</div>'
        f'  </header>'
        f'  <ol class="track-list">{"".join(rows)}</ol>'
        f'</article>'
    )


def render_live_api_signals(api_signals: dict[str, Any] | None) -> str:
    """Render Free API & Live Feed Signals section (Google Trends India RSS, Fact-Check RSS, optional YouTube API)."""
    if not api_signals:
        return ""
    gt_items = (api_signals.get("google_trends_india") or {}).get("items", [])
    fc_items = (api_signals.get("fact_check_radar") or {}).get("items", [])
    yt_items = (api_signals.get("youtube_api_india") or {}).get("items", [])
    if not gt_items and not fc_items and not yt_items:
        return ""

    def api_link_chip(url: str, label: str) -> str:
        if not url:
            return ""
        return (
            f'<a class="src-chip" href="{safe_url(url)}" target="_blank" '
            f'rel="noopener noreferrer">{esc(label)} ↗</a>'
        )

    gt_row_list: list[str] = []
    for idx, item in enumerate(gt_items[:8], start=1):
        src_span = (
            f' — <span class="track-artist">{esc(item.get("news_source", ""))}</span>'
            if item.get("news_source")
            else ""
        )
        head_div = (
            f'<div class="track-note">{esc(item.get("headline", ""))}</div>'
            if item.get("headline")
            else ""
        )
        link_chip = api_link_chip(item.get("url", ""), "News")
        gt_row_list.append(
            f'<li class="track-row">'
            f'  <span class="track-rank">#{idx}</span>'
            f'  <span class="move-pill move-new">{esc(item.get("traffic", "Hot"))}</span>'
            f'  <div class="track-main">'
            f'    <div class="track-title-line"><span class="track-name">{esc(item.get("query", ""))}</span>{src_span}</div>'
            f'    {head_div}'
            f'  </div>'
            f'  {link_chip}'
            f'</li>'
        )
    gt_rows = "".join(gt_row_list) or '<li class="track-empty">No Google Trends RSS items recorded.</li>'

    fc_row_list: list[str] = []
    for item in fc_items[:8]:
        pub_div = (
            f'<div class="track-note">{esc(item.get("pub_date", ""))}</div>'
            if item.get("pub_date")
            else ""
        )
        link_chip = api_link_chip(item.get("url", ""), "Verify")
        fc_row_list.append(
            f'<li class="track-row">'
            f'  <span class="move-pill move-eq">{esc(item.get("source", "FactCheck"))}</span>'
            f'  <div class="track-main">'
            f'    <div class="track-title-line"><span class="track-name">{esc(item.get("title", ""))}</span></div>'
            f'    {pub_div}'
            f'  </div>'
            f'  {link_chip}'
            f'</li>'
        )
    fc_rows = "".join(fc_row_list) or '<li class="track-empty">No fact-check RSS items recorded.</li>'

    gt_url = (api_signals.get("google_trends_india") or {}).get("source_url", "https://trends.google.com/trending/rss?geo=IN")
    gt_card = (
        f'<article class="music-card" style="--brand:#0284C7;--brand-soft:#F0F9FF">'
        f'  <header class="plat-header">'
        f'    <div class="plat-id"><span class="api-dot" style="background:#0284C7"></span><h3>Google Trends India — Live Search Spikes</h3></div>'
        f'    <div class="music-head-right"><span class="music-badge">Free RSS · geo=IN</span>'
        f'      <a class="src-chip" href="{safe_url(gt_url)}" target="_blank" rel="noopener noreferrer">RSS ↗</a></div>'
        f'  </header>'
        f'  <ol class="track-list">{gt_rows}</ol>'
        f'</article>'
    )
    fc_card = (
        f'<article class="music-card" style="--brand:#EA580C;--brand-soft:#FFF7ED">'
        f'  <header class="plat-header">'
        f'    <div class="plat-id"><span class="api-dot" style="background:#EA580C"></span><h3>Indian Fact-Check Radar (Live RSS)</h3></div>'
        f'    <div class="music-head-right"><span class="music-badge">Alt News · Factly · Vishvas</span></div>'
        f'  </header>'
        f'  <ol class="track-list">{fc_rows}</ol>'
        f'</article>'
    )

    yt_card = ""
    if yt_items:
        yt_row_list: list[str] = []
        for idx, item in enumerate(yt_items[:8], start=1):
            views_div = (
                f'<div class="track-note">Views: {esc(item.get("views", ""))}</div>'
                if item.get("views")
                else ""
            )
            link_chip = api_link_chip(item.get("url", ""), "Watch")
            yt_row_list.append(
                f'<li class="track-row">'
                f'  <span class="track-rank">#{esc(item.get("rank", idx))}</span>'
                f'  <div class="track-main">'
                f'    <div class="track-title-line"><span class="track-name">{esc(item.get("title", ""))}</span>'
                f'      <span class="track-artist"> — {esc(item.get("channel", ""))}</span></div>'
                f'    {views_div}'
                f'  </div>'
                f'  {link_chip}'
                f'</li>'
            )
        yt_rows = "".join(yt_row_list)
        yt_card = (
            f'<article class="music-card api-yt-wide" style="--brand:#DC2626;--brand-soft:#FEF2F2">'
            f'  <header class="plat-header">'
            f'    <div class="plat-id"><span class="api-dot" style="background:#DC2626"></span><h3>YouTube Data API v3 — India Most Popular</h3></div>'
            f'    <div class="music-head-right"><span class="music-badge">Official API · IN</span></div>'
            f'  </header>'
            f'  <ol class="track-list">{yt_rows}</ol>'
            f'</article>'
        )

    return (
        '<div class="section-title api-break">Free API &amp; Live Feed Signals (India)</div>'
        f'<section class="music-grid">{gt_card}{fc_card}{yt_card}</section>'
    )


def render_music_radar(music_radar: dict[str, Any] | None) -> str:
    """Render the dedicated India Music & Reels Audio Radar section if present."""
    if not music_radar:
        return ""
    sp_tracks = music_radar.get("spotify_top_10", [])
    ig_tracks = music_radar.get("instagram_trending_songs", [])
    if not sp_tracks and not ig_tracks:
        return ""

    chart_date = music_radar.get("spotify_chart_date", "")
    sp_badge = f"Daily Chart {chart_date}" if chart_date else "India Top 10"
    sp_card = render_music_list(
        "Spotify India — Top 10 Songs",
        sp_badge,
        "spotify",
        sp_tracks,
        music_radar.get("spotify_source"),
    )
    ig_card = render_music_list(
        "Instagram India — Trending Reels Songs",
        "Reels Audio Radar",
        "instagram",
        ig_tracks,
        music_radar.get("instagram_source"),
    )
    return (
        '<div class="section-title music-break">India Music &amp; Reels Audio Radar</div>'
        f'<section class="music-grid">{sp_card}{ig_card}</section>'
    )


def render_delta_strip(delta: dict[str, Any] | None) -> str:
    """Render factual day-over-day comparison bar if prior date exists."""
    if not delta:
        return ""
    bits: list[str] = [f'Compared vs. <strong>{esc(delta["prev_date"])}</strong>']
    diff = delta.get("trend_diff", 0)
    if diff > 0:
        bits.append(f'<span class="delta-pill delta-up">+{diff} trends</span>')
    elif diff < 0:
        bits.append(f'<span class="delta-pill delta-dn">{diff} trends</span>')
    else:
        bits.append('<span class="delta-pill">Same trend volume</span>')

    new_plats = delta.get("new_platforms") or []
    if new_plats:
        bits.append(f'<span>Added: <strong>{esc(", ".join(new_plats))}</strong></span>')

    shared = delta.get("shared_keywords") or []
    if shared:
        bits.append(f'<span>Continuing keywords: {esc(", ".join(shared))}</span>')

    return f'<div class="delta-strip">{"".join(bits)}</div>'


def render_platform_card(plat: dict[str, Any]) -> str:
    """Render one platform card for the 2-column Bento grid."""
    key = plat.get("key", "")
    meta = PLATFORM_META.get(
        key,
        {"name": plat.get("name", key), "short": key.upper(), "color": "#334155", "soft": "#F8FAFC"},
    )
    conf = plat.get("confidence", "Medium")
    conf_norm = "high" if conf.lower().startswith("high") else ("low" if conf.lower().startswith("low") else "medium")
    conf_note = plat.get("confidence_note", "")
    trends = plat.get("trends", [])
    cats_attr = ",".join(sorted({t.get("category", "") for t in trends if t.get("category")}))

    items_html: list[str] = []
    for idx, t in enumerate(trends, start=1):
        cat = t.get("category", "General")
        cat_color = CATEGORY_COLORS.get(cat, "#475569")
        tags = "".join(f'<span class="tag-pill">{esc(tag)}</span>' for tag in t.get("tags", []))
        sources = "".join(
            f'<a class="src-chip" href="{safe_url(s.get("url", ""))}" target="_blank" rel="noopener noreferrer">'
            f'{esc(s.get("label", "Source"))} ↗</a>'
            for s in t.get("sources", [])
        )
        items_html.append(
            f'<li class="trend-item" data-cat="{esc(cat)}">'
            f'  <div class="trend-head">'
            f'    <span class="trend-num">0{idx}</span>'
            f'    <span class="trend-title">{esc(t.get("title", ""))}</span>'
            f'    <span class="cat-pill" style="--cat-color:{esc(cat_color)}">{esc(cat)}</span>'
            f'  </div>'
            f'  <p class="trend-summary">{esc(t.get("summary", ""))}</p>'
            f'  <div class="trend-meta">{tags}{sources}</div>'
            f'</li>'
        )

    note_html = f'<div class="conf-note">{esc(conf_note)}</div>' if conf_note else ""
    return (
        f'<article class="plat-card" data-platform="{esc(key)}" data-confidence="{esc(conf_norm)}" '
        f'data-cats="{esc(cats_attr)}" style="--brand:{esc(meta["color"])};--brand-soft:{esc(meta["soft"])}">'
        f'  <header class="plat-header">'
        f'    <div class="plat-id">{platform_icon_svg(key, meta["color"])}<h3>{esc(meta["name"])}</h3></div>'
        f'    {confidence_badge(conf)}'
        f'  </header>'
        f'  {note_html}'
        f'  <ol class="trend-list">{"".join(items_html)}</ol>'
        f'</article>'
    )


def render_mega_card(idx: int, item: dict[str, Any]) -> str:
    """Render one Executive Front Page mega-trend card."""
    plats_html = "".join(
        f'<span class="mini-plat" style="background:{esc(PLATFORM_META[pk]["color"])}">'
        f'{esc(PLATFORM_META[pk]["short"])}</span>'
        for pk in item.get("platforms", [])
        if pk in PLATFORM_META
    )
    srcs_html = "".join(
        f'<a class="src-chip" href="{safe_url(s.get("url", ""))}" target="_blank" rel="noopener noreferrer">'
        f'{esc(s.get("label", "Source"))} ↗</a>'
        for s in item.get("sources", [])
    )
    return (
        f'<div class="mega-card">'
        f'  <div class="mega-top"><span class="mega-idx">0{idx}</span>'
        f'    <div class="mega-plats">{plats_html}</div>'
        f'  </div>'
        f'  <h4>{esc(item.get("title", ""))}</h4>'
        f'  <p>{esc(item.get("summary", ""))}</p>'
        f'  <div class="mega-srcs">{srcs_html}</div>'
        f'</div>'
    )


SHARED_CSS = """
  :root {
    --bg: #F6F5F1;
    --surface: #FFFFFF;
    --surface-alt: #F8FAFC;
    --ink: #0F172A;
    --ink-muted: #475569;
    --ink-faint: #64748B;
    --border: #E2E8F0;
    --accent: #1D4ED8;
    --shadow: 0 1px 3px rgba(15, 23, 42, .06), 0 6px 18px rgba(15, 23, 42, .04);
  }
  [data-theme="dark"] {
    --bg: #0B1120;
    --surface: #111827;
    --surface-alt: #1E293B;
    --ink: #F1F5F9;
    --ink-muted: #CBD5E1;
    --ink-faint: #94A3B8;
    --border: #263244;
    --accent: #60A5FA;
    --shadow: 0 4px 20px rgba(0, 0, 0, .35);
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    background: var(--bg);
    color: var(--ink);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    line-height: 1.48;
    -webkit-font-smoothing: antialiased;
  }
  .page { max-width: 1180px; margin: 0 auto; padding: 22px 22px 38px; }
  .archive-bar {
    background: var(--surface); border: 1px solid var(--border); border-radius: 11px;
    padding: 10px 14px; margin-bottom: 12px; box-shadow: var(--shadow);
    display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
  }
  .archive-left { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .archive-lbl { font-size: 11px; font-weight: 800; text-transform: uppercase; letter-spacing: .06em; color: var(--ink-faint); }
  .date-pills { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
  .date-pill {
    border: 1px solid var(--border); background: var(--surface-alt); color: var(--ink-muted);
    padding: 4px 10px; border-radius: 999px; font-size: 11.5px; font-weight: 600; cursor: pointer; text-decoration: none;
  }
  .date-pill.active { background: var(--ink); color: var(--surface); border-color: var(--ink); }
  .date-select {
    border: 1px solid var(--border); background: var(--surface-alt); color: var(--ink);
    border-radius: 8px; padding: 5px 9px; font-size: 12px; font-weight: 600;
  }
  .archive-actions { display: flex; gap: 7px; align-items: center; flex-wrap: wrap; }

  .archive-search-box {
    background: var(--surface); border: 1px solid var(--border); border-radius: 11px;
    padding: 12px 14px; margin-bottom: 14px; box-shadow: var(--shadow);
  }
  .archive-search-box.hidden { display: none; }
  .archive-search-row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  .archive-results { margin-top: 10px; display: flex; flex-direction: column; gap: 8px; max-height: 360px; overflow: auto; }
  .arch-hit {
    background: var(--surface-alt); border: 1px solid var(--border); border-radius: 8px;
    padding: 8px 10px; display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap;
  }
  .arch-hit-meta { font-size: 11px; font-weight: 700; color: var(--accent); margin-bottom: 2px; }
  .arch-hit-title { font-size: 12.5px; font-weight: 700; color: var(--ink); }
  .arch-hit-sub { font-size: 11.5px; color: var(--ink-muted); }

  .masthead {
    background: var(--surface);
    border: 1px solid var(--border);
    border-top: 4px solid var(--ink);
    border-radius: 12px;
    padding: 20px 24px;
    box-shadow: var(--shadow);
    margin-bottom: 16px;
  }
  .mast-row { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }
  .kicker-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 5px; }
  .kicker {
    font-size: 11px; font-weight: 700; letter-spacing: .1em; text-transform: uppercase;
    color: var(--accent);
  }
  .org-badge {
    font-size: 10.5px; font-weight: 800; letter-spacing: .04em; text-transform: uppercase;
    padding: 2px 8px; border-radius: 999px;
    background: #EFF6FF; color: #1E3A8A; border: 1px solid #BFDBFE;
  }
  [data-theme="dark"] .org-badge { background: #1E293B; color: #93C5FD; border-color: #334155; }
  h1 { margin: 0; font-size: 26px; letter-spacing: -.02em; line-height: 1.18; }
  .subline { margin: 6px 0 0; font-size: 13px; color: var(--ink-muted); }
  .actions { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  .btn {
    border: 1px solid var(--border); background: var(--surface-alt); color: var(--ink);
    padding: 7px 12px; border-radius: 8px; font-size: 12px; font-weight: 600; cursor: pointer;
    text-decoration: none; display: inline-flex; align-items: center; gap: 5px;
  }
  .btn:hover { border-color: var(--accent); }
  .btn-primary { background: var(--ink); color: var(--surface); border-color: var(--ink); }
  .kpi-strip {
    display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-top: 16px;
    padding-top: 14px; border-top: 1px solid var(--border);
  }
  .kpi { background: var(--surface-alt); border: 1px solid var(--border); border-radius: 9px; padding: 10px 12px; }
  .kpi-val { font-size: 22px; font-weight: 800; letter-spacing: -.02em; line-height: 1.1; }
  .kpi-lbl { font-size: 11px; color: var(--ink-faint); margin-top: 3px; font-weight: 600; text-transform: uppercase; letter-spacing: .04em; }
  .delta-strip {
    margin-top: 11px; padding: 8px 11px; border-radius: 8px; background: var(--surface-alt);
    border: 1px solid var(--border); font-size: 12px; color: var(--ink-muted);
    display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
  }
  .delta-pill {
    font-size: 10.5px; font-weight: 700; padding: 1.5px 7px; border-radius: 999px;
    background: var(--surface); border: 1px solid var(--border); color: var(--ink);
  }
  .delta-up { color: #15803D; border-color: #BBF7D0; background: #F0FDF4; }
  .delta-dn { color: #B91C1C; border-color: #FECACA; background: #FEF2F2; }

  .section-title {
    font-size: 13px; font-weight: 800; letter-spacing: .07em; text-transform: uppercase;
    color: var(--ink-muted); margin: 18px 0 10px; display: flex; align-items: center; gap: 8px;
  }
  .section-title::after { content: ""; flex: 1; height: 1px; background: var(--border); }

  .mega-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin-bottom: 16px; }
  .mega-card {
    background: var(--surface); border: 1px solid var(--border); border-radius: 11px;
    padding: 14px 16px; box-shadow: var(--shadow); break-inside: avoid;
  }
  .mega-top { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }
  .mega-idx { font-size: 11px; font-weight: 800; color: var(--accent); letter-spacing: .06em; }
  .mega-plats { display: flex; gap: 4px; flex-wrap: wrap; }
  .mini-plat {
    color: #fff; font-size: 10px; font-weight: 700; padding: 2px 6px; border-radius: 5px; letter-spacing: .03em;
  }
  .mega-card h4 { margin: 0 0 5px; font-size: 15px; line-height: 1.3; }
  .mega-card p { margin: 0 0 8px; font-size: 12.5px; color: var(--ink-muted); }
  .mega-srcs { display: flex; gap: 6px; flex-wrap: wrap; }

  .music-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; margin-bottom: 16px; }
  .music-card {
    background: var(--surface); border: 1px solid var(--border);
    border-top: 3.5px solid var(--brand); border-radius: 12px;
    padding: 14px 16px; box-shadow: var(--shadow); break-inside: avoid;
  }
  .music-head-right { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
  .api-dot { width: 10px; height: 10px; border-radius: 999px; display: inline-block; flex-shrink: 0; }
  .api-yt-wide { grid-column: 1 / -1; }
  .music-badge {
    font-size: 10.5px; font-weight: 700; padding: 3px 8px; border-radius: 999px;
    border: 1px solid var(--border); background: var(--brand-soft); color: var(--ink);
  }
  [data-theme="dark"] .music-badge { background: var(--surface-alt); color: var(--ink); }
  .track-list { list-style: none; padding: 0; margin: 4px 0 0; display: flex; flex-direction: column; gap: 6px; }
  .track-row {
    display: flex; align-items: center; gap: 7px; padding: 6px 8px; border-radius: 8px;
    background: var(--surface-alt); border: 1px solid var(--border);
  }
  .track-rank { font-size: 11.5px; font-weight: 800; color: var(--brand); min-width: 24px; }
  [data-theme="dark"] .track-rank { color: var(--accent); }
  .move-pill {
    font-size: 9.5px; font-weight: 800; padding: 1.5px 5px; border-radius: 5px;
    min-width: 28px; text-align: center; border: 1px solid var(--border);
  }
  .move-up { color: #15803D; background: #DCFCE7; border-color: #BBF7D0; }
  .move-dn { color: #B91C1C; background: #FEE2E2; border-color: #FECACA; }
  .move-new { color: #1D4ED8; background: #DBEAFE; border-color: #BFDBFE; }
  .move-eq { color: var(--ink-faint); background: var(--surface); }
  .track-main { flex: 1; min-width: 0; }
  .track-title-line { font-size: 12.5px; line-height: 1.3; }
  .track-name { font-weight: 700; color: var(--ink); }
  .track-artist { color: var(--ink-muted); font-weight: 500; }
  .track-note { font-size: 11px; color: var(--ink-faint); margin-top: 1px; }
  .track-empty { font-size: 12px; color: var(--ink-faint); padding: 8px; }

  .analytics-grid { display: grid; grid-template-columns: 1.35fr 1fr; gap: 12px; margin-bottom: 16px; }
  .panel {
    background: var(--surface); border: 1px solid var(--border); border-radius: 11px;
    padding: 14px 16px; box-shadow: var(--shadow); break-inside: avoid;
  }
  .panel h3 { margin: 0 0 10px; font-size: 13.5px; font-weight: 700; }
  .matrix-table { width: 100%; border-collapse: collapse; font-size: 12px; }
  .matrix-table th, .matrix-table td { padding: 6px 3px; text-align: center; border-bottom: 1px solid var(--border); }
  .matrix-table th { font-size: 10px; color: var(--ink-faint); font-weight: 700; }
  .matrix-table td.topic-cell { text-align: left; font-weight: 600; color: var(--ink); padding-right: 8px; }
  .dot { display: inline-block; width: 8px; height: 8px; border-radius: 999px; background: var(--border); }
  .dot.active { transform: scale(1.18); }

  .cat-svg { overflow: visible; }
  .svg-label { font-size: 11px; fill: var(--ink); font-weight: 600; }
  .svg-track { fill: var(--surface-alt); stroke: var(--border); stroke-width: .7; }
  .svg-count { font-size: 11px; fill: var(--ink-muted); font-weight: 700; }

  .toolbar {
    background: var(--surface); border: 1px solid var(--border); border-radius: 11px;
    padding: 12px 14px; margin-bottom: 14px; display: flex; flex-direction: column; gap: 9px;
  }
  .toolbar-row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
  .search-input {
    border: 1px solid var(--border); background: var(--surface-alt); color: var(--ink);
    border-radius: 8px; padding: 7px 11px; font-size: 12.5px; min-width: 210px; flex: 1;
  }
  .filter-pills { display: flex; gap: 5px; flex-wrap: wrap; align-items: center; }
  .filter-lbl { font-size: 10.5px; font-weight: 800; text-transform: uppercase; letter-spacing: .05em; color: var(--ink-faint); margin-right: 2px; }
  .filter-btn {
    border: 1px solid var(--border); background: var(--surface-alt); color: var(--ink-muted);
    padding: 4.5px 9.5px; border-radius: 999px; font-size: 11px; font-weight: 600; cursor: pointer;
    display: inline-flex; align-items: center; gap: 5px;
  }
  .filter-btn.active { background: var(--ink); color: var(--surface); border-color: var(--ink); }
  .filter-btn span { opacity: .78; font-size: 10px; }
  .pdot { width: 7px; height: 7px; border-radius: 999px; display: inline-block; }

  .bento-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
  .plat-card {
    background: var(--surface); border: 1px solid var(--border);
    border-top: 3.5px solid var(--brand); border-radius: 12px;
    padding: 14px 16px; box-shadow: var(--shadow); break-inside: avoid;
  }
  .plat-card.hidden { display: none; }
  .plat-header { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 8px; }
  .plat-id { display: flex; align-items: center; gap: 8px; }
  .plat-id h3 { margin: 0; font-size: 15.5px; font-weight: 800; }
  .conf-badge {
    display: inline-flex; align-items: center; gap: 5px; font-size: 10.5px; font-weight: 700;
    padding: 3px 8px; border-radius: 999px; border: 1px solid var(--border); background: var(--surface-alt);
  }
  .mbar { width: 4px; height: 9px; border-radius: 2px; background: var(--border); display: inline-block; }
  .conf-high .mbar.on { background: #16A34A; }
  .conf-med .mbar.on { background: #D97706; }
  .conf-low .mbar.on { background: #64748B; }
  .conf-note {
    font-size: 11px; color: var(--ink-faint); background: var(--brand-soft);
    padding: 5px 8px; border-radius: 6px; margin-bottom: 8px;
  }
  [data-theme="dark"] .conf-note { background: var(--surface-alt); }

  .trend-list { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 10px; }
  .trend-item { padding-top: 9px; border-top: 1px dashed var(--border); }
  .trend-item:first-child { border-top: none; padding-top: 2px; }
  .trend-item.dimmed { opacity: .35; }
  .trend-head { display: flex; align-items: baseline; gap: 7px; flex-wrap: wrap; }
  .trend-num { font-size: 11px; font-weight: 800; color: var(--brand); }
  [data-theme="dark"] .trend-num { color: var(--accent); }
  .trend-title { font-size: 13.5px; font-weight: 700; color: var(--ink); flex: 1; }
  .cat-pill {
    font-size: 10px; font-weight: 700; padding: 2px 7px; border-radius: 999px;
    color: var(--cat-color); background: color-mix(in srgb, var(--cat-color) 11%, transparent);
    border: 1px solid color-mix(in srgb, var(--cat-color) 28%, transparent);
  }
  .trend-summary { margin: 4px 0 6px; font-size: 12.5px; color: var(--ink-muted); }
  .trend-meta { display: flex; gap: 5px; flex-wrap: wrap; align-items: center; }
  .tag-pill {
    font-size: 10.5px; font-weight: 600; color: var(--ink-muted);
    background: var(--surface-alt); border: 1px solid var(--border); border-radius: 6px; padding: 1.5px 7px;
  }
  .src-chip {
    font-size: 10.5px; font-weight: 600; color: var(--accent); text-decoration: none;
    background: var(--surface-alt); border: 1px solid var(--border); border-radius: 6px; padding: 1.5px 7px;
  }
  .src-chip:hover { text-decoration: underline; border-color: var(--accent); }

  .md-drawer {
    background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
    padding: 16px; margin-bottom: 16px; box-shadow: var(--shadow);
  }
  .md-drawer.hidden { display: none; }
  .md-tabs { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 12px; }
  .md-rendered {
    background: var(--surface-alt); border: 1px solid var(--border); border-radius: 9px;
    padding: 16px 18px; font-size: 13px; max-height: 480px; overflow: auto; color: var(--ink);
  }
  .md-rendered h1 { font-size: 18px; margin: 0 0 8px; }
  .md-rendered h2 { font-size: 15px; margin: 14px 0 6px; border-bottom: 1px solid var(--border); padding-bottom: 4px; }
  .md-rendered h3 { font-size: 13.5px; margin: 11px 0 4px; }
  .md-rendered p { margin: 6px 0; color: var(--ink-muted); }
  .md-rendered ul, .md-rendered ol { margin: 6px 0 8px; padding-left: 20px; }
  .md-rendered li { margin: 4px 0; color: var(--ink-muted); }
  .md-rendered strong { color: var(--ink); }
  .md-rendered code {
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 11.5px;
    background: var(--surface); border: 1px solid var(--border); border-radius: 4px; padding: 1px 5px;
  }
  .md-rendered a { color: var(--accent); text-decoration: none; }
  .md-rendered a:hover { text-decoration: underline; }
  .md-rendered hr { border: none; border-top: 1px solid var(--border); margin: 12px 0; }
  .md-table { width: 100%; border-collapse: collapse; margin: 10px 0; font-size: 12px; background: var(--surface); border-radius: 8px; overflow: hidden; }
  .md-table th, .md-table td { border: 1px solid var(--border); padding: 6px 9px; text-align: left; }
  .md-table th { background: var(--surface-alt); font-weight: 700; color: var(--ink); }

  .site-footer {
    margin-top: 22px; padding: 13px 16px; border-radius: 10px;
    background: var(--surface); border: 1px solid var(--border);
    display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap;
    font-size: 12px; color: var(--ink-muted);
  }
  .site-footer strong { color: var(--ink); }

  @media screen and (max-width: 860px) {
    .mega-grid, .music-grid, .analytics-grid, .bento-grid, .kpi-strip { grid-template-columns: 1fr; }
  }
  @page { size: A4; margin: 9mm; }
  @media print {
    :root, [data-theme="dark"] {
      --bg: #FFFFFF; --surface: #FFFFFF; --surface-alt: #F8FAFC;
      --ink: #0F172A; --ink-muted: #334155; --ink-faint: #64748B; --border: #CBD5E1;
      --accent: #1D4ED8; --shadow: none;
    }
    body { background: #FFFFFF; font-size: 9.7px; line-height: 1.32; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
    .page { max-width: 100%; padding: 0; }
    .no-print, .toolbar, .archive-bar, .archive-search-box, .md-drawer { display: none !important; }
    .masthead { padding: 10px 14px; margin-bottom: 8px; box-shadow: none; border-radius: 9px; }
    .kicker { font-size: 9px; }
    .org-badge { font-size: 8.5px; padding: 1.5px 6px; }
    h1 { font-size: 17.5px; }
    .subline { font-size: 10px; margin-top: 3px; }
    .kpi-strip { grid-template-columns: repeat(4, minmax(0, 1fr)); margin-top: 7px; padding-top: 7px; gap: 7px; }
    .kpi { padding: 5px 8px; border-radius: 7px; }
    .kpi-val { font-size: 14.5px; }
    .kpi-lbl { font-size: 8.5px; }
    .delta-strip { margin-top: 7px; padding: 5px 8px; font-size: 9px; }
    .section-title { font-size: 10.5px; margin: 8px 0 6px; }
    .mega-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin-bottom: 8px; }
    .music-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 9px; margin-bottom: 0; }
    .analytics-grid { grid-template-columns: 1.3fr 1fr; gap: 8px; margin-bottom: 0; }
    .bento-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 9px; }
    .mega-card, .panel, .music-card { box-shadow: none; padding: 9px 11px; border-radius: 8px; }
    .mega-card h4 { font-size: 11.5px; margin-bottom: 3px; }
    .mega-card p { font-size: 9.8px; margin-bottom: 5px; }
    .track-list { gap: 4px; }
    .track-row { padding: 4px 6px; border-radius: 6px; }
    .track-rank { font-size: 10px; min-width: 19px; }
    .move-pill { font-size: 8px; padding: 1px 4px; min-width: 22px; }
    .track-title-line { font-size: 10px; }
    .track-note { font-size: 8.5px; }
    .music-badge { font-size: 8.5px; padding: 2px 6px; }
    .panel h3 { font-size: 11px; margin-bottom: 6px; }
    .matrix-table { font-size: 9px; }
    .matrix-table th, .matrix-table td { padding: 4px 2px; }
    .dot { width: 6.5px; height: 6.5px; }
    .plat-card { box-shadow: none; padding: 9px 11px; border-radius: 9px; }
    .plat-header { margin-bottom: 5px; }
    .plat-id h3 { font-size: 12px; }
    .conf-badge { font-size: 9px; padding: 2px 6px; }
    .conf-note { font-size: 9px; padding: 3px 6px; margin-bottom: 5px; }
    .trend-list { gap: 6px; }
    .trend-item { padding-top: 6px; }
    .trend-title { font-size: 10.5px; }
    .trend-summary { font-size: 9.5px; margin: 2px 0 4px; }
    .cat-pill, .tag-pill, .src-chip { font-size: 8.5px; padding: 1px 5px; }
    .site-footer { margin-top: 10px; padding: 7px 10px; font-size: 9px; box-shadow: none; break-inside: avoid; }
    .music-break { page-break-before: always; break-before: page; margin-top: 0; }
    .api-break { page-break-before: always; break-before: page; margin-top: 0; }
    .platforms-break { page-break-before: always; break-before: page; margin-top: 0; }
    .bento-grid .plat-card:nth-child(5),
    .bento-grid .plat-card:nth-child(9) { page-break-before: always; break-before: page; }
    .plat-card.hidden { display: block; }
    .trend-item.dimmed { opacity: 1; }
  }
"""


def build_core_sections(data: dict[str, Any], delta: dict[str, Any] | None = None) -> tuple[str, dict[str, Any]]:
    """Render inner dashboard sections for a single date's dataset."""
    date_str = data.get("date", "")
    scan_window = data.get("scan_window", "Past 24–48 hours (IST / Asia/Kolkata)")
    platforms = data.get("platforms", [])
    mega_trends = data.get("mega_trends", [])
    overlap_topics = data.get("overlap_topics", [])
    music_radar = data.get("music_radar")

    platform_keys = [p.get("key") for p in platforms if p.get("key") in PLATFORM_META]
    all_trends = [t for p in platforms for t in p.get("trends", [])]
    cat_counts = Counter(t.get("category", "General") for t in all_trends).most_common()
    high_conf_count = sum(1 for p in platforms if str(p.get("confidence", "")).lower().startswith("high"))

    mega_html = "".join(render_mega_card(i, m) for i, m in enumerate(mega_trends[:4], start=1))
    music_html = render_music_radar(music_radar)
    api_html = render_live_api_signals(data.get("live_api_signals"))
    delta_html = render_delta_strip(delta)
    cat_pills = "".join(
        f'<button type="button" class="filter-btn" data-filter-cat="{esc(cat)}">{esc(cat)} <span>{cnt}</span></button>'
        for cat, cnt in cat_counts
    )
    plat_pills = "".join(
        f'<button type="button" class="filter-btn" data-filter-plat="{esc(pk)}">'
        f'<span class="pdot" style="background:{esc(PLATFORM_META[pk]["color"])}"></span>'
        f'{esc(PLATFORM_META[pk]["short"])}</button>'
        for pk in platform_keys
    )
    cards_html = "".join(render_platform_card(p) for p in platforms)
    matrix_html = build_overlap_matrix(overlap_topics, platform_keys)
    cat_svg = build_category_svg(cat_counts)

    body_html = f"""
  <section class="masthead">
    <div class="mast-row">
      <div>
        <div class="kicker-row">
          <span class="kicker">India Daily Social Media &amp; Music Intelligence</span>
          <span class="org-badge">NCEMU Vertical · I4C</span>
        </div>
        <h1>India Social Media Trend Briefing — {esc(date_str)}</h1>
        <p class="subline">Scan Window: {esc(scan_window)} · {len(platforms)} Platforms Monitored · Developed and managed by NCEMU vertical, I4C</p>
      </div>
      <div class="actions no-print">
        <button type="button" class="btn" id="copyBriefBtn">Copy Executive Brief</button>
        <button type="button" class="btn" id="themeBtn">Dark Mode</button>
        <button type="button" class="btn btn-primary" onclick="window.print()">Print / Save PDF</button>
      </div>
    </div>
    <div class="kpi-strip">
      <div class="kpi"><div class="kpi-val">{len(platforms)}</div><div class="kpi-lbl">Platforms Tracked</div></div>
      <div class="kpi"><div class="kpi-val">{len(all_trends)}</div><div class="kpi-lbl">Curated India Trends</div></div>
      <div class="kpi"><div class="kpi-val">{len(overlap_topics)}</div><div class="kpi-lbl">Cross-Platform Themes</div></div>
      <div class="kpi"><div class="kpi-val">{high_conf_count}/{len(platforms)}</div><div class="kpi-lbl">High-Signal Feeds</div></div>
    </div>
    {delta_html}
  </section>

  <div class="section-title">Top Cross-Platform Mega-Trends</div>
  <section class="mega-grid">{mega_html}</section>

  <section class="analytics-grid">
    <div class="panel">
      <h3>Cross-Platform Overlap Matrix</h3>
      {matrix_html}
    </div>
    <div class="panel">
      <h3>Topic Category Mix (Today&#39;s Captured Trends)</h3>
      {cat_svg}
    </div>
  </section>

  {music_html}

  {api_html}

  <div class="section-title platforms-break">Platform-by-Platform India Briefings</div>
  <div class="toolbar no-print">
    <div class="toolbar-row">
      <input type="search" class="search-input" id="searchInput" placeholder="Filter trends, songs, creators, hashtags, or topics..."/>
      <div class="filter-pills" id="confFilters">
        <span class="filter-lbl">Signal</span>
        <button type="button" class="filter-btn active" data-filter-conf="ALL">All</button>
        <button type="button" class="filter-btn" data-filter-conf="high">High</button>
        <button type="button" class="filter-btn" data-filter-conf="medium">Medium</button>
        <button type="button" class="filter-btn" data-filter-conf="low">Low Proxy</button>
      </div>
    </div>
    <div class="toolbar-row">
      <div class="filter-pills" id="platFilters">
        <span class="filter-lbl">Platforms</span>
        <button type="button" class="filter-btn active" data-filter-plat="ALL">All</button>
        {plat_pills}
      </div>
    </div>
    <div class="toolbar-row">
      <div class="filter-pills" id="catFilters">
        <span class="filter-lbl">Topics</span>
        <button type="button" class="filter-btn active" data-filter-cat="ALL">All Categories</button>
        {cat_pills}
      </div>
    </div>
  </div>

  <section class="bento-grid" id="bentoGrid">{cards_html}</section>

  <footer class="site-footer">
    <span><strong>Developed and managed by NCEMU vertical, I4C</strong> · India Daily Social Media &amp; Music Trend Intelligence</span>
    <span>Report Date: {esc(date_str)} (IST / Asia/Kolkata)</span>
  </footer>
"""
    stats = {
        "platforms_count": len(platforms),
        "trends_count": len(all_trends),
        "has_music_radar": bool(music_html),
    }
    return body_html, stats


FILTER_AND_THEME_JS = r"""
  var root = document.documentElement;
  function bindThemeButton() {
    var themeBtn = document.getElementById('themeBtn');
    if (!themeBtn) return;
    themeBtn.textContent = root.getAttribute('data-theme') === 'dark' ? 'Light Mode' : 'Dark Mode';
    themeBtn.onclick = function() {
      var isDark = root.getAttribute('data-theme') === 'dark';
      if (isDark) {
        root.removeAttribute('data-theme');
        themeBtn.textContent = 'Dark Mode';
        try { localStorage.setItem('india_trends_theme', 'light'); } catch (e) {}
      } else {
        root.setAttribute('data-theme', 'dark');
        themeBtn.textContent = 'Light Mode';
        try { localStorage.setItem('india_trends_theme', 'dark'); } catch (e) {}
      }
    };
  }
  try {
    if (localStorage.getItem('india_trends_theme') === 'dark') {
      root.setAttribute('data-theme', 'dark');
    }
  } catch (e) {}

  function copyTextToClipboard(text, btn) {
    function markDone() {
      if (!btn) return;
      var orig = btn.textContent;
      btn.textContent = 'Copied!';
      setTimeout(function() { btn.textContent = orig; }, 1800);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(markDone).catch(function() {
        fallbackCopy(text, markDone);
      });
    } else {
      fallbackCopy(text, markDone);
    }
  }
  function fallbackCopy(text, cb) {
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand('copy'); } catch (e) {}
    document.body.removeChild(ta);
    if (cb) cb();
  }

  function formatExecutiveBrief(data) {
    var lines = [];
    lines.push('India Daily Social Media & Music Trend Briefing — ' + (data.date || ''));
    lines.push('Developed and managed by NCEMU vertical, I4C');
    lines.push('');
    lines.push('TOP CROSS-PLATFORM MEGA-TRENDS:');
    (data.mega_trends || []).forEach(function(m, idx) {
      lines.push((idx + 1) + '. ' + (m.title || '') + ' — ' + (m.summary || ''));
    });
    var mr = data.music_radar || {};
    if (mr.spotify_top_10 && mr.spotify_top_10.length) {
      lines.push('');
      lines.push('SPOTIFY INDIA TOP 5 (' + (mr.spotify_chart_date || 'Latest') + '):');
      mr.spotify_top_10.slice(0, 5).forEach(function(s) {
        lines.push('#' + s.rank + ' ' + s.title + ' — ' + s.artist);
      });
    }
    if (mr.instagram_trending_songs && mr.instagram_trending_songs.length) {
      lines.push('');
      lines.push('INSTAGRAM INDIA TRENDING REELS SONGS:');
      mr.instagram_trending_songs.slice(0, 5).forEach(function(s) {
        lines.push('#' + s.rank + ' ' + s.title + ' — ' + s.artist);
      });
    }
    lines.push('');
    lines.push('Portal: https://india-social-trends.vercel.app/?date=' + encodeURIComponent(data.date || ''));
    return lines.join('\n');
  }

  function bindCopyBrief(getDataFn) {
    var btn = document.getElementById('copyBriefBtn');
    if (!btn) return;
    btn.onclick = function() {
      var data = getDataFn ? getDataFn() : null;
      if (data) copyTextToClipboard(formatExecutiveBrief(data), btn);
    };
  }

  function bindFilters(presetQuery) {
    var activeCat = 'ALL';
    var activePlat = 'ALL';
    var activeConf = 'ALL';
    var searchEl = document.getElementById('searchInput');
    var cards = Array.prototype.slice.call(document.querySelectorAll('.plat-card'));
    var catBtns = Array.prototype.slice.call(document.querySelectorAll('[data-filter-cat]'));
    var platBtns = Array.prototype.slice.call(document.querySelectorAll('[data-filter-plat]'));
    var confBtns = Array.prototype.slice.call(document.querySelectorAll('[data-filter-conf]'));
    if (!searchEl) return;
    if (typeof presetQuery === 'string') searchEl.value = presetQuery;

    function applyFilters() {
      var q = (searchEl.value || '').trim().toLowerCase();
      cards.forEach(function(card) {
        var pk = card.getAttribute('data-platform') || '';
        var pConf = card.getAttribute('data-confidence') || 'medium';
        var platOk = activePlat === 'ALL' || pk === activePlat;
        var confOk = activeConf === 'ALL' || pConf === activeConf;
        if (!platOk || !confOk) {
          card.classList.add('hidden');
          return;
        }
        var items = Array.prototype.slice.call(card.querySelectorAll('.trend-item'));
        var visibleMatches = 0;
        items.forEach(function(item) {
          var cat = item.getAttribute('data-cat') || '';
          var text = (item.textContent || '').toLowerCase();
          var catOk = activeCat === 'ALL' || cat === activeCat;
          var qOk = !q || text.indexOf(q) !== -1 || card.textContent.toLowerCase().indexOf(q) !== -1;
          if (catOk && qOk) {
            item.classList.remove('dimmed');
            visibleMatches += 1;
          } else {
            item.classList.add('dimmed');
          }
        });
        card.classList.toggle('hidden', visibleMatches === 0);
      });
    }

    function wireGroup(btns, setter) {
      btns.forEach(function(btn) {
        btn.addEventListener('click', function() {
          btns.forEach(function(b) { b.classList.remove('active'); });
          btn.classList.add('active');
          setter(btn);
          applyFilters();
        });
      });
    }
    wireGroup(catBtns, function(b) { activeCat = b.getAttribute('data-filter-cat') || 'ALL'; });
    wireGroup(platBtns, function(b) { activePlat = b.getAttribute('data-filter-plat') || 'ALL'; });
    wireGroup(confBtns, function(b) { activeConf = b.getAttribute('data-filter-conf') || 'ALL'; });
    searchEl.addEventListener('input', applyFilters);
    if (searchEl.value) applyFilters();
  }
"""


def render_html(data: dict[str, Any], delta: dict[str, Any] | None = None) -> str:
    """Build standalone single-date HTML dashboard (used for daily archive & PDF export)."""
    date_str = data.get("date", "")
    body_html, _ = build_core_sections(data, delta=delta)
    standalone_json = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>India Daily Social Media Trend Report — {esc(date_str)} | NCEMU, I4C</title>
<style>{SHARED_CSS}</style>
</head>
<body>
<div class="page">
  {body_html}
</div>
<script id="standalone-data" type="application/json">{standalone_json}</script>
<script>
(function() {{
{FILTER_AND_THEME_JS}
  var rawEl = document.getElementById('standalone-data');
  var parsedData = rawEl ? JSON.parse(rawEl.textContent) : null;
  bindThemeButton();
  bindCopyBrief(function() {{ return parsedData; }});
  bindFilters('');
}})();
</script>
</body>
</html>
"""


def collect_archive_manifest(root_dir: Path) -> dict[str, Any]:
    """Scan all YYYY-MM-DD folders in root_dir and build an archive manifest with day-over-day deltas."""
    raw_entries: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for child in sorted(root_dir.iterdir(), key=lambda p: p.name, reverse=True):
        if not child.is_dir() or not DATE_DIR_RE.match(child.name):
            continue
        trends_file = child / "trends.json"
        if not trends_file.exists():
            continue
        try:
            payload = json.loads(trends_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        platforms = payload.get("platforms", [])
        all_trends = [t for p in platforms for t in p.get("trends", [])]
        mega = payload.get("mega_trends", [])
        headline = mega[0].get("title", "") if mega else ""
        md_files = sorted(f.name for f in child.glob("*.md"))
        music_radar = payload.get("music_radar") or {}
        has_music = bool(music_radar.get("spotify_top_10") or music_radar.get("instagram_trending_songs"))
        meta_entry = {
            "date": child.name,
            "platforms_count": len(platforms),
            "trends_count": len(all_trends),
            "has_music_radar": has_music,
            "has_pdf": (child / "daily-report.pdf").exists(),
            "pdf_url": f"{child.name}/daily-report.pdf",
            "dashboard_url": f"{child.name}/dashboard.html",
            "trends_url": f"{child.name}/trends.json",
            "markdown_files": md_files,
            "headline": headline,
            "delta": None,
        }
        raw_entries.append((meta_entry, payload))

    entries: list[dict[str, Any]] = []
    for idx, (meta_entry, payload) in enumerate(raw_entries):
        prev_payload = raw_entries[idx + 1][1] if idx + 1 < len(raw_entries) else None
        meta_entry["delta"] = compute_day_delta(payload, prev_payload)
        entries.append(meta_entry)

    return {
        "latest": entries[0]["date"] if entries else "",
        "total_days": len(entries),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "maintained_by": "NCEMU vertical, I4C",
        "dates": entries,
    }


PORTAL_SCRIPT = r"""
(function() {
  var bootEl = document.getElementById('portal-bootstrap');
  if (!bootEl) return;
  var boot = JSON.parse(bootEl.textContent);
  var manifest = boot.manifest || { dates: [] };
  var latestData = boot.latestData || {};
  var PLATFORM_META = boot.platformMeta || {};
  var CATEGORY_COLORS = boot.categoryColors || {};

  var trendsCache = {};
  if (latestData.date) trendsCache[latestData.date] = latestData;
  var currentDate = manifest.latest || latestData.date || '';
  var currentData = latestData;
  var mdDrawerOpen = false;
  var archiveSearchOpen = false;

  function esc(val) {
    return String(val == null ? '' : val)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function safeUrl(u) {
    var s = String(u || '').trim();
    return (s.indexOf('https://') === 0 || s.indexOf('http://') === 0) ? esc(s) : '#';
  }
  function formatInlineMd(escapedLine) {
    var out = escapedLine;
    out = out.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, function(_, label, href) {
      return '<a href="' + href + '" target="_blank" rel="noopener noreferrer">' + label + ' ↗</a>';
    });
    out = out.replace(/`([^`]+)`/g, '<code>$1</code>');
    out = out.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    out = out.replace(/\*([^*]+)\*/g, '<em>$1</em>');
    return out;
  }
  function renderSafeMarkdown(raw) {
    var lines = String(raw || '').replace(/\r\n/g, '\n').split('\n');
    var html = [];
    var inUl = false;
    var inOl = false;
    var tableRows = [];

    function closeLists() {
      if (inUl) { html.push('</ul>'); inUl = false; }
      if (inOl) { html.push('</ol>'); inOl = false; }
    }
    function flushTable() {
      if (!tableRows.length) return;
      var body = tableRows.filter(function(r) { return !/^\|?[\s:\-|]+\|?$/.test(r); });
      if (body.length) {
        html.push('<table class="md-table">');
        body.forEach(function(row, idx) {
          var cells = row.replace(/^\|/, '').replace(/\|$/, '').split('|');
          var tag = idx === 0 ? 'th' : 'td';
          if (idx === 0) html.push('<thead>');
          if (idx === 1) html.push('<tbody>');
          html.push('<tr>' + cells.map(function(c) {
            return '<' + tag + '>' + formatInlineMd(esc(c.trim())) + '</' + tag + '>';
          }).join('') + '</tr>');
          if (idx === 0) html.push('</thead>');
        });
        if (body.length > 1) html.push('</tbody>');
        html.push('</table>');
      }
      tableRows = [];
    }

    lines.forEach(function(rawLine) {
      var trimmed = rawLine.trim();
      if (trimmed.indexOf('|') === 0 && trimmed.lastIndexOf('|') > 0) {
        closeLists();
        tableRows.push(trimmed);
        return;
      }
      flushTable();
      if (!trimmed) {
        closeLists();
        return;
      }
      if (/^---+$/.test(trimmed)) {
        closeLists();
        html.push('<hr/>');
        return;
      }
      var hm = trimmed.match(/^(#{1,3})\s+(.*)$/);
      if (hm) {
        closeLists();
        var lvl = hm[1].length;
        html.push('<h' + lvl + '>' + formatInlineMd(esc(hm[2])) + '</h' + lvl + '>');
        return;
      }
      var ulm = trimmed.match(/^[-*]\s+(.*)$/);
      if (ulm) {
        if (inOl) { html.push('</ol>'); inOl = false; }
        if (!inUl) { html.push('<ul>'); inUl = true; }
        html.push('<li>' + formatInlineMd(esc(ulm[1])) + '</li>');
        return;
      }
      var olm = trimmed.match(/^\d+\.\s+(.*)$/);
      if (olm) {
        if (inUl) { html.push('</ul>'); inUl = false; }
        if (!inOl) { html.push('<ol>'); inOl = true; }
        html.push('<li>' + formatInlineMd(esc(olm[1])) + '</li>');
        return;
      }
      closeLists();
      html.push('<p>' + formatInlineMd(esc(trimmed)) + '</p>');
    });
    flushTable();
    closeLists();
    return html.join('');
  }

  function iconSvg(key, color) {
    var icons = {
      x: '<path d="M4 4l10 10M14 4L4 14" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
      youtube: '<rect x="2" y="4" width="14" height="10" rx="3" fill="none" stroke="currentColor" stroke-width="1.7"/><polygon points="8,6.8 12,9 8,11.2" fill="currentColor"/>',
      public_app: '<circle cx="9" cy="7.5" r="3" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="M4.5 14.5c1-2.2 8-2.2 9 0" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/>',
      sharechat: '<circle cx="9" cy="9" r="6" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="M6.5 9.5c1.5 1.5 3.5 1.5 5 0M7 7h.01M11 7h.01" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>',
      telegram: '<path d="M15 3.5L2.5 8.5l4.2 1.5 1.6 4.5 2.4-2.8 3.6 2.5L15 3.5z" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/>',
      facebook: '<path d="M10.5 15V9.5h2l.4-2.3h-2.4V5.8c0-.7.3-1.1 1.2-1.1h1.3V2.7c-.2 0-1-.1-1.8-.1-1.9 0-3.1 1.1-3.1 3.2v1.4H6v2.3h2.1V15h2.4z" fill="currentColor"/>',
      whatsapp: '<path d="M9 2.8a6.2 6.2 0 00-5.3 9.4L3 15.2l3.1-.7A6.2 6.2 0 109 2.8z" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M6.8 6.8c.2.9 1.5 2.5 3.4 3.4l.8-.7.9.4-.4 1c-.6.2-2-.1-3.4-1.5s-1.8-2.8-1.5-3.4l1-.4.4.9-.2.3z" fill="currentColor"/>',
      linkedin: '<rect x="2.8" y="2.8" width="12.4" height="12.4" rx="2" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M6 8v4.5M6 5.6v.2M8.8 12.5V8.2c0-.9.6-1.5 1.5-1.5s1.4.6 1.4 1.5v4.3" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>',
      spotify: '<circle cx="9" cy="9" r="6.5" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M5.5 7.4c2.4-.7 5-.5 7 .5M6 9.6c2-.5 4.2-.4 5.8.4M6.6 11.7c1.5-.4 3.2-.3 4.5.3" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>',
      instagram: '<rect x="3" y="3" width="12" height="12" rx="3.4" fill="none" stroke="currentColor" stroke-width="1.6"/><circle cx="9" cy="9" r="2.7" fill="none" stroke="currentColor" stroke-width="1.5"/><circle cx="12.3" cy="5.7" r=".8" fill="currentColor"/>'
    };
    return '<svg width="18" height="18" viewBox="0 0 18 18" style="color:' + esc(color) + ';flex-shrink:0" aria-hidden="true">' + (icons[key] || '') + '</svg>';
  }
  function confBadge(level) {
    var norm = String(level || 'Medium').toLowerCase();
    var cls = 'conf-med', bars = 2, label = 'Medium Signal';
    if (norm.indexOf('high') === 0) { cls = 'conf-high'; bars = 3; label = 'High Signal'; }
    else if (norm.indexOf('low') === 0) { cls = 'conf-low'; bars = 1; label = 'Low Proxy'; }
    var meter = '';
    for (var i = 0; i < 3; i++) meter += '<span class="mbar ' + (i < bars ? 'on' : '') + '"></span>';
    return '<span class="conf-badge ' + cls + '">' + meter + '<span>' + label + '</span></span>';
  }
  function moveBadgeHtml(t) {
    var mv = String(t.move || '').trim();
    if (!mv) {
      var m = String(t.note || '').match(/Move:\s*([^\s·]+)/);
      mv = m ? m[1] : '';
    }
    if (!mv) return '';
    if (mv.toUpperCase() === 'NEW') return '<span class="move-pill move-new">NEW</span>';
    if (mv.indexOf('+') === 0) return '<span class="move-pill move-up">▲ ' + esc(mv) + '</span>';
    if (mv.indexOf('-') === 0) return '<span class="move-pill move-dn">▼ ' + esc(mv) + '</span>';
    if (mv === '=') return '<span class="move-pill move-eq">=</span>';
    return '<span class="move-pill move-eq">' + esc(mv) + '</span>';
  }
  function renderLiveApiSignalsHtml(api) {
    if (!api) return '';
    var gt = (api.google_trends_india && api.google_trends_india.items) || [];
    var fc = (api.fact_check_radar && api.fact_check_radar.items) || [];
    var yt = (api.youtube_api_india && api.youtube_api_india.items) || [];
    if (!gt.length && !fc.length && !yt.length) return '';

    var gtRows = gt.slice(0, 8).map(function(item, idx) {
      var lnk = item.url ? '<a class="src-chip" href="' + safeUrl(item.url) + '" target="_blank" rel="noopener noreferrer">News ↗</a>' : '';
      var src = item.news_source ? ' — <span class="track-artist">' + esc(item.news_source) + '</span>' : '';
      var hd = item.headline ? '<div class="track-note">' + esc(item.headline) + '</div>' : '';
      return '<li class="track-row"><span class="track-rank">#' + (idx + 1) + '</span>' +
        '<span class="move-pill move-new">' + esc(item.traffic || 'Hot') + '</span>' +
        '<div class="track-main"><div class="track-title-line"><span class="track-name">' + esc(item.query) + '</span>' + src + '</div>' + hd + '</div>' + lnk + '</li>';
    }).join('') || '<li class="track-empty">No Google Trends RSS items recorded.</li>';

    var fcRows = fc.slice(0, 8).map(function(item) {
      var lnk = item.url ? '<a class="src-chip" href="' + safeUrl(item.url) + '" target="_blank" rel="noopener noreferrer">Verify ↗</a>' : '';
      var pd = item.pub_date ? '<div class="track-note">' + esc(item.pub_date) + '</div>' : '';
      return '<li class="track-row"><span class="move-pill move-eq">' + esc(item.source || 'FactCheck') + '</span>' +
        '<div class="track-main"><div class="track-title-line"><span class="track-name">' + esc(item.title) + '</span></div>' + pd + '</div>' + lnk + '</li>';
    }).join('') || '<li class="track-empty">No fact-check RSS items recorded.</li>';

    var gtUrl = (api.google_trends_india && api.google_trends_india.source_url) || 'https://trends.google.com/trending/rss?geo=IN';
    var gtCard = '<article class="music-card" style="--brand:#0284C7;--brand-soft:#F0F9FF">' +
      '<header class="plat-header"><div class="plat-id"><span class="api-dot" style="background:#0284C7"></span><h3>Google Trends India — Live Search Spikes</h3></div>' +
      '<div class="music-head-right"><span class="music-badge">Free RSS · geo=IN</span>' +
      '<a class="src-chip" href="' + safeUrl(gtUrl) + '" target="_blank" rel="noopener noreferrer">RSS ↗</a></div></header>' +
      '<ol class="track-list">' + gtRows + '</ol></article>';

    var fcCard = '<article class="music-card" style="--brand:#EA580C;--brand-soft:#FFF7ED">' +
      '<header class="plat-header"><div class="plat-id"><span class="api-dot" style="background:#EA580C"></span><h3>Indian Fact-Check Radar (Live RSS)</h3></div>' +
      '<div class="music-head-right"><span class="music-badge">Alt News · Factly · Vishvas</span></div></header>' +
      '<ol class="track-list">' + fcRows + '</ol></article>';

    var ytCard = '';
    if (yt.length) {
      var ytRows = yt.slice(0, 8).map(function(item, idx) {
        var lnk = item.url ? '<a class="src-chip" href="' + safeUrl(item.url) + '" target="_blank" rel="noopener noreferrer">Watch ↗</a>' : '';
        var vw = item.views ? '<div class="track-note">Views: ' + esc(item.views) + '</div>' : '';
        return '<li class="track-row"><span class="track-rank">#' + esc(item.rank || (idx + 1)) + '</span>' +
          '<div class="track-main"><div class="track-title-line"><span class="track-name">' + esc(item.title) + '</span>' +
          '<span class="track-artist"> — ' + esc(item.channel) + '</span></div>' + vw + '</div>' + lnk + '</li>';
      }).join('');
      ytCard = '<article class="music-card api-yt-wide" style="--brand:#DC2626;--brand-soft:#FEF2F2">' +
        '<header class="plat-header"><div class="plat-id"><span class="api-dot" style="background:#DC2626"></span><h3>YouTube Data API v3 — India Most Popular</h3></div>' +
        '<div class="music-head-right"><span class="music-badge">Official API · IN</span></div></header>' +
        '<ol class="track-list">' + ytRows + '</ol></article>';
    }

    return '<div class="section-title api-break">Free API &amp; Live Feed Signals (India)</div>' +
      '<section class="music-grid">' + gtCard + fcCard + ytCard + '</section>';
  }
  function renderMusicList(title, badge, pk, tracks, src) {
    var meta = PLATFORM_META[pk] || { color: '#1DB954', soft: '#ECFDF5' };
    var rows = (tracks || []).slice(0, 10).map(function(t, i) {
      var note = t.note || t.vibe || '';
      var lnk = t.url ? '<a class="src-chip" href="' + safeUrl(t.url) + '" target="_blank" rel="noopener noreferrer">Chart ↗</a>' : '';
      return '<li class="track-row"><span class="track-rank">#' + esc(t.rank || (i + 1)) + '</span>' + moveBadgeHtml(t) +
        '<div class="track-main"><div class="track-title-line"><span class="track-name">' + esc(t.title) + '</span>' +
        '<span class="track-artist">— ' + esc(t.artist) + '</span></div>' +
        (note ? '<div class="track-note">' + esc(note) + '</div>' : '') + '</div>' + lnk + '</li>';
    }).join('');
    if (!rows) rows = '<li class="track-empty">No songs recorded for this date.</li>';
    var srcHtml = (src && src.url) ? '<a class="src-chip" href="' + safeUrl(src.url) + '" target="_blank" rel="noopener noreferrer">' + esc(src.label || 'Source') + ' ↗</a>' : '';
    return '<article class="music-card" style="--brand:' + esc(meta.color) + ';--brand-soft:' + esc(meta.soft) + '">' +
      '<header class="plat-header"><div class="plat-id">' + iconSvg(pk, meta.color) + '<h3>' + esc(title) + '</h3></div>' +
      '<div class="music-head-right"><span class="music-badge">' + esc(badge) + '</span>' + srcHtml + '</div></header>' +
      '<ol class="track-list">' + rows + '</ol></article>';
  }
  function renderDeltaHtml(delta) {
    if (!delta) return '';
    var parts = ['Compared vs. <strong>' + esc(delta.prev_date) + '</strong>'];
    var diff = delta.trend_diff || 0;
    if (diff > 0) parts.push('<span class="delta-pill delta-up">+' + diff + ' trends</span>');
    else if (diff < 0) parts.push('<span class="delta-pill delta-dn">' + diff + ' trends</span>');
    else parts.push('<span class="delta-pill">Same trend volume</span>');
    if (delta.new_platforms && delta.new_platforms.length) {
      parts.push('<span>Added: <strong>' + esc(delta.new_platforms.join(', ')) + '</strong></span>');
    }
    if (delta.shared_keywords && delta.shared_keywords.length) {
      parts.push('<span>Continuing keywords: ' + esc(delta.shared_keywords.join(', ')) + '</span>');
    }
    return '<div class="delta-strip">' + parts.join('') + '</div>';
  }
  function renderDashboard(data, dateMeta, presetFilterQuery) {
    currentData = data;
    var platforms = data.platforms || [];
    var mega = (data.mega_trends || []).slice(0, 4);
    var overlaps = data.overlap_topics || [];
    var music = data.music_radar || null;
    var pKeys = platforms.map(function(p) { return p.key; }).filter(function(k) { return !!PLATFORM_META[k]; });
    var allTrends = [];
    platforms.forEach(function(p) { (p.trends || []).forEach(function(t) { allTrends.push(t); }); });

    var catMap = {};
    allTrends.forEach(function(t) {
      var c = t.category || 'General';
      catMap[c] = (catMap[c] || 0) + 1;
    });
    var catCounts = Object.keys(catMap).map(function(k) { return [k, catMap[k]]; }).sort(function(a, b) { return b[1] - a[1]; });
    var highCount = platforms.filter(function(p) { return String(p.confidence || '').toLowerCase().indexOf('high') === 0; }).length;

    var megaHtml = mega.map(function(m, i) {
      var plats = (m.platforms || []).filter(function(pk) { return !!PLATFORM_META[pk]; }).map(function(pk) {
        return '<span class="mini-plat" style="background:' + esc(PLATFORM_META[pk].color) + '">' + esc(PLATFORM_META[pk].short) + '</span>';
      }).join('');
      var srcs = (m.sources || []).map(function(s) {
        return '<a class="src-chip" href="' + safeUrl(s.url) + '" target="_blank" rel="noopener noreferrer">' + esc(s.label || 'Source') + ' ↗</a>';
      }).join('');
      return '<div class="mega-card"><div class="mega-top"><span class="mega-idx">0' + (i + 1) + '</span><div class="mega-plats">' + plats + '</div></div>' +
        '<h4>' + esc(m.title) + '</h4><p>' + esc(m.summary) + '</p><div class="mega-srcs">' + srcs + '</div></div>';
    }).join('');

    var matrixHtml = overlaps.length ? (
      '<table class="matrix-table"><thead><tr><th>Cross-Platform Theme</th>' +
      pKeys.map(function(k) { return '<th title="' + esc(PLATFORM_META[k].name) + '">' + esc(PLATFORM_META[k].short) + '</th>'; }).join('') +
      '</tr></thead><tbody>' + overlaps.map(function(o) {
        var set = {}; (o.platforms || []).forEach(function(x) { set[x] = true; });
        return '<tr><td class="topic-cell">' + esc(o.topic) + '</td>' + pKeys.map(function(k) {
          return set[k] ? '<td><span class="dot active" style="background:' + esc(PLATFORM_META[k].color) + '"></span></td>' : '<td><span class="dot"></span></td>';
        }).join('') + '</tr>';
      }).join('') + '</tbody></table>'
    ) : '<p class="muted">No cross-platform overlaps recorded today.</p>';

    var maxCnt = catCounts.length ? catCounts[0][1] : 1;
    var svgH = catCounts.length * 24 + 6;
    var catSvg = catCounts.length ? (
      '<svg viewBox="0 0 345 ' + svgH + '" width="100%" class="cat-svg">' +
      catCounts.map(function(item, idx) {
        var y = idx * 24 + 4;
        var bw = Math.max(14, Math.floor((item[1] / maxCnt) * 160));
        var col = CATEGORY_COLORS[item[0]] || '#475569';
        return '<text x="0" y="' + (y + 13) + '" class="svg-label">' + esc(item[0]) + '</text>' +
          '<rect x="148" y="' + (y + 2) + '" width="160" height="13" rx="6.5" class="svg-track"/>' +
          '<rect x="148" y="' + (y + 2) + '" width="' + bw + '" height="13" rx="6.5" fill="' + esc(col) + '"/>' +
          '<text x="318" y="' + (y + 13) + '" class="svg-count">' + item[1] + '</text>';
      }).join('') + '</svg>'
    ) : '<p class="muted">No category data available.</p>';

    var musicHtml = '';
    if (music && ((music.spotify_top_10 && music.spotify_top_10.length) || (music.instagram_trending_songs && music.instagram_trending_songs.length))) {
      var spBadge = music.spotify_chart_date ? 'Daily Chart ' + music.spotify_chart_date : 'India Top 10';
      musicHtml = '<div class="section-title music-break">India Music &amp; Reels Audio Radar</div>' +
        '<section class="music-grid">' +
        renderMusicList('Spotify India — Top 10 Songs', spBadge, 'spotify', music.spotify_top_10, music.spotify_source) +
        renderMusicList('Instagram India — Trending Reels Songs', 'Reels Audio Radar', 'instagram', music.instagram_trending_songs, music.instagram_source) +
        '</section>';
    }

    var apiHtml = renderLiveApiSignalsHtml(data.live_api_signals || null);
    var catPills = catCounts.map(function(item) {
      return '<button type="button" class="filter-btn" data-filter-cat="' + esc(item[0]) + '">' + esc(item[0]) + ' <span>' + item[1] + '</span></button>';
    }).join('');
    var platPills = pKeys.map(function(pk) {
      return '<button type="button" class="filter-btn" data-filter-plat="' + esc(pk) + '">' +
        '<span class="pdot" style="background:' + esc(PLATFORM_META[pk].color) + '"></span>' + esc(PLATFORM_META[pk].short) + '</button>';
    }).join('');

    var cardsHtml = platforms.map(function(p) {
      var pk = p.key || '';
      var meta = PLATFORM_META[pk] || { name: p.name || pk, short: pk.toUpperCase(), color: '#334155', soft: '#F8FAFC' };
      var confRaw = String(p.confidence || 'Medium').toLowerCase();
      var confNorm = confRaw.indexOf('high') === 0 ? 'high' : (confRaw.indexOf('low') === 0 ? 'low' : 'medium');
      var items = (p.trends || []).map(function(t, i) {
        var cat = t.category || 'General';
        var cc = CATEGORY_COLORS[cat] || '#475569';
        var tags = (t.tags || []).map(function(tg) { return '<span class="tag-pill">' + esc(tg) + '</span>'; }).join('');
        var srcs = (t.sources || []).map(function(s) {
          return '<a class="src-chip" href="' + safeUrl(s.url) + '" target="_blank" rel="noopener noreferrer">' + esc(s.label || 'Source') + ' ↗</a>';
        }).join('');
        return '<li class="trend-item" data-cat="' + esc(cat) + '">' +
          '<div class="trend-head"><span class="trend-num">0' + (i + 1) + '</span><span class="trend-title">' + esc(t.title) + '</span>' +
          '<span class="cat-pill" style="--cat-color:' + esc(cc) + '">' + esc(cat) + '</span></div>' +
          '<p class="trend-summary">' + esc(t.summary) + '</p><div class="trend-meta">' + tags + srcs + '</div></li>';
      }).join('');
      var noteHtml = p.confidence_note ? '<div class="conf-note">' + esc(p.confidence_note) + '</div>' : '';
      return '<article class="plat-card" data-platform="' + esc(pk) + '" data-confidence="' + confNorm + '" style="--brand:' + esc(meta.color) + ';--brand-soft:' + esc(meta.soft) + '">' +
        '<header class="plat-header"><div class="plat-id">' + iconSvg(pk, meta.color) + '<h3>' + esc(meta.name) + '</h3></div>' + confBadge(p.confidence) + '</header>' +
        noteHtml + '<ol class="trend-list">' + items + '</ol></article>';
    }).join('');

    var deltaHtml = renderDeltaHtml(dateMeta ? dateMeta.delta : null);
    var mount = document.getElementById('reportMount');
    mount.innerHTML =
      '<section class="masthead"><div class="mast-row"><div>' +
      '<div class="kicker-row"><span class="kicker">India Daily Social Media &amp; Music Intelligence</span>' +
      '<span class="org-badge">NCEMU Vertical · I4C</span></div>' +
      '<h1>India Social Media Trend Briefing — ' + esc(data.date) + '</h1>' +
      '<p class="subline">Scan Window: ' + esc(data.scan_window || 'Past 24–48 hours (IST / Asia/Kolkata)') + ' · ' + platforms.length + ' Platforms Monitored · Developed and managed by NCEMU vertical, I4C</p>' +
      '</div><div class="actions no-print"><button type="button" class="btn" id="copyBriefBtn">Copy Executive Brief</button>' +
      '<button type="button" class="btn" id="themeBtn">Dark Mode</button>' +
      '<button type="button" class="btn btn-primary" onclick="window.print()">Print / Save PDF</button></div></div>' +
      '<div class="kpi-strip">' +
      '<div class="kpi"><div class="kpi-val">' + platforms.length + '</div><div class="kpi-lbl">Platforms Tracked</div></div>' +
      '<div class="kpi"><div class="kpi-val">' + allTrends.length + '</div><div class="kpi-lbl">Curated India Trends</div></div>' +
      '<div class="kpi"><div class="kpi-val">' + overlaps.length + '</div><div class="kpi-lbl">Cross-Platform Themes</div></div>' +
      '<div class="kpi"><div class="kpi-val">' + highCount + '/' + platforms.length + '</div><div class="kpi-lbl">High-Signal Feeds</div></div>' +
      '</div>' + deltaHtml + '</section>' +
      '<div class="section-title">Top Cross-Platform Mega-Trends</div><section class="mega-grid">' + megaHtml + '</section>' +
      '<section class="analytics-grid"><div class="panel"><h3>Cross-Platform Overlap Matrix</h3>' + matrixHtml + '</div>' +
      '<div class="panel"><h3>Topic Category Mix (Today&#39;s Captured Trends)</h3>' + catSvg + '</div></section>' +
      musicHtml +
      apiHtml +
      '<div class="section-title platforms-break">Platform-by-Platform India Briefings</div>' +
      '<div class="toolbar no-print">' +
      '<div class="toolbar-row"><input type="search" class="search-input" id="searchInput" placeholder="Filter trends, songs, creators, hashtags, or topics..."/>' +
      '<div class="filter-pills" id="confFilters"><span class="filter-lbl">Signal</span>' +
      '<button type="button" class="filter-btn active" data-filter-conf="ALL">All</button>' +
      '<button type="button" class="filter-btn" data-filter-conf="high">High</button>' +
      '<button type="button" class="filter-btn" data-filter-conf="medium">Medium</button>' +
      '<button type="button" class="filter-btn" data-filter-conf="low">Low Proxy</button></div></div>' +
      '<div class="toolbar-row"><div class="filter-pills" id="platFilters"><span class="filter-lbl">Platforms</span>' +
      '<button type="button" class="filter-btn active" data-filter-plat="ALL">All</button>' + platPills + '</div></div>' +
      '<div class="toolbar-row"><div class="filter-pills" id="catFilters"><span class="filter-lbl">Topics</span>' +
      '<button type="button" class="filter-btn active" data-filter-cat="ALL">All Categories</button>' + catPills + '</div></div></div>' +
      '<section class="bento-grid" id="bentoGrid">' + cardsHtml + '</section>' +
      '<footer class="site-footer"><span><strong>Developed and managed by NCEMU vertical, I4C</strong> · India Daily Social Media &amp; Music Trend Intelligence</span>' +
      '<span>Report Date: ' + esc(data.date) + ' (IST / Asia/Kolkata)</span></footer>';

    document.title = 'India Daily Social Media Trend Report — ' + (data.date || '') + ' | NCEMU, I4C';
    if (window.__portalRebind) window.__portalRebind(function() { return currentData; }, presetFilterQuery || '');
  }

  function updateArchiveControls(dateStr) {
    currentDate = dateStr;
    var entry = (manifest.dates || []).filter(function(d) { return d.date === dateStr; })[0];
    var sel = document.getElementById('dateSelect');
    if (sel) sel.value = dateStr;
    Array.prototype.slice.call(document.querySelectorAll('.date-pill')).forEach(function(btn) {
      btn.classList.toggle('active', btn.getAttribute('data-date') === dateStr);
    });
    var pdfLink = document.getElementById('pdfLink');
    var standaloneLink = document.getElementById('standaloneLink');
    if (pdfLink && entry) {
      pdfLink.href = entry.pdf_url;
      pdfLink.style.display = entry.has_pdf ? 'inline-flex' : 'none';
    }
    if (standaloneLink && entry) standaloneLink.href = entry.dashboard_url;
    renderMarkdownTabs(entry);
  }

  function renderMarkdownTabs(entry) {
    var tabsEl = document.getElementById('mdTabs');
    var mdEl = document.getElementById('mdContent');
    if (!tabsEl || !mdEl || !entry) return;
    var files = entry.markdown_files || [];
    tabsEl.innerHTML = files.map(function(f, idx) {
      return '<button type="button" class="filter-btn ' + (idx === 0 ? 'active' : '') + '" data-md="' + esc(f) + '">' + esc(f) + '</button>';
    }).join('');
    Array.prototype.slice.call(tabsEl.querySelectorAll('[data-md]')).forEach(function(btn) {
      btn.addEventListener('click', function() {
        Array.prototype.slice.call(tabsEl.querySelectorAll('[data-md]')).forEach(function(b) { b.classList.remove('active'); });
        btn.classList.add('active');
        loadMarkdown(entry.date, btn.getAttribute('data-md'));
      });
    });
    if (mdDrawerOpen && files.length) loadMarkdown(entry.date, files[0]);
  }

  function loadMarkdown(dateStr, fname) {
    var mdEl = document.getElementById('mdContent');
    if (!mdEl) return;
    if (location.protocol === 'file:') {
      mdEl.innerHTML = '<p>Formatted Markdown preview requires HTTP/Vercel hosting. Local file: <code>' + esc(dateStr + '/' + fname) + '</code></p>';
      return;
    }
    mdEl.innerHTML = '<p>Loading ' + esc(fname) + '...</p>';
    fetch('./' + dateStr + '/' + fname)
      .then(function(r) { return r.ok ? r.text() : Promise.reject(new Error('HTTP ' + r.status)); })
      .then(function(txt) { mdEl.innerHTML = renderSafeMarkdown(txt); })
      .catch(function(err) { mdEl.innerHTML = '<p>Unable to load ' + esc(fname) + ': ' + esc(err.message) + '</p>'; });
  }

  function selectDate(dateStr, pushHistory, presetQuery) {
    if (!dateStr) return;
    var entry = (manifest.dates || []).filter(function(d) { return d.date === dateStr; })[0];
    if (trendsCache[dateStr]) {
      renderDashboard(trendsCache[dateStr], entry, presetQuery);
      updateArchiveControls(dateStr);
      if (pushHistory && location.protocol !== 'file:') {
        history.replaceState(null, '', '?date=' + encodeURIComponent(dateStr));
      }
      return;
    }
    if (location.protocol === 'file:') {
      location.href = './' + dateStr + '/dashboard.html';
      return;
    }
    fetch('./' + dateStr + '/trends.json')
      .then(function(r) { return r.ok ? r.json() : Promise.reject(new Error('HTTP ' + r.status)); })
      .then(function(json) {
        trendsCache[dateStr] = json;
        renderDashboard(json, entry, presetQuery);
        updateArchiveControls(dateStr);
        if (pushHistory) {
          history.replaceState(null, '', '?date=' + encodeURIComponent(dateStr));
        }
      })
      .catch(function() {
        location.href = './' + dateStr + '/dashboard.html';
      });
  }

  function ensureAllDatesLoaded() {
    var entries = manifest.dates || [];
    if (location.protocol === 'file:') {
      return Promise.resolve(Object.keys(trendsCache).map(function(k) { return trendsCache[k]; }));
    }
    return Promise.all(entries.map(function(d) {
      if (trendsCache[d.date]) return Promise.resolve(trendsCache[d.date]);
      return fetch('./' + d.date + '/trends.json')
        .then(function(r) { return r.ok ? r.json() : null; })
        .then(function(json) { if (json) trendsCache[d.date] = json; return json; })
        .catch(function() { return null; });
    }));
  }

  function runArchiveSearch() {
    var input = document.getElementById('archiveSearchInput');
    var out = document.getElementById('archiveResults');
    if (!input || !out) return;
    var q = (input.value || '').trim().toLowerCase();
    if (!q) {
      out.innerHTML = '<div class="arch-hit-sub">Type a topic, song, hashtag, creator, or platform keyword to search across all saved dates.</div>';
      return;
    }
    out.innerHTML = '<div class="arch-hit-sub">Searching saved archive...</div>';
    ensureAllDatesLoaded().then(function(datasets) {
      var hits = [];
      datasets.filter(Boolean).sort(function(a, b) {
        return String(b.date || '').localeCompare(String(a.date || ''));
      }).forEach(function(ds) {
        (ds.platforms || []).forEach(function(p) {
          (p.trends || []).forEach(function(t) {
            var blob = [t.title, t.summary, t.category, p.name, (t.tags || []).join(' ')].join(' ').toLowerCase();
            if (blob.indexOf(q) !== -1) {
              hits.push({ date: ds.date, where: (p.name || p.key) + ' · ' + (t.category || ''), title: t.title, sub: t.summary });
            }
          });
        });
        var mr = ds.music_radar || {};
        (mr.spotify_top_10 || []).concat(mr.instagram_trending_songs || []).forEach(function(s) {
          var blob = [s.title, s.artist, s.note, s.vibe].join(' ').toLowerCase();
          if (blob.indexOf(q) !== -1) {
            hits.push({ date: ds.date, where: 'Music Radar · #' + s.rank, title: s.title + ' — ' + s.artist, sub: s.note || s.vibe || '' });
          }
        });
        var las = ds.live_api_signals || {};
        ((las.google_trends_india && las.google_trends_india.items) || []).forEach(function(g) {
          var blob = [g.query, g.headline, g.news_source].join(' ').toLowerCase();
          if (blob.indexOf(q) !== -1) {
            hits.push({ date: ds.date, where: 'Google Trends RSS · ' + (g.traffic || ''), title: g.query, sub: g.headline || '' });
          }
        });
        ((las.fact_check_radar && las.fact_check_radar.items) || []).forEach(function(f) {
          var blob = [f.source, f.title].join(' ').toLowerCase();
          if (blob.indexOf(q) !== -1) {
            hits.push({ date: ds.date, where: 'Fact-Check RSS · ' + (f.source || ''), title: f.title, sub: f.pub_date || '' });
          }
        });
      });
      if (!hits.length) {
        out.innerHTML = '<div class="arch-hit-sub">No archive matches found for "' + esc(q) + '".</div>';
        return;
      }
      out.innerHTML = hits.slice(0, 40).map(function(h) {
        return '<div class="arch-hit"><div><div class="arch-hit-meta">' + esc(h.date) + ' · ' + esc(h.where) + '</div>' +
          '<div class="arch-hit-title">' + esc(h.title) + '</div><div class="arch-hit-sub">' + esc(h.sub) + '</div></div>' +
          '<button type="button" class="btn arch-jump" data-jump-date="' + esc(h.date) + '">Open ' + esc(h.date) + '</button></div>';
      }).join('');
      Array.prototype.slice.call(out.querySelectorAll('.arch-jump')).forEach(function(btn) {
        btn.addEventListener('click', function() {
          selectDate(btn.getAttribute('data-jump-date'), true, input.value.trim());
        });
      });
    });
  }

  var sel = document.getElementById('dateSelect');
  if (sel) sel.addEventListener('change', function() { selectDate(sel.value, true, ''); });
  Array.prototype.slice.call(document.querySelectorAll('.date-pill')).forEach(function(btn) {
    btn.addEventListener('click', function() { selectDate(btn.getAttribute('data-date'), true, ''); });
  });
  var mdBtn = document.getElementById('mdToggleBtn');
  var mdDrawer = document.getElementById('mdDrawer');
  if (mdBtn && mdDrawer) {
    mdBtn.addEventListener('click', function() {
      mdDrawerOpen = !mdDrawerOpen;
      mdDrawer.classList.toggle('hidden', !mdDrawerOpen);
      var entry = (manifest.dates || []).filter(function(d) { return d.date === currentDate; })[0];
      if (mdDrawerOpen && entry && entry.markdown_files && entry.markdown_files.length) {
        loadMarkdown(currentDate, entry.markdown_files[0]);
      }
    });
  }
  var archToggleBtn = document.getElementById('archSearchToggleBtn');
  var archBox = document.getElementById('archiveSearchBox');
  var archRunBtn = document.getElementById('archSearchRunBtn');
  var archInput = document.getElementById('archiveSearchInput');
  if (archToggleBtn && archBox) {
    archToggleBtn.addEventListener('click', function() {
      archiveSearchOpen = !archiveSearchOpen;
      archBox.classList.toggle('hidden', !archiveSearchOpen);
      if (archiveSearchOpen && archInput) archInput.focus();
    });
  }
  if (archRunBtn) archRunBtn.addEventListener('click', runArchiveSearch);
  if (archInput) {
    archInput.addEventListener('keydown', function(e) {
      if (e.key === 'Enter') runArchiveSearch();
    });
  }

  updateArchiveControls(currentDate);
  var params = new URLSearchParams(location.search);
  var requested = params.get('date');
  if (requested && requested !== currentDate && (manifest.dates || []).some(function(d) { return d.date === requested; })) {
    selectDate(requested, false, '');
  }
})();
"""


def render_portal_html(latest_data: dict[str, Any], manifest: dict[str, Any]) -> str:
    """Build root index.html web portal with Date Archive Switcher, Cross-Date Search, and Markdown viewer."""
    latest_date = latest_data.get("date", manifest.get("latest", ""))
    dates = manifest.get("dates", [])
    latest_entry = next((d for d in dates if d["date"] == latest_date), dates[0] if dates else {})
    body_html, _ = build_core_sections(latest_data, delta=latest_entry.get("delta"))

    recent_pills = "".join(
        f'<button type="button" class="date-pill {"active" if d["date"] == latest_date else ""}" '
        f'data-date="{esc(d["date"])}">{esc(d["date"])}{" (Latest)" if i == 0 else ""}</button>'
        for i, d in enumerate(dates[:7])
    )
    select_opts = "".join(
        f'<option value="{esc(d["date"])}" {"selected" if d["date"] == latest_date else ""}>'
        f'{esc(d["date"])} ({d["platforms_count"]} platforms · {d["trends_count"]} trends)</option>'
        for d in dates
    )

    bootstrap_json = json.dumps(
        {
            "manifest": manifest,
            "latestData": latest_data,
            "platformMeta": PLATFORM_META,
            "categoryColors": CATEGORY_COLORS,
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")

    pdf_href = esc(latest_entry.get("pdf_url", f"{latest_date}/daily-report.pdf"))
    standalone_href = esc(latest_entry.get("dashboard_url", f"{latest_date}/dashboard.html"))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>India Daily Social Media Trend Report — {esc(latest_date)} | NCEMU, I4C</title>
<style>{SHARED_CSS}</style>
</head>
<body>
<div class="page">
  <nav class="archive-bar no-print" aria-label="Archive Navigation">
    <div class="archive-left">
      <span class="archive-lbl">Saved Archive ({len(dates)} Days)</span>
      <div class="date-pills">{recent_pills}</div>
      <select id="dateSelect" class="date-select" aria-label="Select archived date">{select_opts}</select>
    </div>
    <div class="archive-actions">
      <button type="button" class="btn" id="archSearchToggleBtn">Search All Dates</button>
      <button type="button" class="btn" id="mdToggleBtn">Markdown Briefs</button>
      <a class="btn" id="standaloneLink" href="{standalone_href}">Standalone View</a>
      <a class="btn btn-primary" id="pdfLink" href="{pdf_href}" target="_blank" rel="noopener noreferrer">Download A4 PDF</a>
    </div>
  </nav>

  <section class="archive-search-box hidden no-print" id="archiveSearchBox">
    <div class="archive-search-row">
      <input type="search" class="search-input" id="archiveSearchInput" placeholder="Search across all archived dates (e.g. Bairan, CLAT, Nipah, IPL, Spotify, RBI)..."/>
      <button type="button" class="btn btn-primary" id="archSearchRunBtn">Search Archive</button>
    </div>
    <div class="archive-results" id="archiveResults">
      <div class="arch-hit-sub">Type a keyword above and press Enter to search every saved date in the NCEMU / I4C archive.</div>
    </div>
  </section>

  <section class="md-drawer hidden no-print" id="mdDrawer">
    <div class="md-tabs" id="mdTabs"></div>
    <div class="md-rendered" id="mdContent"><p>Select a Markdown report above to inspect it.</p></div>
  </section>

  <main id="reportMount">
    {body_html}
  </main>
</div>
<script id="portal-bootstrap" type="application/json">{bootstrap_json}</script>
<script>
(function() {{
{FILTER_AND_THEME_JS}
  var initialBoot = JSON.parse(document.getElementById('portal-bootstrap').textContent);
  window.__portalRebind = function(getDataFn, presetQuery) {{
    bindThemeButton();
    bindCopyBrief(getDataFn);
    bindFilters(presetQuery || '');
  }};
  window.__portalRebind(function() {{ return initialBoot.latestData; }}, '');
}})();
{PORTAL_SCRIPT}
</script>
</body>
</html>
"""


def find_edge() -> Path | None:
    """Locate Microsoft Edge executable on Windows."""
    for candidate in EDGE_CANDIDATES:
        if candidate.exists():
            return candidate
    return None


def export_pdf(html_path: Path, pdf_path: Path) -> bool:
    """Export dashboard.html to daily-report.pdf using headless Microsoft Edge."""
    edge = find_edge()
    if edge is None:
        print("Warning: Microsoft Edge not found; skipping PDF export.", file=sys.stderr)
        return False
    cmd = [
        str(edge),
        "--headless",
        "--disable-gpu",
        "--no-pdf-header-footer",
        f"--print-to-pdf={pdf_path.resolve()}",
        html_path.resolve().as_uri(),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
    if result.returncode != 0 or not pdf_path.exists():
        print(f"PDF export failed: {result.stderr}", file=sys.stderr)
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Render India social media trend HTML dashboard, PDF, and NCEMU/I4C archive web portal."
    )
    parser.add_argument("input_path", help="Path to trends.json or a dated report folder containing trends.json")
    parser.add_argument("--no-pdf", action="store_true", help="Generate HTML/portal only without exporting PDF")
    args = parser.parse_args()

    target = Path(args.input_path).resolve()
    json_path = target / "trends.json" if target.is_dir() else target
    if not json_path.exists():
        print(f"Error: Input file not found: {json_path}", file=sys.stderr)
        return 1

    data = json.loads(json_path.read_text(encoding="utf-8"))
    out_dir = json_path.parent
    root_dir = out_dir.parent
    html_path = out_dir / "dashboard.html"
    pdf_path = out_dir / "daily-report.pdf"

    prev_data = load_previous_day_data(root_dir, out_dir.name) if DATE_DIR_RE.match(out_dir.name) else None
    delta = compute_day_delta(data, prev_data)

    html_path.write_text(render_html(data, delta=delta), encoding="utf-8")
    print(f"Wrote {html_path}")
    if not args.no_pdf:
        if export_pdf(html_path, pdf_path):
            print(f"Wrote {pdf_path}")
        else:
            return 2

    if DATE_DIR_RE.match(out_dir.name):
        manifest = collect_archive_manifest(root_dir)
        manifest_path = root_dir / "dates.json"
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Wrote {manifest_path}")

        latest_date = manifest.get("latest") or out_dir.name
        latest_json_path = root_dir / latest_date / "trends.json"
        latest_data = (
            json.loads(latest_json_path.read_text(encoding="utf-8"))
            if latest_json_path.exists()
            else data
        )
        portal_path = root_dir / "index.html"
        portal_path.write_text(render_portal_html(latest_data, manifest), encoding="utf-8")
        print(f"Wrote {portal_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
