# Screen descriptions: a small trial (3 Dec 2026)

_Corrected 3 Dec 2026 after an independent review: the 10-of-10 against 7-of-10 result leans on stale-OCR screens and on questions written after Sonnet's descriptions existed, so the real gap may be 8–9 against 10; two cost figures are also corrected._

Step 6 of the in-app research agent's pre-spike plan. **Experiment only, spike only.** It sends
screen stills to a cloud LLM, which `docs/design-screens.md` §4 (items 2 and 6) rules out for the
product. That rule was crossed here for the spike, on public test data only
(the local Talismanic study, `talismanic-fresh`, public test data). Nothing outside this folder was changed:
the project database was opened `immutable`, and the indexes were read as JSON.

## Headline

- **Sonnet's vision descriptions made visual references findable here.** A local BM25 search
  over the descriptions alone put the right screen first for **10 of 10** questions. Today's OCR
  text alone managed **7 of 10**. On the five purely visual questions ("the blank white page with
  Chrome's banner", "the list of German stores in a side panel"), OCR alone got 3 and Sonnet vision
  got 5. **That gap is probably smaller than it looks.** 4 of the 10 questions target the 3 screens
  (03, 17, 23) whose OCR comes from a different moment than the still (§1), and 2 of OCR's 3 misses
  are on those screens. On a fresh index the result could be 8 or 9 of 10 for OCR against 10 for
  vision. The second question set was also written after Sonnet's descriptions existed and echoes
  their wording (§3), and the search is lexical, so paraphrase was not tested.
- **Cost: $0.0045 a screen, $0.10 for this study's 23 screens** (vision only, `claude-sonnet-4-6`
  at $3/$15 per million tokens). The whole trial spent **$0.1643 (about £0.13)**, against a
  free-count estimate of $0.173.
- **Apple's on-device model accepts images but does not describe them reliably.** Its vision
  descriptions invent things that are not there: headphones on a blank page, mattresses on the
  homepage, shirts for a tea towel. On its own it found 5 of 10. Added to the OCR text it does no
  harm (8 of 10) and adds little. Free and fast (1.6 s a screen), but not good enough to send a
  researcher to a screen.
- **`/usr/bin/fm` could not be used.** Its licence has not been agreed on this Mac, and agreeing
  needs `sudo fm license`. That is the owner's call, so this trial did not do it. The same model was
  reached through the `FoundationModels` framework with a small `swiftc` probe, the route the 3 Dec
  context-size probe took. No settings were changed and no entitlements were requested.

## 1. Screens found

`derive.py` runs the Screens lens's own `derive_screens` on the study's three indexes and its
evidence quotes (`speaker_slots.evidence_quotes`, `shown_text`, `_named_screens`). It uses each
screen's default tab for the still's session and time.

- **23 distinct screens** across 3 sessions: p1 has 9 (IKEA UK, jar to checkout), p2 has 10 (IKEA UK,
  kitchen textiles and dish racks), p3 has 4 (IKEA DE, the BESTÅ planner). 16 screens have quotes
  (56 in all) and 7 have none. That is enough to be useful.
- **The indexes on disk are stale**: `"version": 3`, against `INDEX_VERSION = 5`. `read_index`
  refuses them, and a live serve would delete and re-read them. The shape `derive_screens` needs has
  not changed, so they were loaded directly. One effect shows in the results. Before version 4, a
  slot was read from a frame up to half an interval later than the still shows. So for 3 screens
  the OCR lines describe a later moment than the still:
  - 03: the still is blank, but the OCR has the planner's error dialogue.
  - 17: the still shows "Loading search results", but the OCR has a POÄNG results grid.
  - 23: the still shows the dish-drainer results, but the OCR has the yellow plate-holder page.

  A fresh index would fix that. It flatters vision over the OCR-based sources here by more than
  "slightly": 4 of the 10 questions in §3 target these 3 screens, and 2 of OCR's 3 misses are on
  them (17 came second; 03 was not found).
- The lens's own still cache was not used, because `render_still` writes into the project.
  `ffmpeg` cut the same crop at the same `-ss` time, 1024 px wide, into `stills/` (1.4 MB).

## 2. Descriptions

The instruction (`instructions.txt`) was the same for both models: one or two short lines, the
kind of page first, then the distinctive things. Each screen got four descriptions:

- Sonnet from the still
- Sonnet from the OCR lines alone
- Apple from the still
- Apple from the OCR lines alone

All 92 are side by side in the appendix. Three examples:

| Screen | Sonnet, vision | Apple, vision |
|---|---|---|
| 15, RIKLIG teapot | Product page with mini shopping bag overlay: RIKLIG Teapot (clear glass, black lid, steel infuser, £7)… | product page: coffee cups, clear, black, £7… |
| 16, RINNIG tea towel | Product page: RINNIG tea towel, green/blue striped, 45×60 cm, £3 for a 4-pack… | product page: shirts, striped, blue, green, white, £4… |
| 03, blank planner load | Loading/blank page: Chrome browser with a "Continue where you left off" notification banner… | product page: headphones, black, $19.99, "Shop now" button. |

**What the models did:**

- **Sonnet, vision.** Accurate on the 7 of 23 stills checked by eye (01, 03, 08, 10, 15, 17 and
  23), and consistent with the screen keys on the rest; the other 16 were not checked against the
  still. It names visual
  state as well as text: "loading", "overlay", "cookie consent", "picture-in-picture". It is too
  long, though. **12 of 23 replies hit the 120-token cap**, so "one or two short lines" was ignored.
  Those 12 are cut off mid-sentence, so what they would have said is unknown. A tighter cap or a
  structured schema is needed. Output was about 36% of the vision cost.
- **Sonnet, OCR text.** Good at the kind of page and the product names. It cannot see state or
  pictures, and it inherits the stale-index mismatch above. 10 of 23 replies were capped.
