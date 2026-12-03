# Marking a research term where italic does not exist (3 Dec 2026)

_Research, 3 Dec 2026; nothing built. Produced by a research session for the agent-standing-orders work (`docs/design-agent-standing-orders.md` §4 and §6). It is evidence for the mockup that goes to the owner under the UX gate, not a decision. Sources are W3C layout requirements, national punctuation rules, Microsoft localisation style guides, typographers' writing, and scripted rendering checks on this Mac (macOS 27.0, build 26A428). A finding seen only in a search summary, or through a secondary source, is marked as such. Repo paths are relative to the repo root._

## 1. Summary

**The question is not which glyphs exist but what a reader expects a marked foreign term to look like.** Under the draft rule a research term stays English in every locale, so in Japanese, Chinese, Korean, Russian and Ukrainian the marked run is a Latin-script word inside non-Latin prose. The script contrast already tells the reader "this is a foreign word". JLREQ lists a plain Latin word inside Japanese as a normal case that needs no mark ([JLREQ §3.2.1](https://www.w3.org/TR/jlreq/#composition_of_japanese_and_western_mixed_texts)). Gramota.ru advises no quotation marks around Latin names in Russian, for the same reason ([Habr, quoting Gramota.ru](https://habr.com/en/articles/22249)). So in those five locales the mark has only two jobs left: say "this is a defined term" and say "you can open this".

**No CJK tradition marks a term with italic, and every bracket they use is also a quotation mark.**
- **Japanese.** The native first-use device is apposition in full-width parentheses: the term, then an explanation in （） ([公用文作成の考え方, 2022](https://www.bunka.go.jp/seisaku/bunkashingikai/kokugo/hokoku/pdf/93731901_01.pdf)). For emphasis, JLREQ names a typeface or weight change and brackets as the common methods; emphasis dots, colour and underline are the others ([JLREQ §3.3.9](https://www.w3.org/TR/jlreq/#composition_of_emphasis_dots)).
- **Taiwan.** The Ministry of Education sanctions 「」 for a term used in a special sense ([MOE handbook](https://language.moe.gov.tw/001/Upload/FILES/SITE_CONTENT/M0001/HAU/Revised_Handbook_of_Punctuation.pdf)), and Microsoft's zh-tw guide puts new terms in 「」.
- **Korea.** The national rules give emphasis dots and underline for emphasis, and allow ‘ ’ instead ([국립국어원 rule 18](https://korean.go.kr/kornorms/regltn/regltnView.do?regltn_code=0001&regltn_no=297)).

In each case the bracket is also how speech is quoted. Bristlenose is built on verbatim participant quotes, so a term in 「」 or ‘ ’ would read as something someone said.

**Recommendation for the mockup: separate the two jobs.** One interactive cue works in every locale: a **dotted underline in the accent colour under body-coloured text**. A per-script term cue sits on top of it:
- **italic** in the Latin-script locales;
- **italic on the Latin word** in ru and uk, with roman as a close alternative;
- **no extra mark** in ja, zh-Hant, zh-Hant-HK and ko, where the script contrast already does the job.

Underline is itself a native emphasis device in Japanese (下線, [JLREQ §4.5.1](https://www.w3.org/TR/jlreq/)) and Korean (밑줄, rule 18). A dotted line carries no punctuation meaning in Chinese, where a solid underline means a proper name and a wavy one a book title ([CLREQ §5.2](https://www.w3.org/TR/clreq/)).

**Everything here renders on macOS 27, with two traps:**
- **WKWebView fakes an oblique on CJK; SwiftUI does not.** WKWebView synthesises a slanted version of Japanese, Chinese and Korean text when it is set in italic, while SwiftUI `Text.italic()` leaves those glyphs upright. Both were checked empirically on macOS 27.0.
- **The SPA's web Latin italic is fake.** Inter is loaded with no italic axis, so the italic on its Latin text is synthesised too.

**The biggest clash is at home, not abroad.** Italic already carries seven meanings in Bristlenose, and none of them is "a defined term". A dotted underline is new to the codebase. It must stay visibly distinct from the dashed line that means "you edited this".

## 2. What each script's readers expect

Each table covers three jobs: a term on first use, emphasis, and an interactive term. Under those are the specific devices the evidence speaks to. "Inference" means a researcher's reading of the sources, not something a source states.

### 2a. Japanese (ja)

| Job or device | What the evidence says | Sources |
|---|---|---|
| **Term on first use** | **Government drafting:** apposition. The term comes first, then a plain explanation in （）, and the original foreign word may be added in Latin script, e.g. インクルージョン（…考え方）. **JIS term entries:** ユーザビリティ（usability）. **Microsoft ja:** an introduced term goes in half-width “”, e.g. これを “リボン” と呼びます. **Technical books:** the common claim that they set a new term in bold or gothic, with the English in brackets, is **unverified**; no source was found. | [公用文 Ⅱ-2, Ⅱ-3](https://www.bunka.go.jp/seisaku/bunkashingikai/kokugo/hokoku/pdf/93731901_01.pdf); [JIS Z 8521:2020 cl. 3](https://kikakurui.com/z8/Z8521-2020-01.html); [MS ja guide](https://download.microsoft.com/download/a/8/2/a822a118-18d4-4429-b857-1b65ab388315/jpn-jpn-StyleGuide.pdf) |
| **Emphasis** | JLREQ gives a menu and leaves the choice to editorial policy: emphasis dots, a typeface change (gothic against Mincho), colour, brackets (「」 or 〈〉), or a sideline or underline. It calls the typeface change and brackets the common methods; dots are traditional but less common. The government guidance ties only 【】 to "points to emphasise". | [JLREQ §3.3.9](https://www.w3.org/TR/jlreq/#composition_of_emphasis_dots); [公用文 Ⅰ-5](https://www.bunka.go.jp/seisaku/bunkashingikai/kokugo/hokoku/pdf/93731901_01.pdf) |
| **Interactive term** | **Links:** the Digital Agency design system follows JIS X 8341-3 and WCAG 2.2, and since 2022 treats link text as a text style. Apple Support's Japanese pages underline links in body text (empirical, see §3). **Glossable terms:** no Japanese precedent was found (用語解説 marks, dotted underline). | [DADS link-text update](https://www.digital.go.jp/policies/servicedesign/designsystem/20221228); [DADS overview](https://www.digital.go.jp/assets/contents/node/basic_page/field_ref_resources/79b783f4-5265-4044-a374-f8f6ccd6e5da/5b510767/20260806_meeting_Overview-and-Features-of-DADS_outline_03.pdf) |
| Emphasis dots (圏点) | Half-size dots above the text in horizontal setting, defined for kanji and hiragana runs. JLREQ calls them uncommon outside literary use. | [JLREQ §3.3.9](https://www.w3.org/TR/jlreq/) |
| Corner brackets 「」 | The basic quotation bracket for speech. Microsoft uses 「」 for titles and for text the user types, and [ ] for UI elements. | [公用文 Ⅰ-5](https://www.bunka.go.jp/seisaku/bunkashingikai/kokugo/hokoku/pdf/93731901_01.pdf); [MS ja](https://download.microsoft.com/download/a/8/2/a822a118-18d4-4429-b857-1b65ab388315/jpn-jpn-StyleGuide.pdf) |
| Weight / gothic | JLREQ's glossary defines the gothic face as used for emphasis and headings. Its notes set key words in gothic, and heading numbers and Western characters in gothic or bold. | [JLREQ glossary, §4](https://www.w3.org/TR/jlreq/) |
| Underline / wavy | Underline and sideline (下線・傍線) are named Japanese interlinear devices. In horizontal text the underline goes below the line, so it never collides with ruby or dots, which go above. That Japanese uses a wavy line for emphasis is an inference with no citation. | [JLREQ §4.5.1](https://www.w3.org/TR/jlreq/) |
| Italic / fake oblique | A W3C jlreq-d draft note says kana and kanji have no italic style. It says a mechanically slanted 斜体 is a display effect for headings and advertising, and that running text uses dots or sidelines instead. Whether that text was adopted into the draft is **unconfirmed**. Published JLREQ never mentions italic. | [w3c/jlreq-d #97](https://github.com/w3c/jlreq-d/discussions/97) |
| Ruby | Ruby can show a word's meaning as well as its reading. That includes Latin-script English set as ruby over a Japanese word, which JLREQ says is common in study guides and translated books. | [JLREQ §3.3.1](https://www.w3.org/TR/jlreq/#usage_of_ruby) |
| Katakana as a marker | The sources treat katakana as the normal spelling of loanwords, not as emphasis. Its use for emphasis is real but uncited. | [公用文](https://www.bunka.go.jp/seisaku/bunkashingikai/kokugo/hokoku/pdf/93731901_01.pdf) |
| Spacing | Quarter-em between kana or kanji and Latin letters. Microsoft asks for a half-width space. | [JLREQ §3.2.6](https://www.w3.org/TR/jlreq/); [MS ja](https://download.microsoft.com/download/a/8/2/a822a118-18d4-4429-b857-1b65ab388315/jpn-jpn-StyleGuide.pdf) |

### 2b. Traditional Chinese (zh-Hant for Taiwan, zh-Hant-HK for Hong Kong)

| Job or device | What the evidence says | Sources |
|---|---|---|
| **Term on first use** | **Scholarly prose:** the Chinese term, then the original in （） at first mention, e.g. 利瑪竇（Matteo Ricci, …）; this is HKU's house rule. **Microsoft zh-tw:** new terms take 「」, e.g. 「全球資訊網」. **zh Wikipedia:** bold marks only the article's own subject, and only at first appearance; a foreign word is generally not bolded. | [HKU 研究論文格式舉要](https://clepapps.hku.hk/style/研究論文格式舉要小冊子.pdf); [MS zh-tw](https://download.microsoft.com/download/2/9/3/293e6d41-ba40-451b-a41e-94bdb6242ae3/zho-twn-StyleGuide.pdf); [zh Wikipedia MOS](https://zh.wikipedia.org/zh-tw/Wikipedia:格式手册/文字格式) |
| **Emphasis** | **Taiwan:** the MOE handbook's 15 marks include no emphasis-dot mark. Its 引號 「」 cover both terms used in a special sense (特別指稱) and words given special emphasis (特別強調), and Taipei's municipal table agrees. **CLREQ:** heavier Hei (sans) characters indicate emphasis in body text, and Kai can set text apart. **Microsoft:** avoid bold and italic on hanzi, but keep bold for headings, emphasis and user input. | [MOE handbook](https://language.moe.gov.tw/001/Upload/FILES/SITE_CONTENT/M0001/HAU/Revised_Handbook_of_Punctuation.pdf); [Taipei table](https://laws.gov.taipei/Law/File/0000124854); [CLREQ §3.1.1](https://www.w3.org/TR/clreq/); [MS zh-tw §4.1.7](https://download.microsoft.com/download/2/9/3/293e6d41-ba40-451b-a41e-94bdb6242ae3/zho-twn-StyleGuide.pdf) |
| **Interactive term** | zh Wikipedia says not to use underline for formatting, because readers take it for a link. justfont considers underline legitimate mainly for web links. The claim that Chinese sites colour links rather than underline them is **unsourced**. Apple Support's zh-tw pages underline body links (empirical, §3). **No Chinese UI precedent** for a glossable term was found. | [zh Wikipedia MOS](https://zh.wikipedia.org/zh-tw/Wikipedia:格式手册/文字格式); [justfont](https://blog.justfont.com/?p=5345) |
| **TW vs HK** | **Taiwan:** nests 「」 then 『』. **Hong Kong:** no HK government punctuation standard was found. HKU's Chinese department uses “ ” and ‘ ’; HK press and government prose is commonly seen with 「」, but that is **unsourced**. HK practice is mixed. | [CLREQ §5.2](https://www.w3.org/TR/clreq/); [HKU](https://clepapps.hku.hk/style/研究論文格式舉要小冊子.pdf) |
| Emphasis dots (着重號) | **Under** each character in horizontal Chinese (Japanese puts them above), centred on each Han glyph. They have no convention on Latin letters. | [CLREQ §5.3.1, §5.6.1](https://www.w3.org/TR/clreq/) |
| Underline / wavy | A straight line at the foot of the text is the proper-noun mark (專名號). A wavy line is the Type A book-title mark (書名號). Both sit under horizontal text. One Taiwanese commentary says offices prefer 《》 because underline marks garble electronically (secondary, from a search summary). | [MOE handbook](https://language.moe.gov.tw/001/Upload/FILES/SITE_CONTENT/M0001/HAU/Revised_Handbook_of_Punctuation.pdf); [CLREQ §5.2](https://www.w3.org/TR/clreq/); [udn blog](https://blog.udn.com/chhsia1113/11232800) |
| Italic / fake oblique | **Rejected by every source.** zh Wikipedia: "中文讀寫並不適合斜體" (Chinese reading and writing do not suit italic), and foreign words should not be italicised merely to flag them as foreign. justfont: fake italic wrecks the structure of the glyphs. Microsoft turns italic in sentences into regular. | [zh Wikipedia MOS](https://zh.wikipedia.org/zh-tw/Wikipedia:格式手册/文字格式); [justfont](https://blog.justfont.com/?p=5345); [MS zh-tw](https://download.microsoft.com/download/2/9/3/293e6d41-ba40-451b-a41e-94bdb6242ae3/zho-twn-StyleGuide.pdf) |
| Ruby / annotation | CLREQ describes bilingual annotations (translated terms, acronyms) set above the text, and interlinear comments set below. | [CLREQ §5.5](https://www.w3.org/TR/clreq/) |
| Spacing | A half-width space between hanzi and Latin, none inside full-width brackets. CLREQ allows up to ¼ em. | [MS zh-tw §4.2.10](https://download.microsoft.com/download/2/9/3/293e6d41-ba40-451b-a41e-94bdb6242ae3/zho-twn-StyleGuide.pdf); [CLREQ §6.3.3](https://www.w3.org/TR/clreq/) |

### 2c. Korean (ko)

| Job or device | What the evidence says | Sources |
|---|---|---|
| **Term on first use** | **National rules:** the Korean spelling, then the original in brackets with no space, e.g. 커피(coffee) (rule 10). **Microsoft:** for acronyms the order is reversed, Latin first with the Korean in brackets, e.g. USB(범용 직렬 버스). An English name is kept in Latin with the particle attached, e.g. App Services를. No source was found for a technical-book convention (bold, quotes or plain). | [국립국어원 rule 10](https://korean.go.kr/kornorms/regltn/regltnView.do?regltn_code=0001&regltn_no=297); [MS ko pp. 20–24](https://download.microsoft.com/download/5/b/6/5b62389f-4e3b-4c77-bc18-94efba2fa7bb/kor-kor-StyleGuide.pdf) |
| **Emphasis** | Rule 18 gives emphasis dots (드러냄표) and underline (밑줄), and allows ‘ ’ in their place. A 2001 explainer from the institute says underline (straight or wavy) and ‘ ’ became common because dots are hard to type (seen in a search summary). Microsoft keeps bold as in English and replaces italic emphasis with **underline or bold**. | [국립국어원 rule 18](https://korean.go.kr/kornorms/regltn/regltnView.do?regltn_code=0001&regltn_no=297); [새국어소식, Jul 2001](https://www.korean.go.kr/nkview/nknews/200107/36_5.html); [MS ko §4.1.5](https://download.microsoft.com/download/5/b/6/5b62389f-4e3b-4c77-bc18-94efba2fa7bb/kor-kor-StyleGuide.pdf) |
| **Interactive term** | No Korean-specific link standard was found. The applicable rule is WCAG's: colour alone fails, and an underline or bold is the non-colour cue. Naver's accessibility team works from WCAG. Dotted underlines on Korean sites (Wikipedia `abbr`) were observed by a researcher but **not sourced**. | [WCAG F73](https://www.w3.org/WAI/WCAG22/Techniques/failures/F73); [NULI WCAG 2.1 KR](https://nuli.navercorp.com/data/blog/NULI_Web%20Content%20Accessibility%20Guidelines_2_1_KR.pdf) |
| Quotation marks | “ ” for direct speech. ‘ ’ for inner speech and nested quotation, and as an allowed substitute both for title brackets and for emphasis, so it is heavily overloaded. Horizontal Korean uses curly quotes, and 「」 is the vertical form. | [rules 8, 9, 14](https://korean.go.kr/kornorms/regltn/regltnView.do?regltn_code=0001&regltn_no=297); [KLREQ §6.1.3](https://www.w3.org/TR/klreq/) |
| Square brackets [ ] | Microsoft reserves them for UI control names, e.g. [시작] 메뉴. | [MS ko](https://download.microsoft.com/download/5/b/6/5b62389f-4e3b-4c77-bc18-94efba2fa7bb/kor-kor-StyleGuide.pdf) |
| Italic / fake oblique | **Microsoft** maps Italic to Normal for Korean text. **Sandoll** says italic is a Latin style not generally used in Hangul; for its mixed-script fonts it adjusted the Latin italic to sit well beside Hangul. Hangul italics exist only as designed display faces. A community wiki says translators swap italic for bold or underline (low authority). KLREQ's section on slope and italics is empty. | [MS ko](https://download.microsoft.com/download/5/b/6/5b62389f-4e3b-4c77-bc18-94efba2fa7bb/kor-kor-StyleGuide.pdf); [Sandoll](https://www.sandollcloud.com/story/410); [GQ Korea](https://www.gqkorea.co.kr/?p=145813); [더위키](https://thewiki.kr/w/볼드); [KLREQ §4.3](https://www.w3.org/TR/klreq/) |
| Particles | No space between a Latin word and the Korean particle that follows, e.g. Bristlenose를. A styled span must therefore wrap the Latin only. | [KLREQ §5.2](https://www.w3.org/TR/klreq/) |

### 2d. Cyrillic (ru, uk)

| Job or device | What the evidence says | Sources |
|---|---|---|
| **Term on first use** | A Latin-script word is already set apart by its script (Gramota.ru, quoted on Habr). A Russian standard sets synonym terms in italic (search summary). A secondary summary of Мильчин's handbook describes bold for terms and italic for a second category. The handbook itself was **not reached**. | [Habr / Gramota](https://habr.com/en/articles/22249); [ГОСТ Р 7.0.60‑2020](https://msal.ru/upload/struktura/otdely%20i%20clujby/biblioteka/chitatelyam/metodicheskie-rekomendatsii-po-oformleniyu-rabot/standarty/ГОСТ%20Р%207.0.60-2020.%20Издания.%20Основные%20виды.%20Термины%20и%20определения.pdf); [Skillbox on Мильчин](https://skillbox.ru/media/design/dizayn-i-tekst-5-pravil-redaktury-ot-arkadiya-milchina/) |
| **Emphasis** | **Russian:** italic, bold and small capitals, with letter-spacing (разрядка) as a historical alternative. Advice is not to stack kinds of emphasis. **Ukrainian:** the 2019 Правопис was **not reached**. | [SPbU terminology dictionary](https://publishing.spbu.ru/files/Sovremennoe_russkoe_pismo_grafika_orfografiya_punktuaciya_Terminologicheskii_slovar.pdf); [Spark.ru](https://spark.ru/startup/espinoza-ru/blog/53424/oshibki-v-oformlenii-teksta) |
| **Interactive term** | No locale-specific link convention was found. | — |
| Quotation marks | Microsoft ru and uk use quotes for UI items that lack other formatting: straight quotes in software, «» in print. Gramota advises no «» around Latin names. | [MS ru](https://download.microsoft.com/download/c/8/a/c8ab1532-a15d-4f94-96c2-9740bc230757/rus-rus-StyleGuide.pdf); [MS uk](https://download.microsoft.com/download/6/4/a/64a8b98e-e69f-47c9-96dd-f8bc55c176c6/ukr-ukr-StyleGuide.pdf) |
| Italic | No source warns against Cyrillic italic on screen. A Latin italic word inside upright Cyrillic is a normal sight (Latin species names); that is an inference. Microsoft's Ukrainian guide uses italic for placeholders, a minor competing meaning. SF Pro's Cyrillic italic is a slanted roman (empirical, §3). | [MS uk](https://download.microsoft.com/download/6/4/a/64a8b98e-e69f-47c9-96dd-f8bc55c176c6/ukr-ukr-StyleGuide.pdf) |

### 2e. Latin-script locales

For a foreign or technical term, every Latin-script locale studied accepts italic. The differences are in what quotation marks mean, and in when italic is expected.

| Locale | Term on first use | What differs from English italic | Sources |
|---|---|---|---|
| en | Microsoft: italicise a new term on first mention when it is defined straight away. | — | [MS Style Guide](https://learn.microsoft.com/en-gb/style-guide/text-formatting/formatting-common-text-elements) |
| de | Italic is the neutral typographic norm. The official rules also allow „…“ for words the writer comments on. | **Quotes read as distancing**: the "sogenannte" effect, a recognised modalising use. Sperrsatz (letter-spacing) is historical. | [Regelwerk 2004](https://www.rechtschreibrat.com/DOX/regelwerk2004.pdf); [Fuhrhop & Reinken 2023](https://ids-pub.bsz-bw.de/frontdoor/deliver/index/docId/12405/file/Fuhrhop_Reinken_Der_modalisierende_Gebrauch_2023.pdf) |
| cs | Quotes are allowed for "expressions from a foreign environment". | The language handbook (IJP) prefers italic where possible. | [IJP, Uvozovky](https://prirucka.ujc.cas.cz/?id=162) |
| pl | Foreign words and phrases are italic (university guide, a proxy for PWN). | Do not combine bold and italic. | [AMU](https://grodecka.home.amu.edu.pl/wp-content/uploads/Zasady-bibliograficzne.pdf); [PW](https://bg.pw.edu.pl/dane/e_learning/Cz_2_4_Edycja_i_poprawnosc_jezykowa_2022_08.pdf) |
| tr | The earlier TDK spelling guide printed unassimilated loanwords in italic (search summary). | The current TDK rule is **unverified**. English terms take Turkish suffixes. | [DergiPark](https://dergipark.org.tr/en/download/article-file/1017656) |
| da | Italic for the first use of an unfamiliar word. | KDE localisation guide only; Dansk Sprognævn was not reached. | [KDE da](https://userbase.kde.org/Translations:Typographical_Guidelines/8/da) |
| fi | Foreign terms italic (AFinLA, an academic proxy). | **English terms take Finnish case endings** (lockdownin), which raises the question of whether the ending is marked too. | [AFinLA](https://www.afinla.fi/wp-content/uploads/Ohjeita-AFinLAn-julkaisuihin-kirjoittaville.pdf); [Taloustaito](https://www.taloustaito.fi/tyo-elake/boomer-multipasking-ja-fursuittaus--testaa-onko-suomen-kielen-taitosi-ajan-tasalla/) |
| nb | Store norske leksikon: italic is the commonest mark for foreign words; bold suits keywords. | Government web style: avoid heavy italic in body text. | [SNL](https://snl.no/kursivere); [regjeringen.no](https://www.regjeringen.no/no/om-nettstedet/innholdsstrategi/ti-bud-for-godt-innhold-pa-regjeringen.no/skriveregler-for-regjeringen.no/id2517901/) |
| sv | Språkrådet offers **quotes** (”…”) for "a new, temporary or foreign word". Italic is for words mentioned as words; bold for key words. | Quotes are the authority's named device, but its own examples include **ironic** ones. | [Språkrådet §1.13, §7.6](https://writing.chalmers.se/wp-content/uploads/2024/06/Snabba-skrivregler-Sprakradet-1.pdf) |
| ca | Unadapted foreign words are italic, and words in the normative dictionary are roman. | Italic marks foreignness, so it is expected **on every use**, not only the first. | [IEC](https://estil.iec.cat/wp-content/uploads/sites/24/2019/02/15_Pag_561-614_p-1.pdf); [UB](https://www.ub.edu/llibre-estil/criteri.php?id=3575); [UPF](https://www.upf.edu/web/llibre-estil/us-d-estrangerismes) |
| es, fr, it, nl, pt-BR, pt-PT | **Not researched in this pass.** | Assume English behaviour only until a reviewer confirms it. | — |

## 3. What macOS and WebKit can render

The empirical checks were scripted on this Mac on 3 Dec 2026, against **macOS 27.0 (build 26A428)**. They used the **system** WebKit, the engine Bristlenose's report runs in, through a snapshot of a `WKWebView`; SwiftUI through `ImageRenderer`; and CoreText and NSFontManager directly. The scripts and screenshots were left in a temporary session folder, not in the repo, so rerun them before relying on a pixel detail. **Nothing was tested on macOS 15.** Statements about macOS 15 come from MDN browser-compat data (BCD) and WebKit release notes.

**Fonts.**
- **SF Pro** and the system UI font have real italics at every weight (empirical). **Hiragino Sans**, Hiragino Kaku Gothic ProN, **PingFang TC and HK**, **Apple SD Gothic Neo**, Heiti TC, Songti TC and AppleMyungjo ship **no italic or oblique face** (empirical, NSFontManager).
- The system font falls back by language tag: a Han character renders in a Japanese UI face under `ja` and a PingFang face under `zh-Hant` or `zh-HK`. So each message's `lang` must match the UI locale.
- **SF Pro's Cyrillic italic is a slanted roman** (empirical): т, и, д and г keep their upright forms, where Times New Roman italic uses the cursive ones. Russian tradition expects the cursive forms. This matters only if Cyrillic text is italicised; a Latin term inside Cyrillic prose gets ordinary SF Latin italic.

**Synthetic oblique.**
- **WKWebView** renders Japanese, Traditional Chinese and Korean in `font-style: italic` as a synthesised slant (empirical, macOS 27.0). `font-synthesis: none` or `font-synthesis-style: none` stops it, while Latin text in the same span keeps SF Pro's real italic. BCD gives `font-synthesis-style` from Safari 16.4 ([BCD](https://raw.githubusercontent.com/mdn/browser-compat-data/main/css/properties/font-synthesis-style.json); [CSS Fonts 4 §2.8](https://drafts.csswg.org/css-fonts-4/#font-synthesis)).
- The belief that WebKit refuses to slant CJK came from **vertical** text and the FreeType port ([WebKit bug 144612](https://bugs.webkit.org/show_bug.cgi?id=144612); [bug 169301](https://bugs.webkit.org/show_bug.cgi?id=169301)). It does not hold for horizontal text in Cocoa WebKit.
- **SwiftUI `Text.italic()` leaves CJK and Hangul upright** and italicises only the Latin and Cyrillic (empirical, macOS 27.0). AppKit's `NSFontManager` italic conversion on mixed CJK text was **not tested**.

**Inter has no italic in the SPA (flag).**
- The web font loads as `family=Inter:wght@400..700` with no `ital` axis (`frontend/index.html:39`), so every web italic on Latin text is itself synthesised.
- In the Mac app the report uses the desktop stack, which starts with `-apple-system` and SF Pro (`bristlenose/theme/tokens-desktop.css:36-40`), so Latin italic there is real.
- In the browser serve mode and the HTML export, it is fake. Fixing that means adding the `ital` axis, which is a second font file and needs a performance review.

**Emphasis marks.**
- Unprefixed `text-emphasis` renders correctly (empirical). It has been supported since Safari 7 ([BCD](https://raw.githubusercontent.com/mdn/browser-compat-data/main/css/properties/text-emphasis.json)) and was unprefixed in 2014 ([WebKit bug 127160](https://bugs.webkit.org/show_bug.cgi?id=127160)).
- The default position follows `lang`, not an `auto` keyword: the marks go **over** under `ja` and `ko`, and **under** under `zh`, `zh-Hant` and `zh-Hant-HK` (empirical). `text-emphasis-position: auto` is not supported.
- Safari 18.2 (macOS 15.2) changed the default underline and emphasis positions for CJK ([WebKit, Safari 18.2](https://webkit.org/blog/16301/webkit-features-in-safari-18-2/)). **On macOS 15.0–15.1, Chinese may get marks over the text: unverified.**
- On a Latin word inside Japanese, WebKit draws one dot over each letter (empirical). That is dense, and it is a convention in none of the 21 locales.
- A 2022 bug places emphasis marks too far from the text under `zh` locales, with no recorded fix ([bug 239693](https://bugs.webkit.org/show_bug.cgi?id=239693)).

**Underlines.**
- Dotted, wavy and solid underlines all render cleanly across mixed Japanese and Latin text in WKWebView (empirical).
- `text-underline-position: under` gives one continuous line under both scripts, where the default sits higher under Latin than under kanji. The spec notes that an alphabetic-baseline underline can sit too high for Han, and that skip-ink should not skip CJK ([CSS Text Decoration 4](https://drafts.csswg.org/css-text-decor-4/)). `under` has been supported since Safari 12.1 ([BCD](https://raw.githubusercontent.com/mdn/browser-compat-data/main/css/properties/text-underline-position.json)).
- **SwiftUI `Text.underline(pattern: .dot)` draws short dashes, not dots** (empirical, macOS 27.0). That matters for the clash in §5.
- Korean and Cyrillic were not tested with dotted underline.

**Ruby.**
- `<ruby>mental model<rt>メンタルモデル</rt></ruby>` renders in WKWebView (empirical), but a long annotation spreads the base word apart.
- Unprefixed `ruby-position`, `ruby-align` and `ruby-overhang` arrived in Safari 18.2, so on macOS 15.0–15.1 only `-webkit-ruby-position` exists ([BCD](https://raw.githubusercontent.com/mdn/browser-compat-data/main/css/properties/ruby-position.json)).

**How Apple marks links.**
- The HIG frames emphasis as weight, size and colour, and says nothing about italic ([HIG Typography](https://developer.apple.com/design/human-interface-guidelines/typography)). Its link guidance is about wording only ([HIG Writing](https://developer.apple.com/design/human-interface-guidelines/writing)).
- **AppKit:** a fresh `NSTextView`'s link attributes are the link colour, a single underline and a pointing-hand cursor (empirical, macOS 27.0; [docs](https://developer.apple.com/documentation/appkit/nstextview/linktextattributes)).
- **SwiftUI:** Markdown links in `Text` render in the link colour with **no underline** (empirical; rendered off-screen, so hover was not observed).
- **Apple's own CJK help pages underline body links.** Apple Support's [Japanese](https://support.apple.com/ja-jp/guide/mac-help/mchlp1066/mac), [Traditional Chinese](https://support.apple.com/zh-tw/guide/mac-help/mchlp1066/mac), [Korean](https://support.apple.com/ko-kr/guide/mac-help/mchlp1066/mac) and [British English](https://support.apple.com/en-gb/guide/mac-help/mchlp1066/mac) Mac User Guide pages all style inline links blue with a solid underline (empirical, computed styles in WebKit). [apple.com/jp](https://www.apple.com/jp/macbook-air/) drops the underline on its call-to-action links. So an underline under CJK text is Apple-native, not imported.
- No Apple ja, zh or ko style guide on emphasis or quotation marks was found.

This matters because the agent panel may be native. The panel research proposes a SwiftUI inspector and weighs `Text` against `NSTextView` for the answer surface (`docs/research/agent-panel-ux-2026-12.md` §2.5). If the panel is native, the oblique trap disappears, because SwiftUI leaves CJK upright. The underline trap appears instead: a SwiftUI dotted underline draws dashes.

## 4. Recommended mark per locale

### Two jobs, two cues

A mark on a first-use term does two jobs. It says **"this is a term"**, which is the job italic does in English. It also says **"this is expandable"**, which italic does in no locale. The cleaner design gives each job its own cue:
- **The interactive cue is the same everywhere:** a dotted underline in the accent colour, under text that stays in the body colour, placed `under` with a small offset. Activating it expands the gloss in place, as the draft's Level 1 describes. The component, keyboard behaviour and screen-reader semantics (a button with an expanded state) are then identical in every locale.
- **The term cue is a per-script style token,** cheap to wire because the SPA already sets `<html lang>` from the UI locale (`frontend/src/i18n/index.ts:133`). It resolves to **italic** in Latin-script locales and to **nothing** where the script contrast already marks the word.

**Why this interactive cue holds up:**
- It passes WCAG's colour-only test ([F73](https://www.w3.org/WAI/WCAG22/Techniques/failures/F73)).
- It sits inside each CJK tradition rather than against it: 下線 is a JLREQ device, and 밑줄 is Korean rule 18. In Chinese, a dotted line has no punctuation meaning, while a solid one is 專名號 and a wavy one 書名號.
- It differs from Bristlenose's own links in two ways. House links are accent-coloured text with no underline at rest (§5); this mark is body-coloured text with an accent underline. It also differs from Apple's links, which are coloured text, sometimes with a solid underline.

**The cost:** in CJK the two jobs share one cue, and a second use of the term in the same answer has no mark at all. That matches the draft rule in every locale, so it is not a CJK-specific loss.

### Per-locale table

| Locale | Recommended mark (first use) | Alternative | Main clash risk |
|---|---|---|---|
| en, de, cs, pl, tr, da, nb (es, fr, it, nl, pt-BR, pt-PT not researched) | Italic + dotted accent underline | Roman + dotted underline. **Never quotation marks** in de (distancing). | Italic already has seven meanings in the app (§5). The web italic is synthesised until Inter's italic loads. |
| sv | Italic + dotted underline | ”…” + dotted underline, which Språkrådet names for a new or foreign word | Swedish quotes can read as ironic. Quotes also look like a quote in a quote-led product. |
| fi | Italic + dotted underline, with the span covering the case ending | Roman + dotted underline. Or the standing orders keep the term uninflected. | Inflected English (mental modelin) splits the span. Finnish practice for marking the ending is **unverified**. |
| ca | Italic on **every** use, dotted underline on the first use only | Italic on the first use only (the draft's default) | First-use-only italic breaks Catalan's foreign-word rule, so a Catalan editor may flag the later roman uses. |
| ru | Italic on the Latin word (real SF Latin italic) + dotted underline | Roman Latin + dotted underline, relying on script contrast | Never «» (Microsoft uses quotes for UI items; Gramota: no quotes for Latin). No разрядка. |
| uk | As ru | As ru | As ru, plus italic means "placeholder" in Microsoft's Ukrainian software docs (minor). |
| ja | Upright Latin, no brackets, dotted accent underline; quarter-em or half-width space either side | Upright Latin in semibold + dotted underline (the Japanese note's pick) | Weight is already spent in Bristlenose. 「」 and “” both read as quotation. |
| zh-Hant | Upright Latin, no brackets, dotted accent underline; half-width space either side | 「mental model」 with the dotted underline on the Latin only | 「」 is Taiwan's quotation mark. Weight competes with the house ladder and with zh Wikipedia's bold-for-subject. A solid line reads as 專名號, a wavy one as 書名號. |
| zh-Hant-HK | As zh-Hant; no override needed | “mental model” + dotted underline (HKU style) | HK bracket practice is mixed. The bracketless mark avoids choosing between 「」 and “”. |
| ko | Upright Latin + dotted accent underline, with the span ending before the particle | Real Latin italic on the Latin only, `font-synthesis-style: none` as a guard, + dotted underline | ‘ ’ reads as inner speech or quotation. [ ] means a UI control (Microsoft). Bold is spent. |

### Weighing the researchers' disagreements

**Japanese.**
- **The Japanese note's pick:** semibold plus a dotted underline. Its case is that a weight change is one of JLREQ's two common emphasis methods, and that, unlike italic, it would still work if the term were ever written in katakana.
- **Microsoft's choice:** half-width “”, its device for an introduced term.
- **This report's pick: neither, as the default.** “” is a quotation mark in a product built on quotations. Weight is the scarcer resource in Bristlenose: the theme already gives four weights a meaning, and the lead-paragraph atom refuses to add another inside prose (§5).
- **Why upright plus underline is enough:** JLREQ treats a Latin word in Japanese as needing no mark, and the underline is a native device, so upright Latin with a dotted underline is idiomatic and costs nothing in the house grammar.
- **The trigger for semibold:** if the mockup shows the mark too weak, semibold is the step up, with the clash confined to the panel.
- **A sibling finding cuts across this.** `docs/research/agent-terms-in-translation-2026-12.md` §4 found that Japanese prose keeps borrowed terms in katakana, not Latin, and argues for display forms such as アフォーダンス（affordance）. If that is adopted, the marked run is katakana with no script contrast. Then the underline carries both jobs, which stays within JLREQ's 下線, and italic is ruled out for good.

**Traditional Chinese.**
- **The case for 「」 is the strongest native sanction in this study:** the Ministry of Education and Microsoft both name it for a new or special term. It also survives copy and paste.
- **The case against is the product.** A Taiwanese researcher whose participants speak English would see 「I couldn't find the button」 quoted beside 「mental model」, two runs with nothing to tell them apart.
- **The decision rests on one mockup question:** does the panel ever set participant words inline in 「」, or always as cited blocks? If always as blocks, 「」 plus the dotted underline becomes a sound choice for zh-Hant.
- **Weight**, the Chinese note's alternative, has CLREQ's backing for Hei weight as emphasis. It collides with zh Wikipedia's bold-for-subject and with the house ladder.

**Korean.**
- **The Korean note's pick:** a real Latin italic on the Latin only, plus the dotted underline. Its case is that the italic is harmless and matches English.
- **Microsoft's rule** maps italic to Normal for Korean and moves italic emphasis to underline or bold.
- **This report sides with Microsoft and with consistency across CJK:** upright plus underline, where the underline is rule 18's 밑줄.
- **The italic alternative stays open** because, unlike in Japanese and Chinese, it would be a real italic on Latin glyphs. The span must stop before the particle (mental model**을** outside the span), and `font-synthesis-style: none` guards against a stray Hangul character inside it.

**Russian and Ukrainian.**
- **The evidence does not decide between italic and roman.** Italic is redundant as a foreignness signal, but it is accepted for terms (ГОСТ practice) and it keeps ru and uk visually in line with the Latin locales.
- **Italic is recommended** because it costs nothing: the italic is on Latin glyphs, so SF's slanted-roman Cyrillic never appears.

**Options rejected everywhere:**
- **Emphasis dots:** defined per CJK character, and drawn per letter on Latin in WebKit.
- **Ruby:** a cramped fixed annotation, not a control, and it needs a native base word the product has chosen not to use.
- **Wavy underline:** a book title in Chinese, a spelling error in every editor.
- **Fake oblique on CJK:** rejected by every CJK source.
- **Letter-spacing:** historical in Russian and German.
- **A tinted background:** already means a search or evidence highlight (§5).

**Copy and export.** Underline and italic do not survive plain text. If the answer can be copied or exported, the government and Microsoft first-use patterns are the fallback with precedent: the term followed by a short gloss in brackets, such as mental model（…） in Japanese or mental model(…) in Korean. That needs a curated short gloss per term and locale.

## 5. Clashes with what Bristlenose already uses

Source: a read-only audit of HEAD `25e40951a` plus the working tree, 3 Dec 2026.

**Italic already has seven meanings, and "a defined term" is not one of them.**

| Meaning | Where | Clash with an italic term |
|---|---|---|
| A. Moderator or interviewer speech | `bristlenose/theme/atoms/moderator-question.css:116-118`. **Live** in the Discussion lens, where moderator turns are italic `blockquote.quote-card` rows (`frontend/src/islands/discussion/DiscussionLens.tsx:924`, `discussion.css:361`). The chat-lens lab also sets cited quotes in italic (`bristlenose/server/routes/chat_lens.py:188`). | **Worst.** Italic next to quotes already means "not the participant's words". |
| B. Guide items never asked | `frontend/src/islands/discussion/discussion.css:167`; `DiscussionLens.tsx:844` | An answer about the guide could put three italics with three meanings on one screen. |
| C. Annotation, not speech | `bristlenose/theme/templates/transcript.css:301-306` (inaudible); `bristlenose/theme/organisms/coverage.css:214-220`, `:222-227` | "Italic is the app speaking", which the agent's voice partly is. |
| D. Unknown or placeholder ("grey italic = unknown, and only unknown") | `bristlenose/theme/molecules/person-badge.css:153-159`, `:166-169`; `docs/design-people.md:3098`; `codebook-panel.css:227-230`; `search.css:57-60`; `desktop/Bristlenose/Bristlenose/SessionsPopoverList.swift:338-345` | Medium. The term is not grey, but the rule says italic is reserved. |
| E. Provenance (a model row from your settings) | `bristlenose/theme/organisms/settings.css:363-367`; legend at `frontend/src/components/SettingsModal.tsx:772-773` | Low, and local. The only legend in the product that defines italic. |
| F. Status or overflow note | `desktop/Bristlenose/Bristlenose/ProjectDiagnosticPopover.swift:476-481` | Low. |
| G. Attribution in an illustration | `desktop/Bristlenose/Bristlenose/WelcomeIllustrations.swift:2637`, `:2643-2644` | Low. |

**Every other mark in the house grammar is spent too.**
- **Weight.** The ladder in `bristlenose/theme/tokens-typography.css:32-37, :54-56` gives meanings to emphasis 490, starred 520, semibold 600 and strong 700. `bristlenose/theme/atoms/lead-paragraph.css:17-23` records that a fourth weight meaning inside a paragraph would compete, which is why the lead claim ranks by colour. That is the main reason this report does not adopt semibold for ja or zh.
- **Dashed means edited.** `.editable-text.edited` draws a 1px dashed bottom border (`bristlenose/theme/molecules/editable-text.css:64-73`). A dotted term underline must stay visibly dotted. In SwiftUI, `.underline(pattern: .dot)` draws short dashes (§3), so a native panel may need a custom dot pattern. The report and the panel share a window, so the two lines will be seen together.
- **Links are accent-coloured, with no underline until hover:** `bristlenose/theme/atoms/timecode.css:3-20`, `codebook-panel.css:1100-1106`, `sidebar.css:534-539`. There is no global `a {}` rule. An accent-coloured term would read as a link, which is why the recommendation keeps the text in body colour and puts the colour in the underline.
- **`cursor: help` plus a `title` tooltip is the house's "hover for info" cue** (`moderator-question.css:3-14`, `signals.css:228-232`, `discussion.css:154-156`, `settings.css:151-160`). The draft rejects a hover pop-over, so reuse the cursor at most.
- **Tag names are a monospace tinted pill** (`bristlenose/theme/atoms/badge.css:6-16`). A term that is also a tag could be expected to look like one, which is a mockup question.
- **Tinted backgrounds mean a search or evidence hit** (`search.css:89-93`, `signals.css:938-946`).
- **The Mac Welcome tips bold Bristlenose's own feature names** (`bristlenose/locales/en/desktop.json`). That is a different register from a research term, and the two should not share a mark.

**There is no Markdown renderer in the SPA, and the panel must strip the model's own marks.**
- `frontend/package.json` has no Markdown library, and the chat-lens lab escapes model text (`chat_lens.py`). Signals has the model mark its lead claim with a separator rather than with Markdown (`frontend/src/utils/leadSentence.tsx:126-150`). Those are the precedents.
- The draft already has the model mark a term by register key, never by style (`docs/design-agent-standing-orders.md` §4).
- Two consequences follow. **Model-written `*emphasis*` must be stripped or shown as plain text,** or it will pose as the register's mark. In zh-Hant and ja, the model may also add its own 「」 or “” around a term it has marked by key, doubling the mark. The orders should forbid that, and the panel could strip brackets that sit hard against a marked span.

**A CJK ruling reaches beyond the panel.** All shipped italic is locale-blind: there is no `:lang()` rule, `font-synthesis` or `text-emphasis` anywhere in `bristlenose/theme` or `frontend/src`. In the Mac app's WKWebView a Japanese, Chinese or Korean user therefore **already sees faux-italic CJK**: on the unnamed-speaker placeholder, the inaudible annotation, the search placeholder and moderator turns in the Discussion lens. Nobody has ruled on it.

Whatever the mockup settles for CJK will be the product's first per-script typography rule, and it should apply to those uses too. One line would do it: `:lang(ja), :lang(zh), :lang(ko) { font-synthesis-style: none; }`. The rule belongs in `docs/design-i18n.md` or the theme's CLAUDE.md, not only in the agent document. The web font stack also names no Chinese face (`bristlenose/theme/tokens-typography.css:14-20`).

## 6. Open questions

For the mockup:
- **Is the answer surface SwiftUI `Text`, `NSTextView` or a web view?** That decides which trap applies: faux oblique on the web, dashes for dots in SwiftUI. AppKit's italic conversion and dotted underline on CJK were not tested.
- **Does the panel ever set participant words inline in 「」 or “”?** If never, 「」 becomes a sound option for zh-Hant.
- **Is upright plus dotted underline strong enough in ja, zh and ko,** or does the mockup need the semibold step-up and its weight clash?
- **What colour does the dotted underline take under every palette,** and does it hold 3:1 against the background? What are the hover and focus states, and should the cursor be the pointer?
- **Where does the span end?** Before the Korean particle; and does it include the Finnish or Turkish case ending?
- **Does a term that is also a tag look like the tag pill or like the term mark?**
- **What does copy, export or VoiceOver produce?** For example, a parenthetical gloss in plain text.

For the owner:
- **Catalan:** italic on every use, against the draft's first-use-only rule.
- **The existing faux-italic CJK:** should the CJK ruling also cover the shipped placeholder, inaudible and moderator italic?
- **Inter's italic axis:** load it, after a performance review, or accept synthesised Latin italic in browser serve mode and the HTML export.
- **Japanese display forms:** whether to adopt them (katakana with the English in brackets, per `agent-terms-in-translation-2026-12.md`), which changes the marked run's script.

Unverified, and listed by the notes:
- **Apple:** no Apple ja, zh or ko style guide on emphasis, quotes or links was found. Apple's in-app Help Viewer and "Learn more" links were not inspected.
- **macOS 15.0–15.1:** emphasis positions, ruby and `font-synthesis-style` were not tested. Statements about these versions rest on BCD and the Safari 18.2 notes.
- **Japanese:**
  - The jlreq-d note on italic is a draft, and its adoption is unconfirmed.
  - JIS X 4051, the JTCA style guide and publisher house styles were not read.
  - The "bold plus English in brackets" textbook convention is uncited.
  - The use of 波線 for emphasis is uncited.
- **Chinese:**
  - No HK government punctuation standard was found, so the HK convention is mixed.
  - The claim that Chinese sites colour links without underlining them is uncited.
  - No Chinese UI precedent for a glossable term was found.
  - WebKit bug 239693 (marks too far under `zh`) was not measured on macOS 27.
- **Korean:**
  - The KLREQ sections on emphasis and italics are empty.
  - The two 2001 explainers were read only as search summaries.
  - Naver, Kakao and gov.kr link styling, and the Korean dotted-underline convention, are unsourced.
- **Russian, Ukrainian and other locales:**
  - Мильчин's own text and the Ukrainian 2019 Правопис were not reached. Gramota came via quotation.
  - da, fi, tr and uk rest on proxies, and es, fr, it, nl, pt-BR and pt-PT were not researched.
- **No CJK precedent for a glossable term was found in any of the three languages.** The dotted underline rests on its native-emphasis standing and on the web's `abbr` convention, not on observed CJK UI.

Every row in §4 should go to a native-speaking reviewer per locale before it is built.

## Sources

**Standards and layout requirements**
- W3C, Requirements for Japanese Text Layout (JLREQ): https://www.w3.org/TR/jlreq/
- w3c/jlreq-d discussion #97 (italic, draft): https://github.com/w3c/jlreq-d/discussions/97
- W3C, Requirements for Chinese Text Layout (CLREQ): https://www.w3.org/TR/clreq/
- W3C, Requirements for Hangul Text Layout (KLREQ): https://www.w3.org/TR/klreq/
- W3C Internationalization, Font styles: https://www.w3.org/International/articles/typography/fontstyles
- WCAG 2.2 Technique F73: https://www.w3.org/WAI/WCAG22/Techniques/failures/F73
- CSS Text Decoration 3: https://www.w3.org/TR/css-text-decor-3/
- CSS Text Decoration 4 (draft): https://drafts.csswg.org/css-text-decor-4/
- CSS Fonts 4, font-synthesis: https://drafts.csswg.org/css-fonts-4/#font-synthesis
- JIS Z 8521:2020 (kikakurui transcription): https://kikakurui.com/z8/Z8521-2020-01.html

**National and institutional guidance**
- 文化審議会 建議「公用文作成の考え方」(2022): https://www.bunka.go.jp/seisaku/bunkashingikai/kokugo/hokoku/pdf/93731901_01.pdf
- Digital Agency, link-text guide update (2022): https://www.digital.go.jp/policies/servicedesign/designsystem/20221228
- Digital Agency, DADS overview (2026): https://www.digital.go.jp/assets/contents/node/basic_page/field_ref_resources/79b783f4-5265-4044-a374-f8f6ccd6e5da/5b510767/20260806_meeting_Overview-and-Features-of-DADS_outline_03.pdf
- 教育部《重訂標點符號手冊》修訂版: https://language.moe.gov.tw/001/Upload/FILES/SITE_CONTENT/M0001/HAU/Revised_Handbook_of_Punctuation.pdf
- 臺北市 標點符號用法表: https://laws.gov.taipei/Law/File/0000124854
- 香港大學中文學院《研究論文格式舉要》(2022): https://clepapps.hku.hk/style/研究論文格式舉要小冊子.pdf
- 국립국어원, 한글 맞춤법 부록 문장 부호: https://korean.go.kr/kornorms/regltn/regltnView.do?regltn_code=0001&regltn_no=297
- 국립국어연구원 새국어소식, Jul 2001 (search summary): https://www.korean.go.kr/nkview/nknews/200107/36_5.html
- 국립국어연구원 새국어소식, Feb 2001 (search summary): https://www.korean.go.kr/nkview/nknews/200102/31_7.htm
- ГОСТ Р 7.0.60‑2020 (search summary): https://msal.ru/upload/struktura/otdely%20i%20clujby/biblioteka/chitatelyam/metodicheskie-rekomendatsii-po-oformleniyu-rabot/standarty/ГОСТ%20Р%207.0.60-2020.%20Издания.%20Основные%20виды.%20Термины%20и%20определения.pdf
- Друговейко-Должанская & Попов, «Современное русское письмо», СПбГУ: https://publishing.spbu.ru/files/Sovremennoe_russkoe_pismo_grafika_orfografiya_punktuaciya_Terminologicheskii_slovar.pdf
- Rat für deutsche Rechtschreibung, Regelwerk 2004: https://www.rechtschreibrat.com/DOX/regelwerk2004.pdf
- Fuhrhop & Reinken (2023), Der modalisierende Gebrauch: https://ids-pub.bsz-bw.de/frontdoor/deliver/index/docId/12405/file/Fuhrhop_Reinken_Der_modalisierende_Gebrauch_2023.pdf
- Internetová jazyková příručka, Uvozovky: https://prirucka.ujc.cas.cz/?id=162
- Språkrådet, Snabba skrivregler: https://writing.chalmers.se/wp-content/uploads/2024/06/Snabba-skrivregler-Sprakradet-1.pdf
- Store norske leksikon, kursivere: https://snl.no/kursivere
- Skriveregler for regjeringen.no: https://www.regjeringen.no/no/om-nettstedet/innholdsstrategi/ti-bud-for-godt-innhold-pa-regjeringen.no/skriveregler-for-regjeringen.no/id2517901/
- IEC, Llibre d'estil: https://estil.iec.cat/wp-content/uploads/sites/24/2019/02/15_Pag_561-614_p-1.pdf
- UB, Llibre d'estil (manlleus): https://www.ub.edu/llibre-estil/criteri.php?id=3575
- UPF, Llibre d'estil (estrangerismes): https://www.upf.edu/web/llibre-estil/us-d-estrangerismes

**Localisation style guides**
- Microsoft Japanese Localization Style Guide: https://download.microsoft.com/download/a/8/2/a822a118-18d4-4429-b857-1b65ab388315/jpn-jpn-StyleGuide.pdf
- Microsoft Chinese (Traditional) Localization Style Guide: https://download.microsoft.com/download/2/9/3/293e6d41-ba40-451b-a41e-94bdb6242ae3/zho-twn-StyleGuide.pdf
- Microsoft Korean Localization Style Guide: https://download.microsoft.com/download/5/b/6/5b62389f-4e3b-4c77-bc18-94efba2fa7bb/kor-kor-StyleGuide.pdf
- Microsoft Russian Style Guide: https://download.microsoft.com/download/c/8/a/c8ab1532-a15d-4f94-96c2-9740bc230757/rus-rus-StyleGuide.pdf
- Microsoft Ukrainian Style Guide: https://download.microsoft.com/download/6/4/a/64a8b98e-e69f-47c9-96dd-f8bc55c176c6/ukr-ukr-StyleGuide.pdf
- Microsoft Style Guide, Formatting common text elements: https://learn.microsoft.com/en-gb/style-guide/text-formatting/formatting-common-text-elements
- KDE, Typographical Guidelines (da): https://userbase.kde.org/Translations:Typographical_Guidelines/8/da

**Typographers, publishers and secondary sources**
- Wikipedia zh, 格式手冊/文字格式: https://zh.wikipedia.org/zh-tw/Wikipedia:格式手册/文字格式
- justfont, 理想的排版強調法 (2014): https://blog.justfont.com/?p=5345
- udn blog on 專名號 and 書名號 (secondary, search summary): https://blog.udn.com/chhsia1113/11232800
- Sandoll, SD Greta Sans story (2023): https://www.sandollcloud.com/story/410
- GQ Korea, Hangul display italic: https://www.gqkorea.co.kr/?p=145813
- 더위키, 볼드 (low authority): https://thewiki.kr/w/볼드
- NULI, WCAG 2.1 KR: https://nuli.navercorp.com/data/blog/NULI_Web%20Content%20Accessibility%20Guidelines_2_1_KR.pdf
- Habr, quoting Gramota.ru: https://habr.com/en/articles/22249
- Skillbox, on Мильчин (secondary): https://skillbox.ru/media/design/dizayn-i-tekst-5-pravil-redaktury-ot-arkadiya-milchina/
- Spark.ru, on stacking emphasis: https://spark.ru/startup/espinoza-ru/blog/53424/oshibki-v-oformlenii-teksta
- AMU, Zasady bibliograficzne: https://grodecka.home.amu.edu.pl/wp-content/uploads/Zasady-bibliograficzne.pdf
- Politechnika Warszawska, Edycja i poprawność językowa: https://bg.pw.edu.pl/dane/e_learning/Cz_2_4_Edycja_i_poprawnosc_jezykowa_2022_08.pdf
- DergiPark (TDK italic practice, search summary): https://dergipark.org.tr/en/download/article-file/1017656
- AFinLA, author guidelines: https://www.afinla.fi/wp-content/uploads/Ohjeita-AFinLAn-julkaisuihin-kirjoittaville.pdf
- Taloustaito, English terms with Finnish endings: https://www.taloustaito.fi/tyo-elake/boomer-multipasking-ja-fursuittaus--testaa-onko-suomen-kielen-taitosi-ajan-tasalla/

**WebKit, browser data and Apple**
- WebKit bug 127160 (unprefix text-emphasis): https://bugs.webkit.org/show_bug.cgi?id=127160
- WebKit bug 239693 (zh emphasis distance): https://bugs.webkit.org/show_bug.cgi?id=239693
- WebKit bug 144612 (vertical CJK oblique): https://bugs.webkit.org/show_bug.cgi?id=144612
- WebKit bug 169301 (synthesised italics, vertical Japanese): https://bugs.webkit.org/show_bug.cgi?id=169301
- WebKit Features in Safari 18.2: https://webkit.org/blog/16301/webkit-features-in-safari-18-2/
- BCD text-emphasis: https://raw.githubusercontent.com/mdn/browser-compat-data/main/css/properties/text-emphasis.json
- BCD text-emphasis-position: https://raw.githubusercontent.com/mdn/browser-compat-data/main/css/properties/text-emphasis-position.json
- BCD font-synthesis-style: https://raw.githubusercontent.com/mdn/browser-compat-data/main/css/properties/font-synthesis-style.json
- BCD text-underline-position: https://raw.githubusercontent.com/mdn/browser-compat-data/main/css/properties/text-underline-position.json
- BCD ruby-position: https://raw.githubusercontent.com/mdn/browser-compat-data/main/css/properties/ruby-position.json
- Apple HIG, Typography: https://developer.apple.com/design/human-interface-guidelines/typography
- Apple HIG, Writing: https://developer.apple.com/design/human-interface-guidelines/writing
- Apple, NSTextView.linkTextAttributes: https://developer.apple.com/documentation/appkit/nstextview/linktextattributes
- Apple Support, Mac User Guide (ja-jp): https://support.apple.com/ja-jp/guide/mac-help/mchlp1066/mac
- Apple Support, Mac User Guide (zh-tw): https://support.apple.com/zh-tw/guide/mac-help/mchlp1066/mac
- Apple Support, Mac User Guide (ko-kr): https://support.apple.com/ko-kr/guide/mac-help/mchlp1066/mac
- Apple Support, Mac User Guide (en-gb): https://support.apple.com/en-gb/guide/mac-help/mchlp1066/mac
- apple.com/jp, MacBook Air: https://www.apple.com/jp/macbook-air/
