import Foundation
import FoundationModels

@main struct Probe {
  static func main() async {
    let sys = SystemLanguageModel.default
    print("on-device availability:", sys.availability)
    print("on-device contextSize:", sys.contextSize)
    print("on-device supports en:", sys.supportedLanguages.contains(Locale.Language(identifier: "en")), "count:", sys.supportedLanguages.count)
    let pcc = PrivateCloudComputeLanguageModel()
    print("PCC availability:", pcc.availability)
    print("PCC quotaUsage:", pcc.quotaUsage)
    do { print("PCC contextSize:", try await pcc.contextSize) } catch { print("PCC contextSize error:", error) }
    do {
      let s = LanguageModelSession(model: sys, instructions: "Answer in one short sentence.")
      let t0 = Date()
      let r = try await s.respond(to: "Say hello.")
      print("on-device reply:", r.content, "secs:", Date().timeIntervalSince(t0))
      print("usage:", s.usage)
    } catch { print("on-device respond error:", error) }
    do {
      let s = LanguageModelSession(model: pcc, instructions: "Answer in one short sentence.")
      let t0 = Date()
      let r = try await s.respond(to: "Say hello.")
      print("PCC reply:", r.content, "secs:", Date().timeIntervalSince(t0))
      print("usage:", s.usage)
    } catch { print("PCC respond error:", error) }
  }
}
