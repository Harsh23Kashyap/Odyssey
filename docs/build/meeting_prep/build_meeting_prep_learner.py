#!/usr/bin/env python3
"""Build ui-odyssey-datafusion-meeting-prep.html — zero-to-hero primer."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any

from meeting_prep_data import HERO_STATS, MEETING_TOPICS, PIPELINE_EDGES, PIPELINE_NODES
from meeting_prep_zero_primer import CHART_DECODER, PRIMER_PARTS, STUDY_SCHEDULE

DOCS = Path(__file__).resolve().parents[2]
OUT = DOCS / "output" / "html" / "decks" / "ui-odyssey-datafusion-meeting-prep.html"
LEARNER_CSS_SRC = DOCS / "output" / "html" / "learners" / "ui-docs-odyssey-learner.html"
SKILL = Path.home() / ".claude/skills/ui/SKILL.md"

PIPELINE_NODE_LABELS: dict[str, str] = {
    "manifest": "manifest.yaml",
    "generator": "generate_data",
    "parquet": "Parquet",
    "runner": "benchmark_runner",
    "analyze": "analyze_run",
    "combine": "combine_runs",
    "training": "training CSV",
    "ridge": "fit_cost_v1",
    "predict": "evaluate",
    "dashboard": "dashboard_v2",
}

EXEC_DASHBOARD_BASE = "../dashboards/dashboard_exec.html"

EXTRA_CSS = """
    details.accordion {
      border: 1px solid var(--border);
      border-radius: 10px;
      margin: 12px 0;
      background: #FFFFFF;
      overflow: hidden;
    }
    details.accordion > summary {
      cursor: pointer;
      padding: 14px 18px;
      font-size: calc(15px * var(--font-scale));
      font-weight: 600;
      list-style: none;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }
    details.accordion > summary::-webkit-details-marker { display: none; }
    details.accordion > summary::after {
      content: '';
      width: 8px; height: 8px;
      border-right: 2px solid var(--text-secondary);
      border-bottom: 2px solid var(--text-secondary);
      transform: rotate(45deg);
      transition: transform 0.15s;
      flex-shrink: 0;
    }
    details.accordion[open] > summary::after { transform: rotate(-135deg); }
    details.accordion[open] > summary {
      border-bottom: 1px solid var(--border);
      background: var(--sidebar-bg);
    }
    details.accordion .accordion-body {
      padding: 16px 18px 18px;
      font-size: calc(14px * var(--font-scale));
    }
    details.accordion.nested {
      margin: 8px 0 0;
      border-radius: 8px;
    }
    .pill-row { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
    .pill-link {
      display: inline-flex;
      align-items: center;
      padding: 4px 12px;
      border-radius: 100px;
      font-size: calc(12px * var(--font-scale));
      font-weight: 600;
      text-decoration: none;
      background: #EFF6FF;
      border: 1px solid #BFDBFE;
      color: var(--accent);
      transition: background 0.15s, border-color 0.15s;
    }
    .pill-link:hover { background: #DBEAFE; border-color: #93C5FD; color: var(--link-hover); }
    .kpi-row {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 16px;
      margin: 24px 0 32px;
    }
    .kpi-row .stat-card.tone-success .num { color: var(--success); }
    .kpi-row .stat-card.tone-info .num { color: var(--tip); }
    .section-nav {
      width: 100%;
      max-width: 360px;
      margin-bottom: 24px;
      padding: 10px 14px;
      font-size: calc(14px * var(--font-scale));
      border: 1px solid var(--border);
      border-radius: 8px;
      background: #FFFFFF;
      color: var(--text);
    }
    .section-nav:focus { outline: none; border-color: var(--accent); box-shadow: 0 0 0 3px rgba(37,99,235,0.1); }
    .pipeline-svg {
      width: 100%;
      margin: 24px 0;
      border: 1px solid var(--border);
      border-radius: 12px;
      background: #FAFBFC;
      overflow-x: auto;
    }
    .pipeline-svg svg { display: block; max-width: 100%; height: auto; }
    .pipeline-svg .pipe-box {
      fill: #FFFFFF;
      stroke: #2563EB;
      stroke-width: 1.5;
    }
    .pipeline-svg .pipe-label {
      font-size: 10px;
      fill: #1F2937;
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    }
    .pipeline-svg .pipe-edge {
      stroke: #9CA3AF;
      stroke-width: 1.5;
      fill: none;
      marker-end: url(#pipe-arrow);
    }
    .mini-bar-chart {
      width: 100%;
      max-height: 200px;
      margin: 16px 0;
      border: 1px solid var(--border);
      border-radius: 8px;
      background: #FAFBFC;
      padding: 8px;
    }
    .mini-bar-chart .bar-label {
      font-size: 10px;
      fill: #6B7280;
    }
    .mini-bar-chart .bar-value {
      font-size: 9px;
      fill: #374151;
    }
    .scale-line-chart {
      width: 100%;
      margin: 24px 0;
      border: 1px solid var(--border);
      border-radius: 12px;
      background: #FAFBFC;
      padding: 8px;
    }
    .topic-card {
      border: 1px solid var(--border);
      border-radius: 12px;
      margin: 16px 0;
      overflow: hidden;
      background: #FFFFFF;
    }
    .topic-card-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 16px 20px;
      background: var(--sidebar-bg);
      border-bottom: 1px solid var(--border);
      font-size: calc(17px * var(--font-scale));
      font-weight: 600;
    }
    .topic-card-body { padding: 20px; }
    .comp-grid.results-grid { grid-template-columns: repeat(2, 1fr); }
    .story-lead {
      font-size: calc(18px * var(--font-scale));
      line-height: 1.65;
      color: var(--text);
      margin: 0 0 24px;
      max-width: 720px;
    }
    .eli5 {
      background: #FFFBEB;
      border: 1px solid #FDE68A;
      border-left: 4px solid #F59E0B;
      border-radius: 10px;
      padding: 16px 20px;
      margin: 24px 0;
      font-size: calc(15px * var(--font-scale));
      line-height: 1.65;
      color: #78350F;
    }
    .eli5-label {
      font-size: calc(12px * var(--font-scale));
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: #B45309;
      margin-bottom: 8px;
    }
    .character-card {
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 20px;
      margin: 16px 0;
      background: var(--sidebar-bg);
    }
    .character-card h4 { margin: 0 0 8px; font-size: calc(17px * var(--font-scale)); }
    .character-card .role {
      font-size: calc(12px * var(--font-scale));
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--accent);
      margin-bottom: 8px;
    }
    .act-card {
      border-left: 3px solid var(--accent);
      padding: 12px 0 12px 20px;
      margin: 20px 0;
    }
    .act-card h4 { margin: 0 0 8px; }
    .act-card .file-tag {
      font-family: 'JetBrains Mono', monospace;
      font-size: calc(12px * var(--font-scale));
      color: var(--text-secondary);
      margin-bottom: 8px;
    }
    .timeline {
      border-left: 2px solid var(--border);
      margin: 24px 0;
      padding-left: 24px;
    }
    .timeline-item {
      position: relative;
      margin-bottom: 24px;
      padding-bottom: 8px;
    }
    .timeline-item::before {
      content: '';
      position: absolute;
      left: -31px;
      top: 6px;
      width: 12px;
      height: 12px;
      border-radius: 50%;
      background: var(--accent);
      border: 2px solid #FFFFFF;
    }
    .timeline-item strong { display: block; margin-bottom: 4px; }
    .exec-card {
      border: 1px solid var(--border);
      border-radius: 12px;
      margin: 20px 0;
      overflow: hidden;
    }
    .exec-card-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 14px 20px;
      background: var(--sidebar-bg);
      border-bottom: 1px solid var(--border);
    }
    .exec-card-header h3 { margin: 0; font-size: calc(18px * var(--font-scale)); }
    .exec-card-body { padding: 20px; }
    .exec-card-body dl { margin: 12px 0 0; }
    .exec-card-body dt {
      font-weight: 600;
      font-size: calc(13px * var(--font-scale));
      color: var(--text-secondary);
      margin-top: 12px;
    }
    .exec-card-body dd { margin: 4px 0 0; }
    .remember-box {
      background: #EFF6FF;
      border-radius: 8px;
      padding: 12px 16px;
      margin-top: 12px;
      font-size: calc(14px * var(--font-scale));
    }
    .read-order { margin: 16px 0; padding-left: 20px; }
    .read-order li { margin-bottom: 8px; }
    .villain-box {
      background: #FEF2F2;
      border: 1px solid #FECACA;
      border-radius: 12px;
      padding: 20px;
      margin: 24px 0;
    }
    .villain-box h4 { margin: 0 0 8px; color: #DC2626; }
    .study-schedule {
      border: 1px solid var(--border);
      border-radius: 12px;
      overflow: hidden;
      margin: 24px 0;
    }
    .study-schedule table { margin: 0; }
    .section-template {
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 24px;
      margin: 32px 0;
      background: #FFFFFF;
    }
    .section-template h3 {
      margin: 0 0 16px;
      font-size: calc(20px * var(--font-scale));
      padding-bottom: 12px;
      border-bottom: 1px solid var(--border);
    }
    .meeting-line-box {
      background: #F0FDF4;
      border: 1px solid #BBF7D0;
      border-left: 4px solid #16A34A;
      border-radius: 8px;
      padding: 12px 16px;
      margin: 16px 0;
      font-size: calc(14px * var(--font-scale));
    }
    .quiz-box {
      background: #F5F3FF;
      border: 1px solid #DDD6FE;
      border-radius: 8px;
      padding: 12px 16px;
      margin: 16px 0;
      font-size: calc(14px * var(--font-scale));
    }
    .worked-example {
      background: #F8FAFC;
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 16px;
      margin: 16px 0;
    }
    .worked-example .example-label {
      font-size: calc(12px * var(--font-scale));
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--text-secondary);
      margin-bottom: 8px;
    }
    .chart-decoder-card {
      border: 1px solid var(--border);
      border-radius: 10px;
      margin: 16px 0;
      overflow: hidden;
    }
    .chart-decoder-card .chart-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      padding: 12px 16px;
      background: var(--sidebar-bg);
      border-bottom: 1px solid var(--border);
    }
    .chart-decoder-card .chart-header h4 { margin: 0; }
    .chart-decoder-card .chart-body { padding: 16px; }
    .chart-decoder-card dl { margin: 0; }
    .chart-decoder-card dt {
      font-weight: 600;
      font-size: calc(12px * var(--font-scale));
      color: var(--text-secondary);
      margin-top: 8px;
    }
    .chart-decoder-card dd { margin: 2px 0 0; font-size: calc(14px * var(--font-scale)); }
    .quote-pill {
      display: inline-block;
      background: #EFF6FF;
      border: 1px solid #BFDBFE;
      border-radius: 6px;
      padding: 4px 10px;
      font-size: calc(13px * var(--font-scale));
      font-weight: 600;
      color: #1D4ED8;
      margin-top: 8px;
    }
    .part-header {
      margin: 48px 0 24px;
      padding-top: 24px;
      border-top: 2px solid var(--border);
    }
    .part-header h2 { margin: 0 0 8px; }
    .part-header p { margin: 0; color: var(--text-secondary); }
    @media (max-width: 768px) {
      .kpi-row { grid-template-columns: 1fr 1fr; }
      .comp-grid.results-grid { grid-template-columns: 1fr; }
    }