- **Apple, vision.** The `.vision` capability is reported `true`, with a context size of 4,096.
  The descriptions are mostly wrong about what the products are. It often falls back to "product
  page" plus generic colour lists, and on screens 10 and 13 it ran into a repeated list of prices or sizes. It is only
  reliable on prices and a heading or two.
- **Apple, OCR text.** Better than its vision, but it echoes the instruction's field names
  ("product names, what the products are…") and sometimes invents things (screen 2: "headphones,
  black, £49.99" on a delivery page).
- **Example leak (first trial, `fm-try-with-example-prompt.json`).** The first Apple run used the
  brief's example line ("…£24, 'Add to basket', three reviews"). It copied "£24" and "three
  products" onto the delivery page. Any shipped prompt should give the format without concrete
  values. The main runs used the neutral `instructions.txt`.

## 3. Finding the right screen

`resolve.py` is a plain BM25 over one document per screen and source, with diacritics folded and a
light plural stem. No model call is involved: it is the search the Mac would run locally. "OCR"
means the lens's screen name, its heading and the OCR lines on the still.

I wrote the questions. The ground truth comes from looking at the stills and was set before each
set was run. The first set turned out easy for OCR, because the questions share words with what is
on screen. So a second set of purely visual references was added (free: no model calls).

**The second set may be circular.** One person wrote the questions and the answer keys, and set 2
was written after Sonnet's descriptions existed (`sonnet-results.json` was written at 14:10,
`resolve.py` at 14:11). Its wording echoes them: "wooden plate rack" is word for word in Sonnet's
description of screen 23, and "blank… Chrome… banner" matches screen 03. A blind set, written by
someone who has not seen the descriptions, is owed.

| Source | Set 1: top 1 | Set 1: top 3 | Set 2 (visual): top 1 | Set 2 (visual): top 3 | Both: top 1 |
|---|---|---|---|---|---|
| OCR only (today's index) | 4/5 | 5/5 | 3/5 | 3/5 | **7/10** |
| Sonnet vision | 5/5 | 5/5 | 5/5 | 5/5 | **10/10** |
| Sonnet text from OCR | 3/5 | 5/5 | 3/5 | 4/5 | 6/10 |
| Apple vision | 3/5 | 3/5 | 2/5 | 2/5 | 5/10 |
| Apple text from OCR | 2/5 | 3/5 | 2/5 | 2/5 | 4/10 |
| OCR + Sonnet vision | 5/5 | 5/5 | 4/5 | 5/5 | 9/10 |
| OCR + Sonnet text | 4/5 | 5/5 | 3/5 | 4/5 | 7/10 |
| OCR + Apple vision | 5/5 | 5/5 | 3/5 | 3/5 | 8/10 |
| OCR + Apple text | 4/5 | 5/5 | 3/5 | 3/5 | 7/10 |

**Set 1:**

- the screen with the glass teapot with the metal infuser (15)
- the one where the crock pot search was still loading (17)
- the German sale page with the TV benches (5)
- the delivery options screen with express delivery (2)
- the green and blue striped tea towel (16)

**Set 2 (visual):**

- the page with the yellow dish rack (23 or 10)
- the blank white page with Chrome's banner (3)
- the list of German stores in a side panel (8)
- the wooden plate rack (23)
- the cookie pop-up (6 or 9)

Rankings per question are in `resolve-results-first.json` and `resolve-results-visual.json`.

**What it says:**

- A vision description adds what OCR cannot hold: state (loading, blank, a pop-up), layout (a side
  panel) and pictures with no caption (a wooden rack).
- Pasting the description into the OCR document costs a little (10 of 10 alone, 9 of 10 combined):
  long OCR text dilutes the description's few words. Index it as its own field and take the better
  of the two scores, rather than concatenating.
- Text-only descriptions from OCR add nothing over the OCR itself. They summarise the same words.
- **Caveats.** One study (an IKEA web study, where OCR is rich), 23 screens, 10 questions written by
  one person, a simple ranker. A native-app or prototype study, where OCR keys fewer screens, would
  lean harder on vision. The stale index flatters vision: 4 of the 10 questions target the 3
  stale-OCR screens (§1), and on a fresh index OCR alone could reach 8 or 9 of 10. Set 2 may echo
  Sonnet's own words (above). BM25 is lexical: no paraphrase was tested ("lemon squeezer" against
  "citrus juicer"), so whether a model-rewritten query is needed is unknown.

## 4. Tokens, time and cost

| | Input tokens per screen | Output tokens per screen | $ per screen | $ for 23 screens | Mean time |
|---|---|---|---|---|---|
| Sonnet vision (1024 px still) | 951 | 107 (cap 120) | 0.0045 | 0.1025 | 4.1 s |
| Sonnet text from OCR | 356 | 108 (cap 120) | 0.0027 | 0.0618 | 2.6 s |
| Apple vision (on-device) | not measurable* | n/a | 0 | 0 | 1.6 s |
| Apple text from OCR (on-device) | 234 mean, 521 max | n/a | 0 | 0 | 1.7 s |

\* `SystemLanguageModel.tokenCount(for:)` threw on a prompt holding an image attachment, so the
on-device image cost against the 4,096-token window could not be read. Every image call still
fitted.

**Money spent: $0.1643** (about £0.13 at roughly $1.27 to the pound). That was 46 Sonnet calls. The
token counts beforehand used the free `count_tokens` endpoint. Apple's calls are free.

**At the brief's scale.** This study has about 8 distinct screens a session. At 10 to 20 sessions
that is roughly 80 to 160 screens. One vision description each would cost **about $0.35 to $0.70**
at today's default, and less with a 60-token cap, which cuts about $0.0007 a screen. It is a
one-off per screen, not per question. `claude-sonnet-5-5` is priced at $2/$10 in
`bristlenose/llm/pricing.py`, which would make it about a third cheaper. It was not tried.

