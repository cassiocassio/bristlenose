"""Build docs/mockups/azure-d4-and-deployment.html from the native proposal renders.

The PNGs come from AzureScenarioRenderTests (d4Label, wrongDeployment), run with
TEST_RUNNER_BN_AZURE_PROPOSAL_VISUAL=1: the real Settings pane, sidebar row and
diagnostic popover, today's words beside the proposed ones, rendered in one run.
"""

from __future__ import annotations

import html
from pathlib import Path

HERE = Path(__file__).parent
REPO = HERE.parents[1]
OUT = REPO / "docs/mockups/azure-d4-and-deployment.html"
PNG = "../../experiments/azure-scenarios/proposals/"
THEME = ["bristlenose/theme/tokens.css", "bristlenose/theme/tokens-typography.css",
         "bristlenose/theme/colors/palette-default.css"]

D4_CASES = [
    ("deploymentNotFound", "Deployment name wrong (404 DeploymentNotFound)",
     "The case that started D4: the label says the key is bad, the sentence under it says the key is fine."),
    ("wrongURLPasted", "Wrong URL pasted (generic 404)",
     "Same sentence, same contradiction. Azure answers a portal URL, a classic URL and an http endpoint the same way."),
    ("keyRejected", "Key rejected (401)",
     "Included in D4 on purpose: Azure's own 401 says “invalid subscription key or wrong API endpoint”, so the key is never certain."),
    ("noScheme", "Endpoint without https://",
     "Decided before any request is sent; today it is also labelled “Invalid key”."),
    ("unreachable", "Nothing answers (mistyped resource)",
     "Unchanged by D4 as rendered: this is the “Unavailable” status, not “Invalid key”. The design lists host-not-found under D4; see question 2."),
]


# Sub-question 2: the "Unavailable" cases. (fixture, title, narrow changes it?, note)
Q2_CASES = [
    ("unreachable", "Mistyped resource name (host not found)", True,
     "The one case here that is a setting the researcher got wrong, and it never clears by waiting. "
     "Today: orange \u201cUnavailable\u201d and \u201cCheck your connection\u201d, which sends them to their Wi-Fi, not the address."),
    ("timedOut", "Check timed out", False,
     "Usually a slow network or a busy Azure; trying again usually works. Not a setting to change."),
    ("throttled", "Azure throttling (429)", False,
     "Azure answered, so the app is connected. \u201cNot connected\u201d would sit over \u201cYour key is fine, try again in a minute\u201d: "
     "the same contradiction D4 removes, moved somewhere else."),
    ("outage", "Azure outage (503)", False,
     "Azure answered with an error; connected, Azure at fault. Waiting is the fix."),
]


def pic(stem: str, cls: str) -> str:
    return (f'<picture><source srcset="{PNG}{stem}-dark.png" media="(prefers-color-scheme: dark)">'
            f'<img class="{cls}" src="{PNG}{stem}-light.png" alt="{html.escape(stem)}"></picture>')


def run_pic(stem: str) -> str:
    return (f'<picture><source srcset="{PNG}{stem}-dark-sidebar.png" media="(prefers-color-scheme: dark)">'
            f'<img class="row" src="{PNG}{stem}-light-sidebar.png" alt="{stem} sidebar"></picture>'
            f'<picture><source srcset="{PNG}{stem}-dark-popover.png" media="(prefers-color-scheme: dark)">'
            f'<img class="pop" src="{PNG}{stem}-light-popover.png" alt="{stem} popover"></picture>')


def frame(caption: str, tag: str, body: str) -> str:
    return (f'<figure class="frame"><figcaption><span class="dots"></span>{html.escape(caption)}'
            f'<span class="tag {tag}">{tag}</span></figcaption>{body}</figure>')


