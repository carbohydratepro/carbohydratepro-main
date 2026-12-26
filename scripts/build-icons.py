"""npm ci 後、fonttools[woff]==4.69.1 の環境で実行。生成物もコミットする。"""
import json
import re
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "node_modules/@fortawesome/fontawesome-free"
OUTPUT = ROOT / "static/app/vendor"
icons = json.loads((SOURCE / "metadata/icon-families.json").read_text())
codes = {key: icon["unicode"] for name, icon in icons.items()
         for key in (name, *icon.get("aliases", {}).get("names", []))}
names = set()
for folder in ("app/templates", "auth_app/templates", "templates", "src/ts"):
    for path in (ROOT / folder).rglob("*"):
        if path.suffix in (".html", ".ts"):
            names.update(re.findall(r"\bfa-([a-z0-9-]+)", path.read_text()))
names.difference_update(("lg", "2x"))
css = [
    "/* Font Awesome Free 6.7.2 subset - see fontawesome-LICENSE.txt */",
    ".fas,.far{display:inline-block;font-family:AppIcons;font-style:normal;line-height:1;"
    "font-variant:normal;text-rendering:auto;-webkit-font-smoothing:antialiased}",
    ".fas{font-weight:900}.far{font-weight:400}",
    ".fa-lg{font-size:1.25em;line-height:.05em;vertical-align:-.075em}.fa-2x{font-size:2em}",
]
for style, weight in (("solid", 900), ("regular", 400)):
    file = f"fa-{style}-{weight}.woff2"
    font = TTFont(SOURCE / "webfonts" / file, recalcTimestamp=False)
    used = {int(codes[name], 16) for name in names}
    if style == "solid" and used - font.getBestCmap().keys():
        raise ValueError("Missing solid glyph")
    subsetter = subset.Subsetter()
    subsetter.populate(unicodes=used)
    subsetter.subset(font)
    # OFL の予約名をサブセット名として使わない。
    for record in font["name"].names:
        if record.nameID in (1, 3, 4, 6, 16):
            record.string = ("AppIcons" if record.nameID in (1, 16) else "AppIcons-" + style).encode(record.getEncoding())
    font.save(OUTPUT / file)
    css.append("@font-face{font-family:AppIcons;font-style:normal;font-display:swap;"
               f"font-weight:{weight};src:url('{file}') format('woff2')}}")
css.extend(f'.fa-{name}:before{{content:"\\{codes[name]}"}}' for name in sorted(names))
(OUTPUT / "icons.css").write_text("\n".join(css) + "\n")
