// Apple's on-device model (FoundationModels, macOS 27) describing each screen: from the still
// (vision) and from the OCR lines alone. The same framework route as the 3 Dec context probe
// (docs/research/agent-free-tier-trimming-2026-12.md). On-device only; no PCC, no entitlements.
// Usage: fmprobe <inputs.json> <out.json> <instructions.txt>   inputs: [{n, image, ocr: [String]}]
import Foundation
import FoundationModels

struct In: Codable { let n: Int; let image: String; let ocr: [String] }
struct Out: Codable {
    let n: Int
    var vision: String?; var visionError: String?; var visionPromptTokens: Int?; var visionSeconds: Double?
    var text: String?; var textError: String?; var textPromptTokens: Int?; var textSeconds: Double?
}

let instructions = try String(contentsOfFile: CommandLine.arguments[3], encoding: .utf8)

let args = CommandLine.arguments
let inputs = try JSONDecoder().decode([In].self, from: Data(contentsOf: URL(fileURLWithPath: args[1])))
let model = SystemLanguageModel.default
var header: [String: String] = [
    "availability": "\(model.availability)",
    "contextSize": "\(model.contextSize)",
    "vision": "\(model.capabilities.contains(.vision))",
    "guidedGeneration": "\(model.capabilities.contains(.guidedGeneration))",
]
FileHandle.standardError.write("\(header)\n".data(using: .utf8)!)
let opts = GenerationOptions(samplingMode: .greedy, maximumResponseTokens: 120)
var outs: [Out] = []
for i in inputs {
    var o = Out(n: i.n)
    // Vision: the still alone.
    do {
        let url = URL(fileURLWithPath: i.image)
        let p = Prompt { "Describe this screen."; Attachment(imageURL: url) }
        o.visionPromptTokens = try? await model.tokenCount(for: p)
        let s = LanguageModelSession(model: model, instructions: instructions)
        let t0 = Date()
        let r = try await s.respond(to: p, options: opts)
        o.visionSeconds = Date().timeIntervalSince(t0)
        o.vision = r.content
    } catch { o.visionError = "\(error)" }
    // Text: the OCR lines alone.
    do {
        let lines = i.ocr.joined(separator: "\n")
        let p = Prompt { "Describe this screen from the text read off it (OCR, top to bottom):\n\(lines)" }
        o.textPromptTokens = try? await model.tokenCount(for: p)
        let s = LanguageModelSession(model: model, instructions: instructions)
        let t0 = Date()
        let r = try await s.respond(to: p, options: opts)
        o.textSeconds = Date().timeIntervalSince(t0)
        o.text = r.content
    } catch { o.textError = "\(error)" }
    FileHandle.standardError.write("\(i.n): V=\(o.vision ?? o.visionError ?? "") | T=\(o.text ?? o.textError ?? "")\n".data(using: .utf8)!)
    outs.append(o)
}
let enc = JSONEncoder(); enc.outputFormatting = [.prettyPrinted, .sortedKeys]
struct All: Codable { let header: [String: String]; let screens: [Out] }
try enc.encode(All(header: header, screens: outs)).write(to: URL(fileURLWithPath: args[2]))
