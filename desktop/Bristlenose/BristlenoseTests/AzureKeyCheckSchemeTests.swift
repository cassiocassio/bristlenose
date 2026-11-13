import Foundation
import Testing
@testable import Bristlenose

/// https only, no userinfo, and the request URL rebuilt from scheme, host and port
/// (design-azure-connection §12). The key rides in an `api-key` header, so the host it is sent to
/// must be the one the researcher named.
extension AzureKeyCheckHardeningTests {
    @Suite("Azure key check: https only", .serialized)
    struct SchemeTests {
        private let schemeKey = "desktop.llmSettings.validation.azureEndpointScheme"

        @Test("A good https endpoint reaches the network once, to its own host, over https")
        func httpsGoesThrough() async {
            AzureStub.arm(status: 200)
            let (status, _) = await AzureKeyCheckHardeningTests.check(AzureKeyCheckHardeningTests.config())
            #expect(status == .online)
            #expect(AzureStub.seen.count == 1)
            #expect(AzureStub.seen.first?.url?.scheme == "https")
            #expect(AzureStub.seen.first?.url?.host == "acme.openai.azure.com")
        }

        @Test("http is refused with the shipped sentence, and nothing is sent")
        func httpIsRefused() async {
            AzureStub.arm(status: 200)
            let (status, message) = await AzureKeyCheckHardeningTests.check(
                AzureKeyCheckHardeningTests.config("http://acme.openai.azure.com"))
            #expect(status == .invalid)
            #expect(message?.key == schemeKey)
            #expect(AzureStub.seen.isEmpty, "the key must not leave the machine over http")
        }

        @Test("Userinfo is refused: the real host of https://acme.openai.azure.com@evil.example/ is evil.example")
        func userinfoIsRefused() async {
            AzureStub.arm(status: 200)
            for endpoint in ["https://acme.openai.azure.com@evil.example/",
                             "https://user:pw@acme.openai.azure.com"] {
                let (status, message) = await AzureKeyCheckHardeningTests.check(
                    AzureKeyCheckHardeningTests.config(endpoint))
                #expect(status == .invalid, "\(endpoint)")
                #expect(message?.key == schemeKey, "\(endpoint)")
            }
            #expect(AzureStub.seen.isEmpty)
        }

        @Test("The request builder refuses http and userinfo too, not only the validator in front of it")
        func builderRefuses() {
            for endpoint in ["http://acme.openai.azure.com",
                             "https://acme.openai.azure.com@evil.example/",
                             "acme.openai.azure.com"] {
                #expect(throws: URLError.self, "\(endpoint)") {
                    _ = try LLMValidator.buildRequest(
                        provider: .azure, key: "k",
                        azureConfig: AzureKeyCheckHardeningTests.config(endpoint))
                }
            }
        }

        @Test("The URL is rebuilt from scheme, host and port: a pasted path and query are dropped, a port is kept")
        func rebuiltFromOrigin() throws {
            let req = try LLMValidator.buildRequest(
                provider: .azure, key: "k",
                azureConfig: AzureKeyCheckHardeningTests.config(
                    "https://acme.openai.azure.com:8443/openai/deployments/x/chat/completions?foo=bar#frag"))
            #expect(req.url?.absoluteString
                    == "https://acme.openai.azure.com:8443/openai/deployments/prod/chat/completions?api-version=2024-10-21")
        }
    }
}
