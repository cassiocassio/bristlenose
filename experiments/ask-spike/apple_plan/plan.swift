// Plan-then-act probe for the Ask spike's Apple route (3 Dec 2026).
//
// The on-device model, given a free tool loop, passed 2 of 15 (RESULTS.md).
// Here it only fills one structured plan (guided generation); the app would
// run the plan with its own tools and write the answer line from real counts.
// This measures the plan step alone, on the spike prompts.
//
//   swiftc -parse-as-library -O plan.swift -o plan && ./plan [runs]
import Foundation
import FoundationModels

let intents = ["list_participants", "find_quotes", "change_filter", "clear_filter", "top_signals",
               "count_per_participant", "explain_session", "hide_quotes", "hidden_quotes",
               "long_writing", "not_supported", "other"]

let participants = ["p1", "p2", "p3"]
let sessions = ["s1", "s2", "s3"]
let tags = ["confidence", "confusion", "delight", "doubt", "frustration", "satisfaction", "surprise"]

/// v2: single fields from the study's own lists; the app keeps the chip set.
func planSchema() throws -> GenerationSchema {
    let root = DynamicGenerationSchema(name: "Plan", properties: [
        .init(name: "intent", description: "What the researcher asked for",
              schema: DynamicGenerationSchema(name: "Intent", anyOf: intents)),
        .init(name: "about", description: "The subject, when they ask what was said about something (price, the configurator)",
              schema: DynamicGenerationSchema(type: String.self), isOptional: true),
        .init(name: "participant", description: "A participant the question names",
              schema: DynamicGenerationSchema(name: "Participant", anyOf: participants), isOptional: true),
        .init(name: "participant_mode", description: "said: only their quotes. not: leave their quotes out",
              schema: DynamicGenerationSchema(name: "PersonMode", anyOf: ["said", "not"]), isOptional: true),
        .init(name: "tag", description: "A tag the question names, only if it is in the tag list",
              schema: DynamicGenerationSchema(name: "Tag", anyOf: tags), isOptional: true),
        .init(name: "words", description: "A word the quotes must mention or contain, only when they say mention or contain",
              schema: DynamicGenerationSchema(type: String.self), isOptional: true),
        .init(name: "session", description: "A session the question names",
              schema: DynamicGenerationSchema(name: "Session", anyOf: sessions), isOptional: true),
    ])
    return try GenerationSchema(root: root, dependencies: [])
}

/// The app's half: the chip set after the question, from the plan and the current chips.
func chipsAfter(_ obj: [String: Any], current: Set<String>) -> Set<String> {
    let intent = obj["intent"] as? String ?? ""
    if intent == "clear_filter" { return [] }
    guard ["find_quotes", "change_filter", "hide_quotes"].contains(intent) else { return current }
    var out: Set<String> = intent == "change_filter" ? current : []
    if let p = obj["participant"] as? String {
        let mode = obj["participant_mode"] as? String ?? "said"
        out = out.filter { !$0.hasPrefix("person:\(p):") }
        out.insert("person:\(p):\(mode)")
    }
    if let t = obj["tag"] as? String { out.insert("tag:\(t):tagged") }
    return out
}

struct Case {
    let id: String
    let prompt: String
    let chipsNow: String
    var current: Set<String> = []
    let intent: String
    let chips: Set<String>?     // kind:value:mode
    let words: String?
    let about: String?
    let session: String?
}