**A note on "default".** `PROVIDERS["anthropic"].default_model` is `claude-sonnet-4-6`, and that is
the model used here. Project memory says the Claude default follows the latest Sonnet, and the price
table already lists `claude-sonnet-5-5`. Worth checking whether the default is behind.

## 5. What `fm` could and could not do

- **`/usr/bin/fm`** (macOS 27.0, 26A428) has `respond --image <path>`, so the CLI does take images.
  But every command except `fm license` stops at the licence: `fm license --status` says "Not
  agreed". Agreeing applies machine-wide and needs `sudo fm license`. Not done; that is for the
  owner.
- **The same model through `FoundationModels`** (`fmprobe/main.swift`, built with
  `swiftc -O main.swift -o fmprobe/fmprobe`, binary not kept):
  - `SystemLanguageModel.default` reports available, context 4,096, `.vision` true and
    `.guidedGeneration` true.
  - `Attachment(imageURL:)` in a `Prompt` works. All 46 calls succeeded, with greedy sampling and a
    120-token response cap.
  - Private Cloud Compute was not tried. It may need an entitlement, and the brief says request
    none.
- **Quality**, as in §2: it can read prices and a heading, but cannot be trusted to say what a
  product is. Worth re-running when the model or PCC changes, since the probe is free and takes
  77 s for the whole study.

## 6. For the spike

- If vision descriptions are wanted ("the yellow lemon squeezer"), only Sonnet-class vision earned
  it here. That means sending stills to the researcher's provider: a new kind of onward flow,
  which §4 and the open question 19 in `docs/design-agent-standing-orders.md` leave to the owner,
  with a disclosure.
- The free route (Apple on-device) is within §4 item 6 ("a local model"), but its descriptions are
  not good enough today. OCR alone already resolves text-led references well (set 1: 4 of 5 first,
  5 of 5 in the top 3).
- Before any of this, re-read the study's indexes (they are version 3), so the OCR and the still
  are the same moment.
- **Next experiment (free):** re-read the indexes at version 5, have someone who has not seen the
  descriptions write about 20 questions, including paraphrases, and rerun `resolve.py`. Until then
  the vision-over-OCR gap is not a finding.
- **Not shown here:** any non-web study (native app or prototype), and whether a model-rewritten
  query fixes paraphrase.

## Files

- `derive.py`: step 1. Runs the lens's own derivation read-only and writes `screens.json` (each
  screen's key, default still, crop, OCR lines on the still, quotes said there).
- `stills/NN.jpg`: one cropped still per screen, at 1024 px.
- `instructions.txt`: the description instruction both models got.
- `sonnet.py`: `--count` gives the free token estimate; `--run` makes the paid calls and writes
  `sonnet-results.json` (per-call usage).
- `fmprobe/main.swift`, `fm-inputs.json` and `fm-results.json`: the Apple runs.
  `fm-try-with-example-prompt.json` is the first two-screen trial with the brief's example line.
- `resolve.py`: BM25 resolution, `first` or `visual`, writing `resolve-results-*.json`.
- `.gitignore`: keeps `stills/` (participants' screens), `screens.json` (quote text, OCR and
  absolute video paths), `fm-inputs.json` and the `fmprobe` binary out of git. The folder had no
  ignore file when this was first written.


## Appendix: descriptions side by side

Each screen: its key (as the lens names it), the session and still time, then the four descriptions. Sonnet replies that hit the 120-token cap end mid-sentence. `stills/NN.jpg` is the image both vision runs saw.

### 01. `/shoppingcart` (p1, t=904s, 11 quotes, 32 OCR lines)

- **Sonnet, vision:** Shopping bag: IKEA shopping bag page containing one item — KORKEN jar with lid, clear glass, 1 l, £2.50/piece, quantity 2, total £5; delivery options (home delivery to SE4 1LW, Click & collect at Greenwich from £0, Collect near you); order summary panel showing Products £5, Total including VAT £5; "Apply discount code" expander; blue "Continue to checkout" button; payment method icons; Finance Available note.
- **Sonnet, OCR text:** Shopping bag: contains one item — "Jar with lid, clear glass, 1 l" at £2.50/piece (item code 502.135.46); delivery address SE4 1LW; Click & collect option at Greenwich; order total shown as £5; minimum £15 order required for delivery/DPD pick-up; IKEA Family points offer; "Apply discount code" field; "Continue to checkout" button; finance available note.
- **Apple, vision:** product page: mugs, glass mugs, clear, blue, £5, headings, buttons.
- **Apple, OCR text:** Product page: mugs, clear glass, green, £5, £2.50/piece, headings: "Explore what you can get", "Save for later", buttons: "+ Apply discount code", "Continue to checkout".

### 02. `/order/delivery` (p1, t=1008s, 9 quotes, 36 OCR lines)

- **Sonnet, vision:** Checkout – delivery options page on IKEA: postcode field (SE4 1LW); options: Collect from IKEA Store or locker (Free), Collect from partner pick-up point (£2), Selected day parcel delivery – chosen, Thursday 14.05.26 07:00–19:00 (£5), Express delivery (£10); order summary shows 6 items, Products £15, Delivery £5, Total inc VAT £20; "Apply discount code" field; blue "Continue" button;
- **Sonnet, OCR text:** Checkout/delivery options page: delivery or collection method selection for a 6-item IKEA order; postcode SE4 1LW; options include free in-store/locker collect, £2 partner pick-up point, £5 selected day parcel delivery (IKEA Family free over £60), £10 express delivery; order total £20 inc VAT (subtotal £16.67, VAT £3.33); selected slot Thursday 14.05.26 07:00–19:00; discount code field
- **Apple, vision:** delivery: £50.11 WV; product names: IKEA Family, parcel; colours: yellow; prices: £2, £5, £10, £20; headings: Delivery or collect, Continue; buttons: Continue.
- **Apple, OCR text:** Product page: headphones, black, £49.99, headings: "Product", "Specifications", "Reviews", buttons: "Add to cart", "Compare".