"""

PAGE_SCRIPTS = """
    function copyCode(btn) {
      const code = btn.previousElementSibling.textContent;
      navigator.clipboard.writeText(code);
      const orig = btn.innerHTML;
      btn.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" style="vertical-align:-2px"><polyline points="20 6 9 17 4 12"/></svg> Copied';
      setTimeout(() => btn.innerHTML = orig, 2000);
    }

    const sections = document.querySelectorAll('#article > section, .section-template');
    const sidebarLinks = document.querySelectorAll('.sidebar-link');
    const sectionObserver = new IntersectionObserver(entries => {
      entries.forEach(e => {
        if (e.isIntersecting) {
          const id = e.target.id;
          sidebarLinks.forEach(l => l.classList.toggle('active', l.getAttribute('href') === '#' + id));
          document.querySelectorAll('.right-rail-link').forEach(l => {
            l.classList.toggle('active', l.getAttribute('href') === '#' + id);
          });
          const nav = document.getElementById('section-nav');
          if (nav && nav.value !== id) nav.value = id;
        }
      });
    }, { rootMargin: '-80px 0px -70% 0px' });
    sections.forEach(s => sectionObserver.observe(s));

    window.addEventListener('scroll', () => {
      const h = document.documentElement.scrollHeight - window.innerHeight;
      document.getElementById('progress').style.width = h > 0 ? (window.scrollY / h * 100) + '%' : '0%';
    });

    document.getElementById('search').addEventListener('input', e => {
      const q = e.target.value.toLowerCase();
      sections.forEach(sec => {
        sec.style.display = !q || sec.textContent.toLowerCase().includes(q) ? '' : 'none';
      });
    });

    document.getElementById('section-nav').addEventListener('change', e => {
      const el = document.getElementById(e.target.value);
      if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });

    document.addEventListener('keydown', e => {
      if (e.key === '/' && document.activeElement.tagName !== 'INPUT' && document.activeElement.tagName !== 'SELECT') {
        e.preventDefault();
        document.getElementById('search').focus();
      }
      if ((e.ctrlKey || e.metaKey) && e.key === 'e') {
        e.preventDefault();
        if (typeof openEditor === 'function') openEditor();
      }
      if (e.key === 'Escape') {
        if (typeof isEditing !== 'undefined' && isEditing) { cancelEdits(); return; }
        const modal = document.getElementById('ui-editor-modal');
        if (modal && modal.style.display !== 'none') { closeSourceEditor(); return; }
      }
      if ((e.ctrlKey || e.metaKey) && e.key === '0') {
        e.preventDefault();
        if (typeof fs !== 'undefined' && typeof adjSize === 'function') { fs = 1; adjSize(0); }
      }
    });

    const h2s = document.querySelectorAll('.section-template[id], #intro, #meeting-faq, .part-header h2');
    const rail = document.getElementById('right-rail-links');
    h2s.forEach(h => {
      const a = document.createElement('a');
      a.href = '#' + h.id;
      a.className = 'right-rail-link';
      a.textContent = h.textContent;
      a.style.paddingLeft = h.tagName === 'H3' ? '24px' : '12px';
      rail.appendChild(a);
    });
