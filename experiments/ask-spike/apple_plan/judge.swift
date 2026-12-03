// By-meaning judge probe for the Ask spike's Apple route (3 Dec 2026).
//
// "What did p2 say about price" means quotes about price, not the word. The
// on-device model sees p2's quotes in small batches and picks, by guided
// generation, the numbers of the ones about the subject. Compared with the
// set Claude chose in the app (RESULTS.md).
//
//   swiftc -parse-as-library -O judge.swift -o judge && ./judge p2.json price
import Foundation
import FoundationModels

@main struct Judge {
    static func main() async throws {
        let args = CommandLine.arguments
        let quotes = try JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: args[1]))) as! [[String: String]]
        let subject = args[2]
        let reference: Set<String> = ["q-p2-69", "q-p2-478", "q-p2-1570", "q-p2-1813", "q-p2-1627", "q-p2-1677"]
        let batch = Int(args.count > 3 ? args[3] : "6") ?? 6
        // v2: name each quote's topic first, then decide (a small model
        // decides better after it has said what the quote is about).
        let item = DynamicGenerationSchema(name: "Item", properties: [
            .init(name: "number", schema: DynamicGenerationSchema(type: Int.self)),
            .init(name: "topic", description: "What this quote is mainly about, in three words",
                  schema: DynamicGenerationSchema(type: String.self)),
            .init(name: "about_subject", description: "true only if the quote talks about the subject itself",
                  schema: DynamicGenerationSchema(type: Bool.self)),
        ])
        let pick = DynamicGenerationSchema(name: "Pick", properties: [
            .init(name: "items", schema: DynamicGenerationSchema(arrayOf: item)),
        ])
        let schema = try GenerationSchema(root: pick, dependencies: [])
        var chosen = Set<String>()
        let t0 = Date()
        // v3: no hand-written hints. The model first says what counts as the
        // subject and what doesn't; the judge then uses that list.
        let expandSchema = try GenerationSchema(root: DynamicGenerationSchema(name: "Scope", properties: [
            .init(name: "counts", description: "Up to eight words or ideas that mean the subject",
                  schema: DynamicGenerationSchema(arrayOf: DynamicGenerationSchema(type: String.self))),
            .init(name: "does_not_count", description: "Up to four nearby topics that are not the subject",
                  schema: DynamicGenerationSchema(arrayOf: DynamicGenerationSchema(type: String.self))),
        ]), dependencies: [])
        let expander = LanguageModelSession(model: .default, instructions: Instructions(
            "You help find interview quotes about a subject in a study of shopping on a furniture website."))
        let scopeReply = try await expander.respond(to: "Subject: \(subject)", schema: expandSchema,
                                                     options: GenerationOptions(sampling: .greedy))
        let scope = try JSONSerialization.jsonObject(with: Data(scopeReply.content.jsonString.utf8)) as? [String: Any] ?? [:]
        let counts = (scope["counts"] as? [String] ?? []).joined(separator: ", ")
        let notCounts = (scope["does_not_count"] as? [String] ?? []).joined(separator: ", ")
        print("scope: counts [\(counts)] not [\(notCounts)]")
        for start in stride(from: 0, to: quotes.count, by: batch) {
            let slice = Array(quotes[start..<min(start + batch, quotes.count)])
            var text = "Subject: \(subject). Which of these quotes are about \(subject), even when they don't use the word?\n"
            for (i, q) in slice.enumerated() { text += "\(i + 1). \(q["text"] ?? "")\n" }
            let session = LanguageModelSession(model: .default, instructions: Instructions(
                "You judge whether each numbered interview quote is about \(subject), by meaning. "
                + "These count as \(subject): \(counts). These do not, unless they also touch \(subject): \(notCounts). "
                + "Give every quote's number, its topic, and whether it is about the subject."))
            do {
                let r = try await session.respond(to: text, schema: schema, options: GenerationOptions(sampling: .greedy))
                let obj = try JSONSerialization.jsonObject(with: Data(r.content.jsonString.utf8)) as? [String: Any] ?? [:]
                for it in obj["items"] as? [[String: Any]] ?? [] {
                    guard let n = it["number"] as? Int, n >= 1, n <= slice.count, it["about_subject"] as? Bool == true else { continue }
                    chosen.insert(slice[n - 1]["id"] ?? "")
                }
            } catch {
                print("batch \(start) ERROR \(error)")
            }
        }
        let tp = chosen.intersection(reference).count
        print(String(format: "%.1fs; chose %d; agree with Claude on %d of %d; extra %d",
                     Date().timeIntervalSince(t0), chosen.count, tp, reference.count, chosen.count - tp))
        for id in chosen.sorted() {
            let text = quotes.first { $0["id"] == id }?["text"] ?? ""
            print(reference.contains(id) ? "  both  " : "  apple ", id, String(text.prefix(90)))
        }
        for id in reference.subtracting(chosen).sorted() {
            let text = quotes.first { $0["id"] == id }?["text"] ?? ""
            print("  claude", id, String(text.prefix(90)))
        }
    }
}