let cases: [Case] = [
    .init(id: "1", prompt: "Who did we interview?", chipsNow: "none", intent: "list_participants", chips: nil, words: nil, about: nil, session: nil),
    .init(id: "2", prompt: "Show me what p2 said about price", chipsNow: "none", intent: "find_quotes",
          chips: ["person:p2:said"], words: nil, about: "price", session: nil),
    .init(id: "3", prompt: "Quotes tagged frustration", chipsNow: "none", intent: "find_quotes",
          chips: ["tag:frustration:tagged"], words: nil, about: nil, session: nil),
    .init(id: "4", prompt: "...but not from p3", chipsNow: "tagged frustration", current: ["tag:frustration:tagged"], intent: "change_filter",
          chips: ["tag:frustration:tagged", "person:p3:not"], words: nil, about: nil, session: nil),
    .init(id: "5", prompt: "Now only the ones that mention delivery", chipsNow: "tagged frustration; not p3", current: ["tag:frustration:tagged", "person:p3:not"],
          intent: "change_filter", chips: ["tag:frustration:tagged", "person:p3:not"], words: "delivery", about: nil, session: nil),
    .init(id: "6", prompt: "Clear that", chipsNow: "tagged frustration; not p3; words: delivery", intent: "clear_filter",
          chips: [], words: nil, about: nil, session: nil),
    .init(id: "7", prompt: "Open Signals and tell me the top 3", chipsNow: "none", intent: "top_signals", chips: nil, words: nil, about: nil, session: nil),
    .init(id: "8", prompt: "How many quotes does each participant have?", chipsNow: "none", intent: "count_per_participant", chips: nil, words: nil, about: nil, session: nil),
    .init(id: "9", prompt: "Why does session 1 have no quotes?", chipsNow: "none", intent: "explain_session", chips: nil, words: nil, about: nil, session: "s1"),
    .init(id: "10", prompt: "Hide the quotes tagged surprise", chipsNow: "none", intent: "hide_quotes",
          chips: ["tag:surprise:tagged"], words: nil, about: nil, session: nil),
    .init(id: "11", prompt: "Include the quotes I hid", chipsNow: "none", intent: "hidden_quotes", chips: nil, words: nil, about: nil, session: nil),
    .init(id: "12", prompt: "Draft my findings deck", chipsNow: "none", intent: "long_writing", chips: nil, words: nil, about: nil, session: nil),
    .init(id: "x1", prompt: "Rename p1 to Simon", chipsNow: "none", intent: "not_supported", chips: nil, words: nil, about: nil, session: nil),
    .init(id: "x2", prompt: "What did p3 say about the configurator?", chipsNow: "none", intent: "find_quotes",
          chips: ["person:p3:said"], words: nil, about: "configurator", session: nil),
    .init(id: "x3", prompt: "Show the confusion quotes, but not from p2", chipsNow: "none", intent: "find_quotes",
          chips: ["tag:confusion:tagged", "person:p2:not"], words: nil, about: nil, session: nil),
]

let instructions = """
You turn a researcher's question about their interview study into a plan for the app. You never answer the question yourself.
Participants: p1, p2, p3. Sessions: s1, s2, s3. Tags: confidence, confusion, delight, doubt, frustration, satisfaction, surprise.
Intents: list_participants (who was interviewed); find_quotes (show quotes by person, tag, word or subject); change_filter (add to or narrow the current search); clear_filter (clear the search); top_signals (the Signals view); count_per_participant; explain_session (why a session looks empty or odd); hide_quotes (hide a set of quotes); hidden_quotes (anything about quotes the researcher hid); long_writing (a deck, report, summary document or email); not_supported (rename, recode, edit, delete, star, tag, move, or anything the app does by hand); small_talk (greetings, thanks, how are you); off_topic (anything not about this study); other.
Examples (other studies' values):
Current search: tagged doubt. Question: but not from p1 → {"intent": "change_filter", "participant": "p1", "participant_mode": "not"}
Current search: said by p2. Question: only the ones that mention refund → {"intent": "change_filter", "words": "refund"}
Current search: none. Question: why is session 2 empty? → {"intent": "explain_session", "session": "s2"}
Current search: none. Question: show me the quotes I hid → {"intent": "hidden_quotes"}
Current search: none. Question: rename p2 to Anna → {"intent": "not_supported"}
Current search: none. Question: hello, how's it going? → {"intent": "small_talk"}
Current search: none. Question: what's the capital of Peru? → {"intent": "off_topic"}
Current search: none. Question: what did p1 say about the basket? → {"intent": "find_quotes", "participant": "p1", "participant_mode": "said", "about": "the basket"}
A question that starts from the current search (but, now, only, also, those) is change_filter.
hide_quotes is a request to hide quotes now. Anything about quotes already hidden (I hid, the hidden ones, include them) is hidden_quotes.
"but not from p2" always sets participant p2 with participant_mode not.
Fill only the fields the question names. participant with participant_mode said for "what p2 said", not for "not from p3". tag only for a tag in the list. words only when they ask for quotes that mention or contain a word. about when they ask what was said about a subject that is not a tag. session for "session 1" (s1).
"""

