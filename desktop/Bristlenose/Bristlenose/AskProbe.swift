#if DEBUG && canImport(FoundationModels)
import Foundation
import FoundationModels
import os

// Brief measurement 1: does Apple's cloud model (Private Cloud Compute) run
// from a team-signed Debug build, where the unsigned probe failed with
// ModelManagerError 1046? `-BristlenoseAskPCCProbe <stage>` runs one stage at
// launch and logs before and after, so a trap inside the framework still
// leaves the last stage reached in the log:
//   bare     no tools, no instructions, one short prompt
//   instr    the agent's full instructions, no tools
//   onetool  one tool with no parameters
//   alltools the agent's eight tools from the sidecar spec file given by
//            -BristlenoseAskProbeSpec <path>
enum AskProbe {
    static let log = Logger(subsystem: "app.bristlenose", category: "ask")

    @MainActor
    static func runIfAsked() {
        guard let stage = UserDefaults.standard.string(forKey: "BristlenoseAskPCCProbe") else { return }
        Task { @MainActor in
            guard #available(macOS 27.0, *) else {
                log.notice("pcc probe: needs macOS 27")
                return
            }
            let model = PrivateCloudComputeLanguageModel()
            log.notice("pcc probe \(stage, privacy: .public): availability \(String(describing: model.availability), privacy: .public) quota \(String(describing: model.quotaUsage), privacy: .public)")
            do {
                var tools: [any Tool] = []
                var instructions = Instructions("Answer in one short sentence.")
                if stage == "instr" || stage == "alltools" {
                    let path = UserDefaults.standard.string(forKey: "BristlenoseAskProbeSpec") ?? ""
                    if let data = FileManager.default.contents(atPath: path),
                       let spec = try JSONSerialization.jsonObject(with: data) as? [String: Any] {
                        instructions = Instructions(spec["system"] as? String ?? "")
                        if stage == "alltools" {
                            for t in spec["tools"] as? [[String: Any]] ?? [] {
                                tools.append(ProbeTool(name: t["name"] as? String ?? "t",
                                                       description: t["description"] as? String ?? "",
                                                       parameters: try AskApple.schema(for: t)))
                            }
                        }
                    }
                }
                if stage == "onetool" {
                    tools.append(ProbeTool(name: "get_project_overview", description: "The study's overview.",
                                           parameters: try AskApple.schema(for: ["name": "get_project_overview", "params": []])))
                }
                log.notice("pcc probe \(stage, privacy: .public): making session with \(tools.count) tools")
                let session = LanguageModelSession(model: model, tools: tools, instructions: instructions)
                log.notice("pcc probe \(stage, privacy: .public): responding")
                let reply = try await session.respond(to: "Who did we interview?")
                log.notice("pcc probe \(stage, privacy: .public): OK \(reply.content.prefix(200), privacy: .public)")
            } catch {
                log.notice("pcc probe \(stage, privacy: .public): ERROR \(String(describing: error), privacy: .public)")
            }
        }
    }
}

@available(macOS 26.0, *)
private struct ProbeTool: Tool {
    typealias Arguments = GeneratedContent
    typealias Output = String
    let name: String
    let description: String
    let parameters: GenerationSchema
    func call(arguments: GeneratedContent) async throws -> String {
        AskProbe.log.notice("pcc probe tool \(name, privacy: .public) called: \(arguments.jsonString, privacy: .public)")
        return #"{"participants": ["p1", "p2", "p3"], "sessions": 3}"#
    }
}
#endif
