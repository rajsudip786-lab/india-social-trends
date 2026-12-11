"""Generate editorial intelligence HTML dashboard, A4 PDF, and NCEMU/I4C archive web portal from daily India trend JSON."""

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
    Path(r"C:\Program Files (x86)\Microsoft Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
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
    "x": {"name": "X (Twitter)", "short": "X", "color": "#0F172A", "soft": "#EFECE5"},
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
    "Music & Audio": "#15803D",
    "Sports": "#16A34A",
    "Policy & Civic": "#C2410C",
    "Markets & Business": "#0F766E",
    "Lifestyle & Culture": "#7E22CE",
    "Education & Exams": "#0369A1",
    "Workplace & Careers": "#0A66C2",
}

FACTCHECK_COLORS: dict[str, str] = {
    "alt news": "#B91C1C",
    "factly": "#B45309",
    "vishvas news": "#6D28D9",
}

PORTAL_URL = "https://india-social-trends.vercel.app"
GITHUB_REPO_URL = "https://github.com/rajsudip786-lab/india-social-trends"
CONTACT_EMAIL = ""  # Optional: set official NCEMU / I4C email address to enable direct mailto links

SITE_PAGES: tuple[tuple[str, str, str], ...] = (
    ("home", "Home", "index.html"),
    ("archive", "Archive", "archive.html"),
    ("methodology", "Methodology", "methodology.html"),
    ("about", "About", "about.html"),
    ("contact", "Contact Us", "contact.html"),
)

GOOGLE_FONTS_LINK = (
    '<link rel="preconnect" href="https://fonts.googleapis.com"/>'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin/>'
    '<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800'
    '&family=JetBrains+Mono:wght@500;600;700'
    '&family=Newsreader:ital,opsz,wght@0,6..72,500;0,6..72,600;0,6..72,700;1,6..72,500&display=swap" '
    'rel="stylesheet"/>'
)


def esc(value: Any) -> str:
    """Escape arbitrary values safely for HTML text and attributes."""
    return html.escape("" if value is None else str(value), quote=True)


def safe_url(url: str) -> str:
    """Allow only http(s) URLs in href attributes."""
    cleaned = (url or "").strip()
    if cleaned.startswith(("https://", "http://")):
        return esc(cleaned)
    return "#"


def normalize_song_key(title: str) -> str:
    """Normalize a song title to detect Spotify <-> Instagram Reels overlaps."""
    base = re.sub(r"\s*[\(\|].*$", "", str(title or "")).strip()
    cleaned = re.sub(r"[^a-z0-9]+", "", base.lower())
    return cleaned if len(cleaned) >= 3 else ""


def traffic_pct(traffic: str) -> int:
    """Map Google Trends RSS traffic strings (e.g. '2000+') to bar width percentage."""
    m = re.search(r"(\d+)", str(traffic or ""))
    if not m:
        return 30
    val = int(m.group(1))
    if val >= 2000:
        return 100
    if val >= 1000:
        return 74
    if val >= 500:
        return 52
    if val >= 200:
        return 32
    return 24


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


