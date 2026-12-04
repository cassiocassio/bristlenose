"""Generate docs/mockups/minimise-quote.html — minimise (park) a quote, playable.

Run:  .venv/bin/python docs/mockups/minimise-quote.gen.py

A UX prototype for the owner's review (handoff of 4 Dec 2026): a minimise
control on the quote card in the Mac and Windows idioms, the minimise and
restore animation with a reduced-motion version, and four places where
minimised quotes can live. Nothing here is built.

The stylesheet is the whole shipped theme (`get_default_css()`, what
`bristlenose serve` sends), so the card, person badge, tag badge, group
heading, today's hidden-quotes badge and the arrival flash are the design
system's own. Icons are Icon.tsx's own map resolved to the installed Lucide
files. Everything new is in the template's own <style>, under "NEW": the
minimise control, the shelf, the pile, the tray and the shade. The `mk-` rules
are page chrome, not product.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ICON_TSX = ROOT / "frontend" / "src" / "components" / "Icon.tsx"
LUCIDE = ROOT / "frontend" / "node_modules" / "lucide-react" / "dist" / "esm" / "icons"
OUT = Path(__file__).with_suffix("").with_suffix(".html")

sys.path.insert(0, str(ROOT))
from bristlenose.stages.s12_render.theme_assets import get_default_css  # noqa: E402


def kebab(component: str) -> str:
    out = re.sub(r"(?<!^)(?=[A-Z])", "-", component)
    out = re.sub(r"(?<=[A-Za-z])(?=[0-9])", "-", out)
    return out.lower()


def lucide_svg(file_name: str, classes: str) -> str:
    """One Lucide icon as Icon.tsx renders it: 1em, non-scaling stroke, decorative."""
    text = (LUCIDE / (file_name + ".mjs")).read_text(encoding="utf-8")
    parts = []
    for tag, attrs in re.findall(r'\[\s*"(\w+)",\s*\{([^}]*)\}\s*\]', text):
        pairs = [(k, v) for k, v in re.findall(r'(\w+):\s*"([^"]*)"', attrs) if k != "key"]
        attr_s = " ".join(k + '="' + v + '"' for k, v in pairs)
        parts.append("<" + tag + " " + attr_s + ' vector-effect="non-scaling-stroke"/>')
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="1em" height="1em" viewBox="0 0 24 24" '
        'fill="none" stroke="currentColor" stroke-width="1.25" stroke-linecap="round" '
        'stroke-linejoin="round" focusable="false" aria-hidden="true" class="lucide lucide-'
        + file_name + " " + classes + '">' + "".join(parts) + "</svg>"
    )


def lucide_version() -> str:
    pkg = json.loads((LUCIDE.parents[2] / "package.json").read_text(encoding="utf-8"))
    return pkg["version"]


def icons_js() -> str:
    """Icon.tsx's own name map, resolved to the installed Lucide files."""
    src = ICON_TSX.read_text(encoding="utf-8")
    body = src[src.index("const ICONS = {"):src.index("} satisfies")]
    table = {}
    for name, comp in re.findall(r"^\s+(\w+): ([A-Z]\w*),", body, re.M):
        f = kebab(comp)
        if (LUCIDE / (f + ".mjs")).exists():
            table[name] = lucide_svg(f, "bn-icon bn-icon-" + name)
    rows = ",\n".join("  " + json.dumps(k) + ": " + json.dumps(v) for k, v in sorted(table.items()))
    return (
        "// GENERATED from frontend/src/components/Icon.tsx and lucide-react " + lucide_version()
        + ": the shipped icon set, not copies.\n"
        "const LUCIDE_ICONS = {\n" + rows + "\n};\n"
        "function ic(name) {\n"
        "  const svg = LUCIDE_ICONS[name]; if (!svg) throw new Error(\"no icon \" + name);\n"
        "  return svg;\n"
        "}\n"
    )


def built_from() -> str:
    return subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True, text=True
    ).stdout.strip()


TEMPLATE_PATH = Path(__file__).with_name("minimise-quote.html.in")


def main() -> None:
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    theme = "/* ════ get_default_css() — the whole shipped theme, as serve sends it ════ */\n"
    theme += get_default_css()
    html = (
        template.replace("/*__THEME__*/", theme)
        .replace("/*__ICONS__*/", icons_js())
        .replace("__BUILT_FROM__", built_from())
    )
    OUT.write_text(html, encoding="utf-8")
    print("wrote", OUT.relative_to(ROOT), len(html), "bytes")


if __name__ == "__main__":
    main()
