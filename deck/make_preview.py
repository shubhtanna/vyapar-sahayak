"""Build deck/preview.html (all slides on one page) to eyeball layout before exporting."""
import json
import pathlib

root = pathlib.Path(__file__).resolve().parent
deck = json.loads((root / "project" / "deck.json").read_text(encoding="utf-8"))
css = (root / "project" / "deck.css").read_text(encoding="utf-8")
base = """* { margin: 0 }
body { font: 32px/1.2 sans-serif; background:#777; }
body > section { width: 1920px !important; height: 1080px !important; overflow: hidden !important;
  box-sizing: border-box !important; position: relative; isolation: isolate; margin-bottom: 40px !important; }
section[hidden], aside, noscript { display: none !important }
p, li, h1, h2, h3, td, th { overflow-wrap: break-word; text-wrap: pretty }
table { width: 100%; border-collapse: separate; border-spacing: 0; border: solid #0003; border-width: 2px 0 0 2px }
th, td { padding: .35em .6em; text-align: left; border: solid #0003; border-width: 0 2px 2px 0 }
th { font-weight: 600 }
.anim { animation: none !important; }
"""
links = "".join(f'<link rel="stylesheet" href="{f["href"]}">' for f in deck["faces"].values() if "href" in f)
slides = "\n".join((root / "project" / "slides" / f"{i}.html").read_text(encoding="utf-8") for i in deck["order"])
html = f"<!doctype html><html><head><meta charset='utf-8'>{links}<style>{base}\n{css}</style></head><body>{slides}</body></html>"
(root / "preview.html").write_text(html, encoding="utf-8")
print("wrote", root / "preview.html", len(deck["order"]), "slides")