def load_archive_history(root_dir: Path, up_to_date: str | None = None) -> list[dict[str, Any]]:
    """Load chronological trend-volume history across archived folders for momentum sparkbars."""
    if not root_dir.exists():
        return []
    rows: list[dict[str, Any]] = []
    for child in sorted(root_dir.iterdir(), key=lambda p: p.name):
        if not child.is_dir() or not DATE_DIR_RE.match(child.name):
            continue
        if up_to_date and DATE_DIR_RE.match(up_to_date) and child.name > up_to_date:
            continue
        tf = child / "trends.json"
        if not tf.exists():
            continue
        try:
            payload = json.loads(tf.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        plats = payload.get("platforms", [])
        trends_n = sum(len(p.get("trends", [])) for p in plats)
        rows.append({
            "date": child.name,
            "platforms_count": len(plats),
            "trends_count": trends_n,
        })
    return rows[-10:]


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
    """Build an interactive inline SVG horizontal bar chart from real trend category counts."""
    if not category_counts:
        return "<p class='muted'>No category data available.</p>"
    max_count = max(c for _, c in category_counts) or 1
    row_h = 25
    height = len(category_counts) * row_h + 6
    rows_svg: list[str] = []
    for idx, (cat, count) in enumerate(category_counts):
        y = idx * row_h + 4
        bar_w = max(16, int((count / max_count) * 155))
        color = CATEGORY_COLORS.get(cat, "#475569")
        rows_svg.append(
            f'<g class="cat-svg-row" data-filter-cat-svg="{esc(cat)}" tabindex="0" role="button" '
            f'aria-label="Filter by {esc(cat)} ({count} trends)">'
            f'<text x="0" y="{y + 13}" class="svg-label">{esc(cat)}</text>'
            f'<rect x="148" y="{y + 2}" width="155" height="13" rx="4" class="svg-track"/>'
            f'<rect x="148" y="{y + 2}" width="{bar_w}" height="13" rx="4" fill="{esc(color)}"/>'
            f'<text x="313" y="{y + 13}" class="svg-count">{count}</text>'
            f'</g>'
        )
    return (
        f'<svg viewBox="0 0 340 {height}" width="100%" class="cat-svg" '
        f'role="img" aria-label="Trend counts by topic category">{"".join(rows_svg)}</svg>'
    )


def build_confidence_gauge(platforms: list[dict[str, Any]]) -> str:
    """Render stacked signal-confidence breakdown bar across all tracked platforms."""
    total = len(platforms) or 1
    high_n = sum(1 for p in platforms if str(p.get("confidence", "")).lower().startswith("high"))
    med_n = sum(1 for p in platforms if str(p.get("confidence", "")).lower().startswith("med"))
    low_n = max(0, len(platforms) - high_n - med_n)
    hp = round((high_n / total) * 100, 1)
    mp = round((med_n / total) * 100, 1)
    lp = max(0.0, round(100.0 - hp - mp, 1))
    return (
        '<div class="conf-gauge-wrap">'
        '  <div class="conf-gauge-head">'
        '    <span class="conf-gauge-title">Signal Confidence Mix</span>'
        f'    <span class="conf-gauge-legend">'
        f'      <span><i style="background:#16A34A"></i>High <strong>{high_n}</strong></span>'
        f'      <span><i style="background:#D97706"></i>Medium <strong>{med_n}</strong></span>'
        f'      <span><i style="background:#64748B"></i>Proxy <strong>{low_n}</strong></span>'
        '    </span>'
        '  </div>'
        '  <div class="conf-meter-bar" role="img" aria-label="Platform signal confidence ratio">'
        f'    <span style="width:{hp}%;background:#16A34A" title="High Signal: {high_n}"></span>'
        f'    <span style="width:{mp}%;background:#D97706" title="Medium Signal: {med_n}"></span>'
        f'    <span style="width:{lp}%;background:#64748B" title="Low Proxy: {low_n}"></span>'
        '  </div>'
        '</div>'
    )


def build_momentum_svg(history: list[dict[str, Any]], current_date: str) -> str:
    """Build compact inline SVG bar sparkline showing multi-day trend volume from archived dates."""
    if not history:
        return ""
    max_t = max((h.get("trends_count", 0) for h in history), default=1) or 1
    bar_w = 22
    gap = 8
    w = len(history) * (bar_w + gap) + 8
    h = 54
    bars: list[str] = []
    for idx, item in enumerate(history):
        cnt = item.get("trends_count", 0)
        bh = max(6, int((cnt / max_t) * 22))
        x = idx * (bar_w + gap) + 4
        y = 35 - bh
        is_curr = item.get("date") == current_date
        fill = "var(--accent)" if is_curr else "var(--border-strong)"
        short_dt = str(item.get("date", ""))[5:]
        bars.append(
            f'<g>'
            f'  <title>{esc(item.get("date", ""))}: {cnt} trends across {item.get("platforms_count", 0)} platforms</title>'
            f'  <rect x="{x}" y="{y}" width="{bar_w}" height="{bh}" rx="3" fill="{fill}"/>'
            f'  <text x="{x + bar_w / 2}" y="48" text-anchor="middle" class="spark-lbl {"curr" if is_curr else ""}">{esc(short_dt)}</text>'
            f'  <text x="{x + bar_w / 2}" y="{y - 3}" text-anchor="middle" class="spark-val">{cnt}</text>'
            f'</g>'
        )
    return (
        '<div class="momentum-box">'
        '  <div class="momentum-lbl">Archive Trend Volume</div>'
        f'  <svg viewBox="0 0 {w} {h}" height="48" class="spark-svg" role="img" aria-label="Multi-day trend volume">{"".join(bars)}</svg>'
        '</div>'
    )


def build_overlap_matrix(overlap_topics: list[dict[str, Any]], platform_keys: list[str]) -> str:
    """Render clickable Cross-Platform Overlap Matrix table."""
    if not overlap_topics:
        return "<p class='muted'>No cross-platform overlaps recorded today.</p>"
    headers = "".join(
        f'<th title="{esc(PLATFORM_META[k]["name"])}">{esc(PLATFORM_META[k]["short"])}</th>'
        for k in platform_keys
    )
    rows: list[str] = []
    for item in overlap_topics:
        plats = [pk for pk in item.get("platforms", []) if pk in PLATFORM_META]
        present = set(plats)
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
        plats_csv = ",".join(plats)
        rows.append(
            f'<tr class="overlap-row" data-overlap-plats="{esc(plats_csv)}" data-overlap-topic="{esc(item.get("topic", ""))}" '
            f'title="Click to filter platforms for this theme">'
            f'<td class="topic-cell">{esc(item.get("topic", ""))}</td>{"".join(cells)}</tr>'
        )
    return (
        '<table class="matrix-table"><thead><tr><th>Cross-Platform Theme <span class="th-hint">(click row to filter)</span></th>'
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


def compute_audio_crossover(
    sp_tracks: list[dict[str, Any]],
    ig_tracks: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], set[str]]:
    """Find tracks charting simultaneously on Spotify India and Instagram Reels India."""
    ig_map: dict[str, dict[str, Any]] = {}
    for idx, t in enumerate(ig_tracks, start=1):
        key = normalize_song_key(t.get("title", ""))
        if key and key not in ig_map:
            ig_map[key] = {"rank": t.get("rank", idx), "title": t.get("title", ""), "artist": t.get("artist", "")}

    overlaps: list[dict[str, Any]] = []
    overlap_keys: set[str] = set()
    for idx, t in enumerate(sp_tracks, start=1):
        key = normalize_song_key(t.get("title", ""))
        if key and key in ig_map and key not in overlap_keys:
            overlap_keys.add(key)
            overlaps.append({
                "key": key,
                "title": re.sub(r"\s*[\(\|].*$", "", str(t.get("title", ""))).strip(),
                "artist": t.get("artist", ""),
                "sp_rank": t.get("rank", idx),
                "ig_rank": ig_map[key]["rank"],
            })
    return overlaps, overlap_keys


def render_music_list(
    title: str,
    badge_text: str,
    platform_key: str,
    tracks: list[dict[str, Any]],
    source_obj: dict[str, Any] | None,
    overlap_keys: set[str] | None = None,
) -> str:
    """Render one Top-10 music chart panel (Spotify India or Instagram Reels)."""
    meta = PLATFORM_META[platform_key]
    overlaps = overlap_keys or set()
    rows: list[str] = []
    for idx, track in enumerate(tracks[:10], start=1):
        rank = track.get("rank", idx)
        song = track.get("title", "")
        artist = track.get("artist", "")
        note = track.get("note") or track.get("vibe") or ""
        url = track.get("url", "")
        move_html = parse_move_badge(track)
        is_both = normalize_song_key(song) in overlaps
        both_pill = '<span class="both-pill" title="Charting on both Spotify & Instagram Reels">SP↔IG</span>' if is_both else ""
        link_html = (
            f'<a class="src-chip" href="{safe_url(url)}" target="_blank" rel="noopener noreferrer">Chart ↗</a>'
            if url
            else ""
        )
        note_div = f'<div class="track-note">{esc(note)}</div>' if note else ""
        rows.append(
            f'<li class="track-row {"is-crossover" if is_both else ""}">'
            f'  <span class="track-rank">#{esc(rank)}</span>'
            f'  {move_html}'
            f'  <div class="track-main">'
            f'    <div class="track-title-line">'
            f'      <span class="track-name">{esc(song)}</span>'
            f'      <span class="track-artist">— {esc(artist)}</span>'
            f'      {both_pill}'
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


def render_music_radar(music_radar: dict[str, Any] | None) -> str:
    """Render the dedicated India Music & Reels Audio Radar desk with Spotify <-> IG Crossover."""
    if not music_radar:
        return ""
    sp_tracks = music_radar.get("spotify_top_10", [])
    ig_tracks = music_radar.get("instagram_trending_songs", [])
    if not sp_tracks and not ig_tracks:
        return ""

    overlaps, overlap_keys = compute_audio_crossover(sp_tracks, ig_tracks)
    crossover_html = ""
    if overlaps:
        pills = "".join(
            f'<div class="cross-chip">'
            f'  <span class="cross-song">{esc(o["title"])}</span>'
            f'  <span class="cross-ranks">'
            f'    <b class="sp-tag">SP #{esc(o["sp_rank"])}</b>'
            f'    <span class="cross-arrow">↔</span>'
            f'    <b class="ig-tag">IG #{esc(o["ig_rank"])}</b>'
            f'  </span>'
            f'</div>'
            for o in overlaps
        )
        crossover_html = (
            '<div class="crossover-panel">'
            '  <div class="crossover-head">'
            '    <span class="crossover-kicker">Audio Crossover</span>'
            f'    <span class="crossover-sub">{len(overlaps)} tracks charting simultaneously on Spotify India &amp; Instagram Reels</span>'
            '  </div>'
            f'  <div class="crossover-list">{pills}</div>'
            '</div>'
        )

    chart_date = music_radar.get("spotify_chart_date", "")
    sp_badge = f"Daily Chart {chart_date}" if chart_date else "India Top 10"
    sp_card = render_music_list(
        "Spotify India — Top 10 Songs",
        sp_badge,
        "spotify",
        sp_tracks,
        music_radar.get("spotify_source"),
        overlap_keys=overlap_keys,
    )
    ig_card = render_music_list(
        "Instagram India — Trending Reels Songs",
        "Reels Audio Radar",
        "instagram",
        ig_tracks,
        music_radar.get("instagram_source"),
        overlap_keys=overlap_keys,
    )
    return (
        '<div class="desk-section" data-desk-group="music">'
        '  <div class="section-title music-break">India Music &amp; Reels Audio Radar</div>'
        f'  {crossover_html}'
        f'  <section class="music-grid">{sp_card}{ig_card}</section>'
        '</div>'
    )


def render_live_api_signals(api_signals: dict[str, Any] | None) -> str:
    """Render dedicated Live Search Spikes & Fact-Check Verification Desk (distinct from Music cards)."""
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
        traffic = str(item.get("traffic", "Hot"))
        pct = traffic_pct(traffic)
        src_span = (
            f' <span class="spike-src">· {esc(item.get("news_source", ""))}</span>'
            if item.get("news_source")
            else ""
        )
        head_div = (
            f'<div class="spike-headline">{esc(item.get("headline", ""))}</div>'
            if item.get("headline")
            else ""
        )
        link_chip = api_link_chip(item.get("url", ""), "News")
        gt_row_list.append(
            f'<li class="gt-spike-row">'
            f'  <div class="gt-spike-top">'
            f'    <span class="spike-rank">0{idx}</span>'
            f'    <div class="spike-title-wrap"><span class="spike-query">{esc(item.get("query", ""))}</span>{src_span}</div>'
            f'    <span class="traffic-badge">{esc(traffic)}</span>'
            f'    {link_chip}'
            f'  </div>'
            f'  <div class="spike-bar-track"><div class="spike-bar-fill" style="width:{pct}%"></div></div>'
            f'  {head_div}'
            f'</li>'
        )
    gt_rows = "".join(gt_row_list) or '<li class="track-empty">No Google Trends RSS items recorded.</li>'

    fc_row_list: list[str] = []
    for item in fc_items[:8]:
        src_name = str(item.get("source", "FactCheck"))
        src_col = FACTCHECK_COLORS.get(src_name.lower(), "#B45309")
        pub_div = (
            f'<div class="fc-date">{esc(item.get("pub_date", ""))}</div>'
            if item.get("pub_date")
            else ""
        )
        link_chip = api_link_chip(item.get("url", ""), "Verify")
        fc_row_list.append(
            f'<li class="fc-card" style="--fc-col:{esc(src_col)}">'
            f'  <div class="fc-card-top">'
            f'    <span class="fc-outlet">{esc(src_name)}</span>'
            f'    {pub_div}'
            f'    {link_chip}'
            f'  </div>'
            f'  <div class="fc-title">{esc(item.get("title", ""))}</div>'
            f'</li>'
        )
    fc_rows = "".join(fc_row_list) or '<li class="track-empty">No fact-check RSS items recorded.</li>'

    gt_url = (api_signals.get("google_trends_india") or {}).get("source_url", "https://trends.google.com/trending/rss?geo=IN")
    gt_card = (
        '<article class="signal-panel signal-gt">'
        '  <header class="plat-header">'
        '    <div class="plat-id"><span class="api-dot" style="background:#0284C7"></span><h3>Google Trends India — Search Spikes</h3></div>'
        '    <div class="music-head-right"><span class="signal-badge gt-badge">Live RSS · geo=IN</span>'
        f'      <a class="src-chip" href="{safe_url(gt_url)}" target="_blank" rel="noopener noreferrer">RSS ↗</a></div>'
        '  </header>'
        f'  <ol class="spike-list">{gt_rows}</ol>'
        '</article>'
    )
    fc_card = (
        '<article class="signal-panel signal-fc">'
        '  <header class="plat-header">'
        '    <div class="plat-id"><span class="api-dot" style="background:#B91C1C"></span><h3>Indian Fact-Check Verification Desk</h3></div>'
        '    <div class="music-head-right"><span class="signal-badge fc-badge">Alt News · Factly · Vishvas</span></div>'
        '  </header>'
        f'  <ul class="fc-list">{fc_rows}</ul>'
        '</article>'
    )

    yt_card = ""
    if yt_items:
        yt_row_list: list[str] = []
        for idx, item in enumerate(yt_items[:8], start=1):
            views_div = (
                f'<div class="spike-headline">Views: {esc(item.get("views", ""))}</div>'
                if item.get("views")
                else ""
            )
            link_chip = api_link_chip(item.get("url", ""), "Watch")
            yt_row_list.append(
                f'<li class="gt-spike-row">'
                f'  <div class="gt-spike-top">'
                f'    <span class="spike-rank">#{esc(item.get("rank", idx))}</span>'
                f'    <div class="spike-title-wrap"><span class="spike-query">{esc(item.get("title", ""))}</span>'
                f'      <span class="spike-src"> — {esc(item.get("channel", ""))}</span></div>'
                f'    {link_chip}'
                f'  </div>'
                f'  {views_div}'
                f'</li>'
            )
        yt_rows = "".join(yt_row_list)
        yt_card = (
            '<article class="signal-panel api-yt-wide">'
            '  <header class="plat-header">'
            '    <div class="plat-id"><span class="api-dot" style="background:#DC2626"></span><h3>YouTube Data API v3 — India Most Popular</h3></div>'
            '    <div class="music-head-right"><span class="signal-badge">Official API · IN</span></div>'
            '  </header>'
            f'  <ol class="spike-list">{yt_rows}</ol>'
            '</article>'
        )

    return (
        '<div class="desk-section" data-desk-group="signals">'
        '  <div class="section-title api-break">Live Search Spikes &amp; Fact-Check Desk</div>'
        f'  <section class="signals-grid">{gt_card}{fc_card}{yt_card}</section>'
        '</div>'
    )


def render_delta_strip(delta: dict[str, Any] | None, history_svg: str = "") -> str:
    """Render factual day-over-day comparison bar and archive momentum sparkbars."""
    if not delta and not history_svg:
        return ""
    bits: list[str] = []
    if delta:
        bits.append(f'<span>Vs. <strong>{esc(delta["prev_date"])}</strong></span>')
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
            kw_chips = "".join(
                f'<button type="button" class="kw-jump" data-jump-kw="{esc(kw)}" title="Filter platforms by {esc(kw)}">{esc(kw)}</button>'
                for kw in shared
            )
            bits.append(f'<span class="kw-group">Continuing: {kw_chips}</span>')

    left_html = f'<div class="delta-bits">{"".join(bits)}</div>' if bits else '<div class="delta-bits"><span>First archived briefing day</span></div>'
    return f'<div class="delta-strip">{left_html}{history_svg}</div>'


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
    """Render one broadsheet Mega-Trend card (idx==1 renders as Lead Story hero)."""
    plats_html = "".join(
        f'<button type="button" class="mini-plat" data-jump-plat="{esc(pk)}" '
        f'style="background:{esc(PLATFORM_META[pk]["color"])}" title="Jump to {esc(PLATFORM_META[pk]["name"])}">'
        f'{esc(PLATFORM_META[pk]["short"])}</button>'
        for pk in item.get("platforms", [])
        if pk in PLATFORM_META
    )
    srcs_html = "".join(
        f'<a class="src-chip" href="{safe_url(s.get("url", ""))}" target="_blank" rel="noopener noreferrer">'
        f'{esc(s.get("label", "Source"))} ↗</a>'
        for s in item.get("sources", [])
    )
    is_lead = idx == 1
    eyebrow = "LEAD DISPATCH · 01" if is_lead else f"DISPATCH · 0{idx}"
    cls = "mega-card mega-lead" if is_lead else "mega-card"
    return (
        f'<article class="{cls}">'
        f'  <div class="mega-top"><span class="mega-idx">{eyebrow}</span>'
        f'    <div class="mega-plats">{plats_html}</div>'
        f'  </div>'
        f'  <h4>{esc(item.get("title", ""))}</h4>'
        f'  <p>{esc(item.get("summary", ""))}</p>'
        f'  <div class="mega-srcs">{srcs_html}</div>'
        f'</article>'
    )


SHARED_CSS = """
  :root {
    --font-serif: "Newsreader", Georgia, "Times New Roman", serif;
    --font-sans: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    --font-mono: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;

    --bg: #F5F2EB;
    --surface: #FFFEFA;
    --surface-alt: #F1ECE1;
    --ink: #111827;
    --ink-muted: #3F4756;
    --ink-faint: #6B7280;
    --border: #DDD6C8;
    --border-strong: #C4BBA8;
    --accent: #1D4ED8;
    --accent-warm: #B45309;
    --shadow: 0 1px 2px rgba(17, 24, 39, .05), 0 8px 22px rgba(17, 24, 39, .04);
  }
  [data-theme="dark"] {
    --bg: #090E1A;
    --surface: #111827;
    --surface-alt: #182234;
    --ink: #F3F4F6;
    --ink-muted: #CBD5E1;
    --ink-faint: #94A3B8;
    --border: #263248;
    --border-strong: #374763;
    --accent: #60A5FA;
    --accent-warm: #F59E0B;
    --shadow: 0 4px 20px rgba(0, 0, 0, .4);
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    background: var(--bg);
    color: var(--ink);
    font-family: var(--font-sans);
    line-height: 1.5;
    -webkit-font-smoothing: antialiased;
  }
  .page { max-width: 1200px; margin: 0 auto; padding: 20px 22px 42px; }

  .archive-bar {
    background: var(--surface); border: 1px solid var(--border); border-radius: 10px;
    padding: 9px 14px; margin-bottom: 12px; box-shadow: var(--shadow);
    display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
  }
  .archive-left { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .archive-lbl {
    font-family: var(--font-mono); font-size: 10.5px; font-weight: 700;
    text-transform: uppercase; letter-spacing: .06em; color: var(--ink-faint);
  }
  .date-pills { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
  .date-pill {
    font-family: var(--font-mono); font-variant-numeric: tabular-nums;
    border: 1px solid var(--border); background: var(--surface-alt); color: var(--ink-muted);
    padding: 4px 10px; border-radius: 999px; font-size: 11px; font-weight: 600; cursor: pointer; text-decoration: none;
  }
  .date-pill.active { background: var(--ink); color: var(--surface); border-color: var(--ink); }
  .date-select {
    border: 1px solid var(--border); background: var(--surface-alt); color: var(--ink);
    border-radius: 8px; padding: 5px 9px; font-size: 12px; font-weight: 600;
  }
  .archive-actions { display: flex; gap: 7px; align-items: center; flex-wrap: wrap; }

  .archive-search-box {
    background: var(--surface); border: 1px solid var(--border); border-radius: 10px;
    padding: 12px 14px; margin-bottom: 14px; box-shadow: var(--shadow);
  }
  .archive-search-box.hidden { display: none; }
  .archive-search-row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  .archive-results { margin-top: 10px; display: flex; flex-direction: column; gap: 8px; max-height: 360px; overflow: auto; }
  .arch-hit {
    background: var(--surface-alt); border: 1px solid var(--border); border-radius: 8px;
    padding: 8px 10px; display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap;
  }
  .arch-hit-meta { font-family: var(--font-mono); font-size: 10.5px; font-weight: 700; color: var(--accent); margin-bottom: 2px; }
  .arch-hit-title { font-size: 13px; font-weight: 700; color: var(--ink); }
  .arch-hit-sub { font-size: 11.5px; color: var(--ink-muted); }

  /* Broadsheet Masthead */
  .masthead {
    background: var(--surface);
    border: 1px solid var(--border);
    border-top: 4px solid var(--ink);
    box-shadow: var(--shadow);
    border-radius: 10px;
    padding: 20px 24px 16px;
    margin-bottom: 12px;
  }
  .mast-row { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; }
  .kicker-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 6px; }
  .kicker {
    font-family: var(--font-mono); font-size: 10.5px; font-weight: 700; letter-spacing: .1em;
    text-transform: uppercase; color: var(--accent-warm);
  }
  .org-badge {
    font-family: var(--font-mono); font-size: 10px; font-weight: 700; letter-spacing: .05em; text-transform: uppercase;
    padding: 2px 9px; border-radius: 999px; display: inline-flex; align-items: center; gap: 6px;
    background: #EFF6FF; color: #1E3A8A; border: 1px solid #BFDBFE;
  }
  .org-pulse {
    width: 6px; height: 6px; border-radius: 999px; background: #16A34A;
    box-shadow: 0 0 0 3px rgba(22, 163, 74, .2);
  }
  [data-theme="dark"] .org-badge { background: #1E293B; color: #93C5FD; border-color: #334155; }
  h1 {
    margin: 0; font-family: var(--font-serif); font-size: 31px; font-weight: 700;
    letter-spacing: -.02em; line-height: 1.12;
  }
  .subline { margin: 7px 0 0; font-size: 13px; color: var(--ink-muted); }
  .actions { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  .btn {
    border: 1px solid var(--border-strong); background: var(--surface-alt); color: var(--ink);
    padding: 7px 12px; border-radius: 7px; font-size: 12px; font-weight: 600; cursor: pointer;
    text-decoration: none; display: inline-flex; align-items: center; gap: 5px;
    transition: border-color .15s ease, background .15s ease;
  }
  .btn:hover { border-color: var(--accent); }
  .btn-primary { background: var(--ink); color: var(--surface); border-color: var(--ink); }

  .kpi-row {
    display: grid; grid-template-columns: 1.8fr 1.1fr; gap: 12px; margin-top: 16px;
    padding-top: 14px; border-top: 1px solid var(--border); align-items: stretch;
  }
  .kpi-strip { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; }
  .kpi {
    background: var(--surface-alt); border: 1px solid var(--border); border-radius: 8px;
    padding: 9px 11px; display: flex; flex-direction: column; justify-content: center;
  }
  .kpi-val {
    font-family: var(--font-mono); font-variant-numeric: tabular-nums;
    font-size: 21px; font-weight: 700; letter-spacing: -.02em; line-height: 1.1;
  }
  .kpi-lbl {
    font-size: 10px; color: var(--ink-faint); margin-top: 4px; font-weight: 700;
    text-transform: uppercase; letter-spacing: .05em;
  }

  .conf-gauge-wrap {
    background: var(--surface-alt); border: 1px solid var(--border); border-radius: 8px;
    padding: 10px 12px; display: flex; flex-direction: column; justify-content: space-between; gap: 8px;
  }
  .conf-gauge-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }
  .conf-gauge-title {
    font-size: 10.5px; font-weight: 800; text-transform: uppercase; letter-spacing: .05em; color: var(--ink-muted);
  }
  .conf-gauge-legend { display: flex; gap: 9px; font-size: 11px; color: var(--ink-muted); align-items: center; }
  .conf-gauge-legend i { display: inline-block; width: 7px; height: 7px; border-radius: 2px; margin-right: 4px; }
  .conf-gauge-legend strong { font-family: var(--font-mono); color: var(--ink); }
  .conf-meter-bar {
    height: 10px; border-radius: 999px; overflow: hidden; display: flex; gap: 2px;
    background: var(--surface); border: 1px solid var(--border); padding: 1px;
  }
  .conf-meter-bar span { height: 100%; border-radius: 999px; display: block; }

  .delta-strip {
    margin-top: 11px; padding: 9px 12px; border-radius: 8px; background: var(--surface-alt);
    border: 1px solid var(--border); font-size: 12px; color: var(--ink-muted);
    display: flex; align-items: center; justify-content: space-between; gap: 14px; flex-wrap: wrap;
  }
  .delta-bits { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; flex: 1; }
  .delta-pill {
    font-family: var(--font-mono); font-size: 10.5px; font-weight: 700; padding: 2px 8px; border-radius: 999px;
    background: var(--surface); border: 1px solid var(--border); color: var(--ink);
  }
  .delta-up { color: #15803D; border-color: #BBF7D0; background: #F0FDF4; }
  .delta-dn { color: #B91C1C; border-color: #FECACA; background: #FEF2F2; }
  .kw-group { display: inline-flex; align-items: center; gap: 5px; flex-wrap: wrap; }
  .kw-jump {
    border: 1px solid var(--border-strong); background: var(--surface); color: var(--accent);
    border-radius: 6px; padding: 1.5px 7px; font-size: 11px; font-weight: 600; cursor: pointer;
  }
  .kw-jump:hover { border-color: var(--accent); background: var(--surface-alt); }
  .momentum-box { display: flex; align-items: center; gap: 10px; }
  .momentum-lbl {
    font-family: var(--font-mono); font-size: 9.5px; font-weight: 700; text-transform: uppercase;
    letter-spacing: .05em; color: var(--ink-faint); max-width: 68px; line-height: 1.2; text-align: right;
  }
  .spark-svg { overflow: visible; }
  .spark-lbl { font-family: var(--font-mono); font-size: 8px; fill: var(--ink-faint); }
  .spark-lbl.curr { fill: var(--accent); font-weight: 700; }
  .spark-val { font-family: var(--font-mono); font-size: 8px; fill: var(--ink-muted); font-weight: 700; }

  /* Sticky Editorial Desk Rail */
  .desk-rail {
    position: sticky; top: 8px; z-index: 40;
    background: color-mix(in srgb, var(--surface) 92%, transparent);
    backdrop-filter: blur(8px);
    border: 1px solid var(--border-strong); border-radius: 10px;
    padding: 7px 12px; margin-bottom: 16px; box-shadow: var(--shadow);
    display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
  }
  .desk-tabs { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
  .desk-tab {
    border: 1px solid transparent; background: transparent; color: var(--ink-muted);
    padding: 5px 11px; border-radius: 7px; font-size: 12px; font-weight: 700; cursor: pointer;
  }
  .desk-tab:hover { background: var(--surface-alt); color: var(--ink); }
  .desk-tab.active { background: var(--ink); color: var(--surface); }
  .desk-status {
    font-family: var(--font-mono); font-size: 11px; color: var(--ink-faint);
    display: flex; align-items: center; gap: 8px;
  }
  .desk-section.desk-hidden { display: none; }

  .section-title {
    font-family: var(--font-serif); font-size: 18px; font-weight: 700; letter-spacing: -.01em;
    color: var(--ink); margin: 20px 0 11px; display: flex; align-items: center; gap: 10px;
  }
  .section-title::after { content: ""; flex: 1; height: 1px; background: var(--border-strong); }

  /* Broadsheet Mega-Trends */
  .mega-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin-bottom: 16px; }
  .mega-card {
    background: var(--surface); border: 1px solid var(--border); border-top: 2.5px solid var(--border-strong);
    border-radius: 9px; padding: 14px 16px; box-shadow: var(--shadow); break-inside: avoid;
    display: flex; flex-direction: column;
  }
  .mega-card.mega-lead {
    grid-column: 1 / -1;
    border-top: 3.5px solid var(--accent-warm);
    background: linear-gradient(180deg, var(--surface) 0%, color-mix(in srgb, var(--surface-alt) 45%, var(--surface)) 100%);
    padding: 18px 20px;
  }
  .mega-top { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 7px; flex-wrap: wrap; }
  .mega-idx {
    font-family: var(--font-mono); font-size: 10.5px; font-weight: 700;
    color: var(--accent-warm); letter-spacing: .08em;
  }
  .mega-plats { display: flex; gap: 4px; flex-wrap: wrap; }
  .mini-plat {
    border: none; color: #fff; font-family: var(--font-mono); font-size: 10px; font-weight: 700;
    padding: 2px 7px; border-radius: 5px; letter-spacing: .03em; cursor: pointer;
  }
  .mini-plat:hover { opacity: .86; transform: translateY(-1px); }
  .mega-card h4 { margin: 0 0 6px; font-family: var(--font-serif); font-size: 17px; font-weight: 700; line-height: 1.24; }
  .mega-card.mega-lead h4 { font-size: 22px; line-height: 1.18; }
  .mega-card p { margin: 0 0 10px; font-size: 12.8px; color: var(--ink-muted); flex: 1; }
  .mega-card.mega-lead p { font-size: 13.8px; max-width: 96ch; }
  .mega-srcs { display: flex; gap: 6px; flex-wrap: wrap; }

  .analytics-grid { display: grid; grid-template-columns: 1.38fr 1fr; gap: 12px; margin-bottom: 18px; }
  .panel {
    background: var(--surface); border: 1px solid var(--border); border-radius: 10px;
    padding: 14px 16px; box-shadow: var(--shadow); break-inside: avoid;
  }
  .panel h3 {
    margin: 0 0 10px; font-family: var(--font-serif); font-size: 15.5px; font-weight: 700;
    display: flex; justify-content: space-between; align-items: center; gap: 8px;
  }
  .th-hint { font-weight: 500; font-size: 10px; color: var(--ink-faint); text-transform: none; letter-spacing: 0; }
  .matrix-table { width: 100%; border-collapse: collapse; font-size: 12px; }
  .matrix-table th, .matrix-table td { padding: 6px 3px; text-align: center; border-bottom: 1px solid var(--border); }
  .matrix-table th { font-family: var(--font-mono); font-size: 10px; color: var(--ink-faint); font-weight: 700; }
  .matrix-table th:first-child { text-align: left; font-family: var(--font-sans); }
  .matrix-table td.topic-cell { text-align: left; font-weight: 600; color: var(--ink); padding-right: 8px; }
  .overlap-row { cursor: pointer; transition: background .12s ease; }
  .overlap-row:hover { background: var(--surface-alt); }
  .overlap-row.overlap-active { background: color-mix(in srgb, var(--accent) 12%, transparent); }
  .dot { display: inline-block; width: 8px; height: 8px; border-radius: 999px; background: var(--border); }
  .dot.active { transform: scale(1.2); }

  .cat-svg { overflow: visible; }
  .cat-svg-row { cursor: pointer; }
  .cat-svg-row:hover .svg-label { fill: var(--accent); }
  .svg-label { font-size: 11px; fill: var(--ink); font-weight: 600; }
  .svg-track { fill: var(--surface-alt); stroke: var(--border); stroke-width: .7; }
  .svg-count { font-family: var(--font-mono); font-size: 11px; fill: var(--ink-muted); font-weight: 700; }

  /* Music Radar & Audio Crossover */
  .crossover-panel {
    background: var(--surface); border: 1px solid var(--border);
    border-left: 4px solid #1DB954; border-radius: 9px;
    padding: 11px 14px; margin-bottom: 12px; box-shadow: var(--shadow);
  }
  .crossover-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 8px; }
  .crossover-kicker {
    font-family: var(--font-mono); font-size: 10.5px; font-weight: 700; text-transform: uppercase;
    letter-spacing: .06em; color: #15803D; background: #ECFDF5; border: 1px solid #BBF7D0;
    padding: 2px 8px; border-radius: 999px;
  }
  [data-theme="dark"] .crossover-kicker { background: #064E3B; color: #6EE7B7; border-color: #065F46; }
  .crossover-sub { font-size: 12px; color: var(--ink-muted); font-weight: 500; }
  .crossover-list { display: flex; gap: 8px; flex-wrap: wrap; }
  .cross-chip {
    background: var(--surface-alt); border: 1px solid var(--border); border-radius: 8px;
    padding: 5px 9px; display: inline-flex; align-items: center; gap: 8px; font-size: 12px;
  }
  .cross-song { font-weight: 700; color: var(--ink); }
  .cross-ranks { font-family: var(--font-mono); font-size: 10.5px; display: inline-flex; align-items: center; gap: 4px; }
  .sp-tag { color: #15803D; }
  .ig-tag { color: #BE185D; }
  [data-theme="dark"] .sp-tag { color: #4ADE80; }
  [data-theme="dark"] .ig-tag { color: #F472B6; }
  .cross-arrow { color: var(--ink-faint); }

  .music-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; margin-bottom: 16px; }
  .music-card {
    background: var(--surface); border: 1px solid var(--border);
    border-top: 3.5px solid var(--brand); border-radius: 10px;
    padding: 14px 16px; box-shadow: var(--shadow); break-inside: avoid;
  }
  .music-head-right { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
  .api-dot { width: 10px; height: 10px; border-radius: 999px; display: inline-block; flex-shrink: 0; }
  .api-yt-wide { grid-column: 1 / -1; }
  .music-badge {
    font-family: var(--font-mono); font-size: 10px; font-weight: 700; padding: 3px 8px; border-radius: 999px;
    border: 1px solid var(--border); background: var(--brand-soft); color: var(--ink);
  }
  [data-theme="dark"] .music-badge { background: var(--surface-alt); color: var(--ink); }
  .track-list { list-style: none; padding: 0; margin: 6px 0 0; display: flex; flex-direction: column; gap: 6px; }
  .track-row {
    display: flex; align-items: center; gap: 7px; padding: 6px 8px; border-radius: 8px;
    background: var(--surface-alt); border: 1px solid var(--border);
  }
  .track-row.is-crossover { border-left: 3px solid #1DB954; }
  .track-rank { font-family: var(--font-mono); font-size: 11.5px; font-weight: 700; color: var(--brand); min-width: 26px; }
  [data-theme="dark"] .track-rank { color: var(--accent); }
  .move-pill {
    font-family: var(--font-mono); font-size: 9.5px; font-weight: 700; padding: 1.5px 5px; border-radius: 5px;
    min-width: 32px; text-align: center; border: 1px solid var(--border);
  }
  .move-up { color: #15803D; background: #DCFCE7; border-color: #BBF7D0; }
  .move-dn { color: #B91C1C; background: #FEE2E2; border-color: #FECACA; }
  .move-new { color: #1D4ED8; background: #DBEAFE; border-color: #BFDBFE; }
  .move-eq { color: var(--ink-faint); background: var(--surface); }
  .both-pill {
    font-family: var(--font-mono); font-size: 9px; font-weight: 700; padding: 1px 5px; border-radius: 4px;
    background: #ECFDF5; color: #15803D; border: 1px solid #BBF7D0; margin-left: 5px; vertical-align: middle;
  }
  [data-theme="dark"] .both-pill { background: #064E3B; color: #6EE7B7; border-color: #065F46; }
  .track-main { flex: 1; min-width: 0; }
  .track-title-line { font-size: 12.5px; line-height: 1.3; }
  .track-name { font-weight: 700; color: var(--ink); }
  .track-artist { color: var(--ink-muted); font-weight: 500; }
  .track-note { font-size: 11px; color: var(--ink-faint); margin-top: 1px; }
  .track-empty { font-size: 12px; color: var(--ink-faint); padding: 8px; }

  /* Dedicated Live Signals & Fact-Check Desk */
  .signals-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; margin-bottom: 16px; }
  .signal-panel {
    background: var(--surface); border: 1px solid var(--border); border-radius: 10px;
    padding: 14px 16px; box-shadow: var(--shadow); break-inside: avoid;
  }
  .signal-gt { border-top: 3.5px solid #0284C7; }
  .signal-fc { border-top: 3.5px solid #B91C1C; }
  .signal-badge {
    font-family: var(--font-mono); font-size: 10px; font-weight: 700; padding: 3px 8px; border-radius: 999px;
    border: 1px solid var(--border); background: var(--surface-alt); color: var(--ink);
  }
  .gt-badge { background: #F0F9FF; color: #0369A1; border-color: #BAE6FD; }
  .fc-badge { background: #FEF2F2; color: #991B1B; border-color: #FECACA; }
  [data-theme="dark"] .gt-badge { background: #0C4A6E; color: #BAE6FD; border-color: #075985; }
  [data-theme="dark"] .fc-badge { background: #450A0A; color: #FECACA; border-color: #7F1D1D; }

  .spike-list { list-style: none; padding: 0; margin: 6px 0 0; display: flex; flex-direction: column; gap: 7px; }
  .gt-spike-row {
    background: var(--surface-alt); border: 1px solid var(--border); border-radius: 8px;
    padding: 7px 10px;
  }
  .gt-spike-top { display: flex; align-items: center; gap: 7px; }
  .spike-rank { font-family: var(--font-mono); font-size: 11px; font-weight: 700; color: #0284C7; min-width: 22px; }
  .spike-title-wrap { flex: 1; min-width: 0; font-size: 12.5px; }
  .spike-query { font-weight: 700; color: var(--ink); }
  .spike-src { font-size: 11.5px; color: var(--ink-muted); }
  .traffic-badge {
    font-family: var(--font-mono); font-size: 10px; font-weight: 700; color: #0369A1;
    background: #E0F2FE; border: 1px solid #BAE6FD; border-radius: 5px; padding: 1.5px 6px;
  }
  [data-theme="dark"] .traffic-badge { background: #0C4A6E; color: #7DD3FC; border-color: #075985; }
  .spike-bar-track {
    height: 4px; border-radius: 999px; background: var(--surface); margin: 5px 0 4px; overflow: hidden;
  }
  .spike-bar-fill { height: 100%; border-radius: 999px; background: linear-gradient(90deg, #0284C7, #38BDF8); }
  .spike-headline { font-size: 11.3px; color: var(--ink-muted); line-height: 1.35; }

  .fc-list { list-style: none; padding: 0; margin: 6px 0 0; display: flex; flex-direction: column; gap: 7px; }
  .fc-card {
    background: var(--surface-alt); border: 1px solid var(--border);
    border-left: 3.5px solid var(--fc-col, #B45309); border-radius: 8px; padding: 7px 10px;
  }
  .fc-card-top { display: flex; align-items: center; gap: 8px; margin-bottom: 3px; flex-wrap: wrap; }
  .fc-outlet {
    font-family: var(--font-mono); font-size: 10px; font-weight: 700; padding: 1.5px 7px; border-radius: 5px;
    color: #fff; background: var(--fc-col, #B45309);
  }
  .fc-date { font-family: var(--font-mono); font-size: 10px; color: var(--ink-faint); flex: 1; }
  .fc-title { font-size: 12.3px; font-weight: 600; color: var(--ink); line-height: 1.35; }

  /* Filter Toolbar & Platform Bento Grid */
  .toolbar {
    background: var(--surface); border: 1px solid var(--border); border-radius: 10px;
    padding: 12px 14px; margin-bottom: 12px; display: flex; flex-direction: column; gap: 9px;
    box-shadow: var(--shadow);
  }
  .toolbar-row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
  .search-input {
    border: 1px solid var(--border-strong); background: var(--surface-alt); color: var(--ink);
    border-radius: 8px; padding: 7px 11px; font-size: 12.5px; min-width: 210px; flex: 1;
  }
  .density-toggle {
    display: inline-flex; border: 1px solid var(--border-strong); border-radius: 8px;
    overflow: hidden; background: var(--surface-alt);
  }
  .density-btn {
    border: none; background: transparent; color: var(--ink-muted); padding: 6px 10px;
    font-size: 11px; font-weight: 700; cursor: pointer;
  }
  .density-btn.active { background: var(--ink); color: var(--surface); }

  .filter-pills { display: flex; gap: 5px; flex-wrap: wrap; align-items: center; }
  .filter-lbl {
    font-family: var(--font-mono); font-size: 10px; font-weight: 700; text-transform: uppercase;
    letter-spacing: .05em; color: var(--ink-faint); margin-right: 2px;
  }
  .filter-btn {
    border: 1px solid var(--border); background: var(--surface-alt); color: var(--ink-muted);
    padding: 4.5px 9.5px; border-radius: 999px; font-size: 11px; font-weight: 600; cursor: pointer;
    display: inline-flex; align-items: center; gap: 5px;
  }
  .filter-btn.active { background: var(--ink); color: var(--surface); border-color: var(--ink); }
  .filter-btn span { font-family: var(--font-mono); opacity: .78; font-size: 10px; }
  .pdot { width: 7px; height: 7px; border-radius: 999px; display: inline-block; }

  .active-filter-bar {
    background: color-mix(in srgb, var(--accent) 9%, var(--surface));
    border: 1px solid color-mix(in srgb, var(--accent) 30%, var(--border));
    border-radius: 8px; padding: 7px 12px; margin-bottom: 12px;
    display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
    font-size: 12px; color: var(--ink);
  }
  .active-filter-bar.hidden { display: none; }

  .bento-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
  .plat-card {
    background: var(--surface); border: 1px solid var(--border);
    border-top: 3.5px solid var(--brand); border-radius: 10px;
    padding: 14px 16px; box-shadow: var(--shadow); break-inside: avoid;
  }
  .plat-card.hidden { display: none; }
  .plat-header { display: flex; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 8px; }
  .plat-id { display: flex; align-items: center; gap: 8px; }
  .plat-id h3 { margin: 0; font-family: var(--font-serif); font-size: 17px; font-weight: 700; }
  .conf-badge {
    display: inline-flex; align-items: center; gap: 5px; font-family: var(--font-mono); font-size: 10px; font-weight: 700;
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
  .trend-item.dimmed { opacity: .32; }
  .trend-head { display: flex; align-items: baseline; gap: 7px; flex-wrap: wrap; }
  .trend-num { font-family: var(--font-mono); font-size: 11px; font-weight: 700; color: var(--brand); }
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
    font-family: var(--font-mono); font-size: 10px; font-weight: 600; color: var(--ink-muted);
    background: var(--surface-alt); border: 1px solid var(--border); border-radius: 6px; padding: 1.5px 7px;
  }
  .src-chip {
    font-size: 10.5px; font-weight: 600; color: var(--accent); text-decoration: none;
    background: var(--surface-alt); border: 1px solid var(--border); border-radius: 6px; padding: 1.5px 7px;
  }
  .src-chip:hover { text-decoration: underline; border-color: var(--accent); }

  /* Compact Mode on Screen */
  .bento-grid.compact-mode .trend-item { cursor: pointer; }
  .bento-grid.compact-mode .trend-item:not(.expanded) .trend-summary,
  .bento-grid.compact-mode .trend-item:not(.expanded) .tag-pill { display: none; }

  .md-drawer {
    background: var(--surface); border: 1px solid var(--border); border-radius: 10px;
    padding: 16px; margin-bottom: 16px; box-shadow: var(--shadow);
  }
  .md-drawer.hidden { display: none; }
  .md-tabs { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 12px; }
  .md-rendered {
    background: var(--surface-alt); border: 1px solid var(--border); border-radius: 9px;
    padding: 16px 18px; font-size: 13px; max-height: 480px; overflow: auto; color: var(--ink);
  }
  .md-rendered h1 { font-family: var(--font-serif); font-size: 20px; margin: 0 0 8px; }
  .md-rendered h2 { font-family: var(--font-serif); font-size: 16px; margin: 14px 0 6px; border-bottom: 1px solid var(--border); padding-bottom: 4px; }
  .md-rendered h3 { font-size: 13.5px; margin: 11px 0 4px; }
  .md-rendered p { margin: 6px 0; color: var(--ink-muted); }
  .md-rendered ul, .md-rendered ol { margin: 6px 0 8px; padding-left: 20px; }
  .md-rendered li { margin: 4px 0; color: var(--ink-muted); }
  .md-rendered strong { color: var(--ink); }
  .md-rendered code {
    font-family: var(--font-mono); font-size: 11.5px;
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
  .footer-links { display: flex; gap: 12px; flex-wrap: wrap; align-items: center; }
  .footer-links a { color: var(--accent); text-decoration: none; font-weight: 600; }
  .footer-links a:hover { text-decoration: underline; }

  /* Top Institutional Site Header & Subpage Components */
  .site-header {
    background: var(--surface); border: 1px solid var(--border);
    border-top: 3px solid var(--accent-warm); border-radius: 10px;
    padding: 10px 16px; margin-bottom: 12px; box-shadow: var(--shadow);
    display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
  }
  .site-brand {
    display: flex; align-items: center; gap: 10px; text-decoration: none; color: var(--ink);
  }
  .brand-mark {
    width: 30px; height: 30px; border-radius: 7px; background: var(--ink); color: var(--surface);
    font-family: var(--font-mono); font-size: 11px; font-weight: 700;
    display: inline-flex; align-items: center; justify-content: center; letter-spacing: .04em;
  }
  .brand-text { display: flex; flex-direction: column; line-height: 1.15; }
  .brand-title { font-family: var(--font-serif); font-size: 16.5px; font-weight: 700; color: var(--ink); }
  .brand-sub { font-family: var(--font-mono); font-size: 9.5px; color: var(--ink-faint); text-transform: uppercase; letter-spacing: .06em; }
  .site-nav { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
  .nav-link {
    text-decoration: none; color: var(--ink-muted); font-size: 12.5px; font-weight: 600;
    padding: 6px 11px; border-radius: 7px; border: 1px solid transparent;
    transition: background .12s ease, color .12s ease, border-color .12s ease;
  }
  .nav-link:hover { background: var(--surface-alt); color: var(--ink); }
  .nav-link.active { background: var(--ink); color: var(--surface); }

  .standalone-bar {
    background: var(--surface); border: 1px solid var(--border); border-radius: 9px;
    padding: 8px 13px; margin-bottom: 12px; box-shadow: var(--shadow);
    display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap;
    font-size: 12px;
  }
  .standalone-links { display: flex; gap: 12px; flex-wrap: wrap; align-items: center; }
  .standalone-links a { color: var(--accent); text-decoration: none; font-weight: 600; }
  .standalone-links a:hover { text-decoration: underline; }

  .subpage-hero {
    background: var(--surface); border: 1px solid var(--border); border-top: 4px solid var(--ink);
    border-radius: 10px; padding: 22px 24px; margin-bottom: 16px; box-shadow: var(--shadow);
  }
  .subpage-hero h1 { font-size: 30px; margin-bottom: 6px; }
  .subpage-lead { margin: 0; font-size: 14px; color: var(--ink-muted); max-width: 78ch; }
  .editorial-grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; margin-bottom: 16px; }
  .editorial-grid-3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; margin-bottom: 16px; }
  .ed-card {
    background: var(--surface); border: 1px solid var(--border); border-radius: 10px;
    padding: 16px 18px; box-shadow: var(--shadow);
  }
  .ed-card h2, .ed-card h3 { font-family: var(--font-serif); margin: 0 0 8px; color: var(--ink); }
  .ed-card h2 { font-size: 19px; }
  .ed-card h3 { font-size: 16px; }
  .ed-card p { margin: 6px 0; font-size: 13px; color: var(--ink-muted); }
  .ed-list { margin: 8px 0 0; padding-left: 18px; font-size: 13px; color: var(--ink-muted); }
  .ed-list li { margin: 5px 0; }

  .archive-editions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; margin-bottom: 16px; }
  .edition-card {
    background: var(--surface); border: 1px solid var(--border); border-top: 3.5px solid var(--ink);
    border-radius: 10px; padding: 15px 17px; box-shadow: var(--shadow); display: flex; flex-direction: column; gap: 9px;
  }
  .edition-card.hidden { display: none; }
  .edition-top { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }
  .edition-date { font-family: var(--font-mono); font-size: 13px; font-weight: 700; color: var(--ink); }
  .edition-headline { font-family: var(--font-serif); font-size: 17.5px; font-weight: 700; line-height: 1.25; margin: 0; }
  .edition-meta { display: flex; gap: 7px; flex-wrap: wrap; align-items: center; font-size: 11.5px; color: var(--ink-muted); }
  .edition-actions { display: flex; gap: 7px; flex-wrap: wrap; margin-top: auto; padding-top: 4px; }

  .platform-dir-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin-bottom: 16px; }
  .dir-card {
    background: var(--surface); border: 1px solid var(--border); border-left: 4px solid var(--brand);
    border-radius: 9px; padding: 12px 14px; box-shadow: var(--shadow);
    display: flex; gap: 11px; align-items: flex-start;
  }
  .dir-card h4 { margin: 0 0 3px; font-family: var(--font-serif); font-size: 15.5px; }
  .dir-card p { margin: 0; font-size: 12.5px; color: var(--ink-muted); }

  .rubric-table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
  .rubric-table th, .rubric-table td { border-bottom: 1px solid var(--border); padding: 9px 10px; text-align: left; vertical-align: top; }
  .rubric-table th { font-family: var(--font-mono); font-size: 10.5px; text-transform: uppercase; letter-spacing: .05em; color: var(--ink-faint); }

  .contact-layout { display: grid; grid-template-columns: 1.25fr 1fr; gap: 14px; margin-bottom: 16px; }
  .contact-form { display: flex; flex-direction: column; gap: 11px; }
  .field-group { display: flex; flex-direction: column; gap: 4px; }
  .field-lbl { font-family: var(--font-mono); font-size: 10.5px; font-weight: 700; text-transform: uppercase; letter-spacing: .05em; color: var(--ink-faint); }
  .field-input, .field-select, .field-textarea {
    border: 1px solid var(--border-strong); background: var(--surface-alt); color: var(--ink);
    border-radius: 8px; padding: 8px 11px; font-family: var(--font-sans); font-size: 13px; width: 100%;
  }
  .field-textarea { min-height: 118px; resize: vertical; }
  .form-actions { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
  .form-status {
    font-size: 12px; color: var(--ink-muted); background: var(--surface-alt);
    border: 1px solid var(--border); border-radius: 7px; padding: 8px 10px;
  }
  .form-status.hidden { display: none; }

  @media screen and (max-width: 920px) {
    .kpi-row, .mega-grid, .music-grid, .signals-grid, .analytics-grid, .bento-grid,
    .editorial-grid-2, .editorial-grid-3, .archive-editions, .platform-dir-grid, .contact-layout { grid-template-columns: 1fr; }
    .kpi-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .desk-rail { position: static; }
  }
  @page { size: A4; margin: 9mm; }
  @media print {
    :root, [data-theme="dark"] {
      --bg: #FFFFFF; --surface: #FFFFFF; --surface-alt: #F8FAFC;
      --ink: #0F172A; --ink-muted: #334155; --ink-faint: #64748B;
      --border: #CBD5E1; --border-strong: #94A3B8; --accent: #1D4ED8; --accent-warm: #B45309; --shadow: none;
    }
    body { background: #FFFFFF; font-size: 9.5px; line-height: 1.3; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
    .page { max-width: 100%; padding: 0; }
    .no-print, .toolbar, .archive-bar, .archive-search-box, .md-drawer, .desk-rail, .active-filter-bar { display: none !important; }
    .desk-section.desk-hidden { display: block !important; }
    .bento-grid.compact-mode .trend-summary,
    .bento-grid.compact-mode .tag-pill { display: block !important; }
    .bento-grid.compact-mode .tag-pill { display: inline-block !important; }

    .masthead { padding: 10px 14px; margin-bottom: 8px; box-shadow: none; border-radius: 8px; }
    .kicker { font-size: 8.5px; }
    .org-badge { font-size: 8px; padding: 1.5px 6px; }
    h1 { font-size: 19px; }
    .subline { font-size: 9.5px; margin-top: 3px; }
    .kpi-row { grid-template-columns: 1.85fr 1fr; margin-top: 7px; padding-top: 7px; gap: 8px; }
    .kpi-strip { grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 6px; }
    .kpi { padding: 5px 7px; border-radius: 6px; }
    .kpi-val { font-size: 14px; }
    .kpi-lbl { font-size: 8px; }
    .conf-gauge-wrap { padding: 6px 8px; gap: 4px; }
    .conf-gauge-title, .conf-gauge-legend { font-size: 8.5px; }
    .delta-strip { margin-top: 6px; padding: 5px 8px; font-size: 8.8px; }
    .spark-svg { height: 32px; }
    .section-title { font-size: 12px; margin: 8px 0 6px; }

    .mega-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 7px; margin-bottom: 8px; }
    .mega-card, .panel, .music-card, .signal-panel, .crossover-panel { box-shadow: none; padding: 8px 10px; border-radius: 7px; }
    .mega-card.mega-lead { padding: 9px 11px; }
    .mega-card h4 { font-size: 11px; margin-bottom: 3px; }
    .mega-card.mega-lead h4 { font-size: 13px; }
    .mega-card p, .mega-card.mega-lead p { font-size: 9.2px; margin-bottom: 4px; }

    .analytics-grid { grid-template-columns: 1.35fr 1fr; gap: 8px; margin-bottom: 0; }
    .panel h3 { font-size: 11px; margin-bottom: 5px; }
    .matrix-table { font-size: 8.6px; }
    .matrix-table th, .matrix-table td { padding: 3.5px 2px; }
    .dot { width: 6px; height: 6px; }

    .crossover-panel { padding: 6px 10px; margin-bottom: 7px; }
    .cross-chip { padding: 3px 6px; font-size: 9px; }
    .music-grid, .signals-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin-bottom: 0; }
    .track-list, .spike-list, .fc-list { gap: 4px; }
    .track-row, .gt-spike-row, .fc-card { padding: 4px 6px; border-radius: 5px; }
    .track-rank, .spike-rank { font-size: 9.5px; min-width: 19px; }
    .move-pill, .traffic-badge, .fc-outlet { font-size: 7.8px; padding: 1px 4px; min-width: 22px; }
    .track-title-line, .spike-title-wrap, .fc-title { font-size: 9.6px; }
    .track-note, .spike-headline, .fc-date { font-size: 8.2px; }
    .music-badge, .signal-badge { font-size: 8px; padding: 1.5px 6px; }

    .bento-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 9px; }
    .plat-card { box-shadow: none; padding: 8px 10px; border-radius: 8px; }
    .plat-header { margin-bottom: 5px; }
    .plat-id h3 { font-size: 11.8px; }
    .conf-badge { font-size: 8.5px; padding: 2px 6px; }
    .conf-note { font-size: 8.5px; padding: 3px 6px; margin-bottom: 5px; }
    .trend-list { gap: 5px; }
    .trend-item { padding-top: 5px; }
    .trend-title { font-size: 10.2px; }
    .trend-summary { font-size: 9.2px; margin: 2px 0 4px; }
    .cat-pill, .tag-pill, .src-chip, .both-pill { font-size: 8px; padding: 1px 5px; }
    .site-footer { margin-top: 10px; padding: 7px 10px; font-size: 8.8px; box-shadow: none; break-inside: avoid; }
    .music-break { page-break-before: always; break-before: page; margin-top: 0; }
    .api-break { page-break-before: always; break-before: page; margin-top: 0; }
    .platforms-break { page-break-before: always; break-before: page; margin-top: 0; }
    .bento-grid .plat-card:nth-child(5),
    .bento-grid .plat-card:nth-child(9) { page-break-before: always; break-before: page; }
    .plat-card.hidden { display: block; }
    .trend-item.dimmed { opacity: 1; }
  }
"""


def build_core_sections(
    data: dict[str, Any],
    delta: dict[str, Any] | None = None,
    archive_history: list[dict[str, Any]] | None = None,
) -> tuple[str, dict[str, Any]]:
    """Render inner dashboard sections for a single date's dataset."""
    date_str = data.get("date", "")
    scan_window = data.get("scan_window", "Past 24–48 hours (IST / Asia/Kolkata)")
    platforms = data.get("platforms", [])
    mega_trends = data.get("mega_trends", [])
    overlap_topics = data.get("overlap_topics", [])
    music_radar = data.get("music_radar")
    live_api = data.get("live_api_signals")

    platform_keys = [p.get("key") for p in platforms if p.get("key") in PLATFORM_META]
    all_trends = [t for p in platforms for t in p.get("trends", [])]
    cat_counts = Counter(t.get("category", "General") for t in all_trends).most_common()
    high_conf_count = sum(1 for p in platforms if str(p.get("confidence", "")).lower().startswith("high"))

    mega_html = "".join(render_mega_card(i, m) for i, m in enumerate(mega_trends[:4], start=1))
    music_html = render_music_radar(music_radar)
    api_html = render_live_api_signals(live_api)
    history_svg = build_momentum_svg(archive_history or [], date_str)
    delta_html = render_delta_strip(delta, history_svg=history_svg)
    conf_gauge_html = build_confidence_gauge(platforms)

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

    music_tab_btn = '<button type="button" class="desk-tab" data-desk-target="music">Music Radar</button>' if music_html else ""
    signals_tab_btn = '<button type="button" class="desk-tab" data-desk-target="signals">Live Signals &amp; Fact-Checks</button>' if api_html else ""

    body_html = f"""
  <section class="masthead">
    <div class="mast-row">
      <div>
        <div class="kicker-row">
          <span class="kicker">India Daily Social Media &amp; Music Intelligence</span>
          <span class="org-badge"><span class="org-pulse" aria-hidden="true"></span>NCEMU Vertical · I4C</span>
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
    <div class="kpi-row">
      <div class="kpi-strip">
        <div class="kpi"><div class="kpi-val">{len(platforms)}</div><div class="kpi-lbl">Platforms Tracked</div></div>
        <div class="kpi"><div class="kpi-val">{len(all_trends)}</div><div class="kpi-lbl">Curated Trends</div></div>
        <div class="kpi"><div class="kpi-val">{len(overlap_topics)}</div><div class="kpi-lbl">Cross-Platform</div></div>
        <div class="kpi"><div class="kpi-val">{high_conf_count}/{len(platforms)}</div><div class="kpi-lbl">High-Signal</div></div>
      </div>
      {conf_gauge_html}
    </div>
    {delta_html}
  </section>

  <nav class="desk-rail no-print" id="deskRail" aria-label="Briefing Desks">
    <div class="desk-tabs" id="deskTabs">
      <button type="button" class="desk-tab active" data-desk-target="all">All Desks</button>
      <button type="button" class="desk-tab" data-desk-target="front">Front Page</button>
      {music_tab_btn}
      {signals_tab_btn}
      <button type="button" class="desk-tab" data-desk-target="platforms">10 Platforms</button>
    </div>
    <div class="desk-status">
      <span id="visibleTrendCount">{len(all_trends)}/{len(all_trends)} trends visible</span>
    </div>
  </nav>

  <div class="desk-section" data-desk-group="front">
    <div class="section-title">Front Page — Cross-Platform Mega-Trends</div>
    <section class="mega-grid">{mega_html}</section>

    <section class="analytics-grid">
      <div class="panel">
        <h3>Cross-Platform Overlap Matrix</h3>
        {matrix_html}
      </div>
      <div class="panel">
        <h3>Topic Category Mix <span class="th-hint">(click bar to filter)</span></h3>
        {cat_svg}
      </div>
    </section>
  </div>

  {music_html}

  {api_html}

  <div class="desk-section" data-desk-group="platforms" id="platformsSection">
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
        <div class="density-toggle" id="densityToggle" role="group" aria-label="Card density">
          <button type="button" class="density-btn active" data-density="detailed">Detailed</button>
          <button type="button" class="density-btn" data-density="compact">Compact</button>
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

    <div class="active-filter-bar hidden no-print" id="activeFilterBar">
      <span id="activeFilterText"></span>
      <button type="button" class="btn" id="resetFiltersBtn">Reset Filters</button>
    </div>

    <section class="bento-grid" id="bentoGrid">{cards_html}</section>
  </div>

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
    var btns = Array.prototype.slice.call(document.querySelectorAll('[data-theme-toggle], #themeBtn'));
    if (!btns.length) return;
    function syncLabels() {
      var lbl = root.getAttribute('data-theme') === 'dark' ? 'Light Mode' : 'Dark Mode';
      btns.forEach(function(b) { b.textContent = lbl; });
    }
    syncLabels();
    btns.forEach(function(btn) {
      btn.onclick = function() {
        var isDark = root.getAttribute('data-theme') === 'dark';
        if (isDark) {
          root.removeAttribute('data-theme');
          try { localStorage.setItem('india_trends_theme', 'light'); } catch (e) {}
        } else {
          root.setAttribute('data-theme', 'dark');
          try { localStorage.setItem('india_trends_theme', 'dark'); } catch (e) {}
        }
        syncLabels();
      };
    });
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
    var activeOverlap = null;
    var activeDesk = 'all';

    var searchEl = document.getElementById('searchInput');
    var bentoGrid = document.getElementById('bentoGrid');
    var cards = Array.prototype.slice.call(document.querySelectorAll('.plat-card'));
    var catBtns = Array.prototype.slice.call(document.querySelectorAll('[data-filter-cat]'));
    var platBtns = Array.prototype.slice.call(document.querySelectorAll('[data-filter-plat]'));
    var confBtns = Array.prototype.slice.call(document.querySelectorAll('[data-filter-conf]'));
    var deskBtns = Array.prototype.slice.call(document.querySelectorAll('[data-desk-target]'));
    var deskGroups = Array.prototype.slice.call(document.querySelectorAll('[data-desk-group]'));
    var overlapRows = Array.prototype.slice.call(document.querySelectorAll('.overlap-row'));
    var catSvgRows = Array.prototype.slice.call(document.querySelectorAll('[data-filter-cat-svg]'));
    var jumpPlatBtns = Array.prototype.slice.call(document.querySelectorAll('[data-jump-plat]'));
    var jumpKwBtns = Array.prototype.slice.call(document.querySelectorAll('[data-jump-kw]'));
    var densityBtns = Array.prototype.slice.call(document.querySelectorAll('[data-density]'));
    var activeBar = document.getElementById('activeFilterBar');
    var activeText = document.getElementById('activeFilterText');
    var resetBtn = document.getElementById('resetFiltersBtn');
    var countEl = document.getElementById('visibleTrendCount');

    if (!searchEl) return;
    if (typeof presetQuery === 'string') searchEl.value = presetQuery;

    var totalTrends = document.querySelectorAll('#bentoGrid .trend-item').length;

    function setDesk(target) {
      activeDesk = target || 'all';
      deskBtns.forEach(function(b) {
        b.classList.toggle('active', b.getAttribute('data-desk-target') === activeDesk);
      });
      deskGroups.forEach(function(g) {
        var grp = g.getAttribute('data-desk-group');
        g.classList.toggle('desk-hidden', activeDesk !== 'all' && grp !== activeDesk);
      });
    }

    function ensurePlatformsVisibleAndScroll() {
      if (activeDesk !== 'all' && activeDesk !== 'platforms') setDesk('all');
      var sec = document.getElementById('platformsSection');
      if (sec && sec.scrollIntoView) sec.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }

    function applyFilters() {
      var q = (searchEl.value || '').trim().toLowerCase();
      var visibleTotal = 0;
      cards.forEach(function(card) {
        var pk = card.getAttribute('data-platform') || '';
        var pConf = card.getAttribute('data-confidence') || 'medium';
        var overlapOk = !activeOverlap || activeOverlap.plats.indexOf(pk) !== -1;
        var platOk = activePlat === 'ALL' || pk === activePlat;
        var confOk = activeConf === 'ALL' || pConf === activeConf;
        if (!overlapOk || !platOk || !confOk) {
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
            visibleTotal += 1;
          } else {
            item.classList.add('dimmed');
          }
        });
        card.classList.toggle('hidden', visibleMatches === 0);
      });

      if (countEl) countEl.textContent = visibleTotal + '/' + totalTrends + ' trends visible';

      var reasons = [];
      if (activeOverlap) reasons.push('Theme: "' + activeOverlap.topic + '"');
      if (activePlat !== 'ALL') reasons.push('Platform: ' + activePlat.toUpperCase());
      if (activeCat !== 'ALL') reasons.push('Topic: ' + activeCat);
      if (activeConf !== 'ALL') reasons.push('Signal: ' + activeConf);
      if (q) reasons.push('Query: "' + q + '"');

      if (activeBar && activeText) {
        if (reasons.length) {
          activeText.textContent = 'Filtered (' + visibleTotal + ' matching) — ' + reasons.join(' · ');
          activeBar.classList.remove('hidden');
        } else {
          activeBar.classList.add('hidden');
        }
      }
    }

    function wireGroup(btns, attr, setter) {
      btns.forEach(function(btn) {
        btn.addEventListener('click', function() {
          btns.forEach(function(b) { b.classList.remove('active'); });
          btn.classList.add('active');
          setter(btn.getAttribute(attr) || 'ALL');
          applyFilters();
        });
      });
    }

    wireGroup(catBtns, 'data-filter-cat', function(v) { activeCat = v; });
    wireGroup(platBtns, 'data-filter-plat', function(v) {
      activePlat = v;
      activeOverlap = null;
      overlapRows.forEach(function(r) { r.classList.remove('overlap-active'); });
    });
    wireGroup(confBtns, 'data-filter-conf', function(v) { activeConf = v; });

    deskBtns.forEach(function(btn) {
      btn.addEventListener('click', function() {
        setDesk(btn.getAttribute('data-desk-target'));
      });
    });

    overlapRows.forEach(function(row) {
      row.addEventListener('click', function() {
        var topic = row.getAttribute('data-overlap-topic') || '';
        var plats = (row.getAttribute('data-overlap-plats') || '').split(',').filter(Boolean);
        if (activeOverlap && activeOverlap.topic === topic) {
          activeOverlap = null;
          row.classList.remove('overlap-active');
          applyFilters();
          return;
        }
        overlapRows.forEach(function(r) { r.classList.remove('overlap-active'); });
        row.classList.add('overlap-active');
        activeOverlap = { topic: topic, plats: plats };
        activePlat = 'ALL';
        platBtns.forEach(function(b) { b.classList.toggle('active', b.getAttribute('data-filter-plat') === 'ALL'); });
        applyFilters();
        ensurePlatformsVisibleAndScroll();
      });
    });

    catSvgRows.forEach(function(g) {
      function triggerCat() {
        var cat = g.getAttribute('data-filter-cat-svg') || 'ALL';
        activeCat = cat;
        catBtns.forEach(function(b) { b.classList.toggle('active', b.getAttribute('data-filter-cat') === cat); });
        applyFilters();
        ensurePlatformsVisibleAndScroll();
      }
      g.addEventListener('click', triggerCat);
      g.addEventListener('keydown', function(e) {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); triggerCat(); }
      });
    });

    jumpPlatBtns.forEach(function(btn) {
      btn.addEventListener('click', function() {
        var pk = btn.getAttribute('data-jump-plat') || 'ALL';
        activeOverlap = null;
        overlapRows.forEach(function(r) { r.classList.remove('overlap-active'); });
        activePlat = pk;
        platBtns.forEach(function(b) { b.classList.toggle('active', b.getAttribute('data-filter-plat') === pk); });
        applyFilters();
        ensurePlatformsVisibleAndScroll();
      });
    });

    jumpKwBtns.forEach(function(btn) {
      btn.addEventListener('click', function() {
        searchEl.value = btn.getAttribute('data-jump-kw') || '';
        applyFilters();
        ensurePlatformsVisibleAndScroll();
      });
    });

    densityBtns.forEach(function(btn) {
      btn.addEventListener('click', function() {
        var mode = btn.getAttribute('data-density');
        densityBtns.forEach(function(b) { b.classList.toggle('active', b === btn); });
        if (bentoGrid) bentoGrid.classList.toggle('compact-mode', mode === 'compact');
      });
    });

    if (bentoGrid) {
      Array.prototype.slice.call(bentoGrid.querySelectorAll('.trend-item')).forEach(function(item) {
        item.addEventListener('click', function(e) {
          if (e.target && e.target.closest && e.target.closest('a')) return;
          if (bentoGrid.classList.contains('compact-mode')) item.classList.toggle('expanded');
        });
      });
    }

    if (resetBtn) {
      resetBtn.addEventListener('click', function() {
        activeCat = 'ALL';
        activePlat = 'ALL';
        activeConf = 'ALL';
        activeOverlap = null;
        searchEl.value = '';
        catBtns.forEach(function(b) { b.classList.toggle('active', b.getAttribute('data-filter-cat') === 'ALL'); });
        platBtns.forEach(function(b) { b.classList.toggle('active', b.getAttribute('data-filter-plat') === 'ALL'); });
        confBtns.forEach(function(b) { b.classList.toggle('active', b.getAttribute('data-filter-conf') === 'ALL'); });
        overlapRows.forEach(function(r) { r.classList.remove('overlap-active'); });
        applyFilters();
      });
    }

    searchEl.addEventListener('input', applyFilters);
    if (searchEl.value) applyFilters();
  }
"""


def render_site_header(active_key: str, total_days: int) -> str:
    """Render shared editorial top navigation bar across all portal pages."""
    nav_links = "".join(
        f'<a class="nav-link {"active" if key == active_key else ""}" href="{esc(href)}">{esc(label)}</a>'
        for key, label, href in SITE_PAGES
    )
    return (
        '<header class="site-header no-print" aria-label="Primary Site Navigation">'
        '  <a class="site-brand" href="index.html">'
        '    <span class="brand-mark">I4C</span>'
        '    <span class="brand-text">'
        '      <span class="brand-title">India Social Trends</span>'
        f'      <span class="brand-sub">NCEMU Vertical · I4C · {total_days} Days Archived</span>'
        '    </span>'
        '  </a>'
        f'  <nav class="site-nav">{nav_links}'
        '    <button type="button" class="btn" data-theme-toggle>Dark Mode</button>'
        '  </nav>'
        '</header>'
    )


def render_site_footer(right_note: str) -> str:
    """Render shared editorial footer with quick links across portal pages."""
    links = "".join(
        f'<a href="{esc(href)}">{esc(label)}</a>'
        for _, label, href in SITE_PAGES
    )
    return (
        '<footer class="site-footer">'
        '  <span><strong>Developed and managed by NCEMU vertical, I4C</strong> · India Daily Social Media &amp; Music Trend Intelligence</span>'
        f'  <div class="footer-links">{links}<a href="{esc(GITHUB_REPO_URL)}" target="_blank" rel="noopener noreferrer">GitHub ↗</a>'
        f'    <span>{esc(right_note)}</span></div>'
        '</footer>'
    )


def render_subpage_shell(title: str, active_key: str, manifest: dict[str, Any], body_html: str, extra_js: str = "") -> str:
    """Wrap a static portal page (Archive, Methodology, About, Contact) in the shared editorial shell."""
    dates = manifest.get("dates", [])
    latest = manifest.get("latest", "")
    header_html = render_site_header(active_key, len(dates))
    footer_html = render_site_footer(f"Latest Edition: {latest}" if latest else "NCEMU · I4C")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{esc(title)} | India Social Trends — NCEMU, I4C</title>
{GOOGLE_FONTS_LINK}
<style>{SHARED_CSS}</style>
</head>
<body>
<div class="page">
  {header_html}
  {body_html}
  {footer_html}
</div>
<script>
(function() {{
{FILTER_AND_THEME_JS}
  bindThemeButton();
{extra_js}
}})();
</script>
</body>
</html>
"""


def render_archive_page_html(manifest: dict[str, Any]) -> str:
    """Build archive.html with searchable edition cards for all saved YYYY-MM-DD reports."""
    dates = manifest.get("dates", [])
    total_trends = sum(int(d.get("trends_count", 0)) for d in dates)
    latest_date = manifest.get("latest", "")

    cards: list[str] = []
    for idx, entry in enumerate(dates):
        dt = entry.get("date", "")
        headline = entry.get("headline", "") or "Daily India Social Media & Music Trend Briefing"
        p_cnt = entry.get("platforms_count", 0)
        t_cnt = entry.get("trends_count", 0)
        has_music = entry.get("has_music_radar", False)
        has_pdf = entry.get("has_pdf", False)
        delta = entry.get("delta") or {}
        shared_kw = delta.get("shared_keywords") or []

        badges: list[str] = [f'<span class="tag-pill">{p_cnt} platforms · {t_cnt} trends</span>']
        if idx == 0:
            badges.append('<span class="move-pill move-new">LATEST</span>')
        if has_music:
            badges.append('<span class="both-pill">Music Radar</span>')
        if delta.get("prev_date"):
            diff = delta.get("trend_diff", 0)
            if diff > 0:
                badges.append(f'<span class="delta-pill delta-up">+{diff} vs {esc(delta["prev_date"])}</span>')
            elif diff < 0:
                badges.append(f'<span class="delta-pill delta-dn">{diff} vs {esc(delta["prev_date"])}</span>')
            else:
                badges.append(f'<span class="delta-pill">= vs {esc(delta["prev_date"])}</span>')

        kw_str = " ".join(shared_kw)
        pdf_btn = (
            f'<a class="btn btn-primary" href="{esc(entry.get("pdf_url", dt + "/daily-report.pdf"))}" target="_blank" rel="noopener noreferrer">A4 PDF ↗</a>'
            if has_pdf
            else ""
        )
        cards.append(
            f'<article class="edition-card" data-edition-blob="{esc((dt + " " + headline + " " + kw_str).lower())}">'
            '  <div class="edition-top">'
            f'    <span class="edition-date">{esc(dt)}</span>'
            f'    <div class="edition-meta">{"".join(badges)}</div>'
            '  </div>'
            f'  <h2 class="edition-headline">{esc(headline)}</h2>'
            f'  <div class="edition-meta"><span>{len(entry.get("markdown_files", []))} Markdown briefs · JSON dataset preserved</span></div>'
            '  <div class="edition-actions">'
            f'    <a class="btn" href="index.html?date={esc(dt)}">Open in Portal</a>'
            f'    <a class="btn" href="{esc(entry.get("dashboard_url", dt + "/dashboard.html"))}">Standalone View</a>'
            f'    <a class="btn" href="{esc(entry.get("trends_url", dt + "/trends.json"))}" target="_blank" rel="noopener noreferrer">JSON</a>'
            f'    {pdf_btn}'
            '  </div>'
            '</article>'
        )

    cards_html = "".join(cards) if cards else '<div class="ed-card"><p>No archived editions found yet.</p></div>'
    body_html = f"""
  <section class="subpage-hero">
    <div class="kicker-row">
      <span class="kicker">Permanent Historical Repository</span>
      <span class="org-badge">NCEMU Vertical · I4C</span>
    </div>
    <h1>Daily Briefing Archive</h1>
    <p class="subline">Browse every preserved daily India social-media and music intelligence edition, download A4 executive PDFs, or inspect raw structured JSON datasets.</p>
    <div class="kpi-row">
      <div class="kpi-strip">
        <div class="kpi"><div class="kpi-val">{len(dates)}</div><div class="kpi-lbl">Saved Editions</div></div>
        <div class="kpi"><div class="kpi-val">{total_trends}</div><div class="kpi-lbl">Archived Trends</div></div>
        <div class="kpi"><div class="kpi-val">10</div><div class="kpi-lbl">Tracked Platforms</div></div>
        <div class="kpi"><div class="kpi-val">{esc(latest_date or "—")}</div><div class="kpi-lbl">Latest Edition</div></div>
      </div>
      <div class="conf-gauge-wrap">
        <div class="conf-gauge-head"><span class="conf-gauge-title">Filter Saved Editions</span></div>
        <input type="search" class="search-input" id="editionFilterInput" placeholder="Filter editions by date, headline, or keyword..."/>
      </div>
    </div>
  </section>

  <section class="archive-editions" id="editionGrid">
    {cards_html}
  </section>
"""
    extra_js = r"""
  var edInput = document.getElementById('editionFilterInput');
  var edCards = Array.prototype.slice.call(document.querySelectorAll('.edition-card'));
  if (edInput) {
    edInput.addEventListener('input', function() {
      var q = (edInput.value || '').trim().toLowerCase();
      edCards.forEach(function(c) {
        var blob = c.getAttribute('data-edition-blob') || '';
        c.classList.toggle('hidden', !!q && blob.indexOf(q) === -1);
      });
    });
  }
"""
    return render_subpage_shell("Archive", "archive", manifest, body_html, extra_js=extra_js)


def render_methodology_page_html(manifest: dict[str, Any]) -> str:
    """Build methodology.html detailing signal confidence levels, feeds, and deduplication."""
    cat_pills = "".join(
        f'<span class="cat-pill" style="--cat-color:{esc(col)}">{esc(cat)}</span>'
        for cat, col in CATEGORY_COLORS.items()
    )
    body_html = f"""
  <section class="subpage-hero">
    <div class="kicker-row">
      <span class="kicker">Verification &amp; Scoring Framework</span>
      <span class="org-badge">NCEMU Vertical · I4C</span>
    </div>
    <h1>Intelligence Methodology &amp; Signal Rubric</h1>
    <p class="subline">How daily India social-media and music trends are gathered, deduplicated, verified, and graded for signal confidence.</p>
  </section>

  <section class="editorial-grid-3">
    <article class="ed-card">
      <h3>1. Automated Daily Cadence</h3>
      <p>Every morning at <strong>10:00 AM IST (Asia/Kolkata)</strong>, the pipeline scans the preceding 24–48 hours across 10 platforms using live public charts, RSS feeds, and verified media reporting.</p>
    </article>
    <article class="ed-card">
      <h3>2. Rolling 5-Day Deduplication</h3>
      <p>Before drafting each briefing, topics from the last 3–5 days in <code>recent-topics.md</code> are checked so stale stories are excluded unless a major new development or fresh chart movement occurs.</p>
    </article>
    <article class="ed-card">
      <h3>3. Neutral Editorial Scope</h3>
      <p>All 9 topic categories are tracked in a neutral, factual register with direct source URLs—never fabricating engagement numbers or platform rankings.</p>
    </article>
  </section>

  <section class="ed-card" style="margin-bottom:16px">
    <h2>Signal Confidence Classification</h2>
    <table class="rubric-table">
      <thead>
        <tr><th>Confidence Level</th><th>Platforms</th><th>Primary Evidence Basis</th></tr>
      </thead>
      <tbody>
        <tr>
          <td>{confidence_badge("High")}</td>
          <td><strong>X (Twitter)</strong>, <strong>YouTube</strong>, <strong>Spotify India</strong></td>
          <td>Direct daily chart rankings (Kworb Spotify Daily Chart India), live search spikes, official trailer/event telemetry, and verified trend trackers.</td>
        </tr>
        <tr>
          <td>{confidence_badge("Medium")}</td>
          <td><strong>Public App</strong>, <strong>Telegram</strong>, <strong>Facebook</strong>, <strong>LinkedIn</strong>, <strong>Instagram India</strong></td>
          <td>Verified public news syndication, official exam/regulatory advisories, creator trend trackers, and public viral-video reporting.</td>
        </tr>
        <tr>
          <td>{confidence_badge("Low")}</td>
          <td><strong>ShareChat</strong>, <strong>WhatsApp</strong></td>
          <td>Regional &amp; cross-platform proxies via Indian fact-checkers (Alt News, Factly, Vishvas News) and official public advisories, because private chats and app feeds are encrypted or login-walled.</td>
        </tr>
      </tbody>
    </table>
  </section>

  <section class="editorial-grid-2">
    <article class="ed-card">
      <h2>Live Zero-Key Data Feeds</h2>
      <ul class="ed-list">
        <li><strong>Kworb Spotify Daily Chart (India):</strong> Live Top 10 songs, rank moves (<code>+N</code>, <code>-N</code>, <code>=</code>), days on chart, and peak positions.</li>
        <li><strong>Google Trends India RSS (<code>geo=IN</code>):</strong> Real-time regional &amp; national search spikes with traffic buckets (<code>2000+</code>, <code>1000+</code>, <code>500+</code>, <code>200+</code>).</li>
        <li><strong>Indian Fact-Check Radar:</strong> Live RSS monitoring from <em>Alt News</em>, <em>Factly</em>, and <em>Vishvas News</em> to surface viral hoaxes and AI deepfake debunks.</li>
        <li><strong>Optional YouTube Data API v3:</strong> Automatically activates when <code>YOUTUBE_API_KEY</code> is configured.</li>
      </ul>
    </article>
    <article class="ed-card">
      <h2>Tracked India Topic Categories</h2>
      <p>Every curated platform trend is classified into one of nine standardized editorial categories for cross-platform matrix and filter analysis:</p>
      <div style="display:flex;gap:6px;flex-wrap:wrap;margin-top:10px">{cat_pills}</div>
    </article>
  </section>
"""
    return render_subpage_shell("Methodology", "methodology", manifest, body_html)


def render_about_page_html(manifest: dict[str, Any]) -> str:
    """Build about.html describing the NCEMU / I4C portal and 10 covered platforms."""
    platform_descriptions = {
        "x": "Real-time national hashtags, sports reactions, policy debates, market cues, and official fact-check responses.",
        "youtube": "Trailer launches, creator economy shifts, podcast narratives, gaming streams, and Shorts virality.",
        "public_app": "Hyperlocal civic reporting, district administration updates, and citizen journalism across Indian states.",
        "sharechat": "Vernacular status videos, regional folk trends, festival templates, and Hindi-belt short-video waves.",
        "telegram": "Competitive exam trackers (UPSC/SSC/CAT), IPO & equity broadcast channels, and tech-policy discussions.",
        "facebook": "High-share community reels, cultural debates, regional entertainment clips, and viral visual verification.",
        "whatsapp": "Widely forwarded claims, public health/financial advisories, and viral misinformation flagged by fact-checkers.",
        "linkedin": "Startup restructuring, hiring trends, workforce studies, and India's sovereign AI ecosystem.",
        "spotify": "Daily Top 10 India streaming ranks, regional non-film breakthroughs, and album chart milestones.",
        "instagram": "Trending Reels audio tracks, creator challenge formats, and cross-platform music overlap with Spotify.",
    }
    dir_cards = "".join(
        f'<article class="dir-card" style="--brand:{esc(meta["color"])}">'
        f'  {platform_icon_svg(pk, meta["color"])}'
        f'  <div><h4>{esc(meta["name"])}</h4><p>{esc(platform_descriptions.get(pk, ""))}</p></div>'
        '</article>'
        for pk, meta in PLATFORM_META.items()
    )
    body_html = f"""
  <section class="subpage-hero">
    <div class="kicker-row">
      <span class="kicker">Institutional Initiative</span>
      <span class="org-badge">NCEMU Vertical · I4C</span>
    </div>
    <h1>About India Social Trends</h1>
    <p class="subline">Developed and managed by the <strong>NCEMU vertical, I4C</strong>, this portal delivers a structured, verifiable daily snapshot of what India is watching, searching, sharing, and listening to across 10 major digital ecosystems.</p>
  </section>

  <section class="editorial-grid-2">
    <article class="ed-card">
      <h2>Purpose &amp; Mandate</h2>
      <p>Digital narratives in India move rapidly across open social feeds, regional short-video apps, broadcast channels, and streaming charts. This briefing portal consolidates cross-platform momentum into one executive front page without hype or fabricated metrics.</p>
      <p>Every daily edition preserves a permanent archive folder (<code>YYYY-MM-DD/</code>) containing structured JSON, 11 Markdown briefings, an interactive HTML dashboard, and a multi-page A4 executive PDF.</p>
    </article>
    <article class="ed-card">
      <h2>Key Portal Capabilities</h2>
      <ul class="ed-list">
        <li><strong>Cross-Platform Desk Views:</strong> Switch instantly between Front Page, Music Radar, Live Signals &amp; Fact-Checks, and all 10 Platform briefings.</li>
        <li><strong>Audio Crossover Tracking:</strong> Automatically identifies songs charting simultaneously on Spotify India and Instagram Reels.</li>
        <li><strong>Cross-Date Archive Search:</strong> Search across all preserved dates in <code>dates.json</code> for creators, hashtags, songs, or policy themes.</li>
        <li><strong>Print-Ready A4 PDFs:</strong> Every edition exports deterministically via headless Chromium/Edge for offline distribution.</li>
      </ul>
    </article>
  </section>

  <div class="section-title">10 Covered Digital Ecosystems</div>
  <section class="platform-dir-grid">
    {dir_cards}
  </section>
"""
    return render_subpage_shell("About", "about", manifest, body_html)


def render_contact_page_html(manifest: dict[str, Any]) -> str:
    """Build contact.html with verified portal channels and interactive feedback composer."""
    email_html = (
        f'<p><strong>Editorial Email:</strong> <a href="mailto:{esc(CONTACT_EMAIL)}">{esc(CONTACT_EMAIL)}</a></p>'
        if CONTACT_EMAIL
        else '<p><strong>Direct Email:</strong> <em>Not configured yet.</em> Set <code>CONTACT_EMAIL</code> in <code>render_visual_report.py</code> to enable direct <code>mailto:</code> links, or use the GitHub Issue / Copy tools alongside.</p>'
    )
    email_btn = (
        f'<button type="button" class="btn" id="mailtoInquiryBtn">Open Email Draft</button>'
        if CONTACT_EMAIL
        else ""
    )
    body_html = f"""
  <section class="subpage-hero">
    <div class="kicker-row">
      <span class="kicker">Editorial &amp; Technical Desk</span>
      <span class="org-badge">NCEMU Vertical · I4C</span>
    </div>
    <h1>Contact &amp; Feedback Desk</h1>
    <p class="subline">Submit factual corrections, suggest verified Indian RSS or trend sources, or report portal display issues directly to the maintainers.</p>
  </section>

  <section class="contact-layout">
    <article class="ed-card">
      <h2>Compose Inquiry or Correction</h2>
      <form class="contact-form" id="contactComposer" onsubmit="return false;">
        <div class="field-group">
          <label class="field-lbl" for="cName">Your Name / Unit (Optional)</label>
          <input type="text" class="field-input" id="cName" placeholder="e.g., Analyst / Regional Desk"/>
        </div>
        <div class="field-group">
          <label class="field-lbl" for="cType">Inquiry Category</label>
          <select class="field-select" id="cType">
            <option value="Data Correction">Data Correction / Source Update</option>
            <option value="New Source Suggestion">New Public Feed / RSS Suggestion</option>
            <option value="Portal Bug">Portal / PDF Layout Issue</option>
            <option value="General Feedback">General Feedback</option>
          </select>
        </div>
        <div class="field-group">
          <label class="field-lbl" for="cSubject">Subject</label>
          <input type="text" class="field-input" id="cSubject" placeholder="Brief summary (e.g., Update source link for 2026-12-11)"/>
        </div>
        <div class="field-group">
          <label class="field-lbl" for="cMessage">Details &amp; Reference URL</label>
          <textarea class="field-textarea" id="cMessage" placeholder="Include the report date, platform, and verified public reference link..."></textarea>
        </div>
        <div class="form-actions">
          <button type="button" class="btn btn-primary" id="ghIssueBtn">Open GitHub Issue ↗</button>
          <button type="button" class="btn" id="copyInquiryBtn">Copy Formatted Message</button>
          {email_btn}
        </div>
        <div class="form-status hidden" id="contactStatus"></div>
      </form>
    </article>

    <aside class="ed-card">
      <h2>Verified Portal Channels</h2>
      <p><strong>Maintained By:</strong> NCEMU vertical, I4C</p>
      <p><strong>Daily Briefing Schedule:</strong> 10:00 AM IST (<code>Asia/Kolkata</code>)</p>
      <p><strong>Live Web Portal:</strong> <a href="{esc(PORTAL_URL)}" target="_blank" rel="noopener noreferrer">{esc(PORTAL_URL)} ↗</a></p>
      <p><strong>GitHub Repository:</strong> <a href="{esc(GITHUB_REPO_URL)}" target="_blank" rel="noopener noreferrer">rajsudip786-lab/india-social-trends ↗</a></p>
      {email_html}
      <hr style="border:none;border-top:1px solid var(--border);margin:14px 0"/>
      <h3>Editorial Correction Policy</h3>
      <p>Every item in the daily briefing links to an observed public report, chart, or RSS item. If a link becomes stale or a fact-check requires an update, open a GitHub Issue or copy a structured note with the exact edition date (<code>YYYY-MM-DD</code>).</p>
    </aside>
  </section>
"""
    extra_js = f"""
  var GH_REPO = {json.dumps(GITHUB_REPO_URL)};
  var CFG_EMAIL = {json.dumps(CONTACT_EMAIL)};
  function buildInquiryPayload() {{
    var name = (document.getElementById('cName').value || '').trim();
    var kind = document.getElementById('cType').value || 'General Feedback';
    var subj = (document.getElementById('cSubject').value || '').trim() || ('[' + kind + '] Portal Feedback');
    var msg = (document.getElementById('cMessage').value || '').trim();
    var body = [
      'Category: ' + kind,
      name ? ('From: ' + name) : 'From: Portal Reader',
      'Portal: ' + location.href,
      '',
      msg || '(No message entered)'
    ].join('\\n');
    return {{ subj: '[' + kind + '] ' + subj, body: body }};
  }}
  function showStatus(txt) {{
    var st = document.getElementById('contactStatus');
    if (!st) return;
    st.textContent = txt;
    st.classList.remove('hidden');
  }}
  var ghBtn = document.getElementById('ghIssueBtn');
  if (ghBtn) {{
    ghBtn.addEventListener('click', function() {{
      var p = buildInquiryPayload();
      var url = GH_REPO + '/issues/new?title=' + encodeURIComponent(p.subj) + '&body=' + encodeURIComponent(p.body);
      window.open(url, '_blank', 'noopener,noreferrer');
      showStatus('Opened pre-filled GitHub Issue draft in a new tab.');
    }});
  }}
  var copyBtn = document.getElementById('copyInquiryBtn');
  if (copyBtn) {{
    copyBtn.addEventListener('click', function() {{
      var p = buildInquiryPayload();
      copyTextToClipboard(p.subj + '\\n\\n' + p.body, copyBtn);
      showStatus('Formatted inquiry copied to clipboard.');
    }});
  }}
  var mailBtn = document.getElementById('mailtoInquiryBtn');
  if (mailBtn && CFG_EMAIL) {{
    mailBtn.addEventListener('click', function() {{
      var p = buildInquiryPayload();
      location.href = 'mailto:' + encodeURIComponent(CFG_EMAIL) + '?subject=' + encodeURIComponent(p.subj) + '&body=' + encodeURIComponent(p.body);
    }});
  }}
"""
    return render_subpage_shell("Contact Us", "contact", manifest, body_html, extra_js=extra_js)


def render_html(
    data: dict[str, Any],
    delta: dict[str, Any] | None = None,
    archive_history: list[dict[str, Any]] | None = None,
) -> str:
    """Build standalone single-date HTML dashboard (used for daily archive & PDF export)."""
    date_str = data.get("date", "")
    body_html, _ = build_core_sections(data, delta=delta, archive_history=archive_history)
    standalone_json = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    standalone_bar = (
        '<nav class="standalone-bar no-print" aria-label="Portal Navigation">'
        '  <div class="standalone-links">'
        '    <a href="../index.html">← Back to Portal (Home)</a>'
        '    <a href="../archive.html">Archive</a>'
        '    <a href="../methodology.html">Methodology</a>'
        '    <a href="../about.html">About</a>'
        '    <a href="../contact.html">Contact Us</a>'
        '  </div>'
        '  <span class="archive-lbl">Standalone Edition · ' + esc(date_str) + '</span>'
        '</nav>'
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>India Daily Social Media Trend Report — {esc(date_str)} | NCEMU, I4C</title>
{GOOGLE_FONTS_LINK}
<style>{SHARED_CSS}</style>
</head>
<body>
<div class="page">
  {standalone_bar}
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
  var FACTCHECK_COLORS = boot.factcheckColors || {};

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
  function normalizeSongKey(title) {
    var base = String(title || '').replace(/\s*[\(\|].*$/, '').trim();
    var cleaned = base.toLowerCase().replace(/[^a-z0-9]+/g, '');
    return cleaned.length >= 3 ? cleaned : '';
  }
  function trafficPct(traffic) {
    var m = String(traffic || '').match(/(\d+)/);
    if (!m) return 30;
    var val = parseInt(m[1], 10);
    if (val >= 2000) return 100;
    if (val >= 1000) return 74;
    if (val >= 500) return 52;
    if (val >= 200) return 32;
    return 24;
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
      if (!trimmed) { closeLists(); return; }
      if (/^---+$/.test(trimmed)) { closeLists(); html.push('<hr/>'); return; }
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

  function buildConfidenceGaugeHtml(platforms) {
    var total = platforms.length || 1;
    var highN = platforms.filter(function(p) { return String(p.confidence || '').toLowerCase().indexOf('high') === 0; }).length;
    var medN = platforms.filter(function(p) { return String(p.confidence || '').toLowerCase().indexOf('med') === 0; }).length;
    var lowN = Math.max(0, platforms.length - highN - medN);
    var hp = ((highN / total) * 100).toFixed(1);
    var mp = ((medN / total) * 100).toFixed(1);
    var lp = Math.max(0, 100 - parseFloat(hp) - parseFloat(mp)).toFixed(1);
    return '<div class="conf-gauge-wrap"><div class="conf-gauge-head">' +
      '<span class="conf-gauge-title">Signal Confidence Mix</span><span class="conf-gauge-legend">' +
      '<span><i style="background:#16A34A"></i>High <strong>' + highN + '</strong></span>' +
      '<span><i style="background:#D97706"></i>Medium <strong>' + medN + '</strong></span>' +
      '<span><i style="background:#64748B"></i>Proxy <strong>' + lowN + '</strong></span>' +
      '</span></div><div class="conf-meter-bar">' +
      '<span style="width:' + hp + '%;background:#16A34A"></span>' +
      '<span style="width:' + mp + '%;background:#D97706"></span>' +
      '<span style="width:' + lp + '%;background:#64748B"></span>' +
      '</div></div>';
  }

  function buildMomentumSvgHtml(currentDt) {
    var hist = (manifest.dates || []).slice().sort(function(a, b) {
      return String(a.date || '').localeCompare(String(b.date || ''));
    }).filter(function(d) {
      return !currentDt || String(d.date || '') <= currentDt;
    }).slice(-10);
    if (!hist.length) return '';
    var maxT = Math.max.apply(null, hist.map(function(h) { return h.trends_count || 0; })) || 1;
    var barW = 22, gap = 8, w = hist.length * (barW + gap) + 8, h = 54;
    var bars = hist.map(function(item, idx) {
      var cnt = item.trends_count || 0;
      var bh = Math.max(6, Math.floor((cnt / maxT) * 22));
      var x = idx * (barW + gap) + 4;
      var y = 35 - bh;
      var isCurr = item.date === currentDt;
      var fill = isCurr ? 'var(--accent)' : 'var(--border-strong)';
      var shortDt = String(item.date || '').slice(5);
      return '<g><title>' + esc(item.date) + ': ' + cnt + ' trends</title>' +
        '<rect x="' + x + '" y="' + y + '" width="' + barW + '" height="' + bh + '" rx="3" fill="' + fill + '"/>' +
        '<text x="' + (x + barW / 2) + '" y="48" text-anchor="middle" class="spark-lbl ' + (isCurr ? 'curr' : '') + '">' + esc(shortDt) + '</text>' +
        '<text x="' + (x + barW / 2) + '" y="' + (y - 3) + '" text-anchor="middle" class="spark-val">' + cnt + '</text></g>';
    }).join('');
    return '<div class="momentum-box"><div class="momentum-lbl">Archive Trend Volume</div>' +
      '<svg viewBox="0 0 ' + w + ' ' + h + '" height="48" class="spark-svg">' + bars + '</svg></div>';
  }

  function renderLiveApiSignalsHtml(api) {
    if (!api) return '';
    var gt = (api.google_trends_india && api.google_trends_india.items) || [];
    var fc = (api.fact_check_radar && api.fact_check_radar.items) || [];
    var yt = (api.youtube_api_india && api.youtube_api_india.items) || [];
    if (!gt.length && !fc.length && !yt.length) return '';

    var gtRows = gt.slice(0, 8).map(function(item, idx) {
      var traffic = String(item.traffic || 'Hot');
      var pct = trafficPct(traffic);
      var lnk = item.url ? '<a class="src-chip" href="' + safeUrl(item.url) + '" target="_blank" rel="noopener noreferrer">News ↗</a>' : '';
      var src = item.news_source ? ' <span class="spike-src">· ' + esc(item.news_source) + '</span>' : '';
      var hd = item.headline ? '<div class="spike-headline">' + esc(item.headline) + '</div>' : '';
      return '<li class="gt-spike-row"><div class="gt-spike-top"><span class="spike-rank">0' + (idx + 1) + '</span>' +
        '<div class="spike-title-wrap"><span class="spike-query">' + esc(item.query) + '</span>' + src + '</div>' +
        '<span class="traffic-badge">' + esc(traffic) + '</span>' + lnk + '</div>' +
        '<div class="spike-bar-track"><div class="spike-bar-fill" style="width:' + pct + '%"></div></div>' + hd + '</li>';
    }).join('') || '<li class="track-empty">No Google Trends RSS items recorded.</li>';

    var fcRows = fc.slice(0, 8).map(function(item) {
      var srcName = String(item.source || 'FactCheck');
      var srcCol = FACTCHECK_COLORS[srcName.toLowerCase()] || '#B45309';
      var lnk = item.url ? '<a class="src-chip" href="' + safeUrl(item.url) + '" target="_blank" rel="noopener noreferrer">Verify ↗</a>' : '';
      var pd = item.pub_date ? '<div class="fc-date">' + esc(item.pub_date) + '</div>' : '';
      return '<li class="fc-card" style="--fc-col:' + esc(srcCol) + '"><div class="fc-card-top">' +
        '<span class="fc-outlet">' + esc(srcName) + '</span>' + pd + lnk + '</div>' +
        '<div class="fc-title">' + esc(item.title) + '</div></li>';
    }).join('') || '<li class="track-empty">No fact-check RSS items recorded.</li>';

    var gtUrl = (api.google_trends_india && api.google_trends_india.source_url) || 'https://trends.google.com/trending/rss?geo=IN';
    var gtCard = '<article class="signal-panel signal-gt">' +
      '<header class="plat-header"><div class="plat-id"><span class="api-dot" style="background:#0284C7"></span><h3>Google Trends India — Search Spikes</h3></div>' +
      '<div class="music-head-right"><span class="signal-badge gt-badge">Live RSS · geo=IN</span>' +
      '<a class="src-chip" href="' + safeUrl(gtUrl) + '" target="_blank" rel="noopener noreferrer">RSS ↗</a></div></header>' +
      '<ol class="spike-list">' + gtRows + '</ol></article>';

    var fcCard = '<article class="signal-panel signal-fc">' +
      '<header class="plat-header"><div class="plat-id"><span class="api-dot" style="background:#B91C1C"></span><h3>Indian Fact-Check Verification Desk</h3></div>' +
      '<div class="music-head-right"><span class="signal-badge fc-badge">Alt News · Factly · Vishvas</span></div></header>' +
      '<ul class="fc-list">' + fcRows + '</ul></article>';

    var ytCard = '';
    if (yt.length) {
      var ytRows = yt.slice(0, 8).map(function(item, idx) {
        var lnk = item.url ? '<a class="src-chip" href="' + safeUrl(item.url) + '" target="_blank" rel="noopener noreferrer">Watch ↗</a>' : '';
        var vw = item.views ? '<div class="spike-headline">Views: ' + esc(item.views) + '</div>' : '';
        return '<li class="gt-spike-row"><div class="gt-spike-top"><span class="spike-rank">#' + esc(item.rank || (idx + 1)) + '</span>' +
          '<div class="spike-title-wrap"><span class="spike-query">' + esc(item.title) + '</span>' +
          '<span class="spike-src"> — ' + esc(item.channel) + '</span></div>' + lnk + '</div>' + vw + '</li>';
      }).join('');
      ytCard = '<article class="signal-panel api-yt-wide">' +
        '<header class="plat-header"><div class="plat-id"><span class="api-dot" style="background:#DC2626"></span><h3>YouTube Data API v3 — India Most Popular</h3></div>' +
        '<div class="music-head-right"><span class="signal-badge">Official API · IN</span></div></header>' +
        '<ol class="spike-list">' + ytRows + '</ol></article>';
    }

    return '<div class="desk-section" data-desk-group="signals">' +
      '<div class="section-title api-break">Live Search Spikes &amp; Fact-Check Desk</div>' +
      '<section class="signals-grid">' + gtCard + fcCard + ytCard + '</section></div>';
  }

  function renderMusicList(title, badge, pk, tracks, src, overlapMap) {
    var meta = PLATFORM_META[pk] || { color: '#1DB954', soft: '#ECFDF5' };
    var rows = (tracks || []).slice(0, 10).map(function(t, i) {
      var note = t.note || t.vibe || '';
      var isBoth = overlapMap && overlapMap[normalizeSongKey(t.title)];
      var bothPill = isBoth ? '<span class="both-pill" title="Charting on both Spotify & Instagram Reels">SP↔IG</span>' : '';
      var lnk = t.url ? '<a class="src-chip" href="' + safeUrl(t.url) + '" target="_blank" rel="noopener noreferrer">Chart ↗</a>' : '';
      return '<li class="track-row ' + (isBoth ? 'is-crossover' : '') + '"><span class="track-rank">#' + esc(t.rank || (i + 1)) + '</span>' + moveBadgeHtml(t) +
        '<div class="track-main"><div class="track-title-line"><span class="track-name">' + esc(t.title) + '</span>' +
        '<span class="track-artist">— ' + esc(t.artist) + '</span>' + bothPill + '</div>' +
        (note ? '<div class="track-note">' + esc(note) + '</div>' : '') + '</div>' + lnk + '</li>';
    }).join('');
    if (!rows) rows = '<li class="track-empty">No songs recorded for this date.</li>';
    var srcHtml = (src && src.url) ? '<a class="src-chip" href="' + safeUrl(src.url) + '" target="_blank" rel="noopener noreferrer">' + esc(src.label || 'Source') + ' ↗</a>' : '';
    return '<article class="music-card" style="--brand:' + esc(meta.color) + ';--brand-soft:' + esc(meta.soft) + '">' +
      '<header class="plat-header"><div class="plat-id">' + iconSvg(pk, meta.color) + '<h3>' + esc(title) + '</h3></div>' +
      '<div class="music-head-right"><span class="music-badge">' + esc(badge) + '</span>' + srcHtml + '</div></header>' +
      '<ol class="track-list">' + rows + '</ol></article>';
  }

  function renderDeltaHtml(delta, currentDt) {
    var histSvg = buildMomentumSvgHtml(currentDt);
    if (!delta && !histSvg) return '';
    var parts = [];
    if (delta) {
      parts.push('<span>Vs. <strong>' + esc(delta.prev_date) + '</strong></span>');
      var diff = delta.trend_diff || 0;
      if (diff > 0) parts.push('<span class="delta-pill delta-up">+' + diff + ' trends</span>');
      else if (diff < 0) parts.push('<span class="delta-pill delta-dn">' + diff + ' trends</span>');
      else parts.push('<span class="delta-pill">Same trend volume</span>');
      if (delta.new_platforms && delta.new_platforms.length) {
        parts.push('<span>Added: <strong>' + esc(delta.new_platforms.join(', ')) + '</strong></span>');
      }
      if (delta.shared_keywords && delta.shared_keywords.length) {
        var kwHtml = delta.shared_keywords.map(function(kw) {
          return '<button type="button" class="kw-jump" data-jump-kw="' + esc(kw) + '">' + esc(kw) + '</button>';
        }).join('');
        parts.push('<span class="kw-group">Continuing: ' + kwHtml + '</span>');
      }
    } else {
      parts.push('<span>First archived briefing day</span>');
    }
    return '<div class="delta-strip"><div class="delta-bits">' + parts.join('') + '</div>' + histSvg + '</div>';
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
        return '<button type="button" class="mini-plat" data-jump-plat="' + esc(pk) + '" style="background:' + esc(PLATFORM_META[pk].color) + '">' + esc(PLATFORM_META[pk].short) + '</button>';
      }).join('');
      var srcs = (m.sources || []).map(function(s) {
        return '<a class="src-chip" href="' + safeUrl(s.url) + '" target="_blank" rel="noopener noreferrer">' + esc(s.label || 'Source') + ' ↗</a>';
      }).join('');
      var isLead = i === 0;
      var eyebrow = isLead ? 'LEAD DISPATCH · 01' : ('DISPATCH · 0' + (i + 1));
      return '<article class="' + (isLead ? 'mega-card mega-lead' : 'mega-card') + '">' +
        '<div class="mega-top"><span class="mega-idx">' + eyebrow + '</span><div class="mega-plats">' + plats + '</div></div>' +
        '<h4>' + esc(m.title) + '</h4><p>' + esc(m.summary) + '</p><div class="mega-srcs">' + srcs + '</div></article>';
    }).join('');

    var matrixHtml = overlaps.length ? (
      '<table class="matrix-table"><thead><tr><th>Cross-Platform Theme <span class="th-hint">(click row to filter)</span></th>' +
      pKeys.map(function(k) { return '<th title="' + esc(PLATFORM_META[k].name) + '">' + esc(PLATFORM_META[k].short) + '</th>'; }).join('') +
      '</tr></thead><tbody>' + overlaps.map(function(o) {
        var plats = (o.platforms || []).filter(function(pk) { return !!PLATFORM_META[pk]; });
        var set = {}; plats.forEach(function(x) { set[x] = true; });
        return '<tr class="overlap-row" data-overlap-plats="' + esc(plats.join(',')) + '" data-overlap-topic="' + esc(o.topic) + '">' +
          '<td class="topic-cell">' + esc(o.topic) + '</td>' + pKeys.map(function(k) {
            return set[k] ? '<td><span class="dot active" style="background:' + esc(PLATFORM_META[k].color) + '"></span></td>' : '<td><span class="dot"></span></td>';
          }).join('') + '</tr>';
      }).join('') + '</tbody></table>'
    ) : '<p class="muted">No cross-platform overlaps recorded today.</p>';

    var maxCnt = catCounts.length ? catCounts[0][1] : 1;
    var svgH = catCounts.length * 25 + 6;
    var catSvg = catCounts.length ? (
      '<svg viewBox="0 0 340 ' + svgH + '" width="100%" class="cat-svg">' +
      catCounts.map(function(item, idx) {
        var y = idx * 25 + 4;
        var bw = Math.max(16, Math.floor((item[1] / maxCnt) * 155));
        var col = CATEGORY_COLORS[item[0]] || '#475569';
        return '<g class="cat-svg-row" data-filter-cat-svg="' + esc(item[0]) + '" tabindex="0" role="button">' +
          '<text x="0" y="' + (y + 13) + '" class="svg-label">' + esc(item[0]) + '</text>' +
          '<rect x="148" y="' + (y + 2) + '" width="155" height="13" rx="4" class="svg-track"/>' +
          '<rect x="148" y="' + (y + 2) + '" width="' + bw + '" height="13" rx="4" fill="' + esc(col) + '"/>' +
          '<text x="313" y="' + (y + 13) + '" class="svg-count">' + item[1] + '</text></g>';
      }).join('') + '</svg>'
    ) : '<p class="muted">No category data available.</p>';

    var musicHtml = '';
    if (music && ((music.spotify_top_10 && music.spotify_top_10.length) || (music.instagram_trending_songs && music.instagram_trending_songs.length))) {
      var spList = music.spotify_top_10 || [];
      var igList = music.instagram_trending_songs || [];
      var igMap = {};
      igList.forEach(function(t, idx) {
        var k = normalizeSongKey(t.title);
        if (k && !igMap[k]) igMap[k] = { rank: t.rank || (idx + 1), title: t.title };
      });
      var overlapMap = {}, overlapItems = [];
      spList.forEach(function(t, idx) {
        var k = normalizeSongKey(t.title);
        if (k && igMap[k] && !overlapMap[k]) {
          overlapMap[k] = true;
          overlapItems.push({
            title: String(t.title || '').replace(/\s*[\(\|].*$/, '').trim(),
            sp_rank: t.rank || (idx + 1),
            ig_rank: igMap[k].rank
          });
        }
      });
      var crossHtml = '';
      if (overlapItems.length) {
        crossHtml = '<div class="crossover-panel"><div class="crossover-head">' +
          '<span class="crossover-kicker">Audio Crossover</span>' +
          '<span class="crossover-sub">' + overlapItems.length + ' tracks charting simultaneously on Spotify India &amp; Instagram Reels</span></div>' +
          '<div class="crossover-list">' + overlapItems.map(function(o) {
            return '<div class="cross-chip"><span class="cross-song">' + esc(o.title) + '</span>' +
              '<span class="cross-ranks"><b class="sp-tag">SP #' + esc(o.sp_rank) + '</b><span class="cross-arrow">↔</span><b class="ig-tag">IG #' + esc(o.ig_rank) + '</b></span></div>';
          }).join('') + '</div></div>';
      }
      var spBadge = music.spotify_chart_date ? 'Daily Chart ' + music.spotify_chart_date : 'India Top 10';
      musicHtml = '<div class="desk-section" data-desk-group="music">' +
        '<div class="section-title music-break">India Music &amp; Reels Audio Radar</div>' + crossHtml +
        '<section class="music-grid">' +
        renderMusicList('Spotify India — Top 10 Songs', spBadge, 'spotify', spList, music.spotify_source, overlapMap) +
        renderMusicList('Instagram India — Trending Reels Songs', 'Reels Audio Radar', 'instagram', igList, music.instagram_source, overlapMap) +
        '</section></div>';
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

    var deltaHtml = renderDeltaHtml(dateMeta ? dateMeta.delta : null, data.date);
    var musicTabBtn = musicHtml ? '<button type="button" class="desk-tab" data-desk-target="music">Music Radar</button>' : '';
    var signalsTabBtn = apiHtml ? '<button type="button" class="desk-tab" data-desk-target="signals">Live Signals &amp; Fact-Checks</button>' : '';

    var mount = document.getElementById('reportMount');
    mount.innerHTML =
      '<section class="masthead"><div class="mast-row"><div>' +
      '<div class="kicker-row"><span class="kicker">India Daily Social Media &amp; Music Intelligence</span>' +
      '<span class="org-badge"><span class="org-pulse" aria-hidden="true"></span>NCEMU Vertical · I4C</span></div>' +
      '<h1>India Social Media Trend Briefing — ' + esc(data.date) + '</h1>' +
      '<p class="subline">Scan Window: ' + esc(data.scan_window || 'Past 24–48 hours (IST / Asia/Kolkata)') + ' · ' + platforms.length + ' Platforms Monitored · Developed and managed by NCEMU vertical, I4C</p>' +
      '</div><div class="actions no-print"><button type="button" class="btn" id="copyBriefBtn">Copy Executive Brief</button>' +
      '<button type="button" class="btn" id="themeBtn">Dark Mode</button>' +
      '<button type="button" class="btn btn-primary" onclick="window.print()">Print / Save PDF</button></div></div>' +
      '<div class="kpi-row"><div class="kpi-strip">' +
      '<div class="kpi"><div class="kpi-val">' + platforms.length + '</div><div class="kpi-lbl">Platforms Tracked</div></div>' +
      '<div class="kpi"><div class="kpi-val">' + allTrends.length + '</div><div class="kpi-lbl">Curated Trends</div></div>' +
      '<div class="kpi"><div class="kpi-val">' + overlaps.length + '</div><div class="kpi-lbl">Cross-Platform</div></div>' +
      '<div class="kpi"><div class="kpi-val">' + highCount + '/' + platforms.length + '</div><div class="kpi-lbl">High-Signal</div></div>' +
      '</div>' + buildConfidenceGaugeHtml(platforms) + '</div>' + deltaHtml + '</section>' +
      '<nav class="desk-rail no-print" id="deskRail" aria-label="Briefing Desks"><div class="desk-tabs" id="deskTabs">' +
      '<button type="button" class="desk-tab active" data-desk-target="all">All Desks</button>' +
      '<button type="button" class="desk-tab" data-desk-target="front">Front Page</button>' +
      musicTabBtn + signalsTabBtn +
      '<button type="button" class="desk-tab" data-desk-target="platforms">10 Platforms</button></div>' +
      '<div class="desk-status"><span id="visibleTrendCount">' + allTrends.length + '/' + allTrends.length + ' trends visible</span></div></nav>' +
      '<div class="desk-section" data-desk-group="front">' +
      '<div class="section-title">Front Page — Cross-Platform Mega-Trends</div><section class="mega-grid">' + megaHtml + '</section>' +
      '<section class="analytics-grid"><div class="panel"><h3>Cross-Platform Overlap Matrix</h3>' + matrixHtml + '</div>' +
      '<div class="panel"><h3>Topic Category Mix <span class="th-hint">(click bar to filter)</span></h3>' + catSvg + '</div></section></div>' +
      musicHtml +
      apiHtml +
      '<div class="desk-section" data-desk-group="platforms" id="platformsSection">' +
      '<div class="section-title platforms-break">Platform-by-Platform India Briefings</div>' +
      '<div class="toolbar no-print">' +
      '<div class="toolbar-row"><input type="search" class="search-input" id="searchInput" placeholder="Filter trends, songs, creators, hashtags, or topics..."/>' +
      '<div class="filter-pills" id="confFilters"><span class="filter-lbl">Signal</span>' +
      '<button type="button" class="filter-btn active" data-filter-conf="ALL">All</button>' +
      '<button type="button" class="filter-btn" data-filter-conf="high">High</button>' +
      '<button type="button" class="filter-btn" data-filter-conf="medium">Medium</button>' +
      '<button type="button" class="filter-btn" data-filter-conf="low">Low Proxy</button></div>' +
      '<div class="density-toggle" id="densityToggle"><button type="button" class="density-btn active" data-density="detailed">Detailed</button>' +
      '<button type="button" class="density-btn" data-density="compact">Compact</button></div></div>' +
      '<div class="toolbar-row"><div class="filter-pills" id="platFilters"><span class="filter-lbl">Platforms</span>' +
      '<button type="button" class="filter-btn active" data-filter-plat="ALL">All</button>' + platPills + '</div></div>' +
      '<div class="toolbar-row"><div class="filter-pills" id="catFilters"><span class="filter-lbl">Topics</span>' +
      '<button type="button" class="filter-btn active" data-filter-cat="ALL">All Categories</button>' + catPills + '</div></div></div>' +
      '<div class="active-filter-bar hidden no-print" id="activeFilterBar"><span id="activeFilterText"></span>' +
      '<button type="button" class="btn" id="resetFiltersBtn">Reset Filters</button></div>' +
      '<section class="bento-grid" id="bentoGrid">' + cardsHtml + '</section></div>' +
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
    archive_history = sorted(
        (
            {
                "date": d["date"],
                "platforms_count": d.get("platforms_count", 0),
                "trends_count": d.get("trends_count", 0),
            }
            for d in dates
        ),
        key=lambda x: x["date"],
    )[-10:]
    body_html, _ = build_core_sections(
        latest_data,
        delta=latest_entry.get("delta"),
        archive_history=archive_history,
    )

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
            "factcheckColors": FACTCHECK_COLORS,
        },
        ensure_ascii=False,
    ).replace("</", "<\\/")

    pdf_href = esc(latest_entry.get("pdf_url", f"{latest_date}/daily-report.pdf"))
    standalone_href = esc(latest_entry.get("dashboard_url", f"{latest_date}/dashboard.html"))
    site_header_html = render_site_header("home", len(dates))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>India Daily Social Media Trend Report — {esc(latest_date)} | NCEMU, I4C</title>
{GOOGLE_FONTS_LINK}
<style>{SHARED_CSS}</style>
</head>
<body>
<div class="page">
  {site_header_html}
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
      <input type="search" class="search-input" id="archiveSearchInput" placeholder="Search across all archived dates (e.g. Love &amp; War, RBI, Swiggy, IPL, Spotify)..."/>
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

    is_dated = bool(DATE_DIR_RE.match(out_dir.name))
    prev_data = load_previous_day_data(root_dir, out_dir.name) if is_dated else None
    delta = compute_day_delta(data, prev_data)
    archive_history = load_archive_history(root_dir, up_to_date=out_dir.name) if is_dated else []

    html_path.write_text(render_html(data, delta=delta, archive_history=archive_history), encoding="utf-8")
    print(f"Wrote {html_path}")
    if not args.no_pdf:
        if export_pdf(html_path, pdf_path):
            print(f"Wrote {pdf_path}")
        else:
            return 2

    if is_dated:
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

        static_pages = (
            ("archive.html", render_archive_page_html(manifest)),
            ("methodology.html", render_methodology_page_html(manifest)),
            ("about.html", render_about_page_html(manifest)),
            ("contact.html", render_contact_page_html(manifest)),
        )
        for fname, content in static_pages:
            out_file = root_dir / fname
            out_file.write_text(content, encoding="utf-8")
            print(f"Wrote {out_file}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
