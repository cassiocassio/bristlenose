# German borrows English terms; Japanese transliterates them

_Design research for the in-app research agent's language rule (§6 of its standing orders). Evidence gathered 3 Dec 2026 from standards, translated books, practitioner bodies and dictionaries in German, Japanese and (thinly) Turkish. Source keys in square brackets resolve to the numbered list at the end. A dagger (†) marks a finding seen only as a search-engine summary or title, not read on the page; a double dagger (‡) marks a 1989-era German form whose attribution to the translator is uncertain._

## 1. Summary

**No language keeps "the English terms" as a block; each keeps a different subset, and the subset depends on register and on the kind of concept.** German professional writing does keep a large share of English in Latin script: the DIN standards themselves leave *User Experience* and *Stakeholder* in English ([G1], [G2]), the UXQB certification glossary prefers *Usability* to the DIN word *Gebrauchstauglichkeit* ([G5]), and the 2016 German Norman keeps *Affordances, Signifiers, Mapping, Constraints, Feedback, Forcing Functions, System-Image* and the *Gulf* headings in English ([G18], [G19]). But the same book translates Norman's psychology and error vocabulary (*Ausrutscher, Irrtum, mentale Modelle, Konzeptmodell, die sieben Handlungsstufen*), and the standards translate ordinary words that happen to be Bristlenose tag names (*Vertrauen, Unterbrechung, Ziel, Behebung von Benutzungsfehlern*) ([G1], [G3]). Japanese never keeps Latin script in any heading seen: its "kept English" is **katakana** (アフォーダンス, シグニファイア, ユーザビリティ), and the Norman translation coins Sino-Japanese words for the relational concepts (制約, 対応づけ, 発見可能性, 実行と評価におけるへだたり) ([J22], [J1]). Turkish written sources, including the TÜBİTAK Norman, coin Turkish words (*sağlarlık* for affordance, *imleyen* for signifier) and put the English in brackets in academic titles ([T2], [T7]). For Bristlenose, the evidence supports keeping the **English tag name as identity and as the label the researcher sees in the app**, but it argues against treating "English plus a home-made gloss" as one rule for all locales: the gloss should be the **attested local term** where one exists, Japanese prose should carry the katakana or kanji form with the English tag in brackets rather than italic Latin text, and for about two thirds of the default UXR tag names there is no evidence of a local term in any of the three languages.

## 2. Term × language table

Column registers: **DE formal** = DIN EN ISO 9241 German editions; **DE practitioner/book** = Norman 2016 (Vahlen), UXQB CPUX-F, German UPA, Mensch und Computer, Kuckartz, MAXQDA, Duden; **JA formal** = JIS; **JA practitioner/book** = Norman 2015 (新曜社) and its 1990 lineage, MAXQDA JP, HCD-Net-adjacent and vendor writing; **TR** = all Turkish sources.

Type codes: **[E]** English kept in Latin script (in German, usually with German capitalisation, plurals or compounding); **[T]** transliterated (katakana); **[N]** native coinage or native word; **[N+E]** native with English in brackets; **[H]** hybrid (native + loan in one compound); **[L]** loanword naturalised in local spelling. A dash (—) means no evidence was found; it does not mean the term is absent from the language.

### 2a. Norman's concepts

