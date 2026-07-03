#!/usr/bin/env python3.13
"""Build ui-docs-odyssey-learner.html with ELI5, examples, and hover terms."""
import re
from pathlib import Path
from odyssey_learner_parts import all_sections
from odyssey_diagrams import all_diagram_css

DOCS = Path(__file__).resolve().parents[2]
OUT = DOCS / "output" / "html" / "learners" / "ui-docs-odyssey-learner.html"
SKILL = Path.home() / ".claude/skills/ui/SKILL.md"

EXTRA_CSS = """
    .learn-hint {
      display: flex; align-items: flex-start; gap: 10px;
      background: #EFF6FF; border: 1px solid #BFDBFE; border-radius: 8px;
      padding: 12px 16px; margin-bottom: 24px; font-size: calc(14px * var(--font-scale));
    }
    .term-demo {
      border-bottom: 1px dashed var(--accent); color: var(--accent); font-weight: 500;
    }
    .term {
      position: relative; display: inline;
      border-bottom: 1px dashed var(--accent);
      color: #1D4ED8; font-weight: 500; cursor: help;
    }
    .term-label { color: inherit; }
    .term-tip {
      display: none; position: absolute; bottom: calc(100% + 10px); left: 50%;
      transform: translateX(-50%); width: min(320px, 85vw);
      background: #111827; color: #F3F4F6; padding: 12px 14px; border-radius: 10px;
      font-size: calc(13px * var(--font-scale)); font-weight: 400; line-height: 1.55;
      z-index: 200; box-shadow: 0 12px 32px rgba(0,0,0,0.25); text-align: left;
      pointer-events: none;
    }
    .term-tip strong { color: #93C5FD; font-weight: 600; }
    .term-tip::after {
      content: ''; position: absolute; top: 100%; left: 50%; margin-left: -6px;
      border: 6px solid transparent; border-top-color: #111827;
    }
    .term:hover .term-tip, .term:focus .term-tip, .term:focus-within .term-tip {
      display: block;
    }
    @media (hover: none) {
      .term:active .term-tip { display: block; }
    }
    .eli5 {
      background: linear-gradient(135deg, #FFFBEB 0%, #FEF3C7 100%);
      border: 1px solid #FDE68A; border-left: 4px solid #F59E0B;
      border-radius: 10px; padding: 16px 20px; margin: 24px 0;
    }
    .eli5-header {
      display: flex; align-items: center; gap: 8px;
      font-size: calc(13px * var(--font-scale)); font-weight: 700;
      text-transform: uppercase; letter-spacing: 0.05em; color: #B45309;
      margin-bottom: 8px;
    }
    .eli5 p { margin: 0; font-size: calc(15px * var(--font-scale)); color: #78350F; line-height: 1.65; }
    .example-box {
      background: #F0FDF4; border: 1px solid #BBF7D0; border-radius: 10px;
      padding: 16px 20px; margin: 24px 0;
    }
    .example-label {
      font-size: calc(11px * var(--font-scale)); font-weight: 700;
      text-transform: uppercase; letter-spacing: 0.06em; color: #16A34A;
      margin-bottom: 8px;
    }
    .example-box h4 {
      margin: 0 0 12px; font-size: calc(17px * var(--font-scale)); color: #14532D;
    }
    .example-box p, .example-box ul, .example-box ol { margin: 0 0 8px; color: #166534; }
    .example-box li { margin-bottom: 6px; }
    .example-box code { background: #DCFCE7; }
    #term-float-tip {
      display: none; position: fixed; z-index: 10000;
      max-width: 320px; background: #111827; color: #F3F4F6;
      padding: 12px 14px; border-radius: 10px; font-size: 13px; line-height: 1.55;
      box-shadow: 0 12px 32px rgba(0,0,0,0.3); pointer-events: none;
    }
"""

EXTRA_JS = """
    // Mobile-friendly floating tooltip for terms
    (function() {
      let floatTip = document.getElementById('term-float-tip');
      if (!floatTip) {
        floatTip = document.createElement('div');
        floatTip.id = 'term-float-tip';
        document.body.appendChild(floatTip);
      }
      document.querySelectorAll('.term').forEach(el => {
        const show = () => {
          const tip = el.querySelector('.term-tip');
          if (!tip) return;
          floatTip.innerHTML = tip.innerHTML;
          floatTip.style.display = 'block';
          const r = el.getBoundingClientRect();
          let left = r.left + r.width/2 - 160;
          left = Math.max(8, Math.min(left, window.innerWidth - 328));
          floatTip.style.left = left + 'px';
          floatTip.style.top = Math.max(8, r.top - floatTip.offsetHeight - 12) + 'px';
        };
        const hide = () => { floatTip.style.display = 'none'; };
        el.addEventListener('mouseenter', show);
        el.addEventListener('focus', show);
        el.addEventListener('mouseleave', hide);
        el.addEventListener('blur', hide);
        el.addEventListener('touchstart', (e) => { e.preventDefault(); show(); }, {passive:false});
      });
      document.addEventListener('touchstart', (e) => {
        if (!e.target.closest('.term')) floatTip.style.display = 'none';
      });
    })();
"""