def main() -> None:
    css = "\n".join(f"/* ════ {p} ════ */\n" + (REPO / p).read_text(encoding="utf-8") for p in THEME)
    d4 = []
    for stem, title, note in D4_CASES:
        d4.append(
            f'<section><h3>{html.escape(title)}</h3><div class="row">'
            + frame("Settings ▸ LLM Provider (Mac)", "today", pic(f"today-{stem}", "pane"))
            + frame("Settings ▸ LLM Provider (Mac)", "proposed", pic(f"d4-{stem}", "pane"))
            + f'</div><div class="commentary"><p>{html.escape(note)}</p></div></section>')
    q2 = []
    for stem, title, narrow_changes, note in Q2_CASES:
        q2.append(
            f'<section><h3>{html.escape(title)}</h3><div class="row">'
            + frame("Today", "today", pic(f"today-{stem}", "pane"))
            + frame("Wide: every Unavailable reads Not connected", "proposed", pic(f"wide-{stem}", "pane"))
            + frame("Narrow: only a setting the researcher got wrong", "proposed" if narrow_changes else "today",
                    pic(f"{'wide' if narrow_changes else 'today'}-{stem}", "pane"))
            + f'</div><div class="commentary"><p>{html.escape(note)}</p></div></section>')
    deploy = ('<div class="row">'
              + frame("Sidebar row and its popover (Mac)", "today", run_pic("deploy-today"))
              + frame("Option A: shipped words", "proposed", run_pic("deploy-a"))
              + frame("Option B: an Azure sentence (S2)", "proposed", run_pic("deploy-b"))
              + "</div>")
    page = f"""<!doctype html>
<html lang="en" data-color-theme="default"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Azure D4 and wrong deployment</title>
<style>
{css}
/* ════ page chrome (not product) ════ */
:root {{ color-scheme: light dark; }}
body {{ margin:0; padding:24px; font-family:var(--bn-font-body); background:var(--bn-colour-bg); color:var(--bn-colour-text); }}
header, .key, .commentary, table {{ max-width:1100px; }}
.key {{ font-family:var(--bn-font-mono); font-size:12px; color:var(--bn-colour-muted); }}
.commentary {{ border-left:3px solid var(--bn-colour-border); padding:8px 16px; margin:12px 0;
  background:repeating-linear-gradient(135deg, transparent 0 8px, color-mix(in srgb, var(--bn-colour-border) 25%, transparent) 8px 9px); }}
.commentary::before {{ content:"Commentary"; display:block; font-family:var(--bn-font-mono); font-size:11px; color:var(--bn-colour-muted); }}
.commentary p, .commentary li {{ margin:4px 0; }}
h2 {{ font-size:var(--bn-text-title); font-weight:var(--bn-weight-emphasis); margin:40px 0 4px; border-top:1px solid var(--bn-colour-border); padding-top:16px; }}
h3 {{ font-size:var(--bn-text-heading); font-weight:var(--bn-weight-emphasis); margin:24px 0 8px; }}
.row {{ display:flex; flex-wrap:wrap; gap:16px; align-items:flex-start; }}
.frame {{ margin:0; border:1px solid var(--bn-colour-border); border-radius:10px; overflow:hidden; background:var(--bn-colour-bg); box-shadow:0 1px 3px var(--bn-colour-shadow); }}
.frame figcaption {{ display:flex; gap:8px; align-items:center; padding:6px 10px; font-size:12px; background:var(--bn-colour-hover); border-bottom:1px solid var(--bn-colour-border); }}
.dots {{ width:34px; height:10px; background:radial-gradient(circle at 5px 5px,#ff5f57 4px,transparent 5px),radial-gradient(circle at 17px 5px,#febc2e 4px,transparent 5px),radial-gradient(circle at 29px 5px,#28c840 4px,transparent 5px); }}
.tag {{ margin-left:auto; font-family:var(--bn-font-mono); font-size:11px; }}
.tag.today {{ color:var(--bn-colour-muted); }} .tag.proposed {{ color:#b25000; }}
img {{ display:block; }} img.pane {{ width:440px; }} img.row {{ width:290px; }}
img.pop {{ width:360px; border-top:1px solid var(--bn-colour-border); }}
table {{ border-collapse:collapse; font-size:13px; margin:8px 0; }}
td, th {{ border:1px solid var(--bn-colour-border); padding:6px 8px; text-align:left; vertical-align:top; }}
code {{ font-family:var(--bn-font-mono); font-size:12px; }}
@media (max-width: 700px) {{ body {{ padding:16px; }} img.pane, img.row, img.pop {{ width:100%; }} }}
</style></head><body>
<header><h1>Azure: D4 and the wrong-deployment run</h1>
<p class="key">Framed boxes are the app's own views, rendered off-screen by AzureScenarioRenderTests
(d4Label, wrongDeployment) with fake settings; only the words differ between today and proposed.
Hatched boxes are commentary. Follows your light or dark setting. Nothing here is built; both are owner calls.</p></header>

<h2>1. D4: the Azure status label</h2>
<div class="commentary">
<p><b>Proposal</b> (<code>docs/design-azure-connection.md</code> §6, L1): on any Azure failure the label reads
<b>Not connected</b> instead of <b>Invalid key</b>. It is chosen from the failure's sentence key, so <code>ProviderStatus</code>
gains no case, the red dot stays, and other providers keep “Invalid key”. VoiceOver must speak the same label
(<code>ValidationAnnouncement</code> builds it from the status alone today).</p>
<p><b>Cost:</b> one new key in 21 locales (frames here patch the English value for the render only).</p>
</div>
{"".join(d4)}

<h2>1b. The \u201cUnavailable\u201d cases (D4's sub-question)</h2>
<div class="commentary">
<p><b>What is being decided.</b> D4 changes the red \u201cInvalid key\u201d label. These four cases carry a different,
orange label, \u201cUnavailable\u201d, because the app learned nothing about the key. Should any of them also read
\u201cNot connected\u201d?</p>
<p><b>Wide</b> relabels all four. Cheap (the label follows the status), but it calls a throttled or failing Azure
\u201cnot connected\u201d when it answered, and it puts the same words under two dot colours (red for D4's cases, orange here).
<b>Narrow</b> relabels only a host that cannot be found, the one case that is the researcher's setting; it needs the
label chosen from the failure, not the status. <b>Neither</b> keeps today's \u201cUnavailable\u201d for all four.</p>
<p><b>Context that matters more than the label:</b> for a mistyped resource the sentence is the bigger problem.
\u201cCouldn't reach Azure OpenAI. Check your connection.\u201d points at the network; the design's S6,
\u201cCouldn't find that endpoint. Check the address.\u201d, points at the fix. That is a new string, not drawn here.</p>
<p><b>Recommendation:</b> Neither for now. D4 fixes the contradiction a researcher actually sees; these four are honest
as \u201cUnavailable\u201d, and the mistyped resource is better fixed by S6 than by its label.</p>
</div>
{"".join(q2)}

<h2>2. A run with a wrong deployment name</h2>
{deploy}
<div class="commentary">
<p><b>Why it says “Something went wrong” today.</b> The pre-run check stops the run before its events log opens,
so the Mac sorts the failure from the printed output. The line reads <code>Azure OpenAI rejected (Deployment
'research-gpt41mini' not found)</code>, the terminal wraps it after <code>not</code>, and no pattern in
<code>PipelineRunner.categoriseFailure</code> matches either form. A rejected key at the same check is already right
(“Your Azure OpenAI key was rejected.”).</p>
<p><b>Option A, no new words.</b> One pattern, <code>deployment '[^']*' not\\s+found</code>, sends it to Model unavailable.
The sentence is true but its remedy is for other providers: “Choose another” model, where Azure's fix is the
deployment name. It does point at the right Settings pane.</p>
<p><b>Option B, an Azure sentence.</b> The same pattern, plus an Azure leaf at <code>FailureMessage</code>'s
extension point using the design's sentence S2, with the name read from the line. One new key in 21 locales;
pairs with D4's string batch.</p>
<p>Either way the sidebar row still reads “Run failed” and the category under the sentence becomes
“Model unavailable”. Neither needs Python changes. The fuller fix, the pre-run check writing a structured cause
the Mac reads instead of the text, is a larger change and not drawn.</p>
</div>

<h2>Questions</h2>
<div class="commentary"><ol>
<li><b>D4:</b> decided yes (4 Dec). Still to confirm: the 401 (a rejected key) included?</li>
<li><b>The \u201cUnavailable\u201d cases</b> (section 1b): wide, narrow, or neither? (Recommended: neither, and S6 for the mistyped resource.)</li>
<li><b>Wrong deployment:</b> A now (no new words, fits the reliability phase), B with the D4 strings, or both in sequence?</li>
</ol>
<table><tr><th>Key</th><th>English</th><th>Needed by</th></tr>
<tr><td><code>desktop.llmSettings.status.notConnected</code></td><td>Not connected (the 21 translations already exist as <code>accounts.notConnected</code>)</td><td>D4, decided 4 Dec</td></tr>
<tr><td><code>desktop.llmSettings.validation.azureHostNotFound</code> (proposed name)</td><td>Couldn\u2019t find that endpoint. Check the address.</td><td>S6, optional</td></tr>
<tr><td><code>desktop.pipeline.failure.azureDeploymentNotFound</code> (proposed name)</td><td>No deployment named “{{{{name}}}}” on this resource. Key and endpoint are fine; check the name.</td><td>Option B</td></tr>
</table></div>
</body></html>
"""
    OUT.write_text(page, encoding="utf-8")
    print(f"wrote {OUT.relative_to(REPO)}")


if __name__ == "__main__":
    main()