| Term | DE formal (DIN) | DE practitioner / book | JA formal (JIS) | JA practitioner / book | TR |
|---|---|---|---|---|---|
| affordance | — | *Affordances* [E] [G18] [G19] pp. 10, 17, 63, 67; *Angebotscharakter* indexed at p. 10, probably a first-use gloss (form unseen) [N] [G19]; UXQB *Affordance* [E] [G5] | — | アフォーダンス [T] [J22] [J23]; the only form in ja.wikipedia [J27] | *sağlarlık* [N] in the TÜBİTAK book, via a review [T2]; academia *karşılama / sağlarlık / elverme*, often with "(affordance)" [N+E] [T5]† [T6]† [T7]† |
| signifier | — | *Signifiers* [E] [G17] p. 145, [G18], [G19] | — | シグニファイア [T] [J22] | *imleyen* [N] [T2] |
| mapping; natural mapping | — | *Mapping, Mappingprobleme; Natürliches Mapping* (p. 105) [E with German adjective/compound] [G17] [G18] [G19]; 1989-era *natürliche Mappings*‡ [G20] | — | 対応づけ; 自然な対応づけ [N] [J22]; same in 1990 lineage [J26] | *eşlemeler* [T2] / *eşleştirme* [T3]† [N; book's exact form uncertain] |
| feedback | *Rückmeldungen* (9241-210 §7.4.4) [N] [G2] | *Feedback* [E] [G17] [G18]; Duden *das Feedback*, synonym *Rückmeldung* [G10]; UPA *Feedbacks* [G6] | — | フィードバック [T] [J22] [J26] | *geri bildirim* [N] [T2] [T10] |
| feedforward | — | *Feedforward* [E] [G19] p. 67 | — | — | — |
| constraints (physical, cultural, semantic, logical) | — | *Constraints; physische, kulturelle, semantische und logische* (p. 116) [E noun, German adjectives] [G18]; 1989-era *Einschränkungen*‡ [N] [G20] | — | 制約; 物理的・文化的・意味的・論理的 [N] [J22] | *kısıtlayıcılar* [T2] / *kısıtlama* [T3]† [N; form uncertain] |
| forcing function | — | *Forcing Functions* [E] [G19] pp. 132, 136, 165; 1989-era *Zwangsfunktionen*‡ [N] [G20] | — | term not seen; heading paraphrase 望ましい振舞いを強制する制約 [N] [J22] | — |
| discoverability | — | three forms: *Discoverability* [E] (ch. 4 title, p. 67); *Entdeckbarkeit (Discoverability)* [N+E] (p. 145); *Erkennbarkeit* [N] (index, pp. 3, 10) [G17] [G18] [G19] | — | 発見可能性 [N] [J22] | *keşfedilebilirlik* [T2] / *keşfedilirlik* [T3]† [N] |
| conceptual model | — | *Konzeptmodell* [N] [G17] pp. 143, 145; [G19]; 1989-era *konzeptionelles Modell*‡ [G20] | — | 概念モデル [N] in the 1990 lineage [J24]; 2015 form not seen | *kavramsal model* [N] [T2] |
| mental model | — (not in DIN headings) | *mentale Modelle* [N] [G19] p. 25; UXQB *Mentales Modell* [N] [G5] p. 61; 1989-era *gedankliches Modell*‡ [G20] | — | メンタルモデル [T] in a 1990-based lecture, Rasmussen framing [J25]; 2015 Norman form not seen | not seen in the book; *zihinsel model* only in a reviewer's prose [T2] |
| system image | — | *System-Image* [E, hyphenated] [G18] p. 29 | — | システムイメージ [T] [J22] [J24] | — |
| gulfs of execution / evaluation | — | *Gulf of execution / Gulf of evaluation* [E] headings, p. 36 [G18]; running text *Auswertung* [N] [G17] pp. 143–144; 1989-era *Kluft der Ausführung / Auswertung*‡ [G20] | — | 実行と評価におけるへだたり [N, native word written in kana] [J22]; 実行のへだたり / 評価のへだたり (1990 lineage) [J26] | — |
| seven stages of action | — | *die sieben Handlungsstufen* [N] [G18] p. 37 | — | 行為の七段階 [N] [J22] | — |
| knowledge in the head / in the world | — | *Wissen im Kopf / in der Welt* [N] [G18] | — | 頭の中の知識 / 外界にある知識 [N] [J22] [J24] | — |
| slip | — | *Ausrutscher* [N] [G18] p. 158, [G19] pp. 159–160; 1989-era *Fehlleistungen*‡ [G20] | — | スリップ [T] [J22]; also 1990 lineage [J25] | — |
| mistake | — | *Irrtum / Irrtümer* [N]; *regelbasierte / wissensbasierte* (pp. 169, 173) [G18] [G19] | — | ミステーク [T] [J22]; 規則ベース / 知識ベースミステーク [H] [J25] | — |
| capture slip, description-similarity slip, mode error | — | not visible (absent from index) [G19] | — | not visible | — |
| human error; use error | *Benutzungsfehler* (use error) [N] [G3] §5.6 | ch. 5 *Menschliches Versagen?* [N] [G18] | ユースエラー (use error) [T] [J1] 3.3.3 | ヒューマンエラー [T] [J22] | — |
| human-centred design | *menschzentrierte Gestaltung* [N] [G1] §A.2, [G2] title | UXQB same, plus synonym *Benutzerzentrierte Gestaltung* [G5]; Norman 2016 *Human Centered Design* [E] [G18] p. 7 | 人間中心設計 [N] [J1] 3.2.6, [J6] 2.7 | 人間中心デザイン [H] [J22] | — (*insan odaklı tasarım* unverified) |
| root cause analysis | — | *Fehler-Ursachen-Analyse* [N] [G19] pp. 40, 152 | — | not seen | — |

### 2b. Field and method vocabulary

| Term | DE formal (DIN) | DE practitioner / book | JA formal (JIS) | JA practitioner / book | TR |
|---|---|---|---|---|---|
| usability | *Gebrauchstauglichkeit* [N] [G1] title and §3.1 | UXQB prefers *Usability* [E], lists Gebrauchstauglichkeit as synonym [G5] pp. 61, 63; UPA *Usability* ×35, Gebrauchstauglichkeit ×0 [G6]; Duden *die Usability*, glossed Benutzbarkeit [G11]; Krug title [G26] | 使用性 [N] (1999) [J4] [J3] → ユーザビリティ [T] (2020) [J1] [J2]; 使用性 survives in the JIS X software-quality series [J1] bibl. [18] | ユーザビリティ [T] (Krug title) [J19] | *kullanılabilirlik* [N] [T10]; TSE adopted ISO 9241-11 with its English title [T9]† |
| user experience | *User Experience* [E] in DIN's own headings [G1] §6.6.3, [G2] §5.6 | *User Experience / UX* [E] [G5] p. 62, [G6] | ユーザーエクスペリエンス (2019) [J6] → ユーザエクスペリエンス (2020, 2021) [J1] [J7] [T] | katakana; Kurosu's kanji proposal 実利用経験 [N] did not displace it [J9]† | *kullanıcı deneyimi* [N]; "UX" kept [E] [T10] |
| user | *Benutzer* [N] [G1] [G2] [G3] | practitioners say *Nutzer* (UPA 99 : 3; MuC paper 106 : 1) [G6] [G7] | 利用者 (1999) [J3] → ユーザー (2019) [J6] → ユーザ (2020/21) [J1] [J7] [T] | ユーザー (long-vowel form) [T] [J15] | *kullanıcı* [N] [T10] |
| context of use | *Nutzungskontext* [N] [G1] §7, [G2] §7.2 | same [G5] | 利用の状況 → 利用状況 [N] [J3] [J1] 3.1.15 | — | — |
| satisfaction | *Zufriedenstellung* [N] [G1] §6.4 | same [G5] | 満足度 (2019) [J6] / 満足 (2020) [J1] [N] | — | — |
| stakeholder | *Stakeholder* [E] [G2] §7.3.2 | UXQB *Interessenvertreter* [N] [G5] p. 61 | 利害関係者 [N] (2019) [J6] / ステークホルダ [T] (2020) [J1] | — | *paydaşlar* [N] [T10] |
| user need | *Erfordernis* [N] [G2] §7.3.2 | UXQB *Erfordernis* [G5]; UPA *Bedürfnis* ×26, Erfordernis ×0 [G6] | — | ユーザニーズ (in deliverable name) [T] [J8] slide 20 | — |
| prototype | — (headings only) | *Prototyp* [L] [G5] [G12] [G6] | プロトタイプ [T] [J6] 2.9 | 簡易 / 詳細プロトタイプ [H] [J11]† | *prototip, prototipleme* [L] [T12] |
| persona | — | *Persona* [E] [G5] [G6] [G24] | — | ペルソナ [T] [J11]† | *persona* with Turkish suffixes [T16]; English in a job posting [T17]† |
| journey map | — | *User Journey Map* [E], touchpoints glossed *Kontaktpunkte* [G5]; *Customer-Journey* [E] [G24] | — | カスタマージャーニーマップ [T] [J10]† | English "journey maps" in a job posting [T17]†; no Turkish form evidenced |
| wireframe | — | *Wireframe* [E] [G5] | — | — | *tel çerçeve / tel kafes* [N] or *Wireframe'ler* [E], mixed, vendor-localised [T11] [T12] |
| pain point | — | absent from UXQB v3.16 and UPA [G5] [G6]; *Pain Points* in business prose [G25]† | — | ペインポイント [T] [J15] | *pain point* [E] inside Turkish prose [T15]† |
| onboarding | — | *das Onboarding*; Duden's only sense is staff induction [G9] | — | — | — |
| jobs to be done | — | absent from UXQB and UPA [G5] [G6] | — | ジョブ [T] (book title ジョブ理論) [J20] | — |
| affinity diagram | — | *Affinitätsdiagramm* (quality-management register, KJ-Methode) [N] [G22]; *Affinity Mapping* [E] (one consultancy) [G23] | — | KJ法 / 親和図法 [N] [J18]†; アフィニティ・ダイアグラム [T] in vendor content [J16] | *Yakınlık Diyagramı (Affinity Diagram)* [N+E] [T13]† |
| contextual inquiry | — | *Kontextuelles Interview* [N] [G5] | — | コンテクスチュアルインクワイアリ（文脈調査）[T+N] [J17] | — |
| code (noun) | — | *Code* in every current source [G14] [G15] [G16]†; no current source uses *Kode* | — | コード [T] [J12] | *kod* [T14]† |
| coding (verb) | — | *codieren* (Duden-recommended; Kuckartz; MAXQDA) [G13] [G15] [G16]†; *kodieren / Kodierung* (German UPA) [G6] | — | コーディング [T] [J12] | *kodlama* [T14]† |
| codebook | — | *Kategorienhandbuch, Codierleitfaden* [N] [G15] §2.5; *Codebuch* not attested; MAXQDA's structure is *Codesystem* [G16]† | — | コードブック not attested; MAXQDA uses コードシステム [T] [J12] | *kod kitabı* not verified |
| category; theme | — | *Kategorie; Thema* [G15] §2.1, §2.3 | — | カテゴリ / カテゴリー [T] [J12] [J29] | *tema* [T14]† |
| thematic analysis | — | no German source found | — | (再帰的)テーマティック分析 [T+N] [J13] | *tematik analiz* [L] [T14]† |
| memo | — | *Memo* [G15] §4.5.2 | — | メモ [T] [J12] | — |

### 2c. Bristlenose codebook tag names

| Tag | DE formal (DIN) | DE practitioner / book | JA formal (JIS) | JA practitioner / book | TR |
|---|---|---|---|---|---|
| workaround | — | *der Workaround* [E], Duden IT sense [G8]†; absent from UXQB v3.16 and UPA [G5] [G6] | — | — (neither ワークアラウンド nor 回避策 found) | — (*geçici çözüm* unverified) |
| exploration | *Exploration* [E/L] [G3] §5.4.3 (beside *Entdeckung*, discovery, §5.4.2) | — | — | — | — |
| error recovery | *Behebung von Benutzungsfehlern* [N] [G3] §5.6.4 | — | — | — | — |
| interruption | *Unterbrechung* [N] [G3] §5.5.2 | — | — | — | — |
| trust; distrust | *Vertrauen* [N] [G1] §A.7.3; *Vertrauenswürdigkeit* [G3] §5.7.3; distrust — | — | — | — | — (*güven* unchecked) |
| expectation mismatch | adjacent only: *Erwartungskonformität* (conformity with expectations) [N] [G3] §5.3 | same [G5] | — | — | — |
| goal | *Ziel* [N] [G1] §5.3.3 | [G5] | 目標 [N] [J1] 3.1.10, [J6] 2.6 | — | — |
| mental model | see 2a | *Mentales Modell* [G5] | — | メンタルモデル [J25] | see 2a |
| unmet need | adjacent: *Erfordernis* [G2] | adjacent: *Bedürfnis* [G6] | — | adjacent: ユーザニーズ [J8] | — |
| learning curve | adjacent only: *Erlernbarkeit* (learnability) [G3] §5.4 | UXQB still *Lernförderlichkeit* [G5] | adjacent only: 習熟性 (learnability) [J1] | — | — (*öğrenme eğrisi* unchecked) |
| job-to-be-done | — | — | — | ジョブ [J20] | — |
| habit, avoidance, say-do gap, friction, dead end, abandonment, lost my place, feature request, desire path, assumption, prior experience, misconception, trigger, barrier, anxiety, time pressure, social influence, device/channel, aha moment, self-taught, expertise, first-time use | — | — | — | — | — |

The last row is the honest headline for the codebook: **23 of the 34 default UXR tag names (the 22 in the last row, plus distrust) have no attested form in any language or register examined**. Of the other 11, three are attested only as a neighbouring concept (unmet need, expectation mismatch, learning curve), and most of the rest come from German standards headings, which use the words for interaction principles, not as research codes.

## 3. The patterns

### Standards translate the process; practitioners borrow the methods

In German the register split is sharp and measurable. DIN translates the ergonomic process vocabulary that ISO defines (*Nutzungskontext, Nutzungsanforderung, Erfordernis, Zufriedenstellung, menschzentrierte Gestaltung, Benutzer*) but does not coin a German word for user experience, leaving *User Experience* in English in its own section headings, and the 2020 human-centred-design standard even writes *Stakeholdern* ([G1], [G2]). The common claim that "the standard calls it Benutzererlebnis" is not supported by DIN's headings. The UXQB certification glossary follows DIN on process concepts and translates *mental model* as *Mentales Modell*, but it prefers *Usability* to *Gebrauchstauglichkeit*, Germanises *Stakeholder* as *Interessenvertreter* where DIN does not, and keeps every method artefact in English: *Persona, Wireframe, Storyboard, Affordance, User Journey Map, Card-Sorting* ([G5]). Practitioner prose goes furthest: the German UPA's user-research paper uses "User Research" 132 times and *Gebrauchstauglichkeit* not once, says *Nutzer* where the standard says *Benutzer*, and *Bedürfnis* where the standard says *Erfordernis* ([G6]); a Mensch und Computer paper shows the same *Nutzer* preference, 106 to 1 ([G7]). Even official bodies wobble: an EU-OSHA German thesaurus renders the ISO definition with *Benutzerfreundlichkeit* ([G27]†), which is also Duden's everyday gloss for *Usability* ([G11]).

Japanese shows the same split in a different script. JIS writes headline concepts in **katakana** (ユーザビリティ, ユーザエクスペリエンス, アクセシビリティ, プロトタイプ, タスク) and the measurement and process vocabulary in **kanji** (利用状況, 効果, 効率, 満足, 目標, 人間中心設計, 要求事項) ([J1], [J6]). Practitioner and HCD-Net-adjacent writing uses katakana for every method artefact: ペルソナ, シナリオ, カスタマージャーニーマップ ([J10]†, [J11]†). One orthographic detail marks the register precisely: JIS Z 8521:2020 and Z 8530:2021 write ユーザ without the long-vowel mark, Z 8530:2019 wrote ユーザー, and practitioner writing overwhelmingly uses ユーザー ([J1], [J6], [J7], [J15]). In Turkish the evidence is too thin for a confident register map, but the visible pattern is the same shape: established concepts are Turkish even in practitioner text (*kullanılabilirlik, kullanıcı deneyimi, geri bildirim, paydaşlar*), while the job title "UX Researcher" and newer jargon such as *persona* and *pain point* stay English, taking Turkish suffixes ([T10], [T15]†, [T16]).

### Germany re-anglicised; Japan converted to katakana but kept its Norman coinages

Time moves the two languages in different directions. In German, a 1992 summary of the 1989 Norman translation uses *Einschränkungen, Zwangsfunktionen, Kluft der Ausführung / Auswertung, gedankliches Modell* and *Fehlleistungen*, where the 2016 translation has *Constraints, Forcing Functions, Gulf of execution / evaluation, mentale Modelle* and *Ausrutscher* ([G20]‡, [G18]). If those 1989 forms are the translator's rather than the summariser's (this is uncertain), German moved **from native words to English** for Norman's design vocabulary over 27 years, while *Mapping* and *Feedback* were already English in both eras. Part of the drift is Norman's own: "visibility" became "discoverability" and "signifier" was new in 2013, so not every change is a translation choice.

Japanese standards moved towards katakana: 使用性 became ユーザビリティ, 利用者 became ユーザ, and 有効さ / 満足度 became 効果 / 満足 between the 1999/2019 and 2020 editions ([J3], [J6], [J1]). The Norman translation did the opposite and held still. Its native coinages from 野島久雄's 1990 translation (対応づけ, 制約, 実行のへだたり / 評価のへだたり, 頭の中の知識, 概念モデル) reappear unchanged in the 2015 headings, and 野島 is credited as a translator of both ([J24], [J26], [J22], [J21]). The new 2013 concepts got katakana (シグニファイア) or a fresh Sino-Japanese compound (発見可能性). Nobody seems to have proposed 淵 for "gulf": a search for it returned no Japanese source ([J22]). The lesson for Bristlenose is that a term's local form is often a matter of **lineage**, set by whoever translated the canonical book first, not of a general rule about loanwords.

### Coined concepts stay English or katakana; psychology and everyday words get translated

Within the German Norman the split follows the kind of concept. The design-practice terms that Norman coined or carried into design (affordance as design uses it, signifier, mapping, constraint, forcing function, feedback, system image, the gulfs) stay English; the cognitive-psychology terms with a German academic tradition (mental model, conceptual model, slip, mistake, knowledge in the head, stages of action) are German ([G18], [G19]). The Japanese edition splits along a different line: concepts that arrived as academic loanwords or are new (affordance via Gibson, feedback, system image, signifier) are katakana, relational and structural concepts (mapping, constraint, discoverability, gulf, stages) are Sino-Japanese, and the error types スリップ and ミステーク are katakana, which keeps Norman's technical sense apart from everyday 失敗 or 誤り ([J22]; the motive is an inference). Turkish, on the evidence of one fetched review, coins all of them ([T2]).

This matters for the codebook because **most Bristlenose tag names are not coined concepts but ordinary English words**: trust, anxiety, habit, interruption, goal, barrier, trigger. Where DIN needed these words it simply used German ones (*Vertrauen, Unterbrechung, Ziel*), and DIN keeps *Exploration* only because the word is also ordinary German ([G1], [G3]). The terms of art in the list (workaround, mental model, say-do gap, desire path, job-to-be-done, aha moment) are a minority, and only three of those have attested local forms: *Workaround* is a Duden headword ([G8]†), mental model is *Mentales Modell* in the UXQB glossary and メンタルモデル in Japanese teaching material ([G5], [J25]), and Japanese has ジョブ from the JTBD book title ([J20]).

### German writes English in Latin script; Japanese never does

The two loanword cultures differ at the level of script. German absorbs an English noun into German grammar while keeping its spelling: it is capitalised, given a gender (*das Mapping*, *der Workaround*), given English plurals (*Affordances, Feedbacks*), and compounded German-style (*Mappingprobleme, System-Image, Usability-Test*) ([G17], [G18], [G5], [G6]). Japanese, by contrast, did not put Latin-script English into a single heading of the 2015 Norman table of contents, and JIS gives English only in brackets after a term's label in its definitions clause (ユーザビリティ（usability）) ([J22], [J1]). "Keeping the English term" in Japanese professional writing therefore means writing it in **katakana**; the bracketed Latin form is a definitional device, not running prose. Turkish academic writing uses the bracket the other way round, native term first and English after: *Sağlarlık Teorisi (Affordance Theory)*, *Yakınlık Diyagramı (Affinity Diagram)* ([T7]†, [T13]†). The German Norman does this once too, *Entdeckbarkeit (Discoverability)* ([G17] p. 145).

### Nobody explains their choices, except the Japanese standards committee

No translator's preface, glossary or translator's note was found in any of the three Norman translations. The German table of contents has only the author's preface, chapters, acknowledgements, notes, references and index ([G18]); the Japanese 訳注 and 訳者あとがき could not be seen ([J21]); the Turkish book's apparatus was not visible at all ([T1]). The nearest things to an explanation are three. The **German index** pairs English and German entry words (*Affordances* and *Angebotscharakter* at p. 10, *Prospective Memory* and *prospektives Erinnern*), which reads as a published term map without a policy statement ([G19]); German Wikipedia's *Affordanz* article recommends *Angebotscharakter* and notes that the English term is now common in practice ([G21]). **JIS Z 8521:2020 Annex JA** explains why Japan modified ISO 9241-11: Japan does not count UX as part of quality, does not accept that usability improves all UX, and treats part of UX as an outcome of use; it also drops ISO's "human-centred quality" as redundant with 利用の成果, to avoid confusing readers ([J1]). And the Japan Ergonomics Society's 2001 handbook records that the industry, government and academic team translating JIS Z 8530:2000 disagreed over 訳語の選定 (choice of translated terms) and settled the disputes by putting readability first ([J5]). That last principle, readability over fidelity, is the only stated rationale for term choice anywhere in the evidence.

## 4. What this means for the agent's rule

The draft rule has two parts that the evidence treats differently. **Storage and identity**: the tag key is the English string the codebook stores, and the 21 Sep 2026 ruling that shipped codebooks are not translated already settles that. Nothing found here challenges it, because it is an identity decision, not a claim about language. **Display**: what the researcher reads in the agent's prose. Here the strongest argument for showing the English tag name is not linguistic at all: the researcher sees that English string in the app's tag interface, so the agent must use the same string or the researcher cannot find what it is talking about. The evidence then bears on the gloss, and on whether "English plus a short local gloss" reads naturally in each language.

**German fits the rule best, with one correction.** German professional prose already carries many of these English nouns in Latin script ([G5], [G6], [G18]), so *affordance*, *signifier*, *mapping*, *constraint*, *feedback*, *workaround* and *persona* followed by a German gloss will read as normal German UX writing. The correction is the gloss: where the German Norman translates, the gloss should be the book's word, because that is what a German researcher learned. That means *slip* → *Ausrutscher*, *mistake* → *Irrtum*, *mental model* → *mentales Modell*, *conceptual model* → *Konzeptmodell*, *gulf of evaluation* → the book's *Gulf of evaluation* heading with *Auswertung* in the gloss, and *affordance* → *Angebotscharakter* if a German noun is wanted ([G18], [G19], [G21]). For everyday-word tags (trust, interruption, goal, error recovery) the gloss is simply the ordinary German word DIN uses (*Vertrauen, Unterbrechung, Ziel, Behebung von Benutzungsfehlern*) ([G1], [G3]); the English tag there is a label, not a term of art, and the gloss should not pretend otherwise. The owner's friend is right about direction but "wholesale" overclaims: even the anglophone UXQB translates *mental model*, *context of use* and *user need* ([G5]), and the 2016 Norman translates every error and psychology term.

**Japanese fits the rule worst, and probably needs display forms.** No Japanese source seen puts Latin-script English into running prose; the professional convention for a kept term is katakana, and for Norman's relational concepts it is a Sino-Japanese coinage ([J22], [J1]). A Japanese researcher who has read 『誰のためのデザイン？』 knows アフォーダンス, シグニファイア, フィードバック, システムイメージ, スリップ and ミステーク, and knows 制約, 対応づけ, 発見可能性 and 実行と評価のへだたり rather than "constraint" or "mapping" ([J22]). Italic Latin text with a gloss would therefore look foreign in a way it does not in German, and the sources give no precedent for italics in Japanese. The evidence supports a Japanese display order of **attested local form first, English tag in brackets** (for example アフォーダンス（affordance）, 制約（constraint）), which keeps the English string visible for identity and follows the JIS bracket convention. This needs a per-term display table, and it must be limited to attested forms: inventing katakana for *friction* or *dead end* would be no better evidenced than inventing kanji. For terms with no attested form, English plus a plain Japanese explanation remains the honest default.

**Turkish contradicts the owner's guess in writing, though not necessarily in speech.** The standard Turkish Norman, from the state science publisher, uses *sağlarlık* and *imleyen*, and a Turkish reader praised *sağlarlık* as "çok yerinde bir çeviri" (a very apt translation) ([T1], [T2]). Turkish academic titles put the Turkish term first and the English in brackets ([T7]†). Spoken use of "affordance" among Istanbul practitioners is plausible, and practitioner jargon such as *persona* and *pain point* does stay English ([T15]†, [T16]), but none of this was observed directly. For Turkish, the gloss for Norman terms should be the book's word (*sağlarlık, imleyen, geri bildirim, kavramsal model*), and because the book's exact forms vary between sources (*kısıtlama* or *kısıtlayıcılar*, *keşfedilirlik* or *keşfedilebilirlik*), the gloss should not be presented as "the book's term" until a physical copy is checked ([T2], [T3]†).

Put together, the evidence suggests replacing the single rule with three cases, decided per term and per locale. Where the locale's professional sources keep the English (German *Affordances, Workaround, Persona*), show the English tag with a light gloss. Where they use an attested local term (German *Ausrutscher*, Japanese 制約 or アフォーダンス, Turkish *sağlarlık*), show the English tag and use that attested term as the gloss, or in Japanese lead with it. Where there is no evidence, which is most of the default UXR codebook, show the English tag and explain it in plain words, without coining anything that looks like an established term. That keeps the tag identity English everywhere, which the evidence does not dispute, while letting the agent speak each researcher's professional vocabulary where that vocabulary demonstrably exists.

**A side finding for the chrome register.** The rule assumes the app chrome is correctly translated, and the evidence touches three chrome words. Bristlenose's German locale today uses *Kodes* and *Kode* for "Codes" (`bristlenose/locales/glossary.csv`; 12 strings in `de/desktop.json`) alongside *Codebuch* and *kodiert* elsewhere ([R1]). Every current German source seen writes the noun *Code*, Duden shows no *Kode* variant, and the verb is split between Duden-recommended *codieren* and the UPA's *kodieren* ([G13], [G14], [G15], [G6]). *Codebuch* is not attested in the Kuckartz school, which says *Kategorienhandbuch* or *Codierleitfaden*, nor is Japanese コードブック in MAXQDA's Japanese guide, which says コードシステム ([G15], [J12]). These are chrome decisions outside the agent rule, but they deserve a review by the locale owner.

## 5. Open questions

The largest gap is the codebook itself: **no source in any language treats these tag names as research codes**, so the locale forms for friction, dead end, abandonment, say-do gap, desire path, aha moment, first-time use and the rest can only come from asking native-speaking researchers. The most useful questions are concrete: show a researcher the English tag in a real report and ask which word they would write in a German, Japanese or Turkish deliverable; ask whether they would read the English tag in Latin script or expect katakana; and ask whether they have read the local Norman and recognise its terms. Spoken and written registers may differ, since the friend's evidence is spoken work talk and all the evidence here is written; one researcher interview per language would test that directly.

Several documents would settle specific cells. The running text of the German Norman at pp. 3, 10, 25, 36 and 158–173 would show how *Affordances* is glossed, whether the gulfs are glossed as *Kluft*, and how the slip subtypes are rendered ([G19]). The 2015 Japanese edition's index, which the NDL record says exists, would give the forms for conceptual model, mental model, forcing function and the slip subtypes, and any 訳注 ([J21]). The 解説 (commentary) of JIS Z 8521:2020 and Z 8530:2021, probably readable in the JISC viewer, may explain the ユーザ / ユーザー change and 効果 versus 有効さ ([J1], [J7]). A physical copy of the TÜBİTAK Norman would fix its Turkish forms and show slip, mistake and the gulfs ([T1]). The current UXQB CPUX-F 4.x and the CPUX-UR curriculum would show whether *Pain Point* and *Workaround* have entered the German certification vocabulary ([G5]). Yıldırım & Şimşek's Turkish qualitative-methods book would settle *kod kitabı*, and the NVivo Japanese interface would show whether ノード or コード is the tool word ([T14], [J12]). Finally, the practitioner columns rest on blogs, vendor pages and one-paper samples, not on a corpus; a count over German and Japanese job postings or conference programmes would turn several "plausible" cells into measured ones.

## What we could and could not see

| Source family | Seen | Not seen |
|---|---|---|
| DIN EN ISO 9241-11:2018, -210:2020, -110:2020 | Official DIN contents pages (all German section headings) [G1] [G2] [G3] | Clause 3 definitions, any national foreword, the 1999 German text; the DIN Media note on *Benutzerbindung* only as a search summary [G4]† |
| UXQB CPUX-F v3.16 DE (2020) | Full text, including the two-way term lists pp. 61–64 [G5] | CPUX-F 4.x (2023), CPUX-UR, any separate German glossary |
| German UPA; Mensch und Computer | One UPA paper (2019) and one MuC 2019 paper, read in full and term-counted [G6] [G7] | Any UPA glossary or quality-standards document; any wider corpus |
| Duden | Live entries for Onboarding, Feedback, Usability, Prototyp, codieren, Code [G9]–[G14] | Workaround only via a search summary [G8]†; no entries checked for Persona, Pain Point, Aha-Erlebnis, Lernkurve, Trampelpfad |
| Kuckartz & Rädiker; MAXQDA DE | Contents page of the 5th edition [G15]; MAXQDA German manuals only via search summaries [G16]† | The text of §2.3 on Kategorie, Code and Thema; current MAXQDA German menu labels; any German Braun & Clarke |
| Norman, German 2016 (Vahlen) | Title page, imprint, full table of contents, full index pp. 317–320, running text pp. 139–146 [G17] [G18] [G19] | Running text of chapters 1–3 and 5, including the affordance gloss, the gulfs and the slip taxonomy |
| Norman, German 1989 (Campus) | Bibliographic records [G28]; a 1992 third-party summary with page citations [G20] | The book's own text; whether the summary's terms are the translator's |
| JIS Z 8521:2020, Z 8530:2019 / 2021 | Z 8521:2020 clause 3, Annex JA and bibliography; Z 8530:2019 clause 2 and body; JSA previews; a committee member's 2021 paper; the JES handbooks [J1]–[J7] | 解説 of any JIS; body of Z 8530:2021; body of Z 8521:1999; JIS X 25010 |
| HCD-Net and Japanese practitioners | A 2023 keynote deck [J8]; vendor blogs [J15]–[J17]; others via search summaries only [J9]–[J11]† | Any HCD-Net 用語集 or certification material; job postings; conference transcripts |
| Norman, Japanese 2015 and 1990 (新曜社) | NDL record [J21]; the 2015 table of contents via two agreeing reading-note pages [J22] [J23]; a 2007 lecture series based on the 1990 translation [J24]–[J26] | Body text, index, 訳注, 訳者あとがき of either edition; no page numbers verified |
| Japanese qualitative methods | MAXQDA 2022 Japanese guide [J12]; catalogue and NDL records [J13] [J14] | NVivo Japanese UI; SCAT step names from a primary source; any use of コードブック |
| Turkish Norman (TÜBİTAK) | Publisher catalogue page [T1]; one reader's review [T2] | The book's text; a Scribd copy only via search summary [T3]†; first printing year |
| Turkish academia and TSE | Article and thesis titles and search summaries only [T5]–[T9]† | Article full texts (one PDF downloaded but could not be extracted); the TSE catalogue; Yıldırım & Şimşek |
| Turkish practitioners | One careers guide [T10]; vendor-localised pages [T11] [T12] | Medium, UXistanbul or any community glossary (blocked or not found); most claims rest on one secondary source each |

## Sources

### German

- **G1** — DIN EN ISO 9241-11:2018-11 (D), *Teil 11: Gebrauchstauglichkeit: Begriffe und Konzepte*. DIN contents page; §§3.1, 5.3.2, 5.3.3, 6.2–6.4, 6.6.3, 7, A.2, A.7.3. https://www.din.de/de/mitwirken/normenausschuesse/naerg/veroeffentlichungen/wdc-beuth:din21:279590417/toc-2757945/download
- **G2** — DIN EN ISO 9241-210:2020-03 (D), *Teil 210: Menschzentrierte Gestaltung interaktiver Systeme*. DIN contents page; §§5.6, 7.2, 7.3.2, 7.4.4. https://www.din.de/de/mitwirken/normenausschuesse/naerg/veroeffentlichungen/wdc-beuth:din21:313017070/toc-3104744/download
- **G3** — DIN EN ISO 9241-110:2020-10 (D), *Teil 110: Interaktionsprinzipien*. DIN contents page; §§5.3, 5.4.2–5.4.3, 5.5.2, 5.6, 5.6.4, 5.7.3. https://www.din.de/de/mitwirken/normenausschuesse/naerg/veroeffentlichungen/wdc-beuth:din21:320862700/toc-3147467/download
- **G4** — DIN Media product page, DIN EN ISO 9241-110 (search summary only). https://www.dinmedia.de/de/norm/din-en-iso-9241-110/320862700
- **G5** — UXQB e.V., *CPUX-F – Curriculum und Glossar*, Version 3.16 DE, 1 Nov 2020; Annex C.1–C.2, pp. 61–64; usability definition p. 10; affordance definition about p. 41 of the PDF. https://uxqb.org/public/documents/CPUX-F_DE_Curriculum-und-Glossar.pdf (mirror: https://tecnovy.com/uploads/editor/images/CPUX-F_DE_Curriculum-und-Glossar.pdf)
- **G6** — German UPA, Arbeitskreis User Research, *Fachschrift User Research: Nutzerzentrierung im Entwicklungsprozess sicherstellen*, file dated 20 Aug 2019, 21 PDF pages; coding passages PDF pp. 11, 13, 14. https://germanupa.de/sites/default/files/2021-11/190820upafachschriftuserresearchv100bf.pdf
- **G7** — Heuwing & Maletz, "Bürger-Services nutzerzentriert gestalten", *Mensch und Computer 2019 – Usability Professionals*, eds. Hess & Fischer, doi:10.18420/muc2019-up-0256. https://dl.gi.de/server/api/core/bitstreams/10647ef8-c474-4c98-b9d4-aebd0fd1487a/content
- **G8** — Duden, "Workaround" (search summary of the entry). https://www.duden.de/rechtschreibung/Workaround
- **G9** — Duden, "Onboarding" (fetched 3 Dec 2026). https://www.duden.de/rechtschreibung/Onboarding
- **G10** — Duden, "Feedback". https://www.duden.de/rechtschreibung/Feedback
- **G11** — Duden, "Usability". https://www.duden.de/rechtschreibung/Usability
- **G12** — Duden, "Prototyp". https://www.duden.de/rechtschreibung/Prototyp
- **G13** — Duden, "codieren". https://www.duden.de/rechtschreibung/codieren
- **G14** — Duden, "Code". https://www.duden.de/rechtschreibung/Code
- **G15** — Kuckartz & Rädiker, *Qualitative Inhaltsanalyse. Methoden, Praxis, Computerunterstützung*, 5. Auflage, Beltz Juventa; contents page: §2.1 p. 53, §2.3 p. 58, §2.4 p. 61, §2.5 p. 65, §2.6 p. 67, §4.5.2 p. 122, §9.3 p. 239. https://sisis.rz.htw-berlin.de/inh2023/12640870.pdf
- **G16** — MAXQDA, German manuals (MAX24 Online-Manual DE; MAX12 Handbuch), search summaries only. https://www.maxqda.com/de/download/manuals/MAX24-Online-Manual-Complete-DE.pdf
- **G17** — Norman, *The Design of Everyday Things: Psychologie und Design der alltäglichen Dinge*, überarbeitete und erweiterte Auflage, trans. Christian Eschenfelder, Verlag Franz Vahlen, München, © 2016, ISBN 978-3-8006-4809-2. Leseprobe, pp. 139–146. https://beckassets.blob.core.windows.net/product/readingsample/13374335/norman-the-design-everyday-things-9783800648092.pdf
- **G18** — Same edition, title page, imprint and Inhaltsverzeichnis. https://beckassets.blob.core.windows.net/product/toc/13374335/norman-the-design-everyday-things-9783800648092.pdf
- **G19** — Same edition, Sachverzeichnis, pp. 317–320. https://beckassets.blob.core.windows.net/product/register/13374335/norman-the-design-everyday-things-9783800648092.pdf
- **G20** — Karl Schmitz (tse Hamburg), summary of Norman, *Dinge des Alltags*, Jan 1992, citing pp. 135, 138, 212, 231; attribution of terms to the 1989 translator uncertain. https://www.tse.de/papiere/internet%20und%20netze/design/Norman88.php
- **G21** — de.wikipedia, "Affordanz" (accessed 3 Dec 2026). https://de.wikipedia.org/wiki/Affordanz
- **G22** — de.wikipedia, "Affinitätsdiagramm" and "KJ-Methode". https://de.wikipedia.org/wiki/Affinit%C3%A4tsdiagramm
- **G23** — Produkt+Markt, "Affinity Mapping". https://www.produktundmarkt.de/en/solutions/tools-and-templates/affinity-mapping/
- **G24** — t3n, headlines using *User-Interviews*, *Personas*, *Customer-Journey*. https://t3n.de/news/sammelst-user-interviews-daten-1285761/ ; https://t3n.de/news/ux-design-persona-konzept-1246642/ ; https://t3n.de/news/ueber-cookies-hinaus-erfasst-1238241/
- **G25** — gruender.de, "Pain Points" (search-result title only). https://www.gruender.de/vertrieb/pain-points/
- **G26** — Krug, *Don't make me think! Web & Mobile Usability: Das intuitive Web*, trans. Dubau & Herling, mitp 2014, ISBN 978-3-8266-9705-0. https://www.schweitzer-online.de/en/buch/Krug/Dont-make-me-think/9783826697050/A25505906/
- **G27** — EU-OSHA thesaurus, German entry for usability (search summary only). https://osha.europa.eu/de/tools-and-resources/eu-osha-thesaurus/term/62030e
- **G28** — Norman, *Dinge des Alltags: Gutes Design und Psychologie für Gebrauchsgegenstände*, trans. Katharine Cofer, Campus, Frankfurt/New York 1989, ISBN 3-593-34134-4 (bookseller records). https://www.abebooks.com/9783593341347/Dinge-Alltags-Gutes-Design-Psychologie-3593341344/plp

### Japanese

- **J1** — JIS Z 8521:2020, 人間工学－人とシステムとのインタラクション－ユーザビリティの定義及び概念 (MOD, ISO 9241-11:2018); clause 3 (3.1.1–3.3.3), §§6.2–6.4, 3.2.1, 附属書JA, 参考文献 [18]; via kikakurui. https://kikakurui.com/z8/Z8521-2020-01.html
- **J2** — JSA preview of JIS Z 8521:2020 (cover, まえがき, 序文). https://webdesk.jsa.or.jp/preview/pre_jis_z_08521_000_000_2020_j_ed10_ch.pdf
- **J3** — 小林大二, 「JIS Z 8521:2020 ユーザビリティの定義及び概念―改訂のポイント」, 人間工学 57 (Suppl.) S10-1, 2021. https://www.jstage.jst.go.jp/article/jje/57/Supplement/57_S10-1/_pdf
- **J4** — 日本人間工学会, 規格便覧 2000, item (12) (JIS Z 8521:1999, 使用性の手引). https://ergonomics.jp/official/page-docs/iso_jis/jenc/binran00/00_JIS.PDF
- **J5** — 日本人間工学会, 規格便覧 2001, items (13) and (20) (JIS Z 8530:2000, 訳語の選定). https://www.ergonomics.jp/official/page-docs/iso_jis/jenc/binran01/01_jis.pdf
- **J6** — JIS Z 8530:2019 (ISO 9241-210:2010), clause 2 (2.1–2.18) and body; via kikakurui. https://kikakurui.com/z8/Z8530-2019-01.html
- **J7** — JSA preview of JIS Z 8530:2021, contents (§§5.6, 7.3, 7.4). https://webdesk.jsa.or.jp/preview/pre_jis_z_08530_000_000_2021_j_ed10_ch.pdf
- **J8** — 福住伸一, 「ユーザビリティとソフトウェア品質」, JaSST'23 Hokkaido keynote, 8 Sep 2023, slides 8, 17, 19, 20. https://jasst.jp/symposium/jasst23hokkaido/pdf/S2.pdf
- **J9** — 黒須正明, HCD-Net通信 #21, Web担当者Forum, 8 Jul 2010 (search snippet only). https://webtan.impress.co.jp/e/2010/07/08/8110
- **J10** — HCD-Net, 2017年度冬季HCD研究発表会予稿集 (search summary only). https://www.hcdnet.org/archives/003/202107/2017年度冬季HCD研究発表会予稿集.pdf
- **J11** — IPSJ Magazine MGN540108 (search summary only). https://ipsj.ixsq.nii.ac.jp/record/87657/files/IPSJ-MGN540108.pdf
- **J12** — MAXQDA 2022 Getting Started guide, Japanese edition. https://www.maxqda.com/download/GettingStarted-MAXQDA2022-JP.pdf
- **J13** — 日本看護研究学会雑誌 45(2), 2022, article on (再帰的)テーマティック分析 (catalogue record). https://vufind.katalog.k.utb.cz/SummonRecord/FETCH-LOGICAL-j211a-1f755e41554cff24ec76ed9317422f5fba487bad56465ce7b29bd20013a8e6143/Details
- **J14** — 大谷尚, 「4ステップコーディングによる質的データ分析手法SCATの提案」, 名古屋大学 教育科学 54(2), 2007 (NDL record). https://id.ndl.go.jp/bib/10361347/eng
- **J15** — UXPin Japanese blog, ペインポイント article. https://www.uxpin.com/studio/jp/blog-jp/what-are-user-pain-points-jp
- **J16** — UXPin Japanese blog, アフィニティ・ダイアグラム article. https://www.uxpin.com/studio/jp/blog-jp/アフィニティダイアグラムとは/
- **J17** — UXPin Japanese blog, UXリサーチ早見表 (コンテクスチュアルインクワイアリ). https://www.uxpin.com/studio/jp/blog-jp/ux-research-cheat-sheet-ja/
- **J18** — KJ法 / 親和図法 explainers, secondary (search summaries only). https://www.issoh.co.jp/column/details/5134 ; https://crexgroup.com/ja/data/?p=172
- **J19** — Krug, 『超明快 Webユーザビリティ』, trans. 福田篤人, BNN新社 (Web担当者Forum excerpt series, 2016). https://webtan.impress.co.jp/e/2016/07/21/23338
- **J20** — Christensen et al., 『ジョブ理論』, trans. 依田光江, HarperCollins Japan (flier summary). https://www.flierinc.com/summary/1164
- **J21** — NDL record: ノーマン, 『誰のためのデザイン？ 増補・改訂版 ―認知科学者のデザイン原論』, trans. 岡本明・安村通晃・伊賀聡一郎・野島久雄, 新曜社, April 2015, 452 + 38 pp., ISBN 978-4-7885-1434-8, 索引あり. https://ndlsearch.ndl.go.jp/en/books/R100000002-I026313338
- **J22** — Scrapbox BCBookReadingCircle, reproduction of the 2015 table of contents. https://scrapbox.io/BCBookReadingCircle/%E3%80%8E%E8%AA%B0%E3%81%AE%E3%81%9F%E3%82%81%E3%81%AE%E3%83%87%E3%82%B6%E3%82%A4%E3%83%B3%EF%BC%9F%E3%80%80%E5%A2%97%E8%A3%9C%E3%83%BB%E6%94%B9%E8%A8%82%E7%89%88%E3%80%80%E2%80%95%E8%AA%8D%E7%9F%A5%E7%A7%91%E5%AD%A6%E8%80%85%E3%81%AE%E3%83%87%E3%82%B6%E3%82%A4%E3%83%B3%E5%8E%9F%E8%AB%96%E3%80%8F
- **J23** — Scrapbox kii-memo, reproduction of the 2015 table of contents (agrees with J22). https://scrapbox.io/kii-memo/%E8%AA%B0%E3%81%AE%E3%81%9F%E3%82%81%E3%81%AE%E3%83%87%E3%82%B6%E3%82%A4%E3%83%B3%EF%BC%9F
- **J24** — 手嶋教之, Ritsumeikan OCW 2007, lecture 3.2 知識の利用 (states it follows 野島's 1990 translation). https://www.ritsumei.ac.jp/ocw/se/2006-53924/lecture_doc/2006-53924-04.pdf
- **J25** — Same series, lecture 3.6 ヒューマンエラー. https://www.ritsumei.ac.jp/ocw/se/2006-53924/lecture_doc/2006-53924-08.pdf
- **J26** — Same series, lecture 3.7 デザインの原則. https://www.ritsumei.ac.jp/ocw/se/2006-53924/lecture_doc/2006-53924-09.pdf
- **J27** — ja.wikipedia, 「アフォーダンス」. https://ja.wikipedia.org/wiki/%E3%82%A2%E3%83%95%E3%82%A9%E3%83%BC%E3%83%80%E3%83%B3%E3%82%B9
- **J28** — CiNii Research record of a report by a translator of *Living with Complexity* (search snippet only; page loaded empty). https://cir.nii.ac.jp/crid/1570291227079491200?lang=en
- **J29** — M-GTA 分析ワークシート note, secondary. https://scrapbox.io/abetakalab/分析ワークシートの作り方

### Turkish

- **T1** — TÜBİTAK Yayınları catalogue: Norman, *Gündelik Şeylerin Tasarımı*, trans. Ayşe Mine Şengel, 3. Basım, ISBN 978-605-312-152-7, 363 pp., Yetişkin Kitaplığı 840. https://yayinlar.tubitak.gov.tr/yetiskin-kitapligi/1484-guendelik-seylerin-tasarimi-2basim.html
- **T2** — roktas.dev, review of *Gündelik Şeylerin Tasarımı*, 4 Feb 2024. https://roktas.dev/9/norman-2017/
- **T3** — Scribd upload of the TÜBİTAK edition (search summary only). https://www.scribd.com/document/702685770/Don-Norman-Gundelik-%C5%9Eeylerin-Tasar%C4%B1m%C4%B1-Tubitak-Yay%C4%B1nlar%C4%B1
- **T4** — Seller listings giving a 2017 "revised and expanded" printing (search summaries only). https://www.nadirkitap.com/gundelik-seylerin-tasarimi-don-norman-kitap42429856.html ; https://www.idefix.com/gundelik-seylerin-tasarimi-p-1229904
- **T5** — Elçioğlu & Bayrakçı, 2009, DergiPark (search summary only; PDF not extracted). https://dergipark.org.tr/en/download/article-file/209293
- **T6** — YÖK thesis, "Endüstri tasarımında karşılama kavramı" (title only). https://acikbilim.yok.gov.tr/handle/20.500.12812/211306
- **T7** — "Sağlarlık Teorisi (Affordance Theory) ve Mobil Cihazların Eğitimsel Sağlarlığı" (title only). https://www.researchgate.net/publication/376974287_Saglarlik_Teorisi_Affordance_Theory_ve_Mobil_Cihazlarin_Egitimsel_Saglarligi
- **T8** — "Mobil arayüz ve deneyim tasarımında temel ilkeler" (search summary only). https://www.researchgate.net/publication/378691489_MOBIL_ARAYUZ_VE_DENEYIM_TASARIMINDA_TEMEL_ILKELER
- **T9** — GlobalSpec listing, TS EN ISO 9241-11, 24 Apr 2002 (search summary only). https://standards.globalspec.com/std/1054453/ts-en-iso-9241-11
- **T10** — techcareer.net, UX Researcher career guide (fetched). https://www.techcareer.net/kariyer-rehberi-fikirleri-ve-basamaklari/ux-researcher
- **T11** — Miro Türkiye, "wireframe nedir". https://miro.com/tr/wireframe/what-is-a-wireframe/
- **T12** — CPO Club TR, tel çerçeveleme / Wireframe'ler / Prototipleme articles. https://cpoclub.com/tr/urun-tasarimi/prototipleme-ve-tel-cerceveleme-farki-nedir/
- **T13** — KÜRE Ansiklopedi, "Yakınlık Diyagramı (Affinity Diagram)" (search summary only). https://kureansiklopedi.com/tr/detay/yakinlik-diyagrami-affinity-diagram-513ed
- **T14** — DergiPark articles on içerik analizi / tematik analiz (search summaries only). https://dergipark.org.tr/en/download/article-file/2410890
- **T15** — tl;dv Turkish blog, pain points (search summary only). https://tldv.io/tr/blog/how-to-identify-user-pain-points/
- **T16** — The CX Lead TR, "Kullanıcı Personalara…". https://thecxlead.com/tr/cx-operasyon-yonetimi/kullanici-personalara-hayat-vermek-icin-arastirma-nasil-kullanilir/
- **T17** — Qureos listing of an Istanbul UX Researcher post (search summary only). https://app.qureos.com/jobs/ux-researcher-1757587320075

### Bristlenose repository

- **R1** — `bristlenose/locales/glossary.csv` (rows Codes → *Kodes* (de), Codebook → *Codebuch* (de), コードブック (ja)) and `bristlenose/locales/de/desktop.json` (12 strings with *Kode*), read 3 Dec 2026.

[G1]: https://www.din.de/de/mitwirken/normenausschuesse/naerg/veroeffentlichungen/wdc-beuth:din21:279590417/toc-2757945/download
[G2]: https://www.din.de/de/mitwirken/normenausschuesse/naerg/veroeffentlichungen/wdc-beuth:din21:313017070/toc-3104744/download
[G3]: https://www.din.de/de/mitwirken/normenausschuesse/naerg/veroeffentlichungen/wdc-beuth:din21:320862700/toc-3147467/download
[G4]: https://www.dinmedia.de/de/norm/din-en-iso-9241-110/320862700
[G5]: https://uxqb.org/public/documents/CPUX-F_DE_Curriculum-und-Glossar.pdf
[G6]: https://germanupa.de/sites/default/files/2021-11/190820upafachschriftuserresearchv100bf.pdf
[G7]: https://dl.gi.de/server/api/core/bitstreams/10647ef8-c474-4c98-b9d4-aebd0fd1487a/content
[G8]: https://www.duden.de/rechtschreibung/Workaround
[G9]: https://www.duden.de/rechtschreibung/Onboarding
[G10]: https://www.duden.de/rechtschreibung/Feedback
[G11]: https://www.duden.de/rechtschreibung/Usability
[G12]: https://www.duden.de/rechtschreibung/Prototyp
[G13]: https://www.duden.de/rechtschreibung/codieren
[G14]: https://www.duden.de/rechtschreibung/Code
[G15]: https://sisis.rz.htw-berlin.de/inh2023/12640870.pdf
[G16]: https://www.maxqda.com/de/download/manuals/MAX24-Online-Manual-Complete-DE.pdf
[G17]: https://beckassets.blob.core.windows.net/product/readingsample/13374335/norman-the-design-everyday-things-9783800648092.pdf
[G18]: https://beckassets.blob.core.windows.net/product/toc/13374335/norman-the-design-everyday-things-9783800648092.pdf
[G19]: https://beckassets.blob.core.windows.net/product/register/13374335/norman-the-design-everyday-things-9783800648092.pdf
[G20]: https://www.tse.de/papiere/internet%20und%20netze/design/Norman88.php
[G21]: https://de.wikipedia.org/wiki/Affordanz
[G22]: https://de.wikipedia.org/wiki/Affinit%C3%A4tsdiagramm
[G23]: https://www.produktundmarkt.de/en/solutions/tools-and-templates/affinity-mapping/
[G24]: https://t3n.de/news/sammelst-user-interviews-daten-1285761/
[G25]: https://www.gruender.de/vertrieb/pain-points/
[G26]: https://www.schweitzer-online.de/en/buch/Krug/Dont-make-me-think/9783826697050/A25505906/
[G27]: https://osha.europa.eu/de/tools-and-resources/eu-osha-thesaurus/term/62030e
[G28]: https://www.abebooks.com/9783593341347/Dinge-Alltags-Gutes-Design-Psychologie-3593341344/plp
[J1]: https://kikakurui.com/z8/Z8521-2020-01.html
[J2]: https://webdesk.jsa.or.jp/preview/pre_jis_z_08521_000_000_2020_j_ed10_ch.pdf
[J3]: https://www.jstage.jst.go.jp/article/jje/57/Supplement/57_S10-1/_pdf
[J4]: https://ergonomics.jp/official/page-docs/iso_jis/jenc/binran00/00_JIS.PDF
[J5]: https://www.ergonomics.jp/official/page-docs/iso_jis/jenc/binran01/01_jis.pdf
[J6]: https://kikakurui.com/z8/Z8530-2019-01.html
[J7]: https://webdesk.jsa.or.jp/preview/pre_jis_z_08530_000_000_2021_j_ed10_ch.pdf
[J8]: https://jasst.jp/symposium/jasst23hokkaido/pdf/S2.pdf
[J9]: https://webtan.impress.co.jp/e/2010/07/08/8110
[J10]: https://www.hcdnet.org/archives/003/202107/2017年度冬季HCD研究発表会予稿集.pdf
[J11]: https://ipsj.ixsq.nii.ac.jp/record/87657/files/IPSJ-MGN540108.pdf
[J12]: https://www.maxqda.com/download/GettingStarted-MAXQDA2022-JP.pdf
[J13]: https://vufind.katalog.k.utb.cz/SummonRecord/FETCH-LOGICAL-j211a-1f755e41554cff24ec76ed9317422f5fba487bad56465ce7b29bd20013a8e6143/Details
[J14]: https://id.ndl.go.jp/bib/10361347/eng
[J15]: https://www.uxpin.com/studio/jp/blog-jp/what-are-user-pain-points-jp
[J16]: https://www.uxpin.com/studio/jp/blog-jp/アフィニティダイアグラムとは/
[J17]: https://www.uxpin.com/studio/jp/blog-jp/ux-research-cheat-sheet-ja/
[J18]: https://www.issoh.co.jp/column/details/5134
[J19]: https://webtan.impress.co.jp/e/2016/07/21/23338
[J20]: https://www.flierinc.com/summary/1164
[J21]: https://ndlsearch.ndl.go.jp/en/books/R100000002-I026313338
[J22]: https://scrapbox.io/BCBookReadingCircle/%E3%80%8E%E8%AA%B0%E3%81%AE%E3%81%9F%E3%82%81%E3%81%AE%E3%83%87%E3%82%B6%E3%82%A4%E3%83%B3%EF%BC%9F%E3%80%80%E5%A2%97%E8%A3%9C%E3%83%BB%E6%94%B9%E8%A8%82%E7%89%88%E3%80%80%E2%80%95%E8%AA%8D%E7%9F%A5%E7%A7%91%E5%AD%A6%E8%80%85%E3%81%AE%E3%83%87%E3%82%B6%E3%82%A4%E3%83%B3%E5%8E%9F%E8%AB%96%E3%80%8F
[J23]: https://scrapbox.io/kii-memo/%E8%AA%B0%E3%81%AE%E3%81%9F%E3%82%81%E3%81%AE%E3%83%87%E3%82%B6%E3%82%A4%E3%83%B3%EF%BC%9F
[J24]: https://www.ritsumei.ac.jp/ocw/se/2006-53924/lecture_doc/2006-53924-04.pdf
[J25]: https://www.ritsumei.ac.jp/ocw/se/2006-53924/lecture_doc/2006-53924-08.pdf
[J26]: https://www.ritsumei.ac.jp/ocw/se/2006-53924/lecture_doc/2006-53924-09.pdf
[J27]: https://ja.wikipedia.org/wiki/%E3%82%A2%E3%83%95%E3%82%A9%E3%83%BC%E3%83%80%E3%83%B3%E3%82%B9
[J28]: https://cir.nii.ac.jp/crid/1570291227079491200?lang=en
[J29]: https://scrapbox.io/abetakalab/分析ワークシートの作り方
[T1]: https://yayinlar.tubitak.gov.tr/yetiskin-kitapligi/1484-guendelik-seylerin-tasarimi-2basim.html
[T2]: https://roktas.dev/9/norman-2017/
[T3]: https://www.scribd.com/document/702685770/Don-Norman-Gundelik-%C5%9Eeylerin-Tasar%C4%B1m%C4%B1-Tubitak-Yay%C4%B1nlar%C4%B1
[T4]: https://www.nadirkitap.com/gundelik-seylerin-tasarimi-don-norman-kitap42429856.html
[T5]: https://dergipark.org.tr/en/download/article-file/209293
[T6]: https://acikbilim.yok.gov.tr/handle/20.500.12812/211306
[T7]: https://www.researchgate.net/publication/376974287_Saglarlik_Teorisi_Affordance_Theory_ve_Mobil_Cihazlarin_Egitimsel_Saglarligi
[T8]: https://www.researchgate.net/publication/378691489_MOBIL_ARAYUZ_VE_DENEYIM_TASARIMINDA_TEMEL_ILKELER
[T9]: https://standards.globalspec.com/std/1054453/ts-en-iso-9241-11
[T10]: https://www.techcareer.net/kariyer-rehberi-fikirleri-ve-basamaklari/ux-researcher
[T11]: https://miro.com/tr/wireframe/what-is-a-wireframe/
[T12]: https://cpoclub.com/tr/urun-tasarimi/prototipleme-ve-tel-cerceveleme-farki-nedir/
[T13]: https://kureansiklopedi.com/tr/detay/yakinlik-diyagrami-affinity-diagram-513ed
[T14]: https://dergipark.org.tr/en/download/article-file/2410890
[T15]: https://tldv.io/tr/blog/how-to-identify-user-pain-points/
[T16]: https://thecxlead.com/tr/cx-operasyon-yonetimi/kullanici-personalara-hayat-vermek-icin-arastirma-nasil-kullanilir/
[T17]: https://app.qureos.com/jobs/ux-researcher-1757587320075
[R1]: #bristlenose-repository