"""


def esc(s: Any) -> str:
    return html.escape(str(s), quote=True)


def extract_infra(skill_text: str) -> str:
    start = skill_text.index("<!-- WYSIWYG Edit Bar")
    end = skill_text.index("```\n\n### What the Widget Contains")
    block = skill_text[start:end].strip()
    if block.startswith("```html"):
        block = block[7:]
    if block.endswith("```"):
        block = block[:-3]
    return block.strip()


def read_base_css() -> str:
    text = LEARNER_CSS_SRC.read_text(encoding="utf-8", errors="replace")
    start = text.index("<style>") + len("<style>")
    end = text.index("</style>", start)
    css = text[start:end]
    cut = css.find("\n    .learn-hint")
    if cut != -1:
        css = css[:cut]
    return css.strip()


def pill_link(href: str, label: str) -> str:
    return f'<a class="pill-link" href="{esc(href)}">{esc(label)}</a>'


def metric_pill(metric_id: str) -> str:
    return pill_link(f"#metric-{metric_id}", metric_id)


def dash_pill(html_id: str, label: str | None = None) -> str:
    return pill_link(f"#dash-{html_id}", label or f"#{html_id}")


def exp_pill(exp_id: str, label: str | None = None) -> str:
    return pill_link(f"#exp-{exp_id}", label or exp_id)


def script_pill(script_id: str, label: str | None = None) -> str:
    return pill_link(f"#script-{script_id}", label or script_id)


def dash_external_link(html_id: str, label: str = "Open in dashboard") -> str:
    return (
        f'<a class="pill-link" href="{esc(DASHBOARD_V2_BASE)}#{esc(html_id)}" '
        f'target="_blank" rel="noopener">{esc(label)}</a>'
    )


def callout(kind: str, title: str, body: str) -> str:
    icons = {
        "info": '<svg class="callout-icon" viewBox="0 0 24 24" fill="none" stroke="#2563EB" stroke-width="2"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/></svg>',
        "success": '<svg class="callout-icon" viewBox="0 0 24 24" fill="none" stroke="#16A34A" stroke-width="2"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg>',
        "warning": '<svg class="callout-icon" viewBox="0 0 24 24" fill="none" stroke="#D97706" stroke-width="2"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>',
    }
    return (
        f'<div class="callout {esc(kind)}">'
        f'{icons.get(kind, icons["info"])}'
        f'<div><strong>{esc(title)}</strong><p style="margin:8px 0 0">{body}</p></div>'
        f'</div>'
    )


def node_ranks() -> dict[str, int]:
    ranks = {n["id"]: 0 for n in PIPELINE_NODES}
    changed = True
    while changed:
        changed = False
        for edge in PIPELINE_EDGES:
            nr = ranks[edge["from"]] + 1
            if nr > ranks[edge["to"]]:
                ranks[edge["to"]] = nr
                changed = True
    return ranks


def render_pipeline_svg() -> str:
    ranks = node_ranks()
    by_rank: dict[int, list[str]] = {}
    for node in PIPELINE_NODES:
        rid = node["id"]
        by_rank.setdefault(ranks[rid], []).append(rid)

    box_w, box_h = 100, 36
    rank_gap, node_gap = 56, 14
    pad = 20
    max_per_rank = max(len(v) for v in by_rank.values())
    height = pad * 2 + max_per_rank * box_h + (max_per_rank - 1) * node_gap
    max_rank = max(by_rank)
    width = pad * 2 + (max_rank + 1) * box_w + max_rank * rank_gap

    positions: dict[str, tuple[float, float]] = {}
    for rank, ids in sorted(by_rank.items()):
        x = pad + rank * (box_w + rank_gap)
        stack_h = len(ids) * box_h + (len(ids) - 1) * node_gap
        y0 = (height - stack_h) / 2
        for i, nid in enumerate(ids):
            y = y0 + i * (box_h + node_gap)
            positions[nid] = (x, y)

    parts = [
        f'<svg class="pipeline-svg" viewBox="0 0 {width:.0f} {height:.0f}" width="100%" role="img" '
        f'aria-label="Benchmark to dashboard pipeline">',
        '<defs><marker id="pipe-arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">'
        '<path d="M0,0 L8,4 L0,8 Z" fill="#9CA3AF"/></marker></defs>',
    ]

    for edge in PIPELINE_EDGES:
        x1, y1 = positions[edge["from"]]
        x2, y2 = positions[edge["to"]]
        sx = x1 + box_w
        sy = y1 + box_h / 2
        tx = x2
        ty = y2 + box_h / 2
        mx = (sx + tx) / 2
        parts.append(
            f'<path class="pipe-edge" d="M{sx:.1f},{sy:.1f} L{mx:.1f},{sy:.1f} L{mx:.1f},{ty:.1f} L{tx:.1f},{ty:.1f}"/>'
        )

    for nid, (x, y) in positions.items():
        label = PIPELINE_NODE_LABELS.get(nid, nid)
        parts.append(f'<rect class="pipe-box" x="{x:.1f}" y="{y:.1f}" width="{box_w}" height="{box_h}" rx="4"/>')
        parts.append(
            f'<text class="pipe-label" x="{x + box_w / 2:.1f}" y="{y + 22:.1f}" text-anchor="middle">{esc(label)}</text>'
        )

    parts.append("</svg>")
    return f'<div class="pipeline-svg">{"".join(parts)}</div>'


def render_mini_bar_chart(chart_data: dict[str, Any]) -> str:
    categories = chart_data["categories"]
    series = chart_data["series"][0]
    values = [float(v) for v in series["data"]]
    y_label = chart_data.get("yLabel", "")
    name = series.get("name", "")
    max_val = max(values) if values else 1.0
    width, height = 320, 160
    left, right, top, bottom = 44, 12, 24, 36
    plot_w = width - left - right
    plot_h = height - top - bottom
    n = len(categories)
    bar_gap = 8
    bar_w = (plot_w - bar_gap * (n - 1)) / max(n, 1)

    parts = [
        f'<svg class="mini-bar-chart" viewBox="0 0 {width} {height}" width="100%" role="img" '
        f'aria-label="{esc(y_label)}">',
        f'<text x="{left}" y="14" font-size="11" fill="#6B7280">{esc(y_label)}</text>',
        f'<line x1="{left}" y1="{top + plot_h}" x2="{left + plot_w}" y2="{top + plot_h}" stroke="#E5E7EB"/>',
    ]
    for i, (cat, val) in enumerate(zip(categories, values)):
        bh = (val / max_val) * plot_h if max_val else 0
        x = left + i * (bar_w + bar_gap)
        y = top + plot_h - bh
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" rx="3" fill="#2563EB"/>')
        parts.append(
            f'<text class="bar-label" x="{x + bar_w / 2:.1f}" y="{top + plot_h + 14}" text-anchor="middle">{esc(cat)}</text>'
        )
        parts.append(
            f'<text class="bar-value" x="{x + bar_w / 2:.1f}" y="{y - 4:.1f}" text-anchor="middle">{esc(val)}</text>'
        )
    if name:
        parts.append(f'<text x="{width - right}" y="14" font-size="10" fill="#374151" text-anchor="end">{esc(name)}</text>')
    parts.append("</svg>")
    return "".join(parts)


def render_scale_line_chart() -> str:
    categories = SCALE_LINE_CHART["categories"]
    series_list = SCALE_LINE_CHART["series"]
    colors = ["#2563EB", "#DC2626"]
    width, height = 420, 220
    left, right, top, bottom = 52, 16, 28, 40
    plot_w = width - left - right
    plot_h = height - top - bottom
    all_vals = [v for s in series_list for v in s["data"]]
    max_val = max(all_vals) if all_vals else 1.0
    n = len(categories)

    def x_at(i: int) -> float:
        if n <= 1:
            return left + plot_w / 2
        return left + i * plot_w / (n - 1)

    def y_at(val: float) -> float:
        return top + plot_h - (val / max_val) * plot_h

    parts = [
        f'<svg class="scale-line-chart" viewBox="0 0 {width} {height}" width="100%" role="img" '
        f'aria-label="Median runtime by row scale">',
        '<text x="8" y="16" font-size="11" fill="#6B7280">Median runtime (ms) by row scale</text>',
        f'<line x1="{left}" y1="{top + plot_h}" x2="{left + plot_w}" y2="{top + plot_h}" stroke="#E5E7EB"/>',
    ]
    for tick in (0, 0.5, 1.0):
        y = top + plot_h * (1 - tick)
        label = f"{max_val * tick:.0f}"
        parts.append(f'<text x="{left - 6}" y="{y + 3}" font-size="9" fill="#9CA3AF" text-anchor="end">{esc(label)}</text>')
        parts.append(f'<line x1="{left}" y1="{y}" x2="{left + plot_w}" y2="{y}" stroke="#F3F4F6"/>')

    for si, series in enumerate(series_list):
        color = colors[si % len(colors)]
        pts = " ".join(f"{x_at(i):.1f},{y_at(v):.1f}" for i, v in enumerate(series["data"]))
        parts.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="2.5" stroke-linecap="round"/>')
        for i, v in enumerate(series["data"]):
            cx, cy = x_at(i), y_at(v)
            parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="3.5" fill="#FFFFFF" stroke="{color}" stroke-width="2"/>')
        lx = left + plot_w - 90 + si * 90
        parts.append(f'<line x1="{lx}" y1="18" x2="{lx + 16}" y2="18" stroke="{color}" stroke-width="2.5"/>')
        parts.append(f'<text x="{lx + 20}" y="21" font-size="10" fill="#374151">{esc(series["name"])}</text>')

    for i, cat in enumerate(categories):
        parts.append(
            f'<text x="{x_at(i):.1f}" y="{top + plot_h + 16}" font-size="10" fill="#6B7280" text-anchor="middle">{esc(cat)}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def render_hero_kpis() -> str:
    cards = []
    for stat in HERO_STATS:
        tone = stat.get("tone", "")
        tone_cls = f" tone-{tone}" if tone else ""
        cards.append(
            f'<div class="stat-card{tone_cls}"><div class="num">{esc(stat["value"])}</div>'
            f'<div class="label">{esc(stat["label"])}</div></div>'
        )
    return f'<div class="kpi-row">{"".join(cards)}</div>'


def eli5_box(text: str) -> str:
    return (
        f'<div class="eli5"><div class="eli5-label">Plain English</div>'
        f'<p style="margin:0">{text}</p></div>'
    )


def exec_link(html_id: str, label: str = "Open in exec brief") -> str:
    return (
        f'<a class="pill-link" href="{esc(EXEC_DASHBOARD_BASE)}#{esc(html_id)}" '
        f'target="_blank" rel="noopener">{esc(label)}</a>'
    )


def render_code_block(command: str | None) -> str:
    if not command:
        return ""
    return f"""
          <div class="code-wrapper">
            <pre class="code-block">{esc(command)}</pre>
            <button class="copy-btn" onclick="copyCode(this)" type="button">Copy</button>
          </div>"""


def render_example_block(example: dict[str, str] | None) -> str:
    if not example:
        return ""
    path_html = ""
    if example.get("path"):
        path_html = f'<p style="margin:0 0 8px;font-size:calc(13px * var(--font-scale))"><code>{esc(example["path"])}</code></p>'
    return f"""
          <div class="worked-example">
            <div class="example-label">{esc(example.get("label", "Real example"))}</div>
            {path_html}
            <pre class="code-block" style="margin:0;white-space:pre-wrap">{esc(example.get("snippet", ""))}</pre>
          </div>"""


def render_table(table: dict[str, Any] | None) -> str:
    if not table:
        return ""
    headers = table.get("headers", [])
    rows = table.get("rows", [])
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body = ""
    for row in rows:
        body += "<tr>" + "".join(f"<td>{cell}</td>" if "<" in str(cell) else f"<td>{esc(cell)}</td>" for cell in row) + "</tr>"
    return f"""
          <table class="docs-table">
            <thead><tr>{head}</tr></thead>
            <tbody>{body}</tbody>
          </table>"""


def render_chart_decoder_cards() -> str:
    cards = []
    for ch in CHART_DECODER:
        cards.append(f"""
          <div class="chart-decoder-card" id="chart-{esc(ch["id"])}">
            <div class="chart-header">
              <h4>{esc(ch["title"])}</h4>
              {exec_link(ch["id"])}
            </div>
            <div class="chart-body">
              <dl>
                <dt>X-axis</dt><dd>{esc(ch["x_axis"])}</dd>
                <dt>Y-axis</dt><dd>{esc(ch["y_axis"])}</dd>
                <dt>One point</dt><dd>{esc(ch["one_point"])}</dd>
              </dl>
              <div class="quote-pill">Quote: {esc(ch["quote"])}</div>
              <div class="meeting-line-box" style="margin-top:12px"><strong>Say:</strong> {esc(ch["meeting_line"])}</div>
            </div>
          </div>""")
    return "".join(cards)


def render_primer_section(sec: dict[str, Any]) -> str:
    paras = "".join(f"<p>{p}</p>" for p in sec.get("paragraphs", []))
    charts = ""
    if sec.get("charts"):
        charts = render_chart_decoder_cards()
    return f"""
          <div class="section-template" id="{esc(sec["id"])}">
            <h3>{esc(sec["title"])}</h3>
            {eli5_box(sec["analogy"])}
            {paras}
            {render_example_block(sec.get("example"))}
            {render_code_block(sec.get("command"))}
            {render_table(sec.get("table"))}
            {charts}
            <div class="meeting-line-box"><strong>In the meeting, say:</strong> {esc(sec["meeting_line"])}</div>
            <div class="quiz-box"><strong>Check yourself:</strong> {esc(sec["quiz"])}</div>
          </div>"""


def render_primer_part(part: dict[str, Any]) -> str:
    sections = "".join(render_primer_section(s) for s in part["sections"])
    return f"""
        <section id="{esc(part["id"])}">
          <div class="part-header">
            <h2>{esc(part["title"])}</h2>
          </div>
          {sections}
        </section>"""


def render_study_schedule() -> str:
    rows = "".join(
        f"<tr><td>Hour {esc(r['hour'])}</td><td>{esc(r['parts'])}</td><td>{esc(r['goal'])}</td></tr>"
        for r in STUDY_SCHEDULE
    )
    return f"""
          <div class="study-schedule">
            <table class="docs-table">
              <thead><tr><th>Hour</th><th>Parts</th><th>Goal</th></tr></thead>
              <tbody>{rows}</tbody>
            </table>
          </div>"""


def render_sidebar() -> str:
    links = ['<a href="#intro" class="sidebar-link">Start + 10-hour plan</a>']
    for part in PRIMER_PARTS:
        links.append(f'<div class="sidebar-section-title">{esc(part["title"].split("—")[0].strip())}</div>')
        for sec in part["sections"]:
            links.append(f'<a href="#{esc(sec["id"])}" class="sidebar-link nested">{esc(sec["title"])}</a>')
    links.append('<div class="sidebar-section-title">Meeting</div>')
    links.append('<a href="#meeting-faq" class="sidebar-link">Professor FAQ</a>')
    return "\n        ".join(links)


def all_section_ids() -> list[tuple[str, str]]:
    items = [("intro", "Start here")]
    for part in PRIMER_PARTS:
        items.append((part["id"], part["title"]))
        for sec in part["sections"]:
            items.append((sec["id"], sec["title"]))
    items.append(("meeting-faq", "Professor FAQ"))
    return items


def render_section_nav() -> str:
    opts = "".join(f'<option value="{esc(sid)}">{esc(label)}</option>' for sid, label in all_section_ids())
    return f'<select class="section-nav" id="section-nav" aria-label="Jump to section">{opts}</select>'


def render_intro() -> str:
    part_ids = "".join(f"<li><a href=\"#{esc(p['id'])}\">{esc(p['title'])}</a></li>" for p in PRIMER_PARTS)
    return f"""
        <section id="intro">
          <div class="hero-meta">
            <span class="badge">Zero to hero</span>
            <span class="badge green">Read top to bottom</span>
            <span class="badge purple">10-hour meeting prep</span>
          </div>
          <h1>Odyssey DataFusion — complete guide from scratch</h1>
          <p class="story-lead">
            You do not need prior knowledge. This document explains every term, every file, every statistic,
            and every chart — using <strong>real examples from this repo</strong>. Read in order before your meeting.
          </p>
          {render_hero_kpis()}
          {callout("info", "Open side-by-side", f'Keep <a href="{EXEC_DASHBOARD_BASE}">dashboard_exec.html</a> open while reading Part 5 (charts) and Part 6 (meeting).')}
          <h2>10-hour study plan</h2>
          <p>Meeting in ~10 hours? Follow this schedule:</p>
          {render_study_schedule()}
          <h2>Document parts</h2>
          <ol class="read-order">{part_ids}</ol>
          {render_pipeline_svg()}
          {callout("warning", "Read this first", "The word <strong>pair</strong> means two things in this project. See section B2 before continuing.")}
        </section>"""


def render_meeting_faq() -> str:
    topics = []
    for topic in MEETING_TOPICS:
        qa = []
        for q in topic.get("qa", []):
            qa.append(
                f'<details class="accordion nested"><summary>They might ask: {esc(q["question"])}</summary>'
                f'<div class="accordion-body"><p>{esc(q["answer"])}</p></div></details>'
            )
        show = exec_link(topic["showHtmlId"], f"Show #{topic['showHtmlId']}") if topic.get("showHtmlId") else ""
        topics.append(
            f'<div class="topic-card" id="topic-{esc(topic["id"])}">'
            f'<div class="topic-card-header"><span>{esc(topic["title"])}</span>{show}</div>'
            f'<div class="topic-card-body">'
            f'{callout("success", "Say this", esc(topic["sayThis"]))}'
            f'{"".join(qa)}</div></div>'
        )
    return f"""
        <section id="meeting-faq">
          <div class="part-header">
            <h2>AE. Professor FAQ</h2>
            <p>Topic-by-topic answers after you finish Parts 0–5.</p>
          </div>
          {"".join(topics)}
        </section>"""


def render_overview() -> str:
    return ""


def render_repo() -> str:
    return ""


def render_experiments() -> str:
    return ""


def render_metrics() -> str:
    return ""


def render_dashboard() -> str:
    return ""


def render_scripts() -> str:
    return ""


def render_results() -> str:
    return ""


def build_html() -> str:
    base_css = read_base_css()
    infra = extract_infra(SKILL.read_text(encoding="utf-8"))
    body = render_intro() + "".join(render_primer_part(p) for p in PRIMER_PARTS) + render_meeting_faq()
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>Odyssey DataFusion — Zero to Hero Guide</title>
  <link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;700&display=swap" rel="stylesheet">
  <style>
{base_css}
{EXTRA_CSS}
  </style>
</head>
<body>
  <main id="ui-content">
    <div class="progress-bar"><div class="progress-fill" id="progress"></div></div>
    <header class="docs-header">
      <a href="#intro" class="logo">
        <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#2563EB" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4M12 8h.01"/></svg>
        DataFusion Guide
      </a>
      <div class="search-wrap">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#9CA3AF" stroke-width="2"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/></svg>
        <input type="search" class="search" id="search" placeholder="Search the guide… (press /)" aria-label="Search">
      </div>
      <span class="badge">local benchmark</span>
    </header>

    <div class="docs-layout">
      <nav class="sidebar" id="sidebar">
        <div class="sidebar-section-title">Guide</div>
        {render_sidebar()}
      </nav>

      <article class="docs-content" id="article">
        <nav class="breadcrumb"><a href="#intro">Zero to hero</a> <span style="color:#D1D5DB">/</span> Odyssey DataFusion</nav>
        {render_section_nav()}
        {body}
      </article>

      <aside class="right-rail" id="right-rail">
        <div class="right-rail-title">On this page</div>
        <div id="right-rail-links"></div>
      </aside>
    </div>
  </main>

{infra}

  <script>
{PAGE_SCRIPTS}
  </script>
</body>
</html>
"""


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    result = build_html()
    OUT.write_text(result, encoding="utf-8")
    print(f"Wrote {OUT} ({len(result)} bytes)")


if __name__ == "__main__":
    main()
