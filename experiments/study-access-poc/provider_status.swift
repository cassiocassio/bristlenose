// Only previously owned synthetic folders. --fresh adds a new tiny canary; no provider settings change.
import Foundation
import CryptoKit

let suffix = "Bristlenose-POC-20261027-6ef01348"
let home = FileManager.default.homeDirectoryForCurrentUser
let roots: [(String, URL)] = [
    ("local", URL(fileURLWithPath: "/private/tmp")),
    ("icloud", home.appendingPathComponent("Library/Mobile Documents/com~apple~CloudDocs")),
    ("dropbox", home.appendingPathComponent("Library/CloudStorage/Dropbox")),
    ("onedrive", home.appendingPathComponent("Library/CloudStorage/OneDrive-Personal"))
]
let keys: Set<URLResourceKey> = [
    .isUbiquitousItemKey, .ubiquitousItemDownloadingStatusKey,
    .ubiquitousItemIsDownloadingKey,
    .ubiquitousItemIsUploadedKey, .ubiquitousItemIsUploadingKey,
    .ubiquitousItemHasUnresolvedConflictsKey,
    .ubiquitousItemDownloadingErrorKey, .ubiquitousItemUploadingErrorKey
]
var results: [[String: Any]] = []
for (provider, parent) in roots {
    let folder = parent.appendingPathComponent(suffix)
    let url = folder.appendingPathComponent("synthetic-media.bin")
    var record: [String: Any] = ["provider": provider, "path": url.path]
    do {
        let ownership = try Data(contentsOf: folder.appendingPathComponent("OWNERSHIP.json"))
        let marker = try JSONSerialization.jsonObject(with: ownership) as? [String: Any]
        guard marker?["no_participant_data"] as? Bool == true else {
            record["refused"] = "Ownership marker not recognised"
            results.append(record)
            continue
        }
        let values = try url.resourceValues(forKeys: keys)
        record["resource_values"] = values.allValues.reduce(into: [String: String]()) {
            $0[$1.key.rawValue] = String(describing: $1.value)
        }
        record["unavailable_keys"] = keys.filter { values.allValues[$0] == nil }
            .map { $0.rawValue }.sorted()
        var coordinationError: NSError?
        var callbackRan = false
        let start = Date()
        NSFileCoordinator(filePresenter: nil).coordinate(readingItemAt: url, options: [],
                                                        error: &coordinationError) { coordinated in
            callbackRan = true
            do {
                let bytes = try Data(contentsOf: coordinated)
                record["bytes"] = bytes.count
                record["sha256"] = SHA256.hash(data: bytes).map { String(format: "%02x", $0) }.joined()
            } catch {
                record["read_error"] = String(describing: error)
            }
        }
        record["coordinated_callback_ran"] = callbackRan
        record["coordinated_read_ms"] = Date().timeIntervalSince(start) * 1000
        if let error = coordinationError { record["coordination_error"] = error.localizedDescription }
        if CommandLine.arguments.contains("--fresh") {
            let fresh = folder.appendingPathComponent("native-status-" + UUID().uuidString + ".txt")
            let payload = Data("Synthetic Bristlenose native status probe\n".utf8)
            var writeError: NSError?
            NSFileCoordinator(filePresenter: nil).coordinate(writingItemAt: fresh, options: [],
                                                            error: &writeError) { target in
                do { try payload.write(to: target, options: .atomic) }
                catch { record["fresh_write_error"] = String(describing: error) }
            }
            if let error = writeError { record["fresh_coordination_error"] = error.localizedDescription }
            record["fresh_canary"] = fresh.path
            var samples: [[String: Any]] = []
            for index in 0..<4 {
                if index > 0 { Thread.sleep(forTimeInterval: 1) }
                do {
                    // New URL object avoids relying on cached resource values.
                    let resource = try URL(fileURLWithPath: fresh.path).resourceValues(forKeys: keys)
                    let description = resource.allValues.reduce(into: [String: String]()) {
                        $0[$1.key.rawValue] = String(describing: $1.value)
                    }
                    samples.append(["seconds_after_write_approx": index, "resource_values": description])
                } catch {
                    samples.append(["seconds_after_write_approx": index, "error": String(describing: error)])
                }
            }
            record["fresh_samples"] = samples
        }
    } catch {
        record["error"] = String(describing: error)
    }
    results.append(record)
}
let data = try JSONSerialization.data(withJSONObject: results, options: [.prettyPrinted, .sortedKeys])
print(String(decoding: data, as: UTF8.self))