### 03. `/addon-app/storageone/besta/web/latest/de/de#/planner` (p3, t=1240s, 5 quotes, 21 OCR lines)

- **Sonnet, vision:** Loading/blank page: Chrome browser with a "Continue where you left off" notification banner at the top; page content has not yet loaded (white/empty).
- **Sonnet, OCR text:** Planner (IKEA BESTA/EKET online planning tool): error modal overlay reading "Die Planung kann nicht geöffnet werden" (the plan cannot be opened), with options "Von Anfang an planen" (plan from scratch) and "Inspirationen ansehen" (view inspirations); background shows planner sidebar with categories Korpusse, Türen & Schubladen, Griffe, Deckplatten, Beine, Raum individuell gestalten; price shown 0.
- **Apple, vision:** product page: headphones, black, $19.99, "Shop now" button.
- **Apple, OCR text:** Product page: BESTA, cabinet doors & drawers, grey, €0.00, headings: BESTA, EKET, Zusammenfassung, buttons: Speichern, ansehen.

### 04. `/p/50213546` (p1, t=772s, 4 quotes, 34 OCR lines)

- **Sonnet, vision:** Product page with add-to-bag confirmation overlay: IKEA KORKEN Jar with lid, clear glass 1l, £2.50, 2 added to bag. "You might also like" panel shows VARDAGEN Measuring cup set of 5 (£5), RINNIG Tea towel white/dark grey (£3/4 pack), IDEALISK Colander stainless steel (£6), KORKEN Strainer/funnel set of 3 (£9), KORKEN Jar
- **Sonnet, OCR text:** Product page (with shopping bag notification overlay): IKEA KORKEN Jar with lid, clear glass 1 l; toast notification confirms 2 KORKEN added to bag with "Continue shopping" and "Go to shopping bag" buttons. Also visible: "You might also like" row featuring VARDAGEN Measuring cup set of 5 ($2.50), RINNIG Tea towel white/dark grey patterned 45×60 cm ($3/4 pack), IDEALISK Colander stainless steel, and
- **Apple, vision:** product page: jars, glass jars, clear, brown, green, beige, blue, white; $2.50, $5, $6, $9, $19; headings: "KORKEN", "You might also like"; buttons: "Add to cart", "View in 360°".
- **Apple, OCR text:** product page: jars, clear glass, 1l, 2.50, "Jar with lid", "Continue shopping", "Go to shopping bag".

### 05. `/cat/st001` (p3, t=1168s, 4 quotes, 69 OCR lines)

