#if DEBUG && canImport(FoundationModels)
import Foundation
import FoundationModels

// The Apple Intelligence route of the Ask spike (see AskSession.swift).
// The tool list comes from the sidecar's spec, so both routes run on one
// declaration; schemas are built at run time with DynamicGenerationSchema,
// as the bake-off's runner did (experiments/agent-bakeoff/apple/runner.swift).

@available(macOS 26.0, *)
enum AskApple {

    /// One question on the session's Apple conversation (made on first use).
    @MainActor
    static func respond(session: AskSession, prompt: String) async throws -> String {
        let lm: LanguageModelSession
        if let existing = session.appleState() as? LanguageModelSession {
            lm = existing
        } else {
            var tools: [any Tool] = []
            for spec in session.toolSpecs {
                tools.append(try AskAppleTool(spec: spec, session: session))
            }
            let instructions = Instructions(session.systemPrompt)
            lm = try makeSession(route: session.route, tools: tools, instructions: instructions)
            session.setAppleState(lm)
        }
        let reply = try await lm.respond(to: prompt)
        return reply.content
    }

    @MainActor
    private static func makeSession(route: AskRoute, tools: [any Tool], instructions: Instructions) throws -> LanguageModelSession {
        guard route == .appleCloud else {
            return LanguageModelSession(model: SystemLanguageModel.default, tools: tools, instructions: instructions)
        }
        // Apple's cloud model traps inside FoundationModels on its first
        // respond from this team-signed Debug build (measured 3 Dec 2026,
        // AskProbe), and a trap can't be caught: it runs only on an explicit
        // opt-in, `-BristlenoseAskAllowPCC YES`. Never a silent fall back to
        // the on-device model, which would be recorded as the cloud.
        guard ProcessInfo.processInfo.arguments.contains("-BristlenoseAskAllowPCC") else {
            throw AskSession.AskError.unavailable("Apple's cloud model isn't available from this build.")
        }
        if #available(macOS 27.0, *) {
            return LanguageModelSession(model: PrivateCloudComputeLanguageModel(), tools: tools, instructions: instructions)
        }
        throw AskSession.AskError.unavailable("Apple's cloud model needs macOS 27.")
    }

    /// What the pop-up says about Apple Intelligence on this Mac.
    static func availability() -> String {
        switch SystemLanguageModel.default.availability {
        case .available: return "available"
        case .unavailable(let reason): return "\(reason)"
        }
    }

    static func schema(for spec: [String: Any]) throws -> GenerationSchema {
        let name = spec["name"] as? String ?? "tool"
        var props: [DynamicGenerationSchema.Property] = []
        for p in spec["params"] as? [[String: Any]] ?? [] {
            let pname = p["name"] as? String ?? "arg"
            let s: DynamicGenerationSchema
            switch p["type"] as? String ?? "string" {
            case "integer": s = DynamicGenerationSchema(type: Int.self)
            case "boolean": s = DynamicGenerationSchema(type: Bool.self)
            case "enum": s = DynamicGenerationSchema(name: "\(name)_\(pname)", anyOf: p["enum"] as? [String] ?? [])
            case "string_array": s = DynamicGenerationSchema(arrayOf: DynamicGenerationSchema(type: String.self))
            case "chips":
                let chip = DynamicGenerationSchema(name: "Chip", description: "One search chip", properties: [
                    .init(name: "kind", schema: DynamicGenerationSchema(name: "ChipKind", anyOf: ["person", "tag"])),
                    .init(name: "value", description: "A participant code or a tag name",
                          schema: DynamicGenerationSchema(type: String.self)),
                    .init(name: "mode", description: "person: said, mentions or not. tag: tagged, contains or not.",
                          schema: DynamicGenerationSchema(name: "ChipMode", anyOf: ["said", "mentions", "not", "tagged", "contains"])),
                ])
                s = DynamicGenerationSchema(arrayOf: chip)
            default: s = DynamicGenerationSchema(type: String.self)
            }
            props.append(.init(name: pname, description: p["description"] as? String, schema: s,
                               isOptional: p["optional"] as? Bool ?? false))
        }
        return try GenerationSchema(root: DynamicGenerationSchema(name: "\(name)_args", properties: props),
                                    dependencies: [])
    }
}

@available(macOS 26.0, *)
struct AskAppleTool: Tool {
    typealias Arguments = GeneratedContent
    typealias Output = String
    let name: String
    let description: String
    let parameters: GenerationSchema
    weak var session: AskSession?

    @MainActor
    init(spec: [String: Any], session: AskSession) throws {
        name = spec["name"] as? String ?? "tool"
        description = spec["description"] as? String ?? ""
        parameters = try AskApple.schema(for: spec)
        self.session = session
    }

    func call(arguments: GeneratedContent) async throws -> String {
        await Self.run(session, name, arguments.jsonString)
    }

    @MainActor
    private static func run(_ session: AskSession?, _ name: String, _ json: String) async -> String {
        guard let session else { return #"{"error": "the panel closed"}"# }
        // Unreadable arguments are refused, never run as {} (an empty
        // set_filter would clear the researcher's search).
        let args = (try? JSONSerialization.jsonObject(with: Data(json.utf8))) as? [String: Any]
        return AskSession.json(await session.runToolFromApple(name, args))
    }
}
#endif