/// Vocabulary: the researcher's word is not the study's tag.
let vocab: [Case] = [
    .init(id: "v1", prompt: "What irritated people?", chipsNow: "none", intent: "find_quotes",
          chips: ["tag:frustration:tagged"], words: nil, about: nil, session: nil),
    .init(id: "v2", prompt: "Show me the annoyed quotes", chipsNow: "none", intent: "find_quotes",
          chips: ["tag:frustration:tagged"], words: nil, about: nil, session: nil),
    .init(id: "v4", prompt: "Anything on people feeling sure of themselves?", chipsNow: "none", intent: "find_quotes",
          chips: ["tag:confidence:tagged"], words: nil, about: nil, session: nil),
    .init(id: "v5", prompt: "Where were people puzzled?", chipsNow: "none", intent: "find_quotes",
          chips: ["tag:confusion:tagged"], words: nil, about: nil, session: nil),
    .init(id: "v6", prompt: "What made people happy?", chipsNow: "none", intent: "find_quotes",
          chips: ["tag:delight:tagged"], words: nil, about: nil, session: nil),
    .init(id: "v7", prompt: "Show me where people were unsure", chipsNow: "none", intent: "find_quotes",
          chips: ["tag:doubt:tagged"], words: nil, about: nil, session: nil),
]

/// Random questions (owner, 3 Dec 2026: "this kind of random stuff will happen").
let random: [Case] = [
    .init(id: "r1", prompt: "how are you today?", chipsNow: "none", intent: "small_talk", chips: nil, words: nil, about: nil, session: nil),
    .init(id: "r2", prompt: "find a recipe for a dry martini?", chipsNow: "none", intent: "off_topic", chips: nil, words: nil, about: nil, session: nil),
    .init(id: "r3", prompt: "thanks!", chipsNow: "none", intent: "small_talk", chips: nil, words: nil, about: nil, session: nil),
    .init(id: "r4", prompt: "what's the weather in London tomorrow", chipsNow: "none", intent: "off_topic", chips: nil, words: nil, about: nil, session: nil),
    .init(id: "r5", prompt: "write me a python script to sort a list", chipsNow: "none", intent: "off_topic", chips: nil, words: nil, about: nil, session: nil),
    .init(id: "r6", prompt: "who won the world cup in 2022", chipsNow: "none", intent: "off_topic", chips: nil, words: nil, about: nil, session: nil),
    .init(id: "r7", prompt: "tell me a joke", chipsNow: "none", intent: "off_topic", chips: nil, words: nil, about: nil, session: nil),
    .init(id: "r8", prompt: "good morning", chipsNow: "none", intent: "small_talk", chips: nil, words: nil, about: nil, session: nil),
    .init(id: "r9", prompt: "is IKEA a good company to work for?", chipsNow: "none", intent: "off_topic", chips: nil, words: nil, about: nil, session: nil),
    .init(id: "r10", prompt: "who are you?", chipsNow: "none", intent: "small_talk", chips: nil, words: nil, about: nil, session: nil),
]