- **Sonnet, vision:** Category/sale page (IKEA.de): Heading "Für dich im Preis gesenkt" (price reductions). Products shown: **BESTÅ** TV-Bank black-brown €145 (was €199); **KALLAX** shelf white 77×147cm €49.99 (was €59.99, Bestseller); **HEMNES** vitrine green/white 90×197cm €299 (was €399); **KALLAX** shelf white 112×147cm €79.99
- **Sonnet, OCR text:** Category page (IKEA BESTÅ storage series): search/nav bar with "Was suchst du?", "Räume," "Angebote," "Ideen & Planer." Grid of BESTÅ media storage combinations — TV banks and cabinet combinations in white, black-brown, oak-effect, and walnut-effect finishes, sizes ranging 120–300 cm wide; prices from €19 to €945, most marked "Neuer niedriger Preis" with strikethrough "Vorher" (
- **Apple, vision:** product page: bookshelves, storage units, colours: white, grey, brown, prices: 49€, 79€, 84€, 218€, headings: "Neuer niedriger Preis", buttons: "Jetzt kaufen"
- **Apple, OCR text:** Product page: product names — BESTA mediaaufbewahrung, Aufbewkomb.+Türen, Aufbewahrung mit TV-Bank mit Türen, TV-Bank, skombination, combination, /Schubladen, Türen; what the products are — media storage, TV cabinets; colours — weiß, schwarzbraun, braun; prices — 189.00€, 135.00€, 945.00€, 224.00€, 214.00€,

### 06. `affordable furniture and home inspiration` (p2, t=1128s, 4 quotes, 32 OCR lines)

- **Sonnet, vision:** Homepage (IKEA UK): Cookie consent banner with "Accept all," "Reject all," "Cookie settings" buttons overlaid; navigation bar with Products, Rooms, Offers, Design, Services; category shortcuts including Offers, Storage furniture, Home storage & organisation, Outdoor living, Kitchens, Kitchenware & tableware, Tables & chairs, Living room; promotional banners showing "Discover our latest news for your home" and "Save £40 on MICKE corner desk."
- **Sonnet, OCR text:** IKEA homepage: cookie consent banner overlaying homepage; navigation categories (Storage furniture, Kitchens, Tables & chairs, Living room, Home storage & organisation, Kitchenware & tableware, Outdoor living); promotional teaser "Save £40 on MICKE corner desk"; "Book assembly via Taskrabbit" banner; Accept all / Reject all / Cookie settings buttons.
- **Apple, vision:** product page: mattresses, orange, grey, £199.99, Discover, Save
- **Apple, OCR text:** product page: product names MICKE, what the products are corner desk, colours, headings Discover our latest, buttons Save £40 on MICKE

### 07. `search for` (p2, t=1464s, 4 quotes, 52 OCR lines)

- **Sonnet, vision:** **Content/category hub page:** "Related Content – 11 content results" carousel showing category tiles: Coffee & tea, Tea pots & accessories, Coffee makers & accessories, Mugs & cups, plus how-to ("How to create an ergonomic workspace at home") and idea ("The sweeter side of dorm life") articles; arrow navigation buttons; below, a "Recommended categories" second carousel with category tiles (living, food, decor themes); participant "Martin" visible in picture-in-picture overlay.
- **Sonnet, OCR text:** Search results page: IKEA UK search results for "Kettle"; shows 11 related content results (no direct product matches visible); results filtered into tabs — Category, Idea, How-to; categories shown include Coffee & tea, Tea pots & accessories, Coffee makers & accessories, Mugs & cups; idea/how-to tiles include "How to create an ergonomic workspace at home" and "The sweeter side of dorm life"; delivery services and postcode/store selector visible at top.
- **Apple, vision:** product page: mugs & cups: white, grey, black; headings: "Related Content", "Recommended categories"; buttons: arrows.
- **Apple, OCR text:** Product page: Kettle, kettle, black, £19.99, "Kettle", "Select store".

### 08. `/addon-app/storageone/besta/web/latest/de/de#/summary` (p3, t=1548s, 4 quotes, 26 OCR lines)

- **Sonnet, vision:** Planner / store-selector overlay: IKEA kitchen/storage planner showing a grey cabinet unit; tabs "Produktliste," "Sicherheit," "Montageübersicht"; section "Deine Planung – 5 Produkte"; product SELSVIKEN Tür/Schubladenfront 60×38 cm, 2×, 35,00 €, 70,00 €, in stock Düsseldorf. Overlay lists German store locations: Brinkum,
- **Sonnet, OCR text:** Planner / assembly overview: city selection list (Düsseldorf, Erfurt, Essen, Frankfurt, Freiburg); planning summary showing 5 products; product listed — SELSVIKEN door/drawer front 60×38 cm, 35.00 € each, 2×, total 70.00 €, in stock in Düsseldorf.
- **Apple, vision:** product page: shelves, grey, 70,00€, headings, buttons.
- **Apple, OCR text:** Product page: product names "Tür/Schubladenfront", "Regal & Fach"; products: storage units; colours: none specified; prices: "70,00€", "35.00€"; headings: "Produktliste", "Montageübersicht"; buttons: "1= Regal & Fach".

### 09. `/` (p1, t=504s, 3 quotes, 49 OCR lines)

- **Sonnet, vision:** Homepage: IKEA UK homepage with category tiles (Storage furniture, Home storage and organisation, Outdoor living, Kitchens, Kitchenware & tableware, Tables & chairs, Living room seating, Beds & mattresses, Home textiles & rugs); promotional banners "Shop 1,000s of new products" and "Pack up and get outdoors"; cookie consent overlay with "Accept all," "Reject all," and "Cookie settings" buttons.
- **Sonnet, OCR text:** Homepage: IKEA UK homepage with navigation categories (Outdoor living, Kitchens, Living room seating, Storage furniture, Kitchenware & tableware, Tables & chairs, Beds & mattresses, Home textiles & rugs), promotional banners ("Shop 1,000s of new products", "Pack up and get outdoors"), IKEA Family price tags, store locator postcode field, and a cookie consent overlay with Accept all/Reject all/Cookie settings buttons.
- **Apple, vision:** product page: chairs, tables, sofas, colours: grey, white, black, prices: not visible, headings: "Shop 1,000s of new products", buttons: "More", "Less"
- **Apple, OCR text:** Product page: outdoor living products, outdoor furniture, colours, IKEA Family price, headings, accept/reject buttons.

### 10. `rinnig dish drainer double-sided green 40x31 cm` (p2, t=2088s, 2 quotes, 35 OCR lines)

- **Sonnet, vision:** Shopping bag / cart page (IKEA): items listed are RINNIG Dish-washing brush (bright yellow/off-white, £1), RINNIG Plate holder (yellow, £3), RINNIG Dish drainer (green, £3), and a partially visible RINNIG item (green/blue striped, £3); each has quantity controls, "Save for later," and delete icons. Order summary shows products £18.50, total including VAT £18.50, "Apply discount code" field, and a
- **Sonnet, OCR text:** Shopping bag: IKEA UK cart containing RINNIG dish drainer double-sided green 40x31 cm £18.50, RINNIG plate holder yellow £3, RINNIG tea towel green/blue striped 4-pack 45x60 cm £7, and a glass teapot 0.6 l; order total £18.50; buttons for "Continue to checkout" and "Apply discount code"; IKEA Family points offer; 365-day return policy note.
- **Apple, vision:** product page: dishwash brush, dish drainer, green: £3, £1, £3, £1, £3, £1, £3, £1, £3, £1, £3, £1, £3, £1, £3, £1, £3, £1, £3, £1, £3, £1, £3, £1, £3, £1, £3, £1, £3, £1, £3, £1, £3, £1, £3, £1
- **Apple, OCR text:** Product page: dish drainer, double-sided, green, 40x31 cm; plate holder, yellow; tea towel, green/blue striped, 4 pack, 45x60 cm; teapot, glass, 0.6 l; headings: "Exclusive bathroom furniture & wellness areas", "Order summary", "Continue to checkout"; buttons: "Continue to checkout", "Learn more".

### 11. `/cat/kt001` (p1, t=632s, 1 quotes, 28 OCR lines)

- **Sonnet, vision:** Category page: IKEA "Kitchenware & tableware" section; subcategory icons for Products, Food storage & organisation, Dinnerware, Cookware, Glassware, Coffee & tea, Serveware, Bakeware, Cutlery; promotional banner "4 for 3 on ISTAD resealable bags" with "Shop now" button (blue background), showing colourful resealable bag images.
- **Sonnet, OCR text:** Category page: IKEA Kitchenware & tableware section; subcategory navigation links (Knives & chopping boards, Table linen, Kitchen utensils, Dishwashing, Kitchen textiles, Napkins & napkin holders, Children's kitchenware & tableware, Picnic & on-the-go, Baby bibs bowls and cutlery); promotional banner offering IKEA Family members 4 for 3 on ISTAD resealable bags until 24 May with "Shop now" button
- **Apple, vision:** product page: kitchenware & tableware: product names, products: food storage & organization, dimmers, cookware, glassware, coffee & tea, tableware, bakeware, cutlery; colours: black, white, gold; prices: not visible; headings: Kitchenware & tableware, Shop now; buttons: Shop now.
- **Apple, OCR text:** Product page: knives, chopping boards, colours, prices, headings, buttons.

### 12. `/order/shipping` (p1, t=1028s, 1 quotes, 30 OCR lines)

- **Sonnet, vision:** Checkout page (IKEA): customer information and delivery address form with fields for email, name, and address (postcode SE4 1LW pre-filled); tabs for Personal/Business customer; order summary showing Products £15, Delivery £5, Total inc VAT £20 (subtotal excl. VAT £16.67, VAT 20% £3.33); small jar product thumbnail; "Apply discount code" accordion; links for 365-day return policy and secure shopping.
- **Sonnet, OCR text:** Checkout page: customer information and delivery address form with fields for email, mobile number, first/last name, house/street address, postcode (pre-filled SE4 1LW); order summary showing subtotal £16.67, VAT £3.33, delivery £5, total inc VAT £20; IKEA Family number field, discount code option, SSL security note, 365-day returns policy.
- **Apple, vision:** product page: products, products, white, £20, Order summary, Delivery, Apply discount code.
- **Apple, OCR text:** checkout: product names (none), products (none), colours (none), prices (£15, £5, £20, £16.67, £3.33), headings (Personal, Business customer, Customer information, Delivery, Total Inc VAT, Subtotal, VAT, I have an IKEA Family number, Apply discount code, Delivery address, First name, Last name, House/Flat number and street address, Postcode, Billing address same as delivery address, 365-day worry-free return policy, Secure shopping with SSL data encryption, Show additional

### 13. `/p/s69612088` (p3, t=1224s, 1 quotes, 28 OCR lines)

- **Sonnet, vision:** Product page (IKEA Germany): BESTÅ shelving/storage combination; dimension diagram showing 120 cm wide × 231 cm tall unit with multiple compartments; colour "Eiche weiß lasiert/Lappviken weiß"; 0% financing banner (72.50 €/month); buttons "Personalisiere dein BESTÅ" (3D-Planer), "Lieferung," "Einrichtungshaus," and blue "In den Warenkorb" (Add to basket).
- **Sonnet, OCR text:** Product page (IKEA BESTA storage system): dimensions listed (120 cm, 20 cm, 60 cm, 16 cm, 231 cm, 36 cm, 56 cm), colour "Eiche weiß lasiert/Lappviken weiß", 3D-Planer personalisation link, delivery/stock-check options, "In den Warenkorb" button, IKEA Family 145 points offer.
- **Apple, vision:** product page: bookcase, white, grey, black, 120 cm, 90 cm, 60 cm, 45 cm, 36 cm, 20 cm, 16 cm, 56 cm, 40 cm, 30 cm, 25 cm, 22 cm, 18 cm, 16 cm, 14 cm, 12 cm, 10 cm, 8 cm, 6 cm, 4 cm, 2 cm, 1 cm, 0.
- **Apple, OCR text:** Product page: product names BESTA, products personalised lamp, colours eiche weiß, headings Farbe, 16 cm, 231 cm, 36 cm, 56 cm, buttons In den Warenkorb, Sammle 145 Punkte mit IKEA Family.

### 14. `teapots - kettles & accessories` (p2, t=1508s, 1 quotes, 42 OCR lines)

- **Sonnet, vision:** Category page (IKEA coffee/tea accessories): products include UPPLAGA teapot white £12, BLOMNING tin brown-red/pink £4/2 pack, UPPHETTA coffee/tea maker glass/stainless £10, GLADELIG teapot grey £15, IKEA 365+ coffee/tea maker clear glass £15, BLOMNING coffee/tea tin black £1.50 ("Last chance"), RÖDMULLE tin with bamboo spoon £5, BLOMNING tin off-white £4
- **Sonnet, OCR text:** Search results page: IKEA UK teapots, kettles and accessories category page; products shown include a white teapot 1.2 l ($12), a grey teapot 1.2 l ($10), a brown-red/pink tin with lid £4/2 pack, a coffee/tea maker; filter options on left (Colour, Size, Type, Price, Material, New products, Features, Series, Customer ratings, Last chance); named product lines RÖDMULLE coffee/tea maker in clear glass/stainless
- **Apple, vision:** product page: mugs, cups, containers, black, white, grey, blue, red, yellow, green, orange, pink, prices, headings, compare buttons.
- **Apple, OCR text:** Product page: teapots, teapots, kettles, accessories, white, grey, brown-red/pink, clear, off-white/glass, clear, 1.2 l, 1 l, 10x10x10 cm, 10x10x20 cm, $12, $10, $1.50, $15, sort, colour, size, type, more options, price, material, new products, compare, features, series, customer ratings, last chance, rödmulle,

### 15. `riklig glass teapot height: 10 cm` (p2, t=1540s, 1 quotes, 33 OCR lines)

- **Sonnet, vision:** Product page (IKEA UK) with mini shopping bag overlay: main product is **RIKLIG Teapot** (clear glass, black lid, steel infuser, £7); overlay lists recently added/bag items — **BEHÖVA** measuring jug £1, **BUMERANG** hangers £5/8pk, **BEVARA** sealing clips £2, **ISTAD** resealable bags £3/30pk, **RINNIG** tea towels £3/4pk, **BLANDA
- **Sonnet, OCR text:** Shopping bag / cart page: contains multiple IKEA items — RIKLIG Teapot £7, RINNIG Tea towel white/dark grey/patterned 45x60cm £3/4 pack, BLANDA Serving bowl clear glass 20cm, UPPHETTA Coffee/tea maker glass/stainless steel 1l £10, IDEALISK Grater stainless steel, PRICKIG Microwave lid grey 26cm, Resealable bag patterned/green 6/
- **Apple, vision:** product page: coffee cups, clear, black, £7, "What are you looking for?", "Continue shopping", "Go to shopping bag".
- **Apple, OCR text:** Product page: product names RIKLIG glass, RINNIG, RIKLIC, BLANDA, UPPHETTA, IDEALISK, PRICKIG; products teapot, tea towel, serving bowl, coffee/tea maker, grater, microwave lid; colours patterned/green, white/dark, grey/patterned, clear, grey; prices $3, $30, $3, £7, $10, €7; headings Products, Choos‹, How tc; buttons Go to shopping bag, Continue shopping, All media.

### 16. `rinnig tea towel green/blue striped 45x60 cm` (p2, t=1564s, 1 quotes, 31 OCR lines)

- **Sonnet, vision:** Product page (IKEA UK): RINNIG tea towel, green/blue striped, 45×60 cm, £3 for a 4-pack; 214 reviews (3.5 stars); options for Delivery and Store collection; quantity selector, add-to-bag button, "Continue shopping" button; "RINNIG was added to your shopping" and "You might also like" panel visible top right; Google Meet overlay with participant "Martin" bottom left.
- **Sonnet, OCR text:** Product page: RINNIG tea towel (green/blue striped, 45x60 cm, 4-pack) on IKEA UK; "added to your shopping bag" confirmation banner; IKEA Family free delivery prompt; "You might also like" section showing a black sink container and a green dish drainer; "More from the RINNIG series" showing a plate holder and a patterned apron; buttons: **Go to shopping bag** and **Continue shopping**.
- **Apple, vision:** product page: shirts, striped, blue, green, white, £4, "RINNIG", "Continue shopping".
- **Apple, OCR text:** Product page: RINNIG tea towel, green/blue striped, 45x60 cm; kitchen textiles; RINNIG; £5 delivery; Go to shopping bag.

### 17. `/search` (p1, t=608s, 0 quotes, 49 OCR lines)

- **Sonnet, vision:** Search results page (loading state): IKEA GB site; search box contains "crock pot"; spinner and "Loading search results" text; no products displayed yet.
- **Sonnet, OCR text:** Category/search results page: filters panel on left (colour, type, price, material, category, series, features, customer ratings, suitable for, recommended age); results show SUNDVIK Hinged wardrobes, POÄNG Rocking-chair in white ($39), black-brown/Gunnared ($180) and birch veneer/Knisa light ($110), and EKORRE Rocking-moose red/rubberwood; PAX frames and PAX interior organisers listed as filter options; promotional banner for new outdoor products
- **Apple, vision:** search results: crock pot, kitchenware, white, no prices, headings: "Loading search results", buttons: search icon.
- **Apple, OCR text:** product page: rocking-chair, desk, chests of drawers, storage furniture, colours: white, black-brown/Gunnared, birch veneer/Knisa light, red/rubberwood, blue, beige, prices: $39, $180, $110, headings: Storage furniture, Features, Customer ratings, buttons: Compare, Shop 1,000s of new products.

### 18. `/cat/15937` (p1, t=640s, 0 quotes, 30 OCR lines)

- **Sonnet, vision:** Category page: IKEA "Kitchenware & tableware" section; subcategory icons for Food storage & organisation (selected), Dinnerware, Cookware, Glassware, Coffee & tea, Serveware, Bakeware, Cutlery; promotional banner "4 for 3 on ISTAD resealable bags" with "Shop now" button.
- **Sonnet, OCR text:** Category page: IKEA Food storage & organisation section; subcategory filter tabs (Food containers, Food container sets, Mix & match containers & lids, Food bags & stands, Fridge organisers, Pantry & worktop storage accessories, Jars & tins, Spice & condiment organisers); promotional banner highlighting new lower price on IKEA 365+ food container set (set of 3); "Shop now" button.
- **Apple, vision:** product page: kitchenware & tableware: products: oven mitts, dinnerware, cookware, glassware, coffee & tea set, servingware, bakingware, cutlery; colours: white, grey, black, gold; prices: not visible; headings: "Kitchenware & tableware", "4 for 3 on ISTAD resealable bags"; buttons: "Shop now".
- **Apple, OCR text:** product page: product names, "IKEA 365+ food container set"; what the products are, "food containers"; colours, none specified; prices, "new lower price"; headings, "Food storage & organisation", "New lower price on IKEA 365+ food container set"; buttons, "Shop now".

### 19. `/cat/15950` (p1, t=648s, 0 quotes, 34 OCR lines)

- **Sonnet, vision:** Category page (IKEA storage jars): Products include **VARDAGEN** clear glass jar 1.9 l £4, **KORALLVIPPA** dry food jar set of 6 transparent £12, **KORKEN** clear glass jar 2 l £3.50, **KORKEN** clear glass jar 13 cl £3/3-pack; top row shows clear glass jars from £2–£7. Left panel has filters: Sort, Size, Material, Colour, Type, Price, Features, Special
- **Sonnet, OCR text:** Search results / filter panel: storage jars category — left-side filters for Sort, Size, Material, Colour, Type, Price, Features, Special price, Series, Customer ratings, New/Last chance; star-rating filter options; products listed include VARDAGEN jar with lid (clear glass, 1.9 l, $3/3 pack), KORALLVIPPA dry food jar with lid set of 6 (transparent, €4), jar with lid clear glass 2 l (£3.50), jar with lid clear glass
- **Apple, vision:** product page: vases, glass, clear, blue, green, yellow, orange, purple, red, white, gold, silver, black; headings: "Compare", "More options"; buttons: "Compare".
- **Apple, OCR text:** Product page: product names (VARDAGEN, KORALLVIPPA), what the products are (Jar with lid, dry food jar), colours (clear glass), prices ($3, €4, £3.50, $12), headings (Size, Material, Colour, Type, Price, Features, Special price, Series, Customer ratings, New products, Last chance), buttons (*, **, •, Compare).

### 20. `new products and collections` (p2, t=1232s, 0 quotes, 18 OCR lines)

- **Sonnet, vision:** **IKEA homepage / new products landing page:** Heading "What's new in the IKEA range" with subtext and links "Shop all new products" and "Discover our new collections." Below, a "Shop news" section shows five category tiles: Outdoor, Storage furniture, Home organisation, Textiles & rugs, Sofas.
- **Sonnet, OCR text:** New products landing page: IKEA UK "What's new in the IKEA range" promotional page; tagline "There are no rules when it's about giving your home a fresh new look!"; buttons for "Shop all new products" and "Discover our new collections"; store/postcode selector; IKEA Family credit card banner; category filter links including Textiles & rugs, Outdoor, Storage furniture, Home organisation, Sofas.
- **Apple, vision:** product page: product names, what the products are, colours, headings, buttons.
- **Apple, OCR text:** product page: new products, collections, colours, prices, headings, buttons

### 21. `ssories` (p2, t=1512s, 0 quotes, 42 OCR lines)

- **Sonnet, vision:** Category/search results page (IKEA UK – Teapots, Kettles & Accessories): products shown include UPPLAGA teapot white 1.2 l £12, BLOMNING tin with lid brown-red/pink £4 for 2-pack (labelled "Limited edition"), UPPHETTA coffee/tea maker glass/stainless steel 1 l £10, and GLADELIG teapot grey 1.2 l £15; left-side filters for Size, Type, Price, Material, New
- **Sonnet, OCR text:** Search results page: IKEA UK teapots, kettles & accessories category; 4 products shown — BLOMNING Teapot grey 1.2l $12, UPPLAGA Teapot white 1.2l $15, UPPHETTA Coffee/tea maker glass/stainless steel $10, GLADELIG Tin with lid brown-red/pink €4/2 pack; filters for Size, Type, Price, Material, Features, Series, Customer ratings; "New products," "Limited edition," "Last chance
- **Apple, vision:** product page: mugs, coffee pots, white, pink, grey, £12, £10, £15, headings, compare, last chance.
- **Apple, OCR text:** Product page: teapots, grey, white, brown-red/pink, 0.6 l, 1.5 l, 1.2 l, $12, $15, € 4/2 pack, headings: BLOMNING, UPPLAGA, UPPHETTA, GLADELIG, buttons: Compare.

### 22. `rinnig dish drying mat beige 51x42 cm` (p2, t=1776s, 0 quotes, 21 OCR lines)

- **Sonnet, vision:** Product page (IKEA UK): RINNIG Dish Drying Mat, beige, 51×42 cm, £4, 4.5-star rating (57 reviews); "Complete with" section shows RINNIG Plate Holder £3 with add-to-bag button; "How to get it" section with Delivery and Store options (checking availability); breadcrumb trail: Products › Laundry & cleaning › Dishwashing accessories › Dish drainers & drying racks; "All media
- **Sonnet, OCR text:** Product page: IKEA RINNIG dish drying mat (beige, 51×42 cm); breadcrumb navigation, star rating (57 reviews), finance available note, "Complete with Plate holder" cross-sell, delivery/store collection options for EC2Y 8NH.
- **Apple, vision:** product page: dish drying mats, beige, £4, headings: "RINNING", "Complete with", "How to get it", buttons: "All media", "Add to cart".
- **Apple, OCR text:** product page: dish drying mats, beige, 51x42 cm, RINNIG, £, "Products › Laundry & cleaning › Dishwashing accessories › Dish drainers & drying racks › RINNIG Dish drying mat", "Click today and collect in store same day. Or, collect from hundreds of local pick-up points", "More from the RINNIG series", "Select store"

### 23. `rinnig plate holder yellow` (p2, t=1784s, 0 quotes, 22 OCR lines)

- **Sonnet, vision:** **Search results / category page – IKEA UK, "dish drainer" search:** Shows "Dish drainers & drying racks" category; products include VÄLVÅRDAD dish drainer white/galvanised £7, RINNIG plate holder black £3, HULTARP dish drainer black £15; filters on left (Sort, Colour, Size, Type, Material, Price, Availability, Best seller, New products); second row shows a stainless steel utensil holder (Best seller badge), wooden plate rack
- **Sonnet, OCR text:** Product page: RINNIG plate holder in yellow by IKEA UK; breadcrumb trail showing path through Dish drainers & drying racks; price not visible; 45 reviews; Finance Available note; delivery/store availability options; "Add to shopping bag" button; 365-day return policy; View in 3D option.
- **Apple, vision:** product page: dish drainers and drying racks: VALVARDØD ($7), RINGING ($3), HULTEARP ($15); colours: white, black, wood; headings: Categories, Compare, Available for delivery; buttons: Compare, Add to cart.
- **Apple, OCR text:** product page: product names RINNIG plate holder, yellow; what the products are dish drainer; colours yellow; prices not specified; headings RINNIG, Products › Laundry & cleaning › Dishwashing accessories › Dish drainers & drying racks › RINNIG Plate holder; buttons Add to shopping bag, View in 3D.
