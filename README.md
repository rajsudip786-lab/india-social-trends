# India Daily Social Media & Music Trend Reports

Automated daily India social-media and music trend intelligence portal covering **10 platforms**: X, YouTube, Public App, ShareChat, Telegram, Facebook, WhatsApp, LinkedIn, **Spotify India (Top 10)**, and **Instagram India (Trending Reels Songs)**.

- **Live Website (Vercel):** https://india-social-trends.vercel.app
- **GitHub Repository:** https://github.com/rajsudip786-lab/india-social-trends

## Schedule & Auto-Publish Flow
- **Automation Name:** India Daily Social Media Trend Reports
- **Maintained By:** NCEMU vertical, I4C
- **Frequency:** Daily at 10:00 AM IST (`Asia/Kolkata`)
- **Mode:** Fresh conversation per run with 5-day deduplication (`recent-topics.md`), permanent historical archive folders (`YYYY-MM-DD/`), and automatic GitHub push → Vercel deployment.

## Repository & Website Layout
- `index.html` — Live NCEMU / I4C Archive Web Portal (loads the latest date by default with Date Picker, Cross-Date Archive Search, Platform/Category/Confidence filters, Day-over-Day Momentum Strip, Music Radar, Copy Executive Brief, formatted Markdown reader, Dark Mode, and PDF downloads)
- `dates.json` — Machine-readable archive index of all saved `YYYY-MM-DD/` reports
- `render_visual_report.py` — Standalone Python generator that creates each day's `dashboard.html`, A4 `daily-report.pdf`, `dates.json`, and `index.html`
- `fetch_spotify_india.py` — Fetches the live Spotify Daily Chart (India) Top 10 songs
- `fetch_free_signals.py` — Fetches zero-key free public feeds: Google Trends India RSS (`geo=IN`), Indian Fact-Check RSS (Alt News, Factly, Vishvas News), plus optional YouTube Data API v3 (`YOUTUBE_API_KEY`)
- `publish_report.py` — Stages and commits new dated reports, `index.html`, `dates.json`, and `recent-topics.md`, then pushes `main` to GitHub for Vercel auto-deploy
- `vercel.json` — Vercel static hosting configuration (`cleanUrls` and fresh cache headers on `/` and `/dates.json`)
- `recent-topics.md` — Rolling 5-day deduplication log (does not remove archived `YYYY-MM-DD/` folders)

### Daily Archive Folder (`YYYY-MM-DD/`)
Each dated folder is preserved permanently and contains:
- `dashboard.html` & `daily-report.pdf` — Interactive dashboard and multi-page A4 executive PDF
- `trends.json` — Structured dataset including `mega_trends`, `overlap_topics`, `music_radar` (Spotify Top 10 + Instagram Reels Trending Songs), and all 10 platform briefings
- `00-daily-executive-summary.md` through `10-instagram.md` — Individual Markdown reports