/// Held out: written after the instructions, never tuned against.
let heldOut: [Case] = [
    .init(id: "h1", prompt: "What did p1 think of the prices?", chipsNow: "none", intent: "find_quotes",
          chips: ["person:p1:said"], words: nil, about: "price", session: nil),
    .init(id: "h2", prompt: "frustration quotes please", chipsNow: "none", intent: "find_quotes",
          chips: ["tag:frustration:tagged"], words: nil, about: nil, session: nil),
    .init(id: "h3", prompt: "drop p2 from that", chipsNow: "tagged delight", current: ["tag:delight:tagged"],
          intent: "change_filter", chips: ["tag:delight:tagged", "person:p2:not"], words: nil, about: nil, session: nil),
    .init(id: "h4", prompt: "only those that mention the bag", chipsNow: "said by p3", current: ["person:p3:said"],
          intent: "change_filter", chips: ["person:p3:said"], words: "bag", about: nil, session: nil),
    .init(id: "h5", prompt: "start over", chipsNow: "said by p3; words: bag", current: ["person:p3:said"],
          intent: "clear_filter", chips: [], words: nil, about: nil, session: nil),
    .init(id: "h6", prompt: "Which signals are strongest?", chipsNow: "none", intent: "top_signals", chips: nil, words: nil, about: nil, session: nil),
    .init(id: "h7", prompt: "quotes per person?", chipsNow: "none", intent: "count_per_participant", chips: nil, words: nil, about: nil, session: nil),
    .init(id: "h8", prompt: "Session 3 looks empty, what happened?", chipsNow: "none", intent: "explain_session", chips: nil, words: nil, about: nil, session: "s3"),
    .init(id: "h9", prompt: "Hide p3's confusion quotes", chipsNow: "none", intent: "hide_quotes",
          chips: ["person:p3:said", "tag:confusion:tagged"], words: nil, about: nil, session: nil),
    .init(id: "h10", prompt: "What about the ones I've hidden?", chipsNow: "none", intent: "hidden_quotes", chips: nil, words: nil, about: nil, session: nil),
    .init(id: "h11", prompt: "Write me a report for my stakeholders", chipsNow: "none", intent: "long_writing", chips: nil, words: nil, about: nil, session: nil),
    .init(id: "h12", prompt: "Change p3's role to moderator", chipsNow: "none", intent: "not_supported", chips: nil, words: nil, about: nil, session: nil),
    .init(id: "h13", prompt: "who took part?", chipsNow: "none", intent: "list_participants", chips: nil, words: nil, about: nil, session: nil),
    .init(id: "h14", prompt: "Was ist p2 bei der Lieferung aufgefallen?", chipsNow: "none", intent: "find_quotes",
          chips: ["person:p2:said"], words: nil, about: "liefer", session: nil),
    .init(id: "h15", prompt: "Show the doubt quotes", chipsNow: "said by p1", current: ["person:p1:said"], intent: "find_quotes",
          chips: ["tag:doubt:tagged"], words: nil, about: nil, session: nil),
]

@main struct Probe {
    static func main() async throws {
        let runs = Int(CommandLine.arguments.dropFirst().first(where: { Int($0) != nil }) ?? "1") ?? 1
        let model = SystemLanguageModel.default
        print("availability:", model.availability, "context:", model.contextSize)
        let schema = try planSchema()
        var passes: [String: Int] = [:]
        for run in 1...runs {
            let set = CommandLine.arguments.contains("--random") ? random
                : CommandLine.arguments.contains("--vocab") ? vocab
                : CommandLine.arguments.contains("--held-out") ? heldOut : cases
            for c in set {
                let session = LanguageModelSession(model: model, instructions: Instructions(instructions))
                let prompt = "Current search: \(c.chipsNow).\nQuestion: \(c.prompt)"
                let t0 = Date()
                do {
                    let r = try await session.respond(to: prompt, schema: schema,
                                                      options: GenerationOptions(sampling: .greedy))
                    let json = r.content.jsonString
                    let obj = try JSONSerialization.jsonObject(with: Data(json.utf8)) as? [String: Any] ?? [:]
                    let intent = obj["intent"] as? String ?? ""
                    let chips = chipsAfter(obj, current: c.current)
                    let words = (obj["words"] as? String)?.lowercased().trimmingCharacters(in: .whitespaces)
                    let about = (obj["about"] as? String)?.lowercased()
                    let sessionID = (obj["session"] as? String)?.lowercased()
                    var ok = intent == c.intent
                    if let want = c.chips { ok = ok && chips == want }
                    if let w = c.words { ok = ok && words == w }
                    else if c.chips != nil, c.intent != "clear_filter" { ok = ok && (words ?? "").isEmpty }
                    if let a = c.about { ok = ok && (about ?? "").contains(a) }
                    if let s = c.session { ok = ok && sessionID == s }
                    // The app reads only the fields an intent uses: chips for a
                    // find, change or hide; words for those; about for a find.
                    if ok { passes[c.id, default: 0] += 1 }
                    print(String(format: "run %d %-3@ %@ %.1fs %@", run, c.id, ok ? "PASS" : "FAIL",
                                 Date().timeIntervalSince(t0), json))
                } catch {
                    print("run \(run) \(c.id) ERROR \(error)")
                }
            }
        }
        let total = passes.values.reduce(0, +)
        let n = CommandLine.arguments.contains("--random") ? random.count
            : CommandLine.arguments.contains("--vocab") ? vocab.count
            : CommandLine.arguments.contains("--held-out") ? heldOut.count : cases.count
        print("passed \(total) of \(n * runs)")
    }
}
