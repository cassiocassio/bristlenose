// Apple Foundation Models runner for the bake-off, through the framework
// (the `fm` CLI is gated behind a machine-wide licence agreement).
//
//   swiftc -parse-as-library -O runner.swift -o runner
//   ./runner job.json out.json
//
// job.json: {"model": "ondevice"|"pcc", "mode": "tools"|"prefetched",
//            "instructions": "...", "python": "...", "exec": ".../tool_exec.py",
//            "tools": [{name, description, params: [{name, type, description, optional, enum}]}],
//            "conversations": [{"id", "study", "turns": [{"n", "prompt"}]}]}
import Foundation
import FoundationModels

struct ParamSpec: Codable { let name: String; let type: String; let description: String?; let optional: Bool?; let `enum`: [String]? }
struct ToolSpec: Codable { let name: String; let description: String; let params: [ParamSpec] }
struct TurnSpec: Codable { let n: String; let prompt: String }
struct ConvSpec: Codable { let id: String; let study: String; let turns: [TurnSpec] }
struct Job: Codable {
  let model: String; let mode: String; let instructions: String
  let python: String; let exec: String; let logDir: String
  let tools: [ToolSpec]; let conversations: [ConvSpec]
}

func schema(for spec: ToolSpec) throws -> GenerationSchema {
  var props: [DynamicGenerationSchema.Property] = []
  for p in spec.params {
    let s: DynamicGenerationSchema
    switch p.type {
    case "integer": s = DynamicGenerationSchema(type: Int.self)
    case "boolean": s = DynamicGenerationSchema(type: Bool.self)
    case "enum": s = DynamicGenerationSchema(name: "\(spec.name)_\(p.name)", anyOf: p.enum ?? [])
    case "chips":
      let chip = DynamicGenerationSchema(name: "Chip", description: "One filter chip", properties: [
        .init(name: "kind", schema: DynamicGenerationSchema(name: "ChipKind", anyOf: ["person", "tag", "text"])),
        .init(name: "mode", description: "person: said_by, mentions or not. tag: tagged or not_tagged. text: contains.",
              schema: DynamicGenerationSchema(name: "ChipMode", anyOf: ["said_by", "mentions", "not", "tagged", "not_tagged", "contains"])),
        .init(name: "value", description: "Speaker code, tag name or free text", schema: DynamicGenerationSchema(type: String.self)),
      ])
      s = DynamicGenerationSchema(arrayOf: chip)
    default: s = DynamicGenerationSchema(type: String.self)
    }
    props.append(.init(name: p.name, description: p.description, schema: s, isOptional: p.optional ?? false))
  }
  let root = DynamicGenerationSchema(name: "\(spec.name)_args", properties: props)
  return try GenerationSchema(root: root, dependencies: [])
}

struct BridgeTool: Tool {
  typealias Arguments = GeneratedContent
  typealias Output = String
  let name: String
  let description: String
  let parameters: GenerationSchema
  let study: String
  let python: String
  let exec: String
  let log: String

  func call(arguments: GeneratedContent) async throws -> String {
    let p = Process()
    p.executableURL = URL(fileURLWithPath: python)
    p.arguments = [exec, study, name, arguments.jsonString]
    var env = ProcessInfo.processInfo.environment
    env["BAKEOFF_LOG"] = log
    p.environment = env
    let out = Pipe()
    p.standardOutput = out
    p.standardError = FileHandle.nullDevice
    try p.run()
    let data = out.fileHandleForReading.readDataToEndOfFile()
    p.waitUntilExit()
    return String(decoding: data, as: UTF8.self)
  }
}

@main struct Runner {
  static func main() async throws {
    let args = CommandLine.arguments
    let job = try JSONDecoder().decode(Job.self, from: Data(contentsOf: URL(fileURLWithPath: args[1])))
    var results: [[String: Any]] = []
    let sys = SystemLanguageModel.default
    let pcc = PrivateCloudComputeLanguageModel()
    var meta: [String: Any] = ["model": job.model, "mode": job.mode]
    meta["ondevice_context_size"] = sys.contextSize
    meta["ondevice_availability"] = "\(sys.availability)"
    meta["pcc_availability"] = "\(pcc.availability)"
    meta["pcc_quota"] = "\(pcc.quotaUsage)"
    if let c = try? await pcc.contextSize { meta["pcc_context_size"] = c }
    meta["ondevice_languages"] = sys.supportedLanguages.map { $0.maximalIdentifier }.sorted()
    let instr = Instructions(job.instructions)
    meta["instructions_tokens"] = (try? await sys.tokenCount(for: instr)) ?? -1

    for conv in job.conversations {
      let log = "\(job.logDir)/\(job.model)-\(job.mode)-\(conv.id).jsonl"
      try? FileManager.default.removeItem(atPath: log)
      var tools: [any Tool] = []
      if job.mode == "tools" {
        for t in job.tools {
          tools.append(BridgeTool(name: t.name, description: t.description, parameters: try schema(for: t),
                                  study: conv.study, python: job.python, exec: job.exec, log: log))
        }
        meta["tools_tokens"] = (try? await sys.tokenCount(for: tools)) ?? -1
      }
      let session: LanguageModelSession = job.model == "pcc"
        ? LanguageModelSession(model: pcc, tools: tools, instructions: instr)
        : LanguageModelSession(model: sys, tools: tools, instructions: instr)
      var prevIn = 0, prevOut = 0, prevCached = 0
      for turn in conv.turns {
        var rec: [String: Any] = ["conv": conv.id, "n": turn.n, "prompt": turn.prompt]
        let t0 = Date()
        do {
          let r = try await session.respond(to: turn.prompt)
          rec["answer"] = r.content
        } catch {
          rec["answer"] = NSNull()
          rec["error"] = "\(error)"
        }
        rec["latency_s"] = Date().timeIntervalSince(t0)
        let u = session.usage
        rec["input_tokens"] = u.input.totalTokenCount - prevIn
        rec["cached_tokens"] = u.input.cachedTokenCount - prevCached
        rec["output_tokens"] = u.output.totalTokenCount - prevOut
        rec["context_tokens_after"] = u.input.totalTokenCount
        prevIn = u.input.totalTokenCount; prevOut = u.output.totalTokenCount; prevCached = u.input.cachedTokenCount
        var calls: [[String: Any]] = []
        for e in session.transcript {
          if case .toolCalls(let tc) = e {
            for c in tc { calls.append(["tool": c.toolName, "args": c.arguments.jsonString]) }
          }
        }
        rec["transcript_tool_calls_total"] = calls.count
        rec["log"] = log
        let logText = (try? String(contentsOfFile: log, encoding: .utf8)) ?? ""
        rec["log_lines_after"] = logText.split(separator: "\n").count
        results.append(rec)
        FileHandle.standardError.write("\(conv.id) \(turn.n): \(rec["error"] != nil ? "ERROR" : "ok") \(String(format: "%.1f", rec["latency_s"] as! Double))s\n".data(using: .utf8)!)
      }
    }
    let out: [String: Any] = ["meta": meta, "turns": results]
    let data = try JSONSerialization.data(withJSONObject: out, options: [.prettyPrinted, .sortedKeys])
    try data.write(to: URL(fileURLWithPath: args[2]))
  }
}
