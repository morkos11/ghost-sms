from pathlib import Path

_CSS_PATH = Path(__file__).resolve().parent.parent / "static" / "style.css"
CSS = _CSS_PATH.read_text(encoding="utf-8")

def brand_icon():
    return '<svg viewBox="0 0 44 44" width="38" height="38" role="img" aria-label="Ghost SMS logo"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#22d3ee"/><stop offset="1" stop-color="#8b5cf6"/></linearGradient></defs><rect x="2" y="2" width="40" height="40" rx="13" fill="url(#g)"/><path d="M13 14.5A12 12 0 0 1 34 22v9l-3-2-3 2-3-2-3 2-3-2-3 2v-7.5a10 10 0 0 1 10-10" fill="none" stroke="white" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/><path d="M19 22h.1M26 22h.1" stroke="white" stroke-width="3.3" stroke-linecap="round"/></svg>'
def hero_art():
    return '<svg class="hero-art" viewBox="0 0 240 150" role="img" aria-label="Ghost SMS routing illustration"><defs><linearGradient id="art" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#22d3ee"/><stop offset="1" stop-color="#8b5cf6"/></linearGradient></defs><circle cx="174" cy="74" r="59" fill="rgba(99,102,241,.13)"/><path d="M96 34h94a18 18 0 0 1 18 18v42a18 18 0 0 1-18 18h-41l-22 17v-17H96a18 18 0 0 1-18-18V52a18 18 0 0 1 18-18" fill="url(#art)"/><path d="M102 60h75M102 76h54M102 92h40" stroke="white" stroke-width="7" stroke-linecap="round"/><circle cx="59" cy="89" r="27" fill="#111d31" stroke="#5ee6ff" stroke-width="2"/><path d="M47 82a14 14 0 0 1 25 8v11l-4-2-4 2-4-2-4 2-4-2v-8a12 12 0 0 1 12-12" fill="none" stroke="#a5f3fc" stroke-width="2.4" stroke-linecap="round"/></svg>'
