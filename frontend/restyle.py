"""Run from the frontend folder: python3 restyle.py"""
from pathlib import Path
import sys

CSS = r""":root { --desk:#dce3e6; --paper:#fff; --ink:#1b2a3a; --soft:#566575; --line:#c5d0d6; --blue:#2747b8; --mark:#ffe066;
  color-scheme: light; font-family:'Atkinson Hyperlegible', system-ui, sans-serif; }
* { box-sizing: border-box; }
[hidden] { display: none !important; }
body { margin:0; background:var(--desk); color:var(--ink); line-height:1.5; }
#root { width:100%; max-width:none; margin:0; border:0; text-align:left; }
h1 { font-family:Literata, serif; font-size:2rem; margin:12px 0 20px; color:var(--ink); }
a { color:var(--blue); }
button { font:inherit; padding:7px 14px; border-radius:8px; border:1px solid var(--line); background:var(--paper); color:var(--ink); cursor:pointer; transition:border-color .15s, transform .1s; }
button:hover:not(:disabled) { border-color:var(--blue); }
button:active:not(:disabled) { transform:scale(.97); }
button:disabled { opacity:.45; cursor:default; }
input, select, textarea { font:inherit; color:var(--ink); background:var(--paper); border:1px solid var(--line); border-radius:8px; }
:focus-visible { outline:2px solid var(--blue); outline-offset:2px; }
.page { max-width:760px; margin:0 auto; padding:32px 20px; }
.meta { color:var(--soft); font-size:.9rem; }
.error { color:#a32d2d; } .warn { color:#8a4b12; } .ok { color:#17683f; }
.books { list-style:none; padding:0; }
.books li { display:flex; flex-wrap:wrap; align-items:center; gap:12px; background:var(--paper); padding:16px 20px; margin:10px 0; border-radius:4px 12px 12px 4px; border-left:6px solid var(--blue); }
.books strong { flex:1; font-family:Literata, serif; }
.reader-bar { background:var(--paper); border-bottom:1px solid var(--line); }
.reader-title { font-family:Literata, serif; }
.reader-body { grid-template-columns:minmax(0,1.3fr) minmax(360px,1fr); }
.pdf-pane { background:var(--desk); padding:20px; }
.react-pdf__Page { box-shadow:0 8px 28px #1b2a3a26; }
.react-pdf__Page canvas { animation:fade .25s ease-out; }
.side-pane { background:var(--paper); border-left:1px solid var(--line); }
.tabs { display:flex; border-bottom:1px solid var(--line); }
.tabs button { flex:1; border:0; border-radius:0; border-bottom:3px solid transparent; }
.tabs button[aria-selected="true"] { border-bottom-color:var(--blue); font-weight:700; }
.tab-body { flex:1; min-height:0; display:flex; flex-direction:column; }
.explain { flex:1; max-height:none; border:0; padding:18px 22px; }
.turns { padding:18px 22px; }
.math-text { font-family:Literata, serif; line-height:1.75; max-width:68ch; }
.question { background:#eaeefb; padding:10px 14px; border-radius:12px 12px 2px 12px; margin-bottom:10px; }
.source { border-left-color:var(--mark); }
.source[open] > :not(summary) { animation:fade .25s ease-out; }
.source blockquote { background:#fff6c7; padding:8px 12px; margin-left:0; }
.composer { border-top-color:var(--line); }
.chip { background:#eaeefb; }
.thinking { animation:pulse 1.4s ease-in-out infinite; }
.textLayer span.evidence { background:linear-gradient(#ffd60066,#ffd60066) no-repeat left / 100% 100%; animation:sweep .7s ease-out; }
@keyframes sweep { from { background-size:0 100%; } }
@keyframes fade { from { opacity:0; } }
@keyframes pulse { 50% { opacity:.4; } }
@media (max-width:800px) { .reader { height:auto; } .reader-body { grid-template-columns:1fr; } .side-pane { height:80vh; } }
@media (prefers-reduced-motion:reduce) { * { animation:none !important; transition:none !important; } }
"""