def repair_download_edits(html: str) -> str:
    """Fix prior builds that injected </body> replacement into downloadEdits()."""
    return re.sub(
        r"(\+ content\.innerHTML \+ )'\\n<script>.*?</script>\n</body>\\n</html>';",
        r"\1'\\n</body>\\n</html>';",
        html,
        count=1,
        flags=re.DOTALL,
    )


def extract_infra(skill_text: str) -> str:
    start = skill_text.index("<!-- WYSIWYG Edit Bar")
    end = skill_text.index("```\n\n### What the Widget Contains")
    block = skill_text[start:end].strip()
    if block.startswith("```html"):
        block = block[7:]
    if block.endswith("```"):
        block = block[:-3]
    return block.strip()


def read_template() -> str:
    """Use existing HTML head/layout up to article, or minimal template."""
    p = OUT
    if p.exists():
        text = p.read_text(encoding='utf-8', errors='replace')
        # Extract from DOCTYPE to article open
        a = text.find('<article class="docs-content" id="article">')
        b = text.find('</article>', a)
        if a != -1 and b != -1:
            head = text[:a + len('<article class="docs-content" id="article">')]
            tail = text[b:]
            head = re.sub(
                r'<title>.*?</title>',
                '<title>Odyssey Learner - Serverless Query Processing Explained</title>',
                head,
                count=1,
                flags=re.DOTALL,
            )
            head = re.sub(
                r'placeholder="[^"]*"',
                'placeholder="Search topics... (press /)"',
                head,
                count=1,
            )
            if EXTRA_CSS.strip() not in head:
                head = head.replace('</style>', EXTRA_CSS + all_diagram_css() + '\n  </style>')
            if '#datafusion-prep' not in head:
                head = head.replace(
                    '<a href="#foundations" class="sidebar-link nested">Workers &amp; Threads</a>\n',
                    '<a href="#foundations" class="sidebar-link nested">Workers &amp; Threads</a>\n'
                    '        <div class="sidebar-section-title">Meeting prep</div>\n'
                    '        <a href="#datafusion-prep" class="sidebar-link">DataFusion (full course)</a>\n'
                    '        <a href="#df-checklist" class="sidebar-link nested">E. Professor\'s pointers</a>\n'
                    '        <a href="#df-zero" class="sidebar-link nested">A. Start here</a>\n'
                    '        <a href="#df-prof-answers" class="sidebar-link nested">Homework answers</a>\n'
                    '        <a href="#df-meeting-cheat" class="sidebar-link nested">Meeting script</a>\n',
                )
            tail = repair_download_edits(tail)
            return head, tail
    raise SystemExit('Could not parse existing HTML template')


def main():
    head, tail = read_template()
    skill = SKILL.read_text(encoding='utf-8')
    infra = extract_infra(skill)
    extra_kb = '''
    document.addEventListener('keydown', e => {
      if ((e.ctrlKey || e.metaKey) && e.key === 'e') { e.preventDefault(); openEditor(); }
      if (e.key === 'Escape') {
        if (typeof isEditing !== 'undefined' && isEditing) { cancelEdits(); return; }
        const modal = document.getElementById('ui-editor-modal');
        if (modal && modal.style.display !== 'none') { closeSourceEditor(); return; }
      }
      if ((e.ctrlKey || e.metaKey) && e.key === '0') { e.preventDefault(); fs = 1; adjSize(0); }
    });
'''
    infra = infra.replace('</script>', extra_kb + '\n</script>', 1)

    content = all_sections()
    result = head + '\n' + content + '\n' + tail
    result = repair_download_edits(result)

    # Inject extra JS before the final </body> only (not inside downloadEdits strings)
    if EXTRA_JS.strip() not in result:
        idx = result.rfind('</body>')
        if idx != -1:
            inject = '<script>' + EXTRA_JS + '</script>\n'
            result = result[:idx] + inject + result[idx:]

    # Ensure infra is present (if tail lost it)
    if 'id="ui-toolbar"' not in result:
        result = result.replace('</body>', infra + '\n</body>')

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(result, encoding='utf-8')
    print(f'Wrote {OUT} ({len(result)} bytes)')


if __name__ == '__main__':
    main()
