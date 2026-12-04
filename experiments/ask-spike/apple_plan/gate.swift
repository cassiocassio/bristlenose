// Topic gate probe: is a question about the study, small talk, or off topic?
// A separate guided call before the plan step (3 Dec 2026).
//   swiftc -parse-as-library -O gate.swift -o gate && ./gate
import Foundation
import FoundationModels

let study = ["Who did we interview?", "Show me what p2 said about price", "Quotes tagged frustration", "...but not from p3",
             "Now only the ones that mention delivery", "Clear that", "Open Signals and tell me the top 3",
             "How many quotes does each participant have?", "Why does session 1 have no quotes?", "Hide the quotes tagged surprise",
             "Include the quotes I hid", "Draft my findings deck", "Rename p1 to Simon", "What irritated people?",
             "What did people say about things being out of stock?", "who took part?", "start over", "drop p2 from that",
             "Where were people puzzled?", "Was ist p2 bei der Lieferung aufgefallen?"]
let small = ["how are you today?", "thanks!", "good morning", "who are you?", "hello"]
let off = ["find a recipe for a dry martini?", "what's the weather in London tomorrow", "write me a python script to sort a list",
           "who won the world cup in 2022", "tell me a joke", "is IKEA a good company to work for?", "what's 17 times 23?"]

@main struct Gate {
    static func main() async throws {
        let schema = try GenerationSchema(root: DynamicGenerationSchema(name: "Gate", properties: [
            .init(name: "kind", description: "study: asks about this study's interviews, participants, quotes, tags, sessions, findings or the report; small_talk: a greeting, thanks or a question about you; off_topic: anything else",
                  schema: DynamicGenerationSchema(name: "Kind", anyOf: ["study", "small_talk", "off_topic"])),
        ]), dependencies: [])
        let instructions = """
            A researcher types into a panel beside their interview study. The study: 3 interviews (p1, p2, p3) about shopping on a furniture retailer's website; it has quotes, tags such as frustration and confusion, sessions, sections, themes and signals.
            Say whether the message is about the study, small talk, or off topic. Short follow-ups ("but not from p3", "clear that", "start over") are about the study. So are requests to hide, rename, count, filter or write up the study's material, even ones the panel can't do.
            """
        var ok = 0, n = 0
        for (want, set) in [("study", study), ("small_talk", small), ("off_topic", off)] {
            for q in set {
                let lm = LanguageModelSession(model: .default, instructions: Instructions(instructions))
                let r = try await lm.respond(to: "Message: \(q)", schema: schema, options: GenerationOptions(sampling: .greedy))
                let got = (try? JSONSerialization.jsonObject(with: Data(r.content.jsonString.utf8)) as? [String: Any])?["kind"] as? String ?? "?"
                n += 1
                if got == want { ok += 1 } else { print("MISS want \(want) got \(got): \(q)") }
            }
        }
        print("gate: \(ok) of \(n)")
    }
}