HIGHLIGHT = r"""  const [layer, setLayer] = useState(0)

  // mark the quoted evidence on the page, ignoring spaces and punctuation
  useEffect(() => {
    const spans = Array.from(document.querySelectorAll<HTMLElement>('.pdf-frame .textLayer span'))
      .filter((s) => s.childElementCount === 0)
    spans.forEach((s) => s.classList.remove('evidence'))
    const squash = (t: string) => t.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '')
    const parts = spans.map((s) => squash(s.textContent ?? ''))
    const target = squash(quote ?? '')
    const start = target.length >= 10 ? parts.join('').indexOf(target) : -1
    if (start < 0) return
    let at = 0
    spans.forEach((s, i) => {
      const end = at + parts[i].length
      if (parts[i] && end > start && at < start + target.length) {
        s.classList.add('evidence')
      }
      at = end
    })
    spans.find((s) => s.classList.contains('evidence'))?.scrollIntoView({ block: 'center' })
  }, [quote, layer])
"""

PATCHES = {
    "src/main.tsx": [
        ("import './index.css'\n",
         "import './index.css'\nimport '@fontsource/literata'\nimport '@fontsource/atkinson-hyperlegible'\n"
         "import '@fontsource/atkinson-hyperlegible/700.css'\nimport './theme.css'\n"),
    ],
    "index.html": [("<title>frontend</title>", "<title>Leuko</title>")],
    "src/components/PdfViewer.tsx": [
        ("import { useState } from 'react'", "import { useEffect, useState } from 'react'"),
        ("  page: number\n", "  page: number\n  quote?: string\n"),
        ("{ url, page, onPageCount }", "{ url, page, quote, onPageCount }"),
        ("  return (\n", HIGHLIGHT + "\n  return (\n"),
        ("width={Math.max(width, 200)}",
         "width={Math.max(width, 200)} onRenderTextLayerSuccess={() => setLayer((n) => n + 1)}"),
    ],
    "src/pages/Reader.tsx": [
        ("  const paneRef",
         "  const [tab, setTab] = useState<'explain' | 'doubts'>('explain')\n"
         "  const [mark, setMark] = useState<{ page: number; quote: string } | null>(null)\n  const paneRef"),
        ("page={page} onPageCount", "page={page} quote={mark?.page === page ? mark.quote : undefined} onPageCount"),
        ('<aside className="side-pane">',
         '<aside className="side-pane">\n'
         '          <div className="tabs" role="tablist">\n'
         "            <button role=\"tab\" aria-selected={tab === 'explain'} onClick={() => setTab('explain')}>Explain</button>\n"
         "            <button role=\"tab\" aria-selected={tab === 'doubts'} onClick={() => setTab('doubts')}>Doubts</button>\n"
         "          </div>\n"
         "          <div className=\"tab-body\" hidden={tab !== 'explain'}>"),
        ("<ChatPanel bookId={bookId} page={page} onGoToPage={goTo} />",
         "</div>\n          <div className=\"tab-body\" hidden={tab !== 'doubts'}>\n"
         "            <ChatPanel bookId={bookId} page={page} onGoToPage={(p, quote) => {\n"
         "              setMark(quote ? { page: p, quote } : null)\n              goTo(p)\n            }} />\n"
         "          </div>"),
    ],
    "src/components/ChatPanel.tsx": [
        ("onGoToPage: (page: number) => void", "onGoToPage: (page: number, quote?: string) => void"),
        ("  async function send()",
         "  useEffect(() => {\n    endRef.current?.scrollIntoView({ block: 'nearest' })\n  }, [turns])\n\n  async function send()"),
        ('<p className="meta">Thinking…</p>', '<p className="meta thinking">Reading the book…</p>'),
        ("onGoToPage(s.pdf_page)", "onGoToPage(s.pdf_page, s.quote)"),
    ],
}

if Path("src/theme.css").exists():
    sys.exit("Already applied: src/theme.css exists.")

results = {}
for name, edits in PATCHES.items():
    text = Path(name).read_text(encoding="utf-8")
    for old, new in edits:
        if text.count(old) != 1:
            sys.exit(f"Nothing changed. {name}: expected exactly one {old!r}")
        text = text.replace(old, new)
    results[name] = text

for name, text in results.items():
    Path(name).write_text(text, encoding="utf-8")
Path("src/theme.css").write_text(CSS, encoding="utf-8")
print("Restyle applied.")