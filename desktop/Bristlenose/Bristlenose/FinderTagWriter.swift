import Foundation

/// Sets and clears colours in a folder's Finder tags (`docs/design-finder-tags.md`,
/// step 3). Writes the attribute itself, as `"Name\nN"` entries, never through
/// `URLResourceKey.tagNamesKey`, which from inside the sandbox stores a standard
/// tag with no colour.
///
/// Every write is read, change, write, against what is on disk at that moment:
/// an entry we don't understand (not a string, a custom tag, a tag in another
/// language) is carried over untouched and in place. Removing a colour removes
/// only tags whose **name** is that colour's standard name, so a custom tag that
/// happens to be red is never deleted.
///
/// The legacy label in `com.apple.FinderInfo` is kept in step, as the system's
/// own write does (measured 10 Dec 2026, macOS 27): it holds the last coloured
/// tag's number, and with the tags attribute absent or empty the system reports
/// a tag rebuilt from it. Leaving a stale label behind would bring back a colour
/// the researcher just took off.
///
/// No security scope is started here: callers write only under a lease that is
/// already open, as the reader does.
enum FinderTagWriter {
    static let finderInfoName = "com.apple.FinderInfo"

    enum WriteError: Error, Equatable {
        case unreadable(errno: Int32)
        /// The attribute is there but isn't a list: we won't overwrite what we
        /// can't read.
        case malformed
        case unwritable(errno: Int32)
    }

    // MARK: Pure

    /// The colour a palette shows as applied: a tag whose name is one of the
    /// colour's standard names. A custom tag of that colour does not count,
    /// because unticking the colour would not remove it.
    static func appliedColours(_ entries: [Any], standard: [String: Int]) -> Set<Int> {
        Set(entries.compactMap { entry in
            (entry as? String).flatMap { standard[FinderTagReader.parse(entry: $0).name.lowercased()] }
        })
    }

    /// `entries` with `colour` applied or taken off. Applying a colour that is
    /// already applied changes nothing; applying adds `labelName` at the end,
    /// where Finder adds it. Taking off removes every tag whose name is a
    /// standard name for that colour, and nothing else.
    static func toggled(_ entries: [Any], colour: Int, on: Bool,
                        standard: [String: Int], labelName: String) -> [Any] {
        let applied = appliedColours(entries, standard: standard).contains(colour)
        if on {
            return applied ? entries : entries + ["\(labelName)\n\(colour)"]
        }
        guard applied else { return entries }
        return entries.filter { entry in
            guard let string = entry as? String else { return true }
            return standard[FinderTagReader.parse(entry: string).name.lowercased()] != colour
        }
    }

    /// The legacy label for these entries: the colour Finder draws for the last
    /// tag that has one, 0 for none.
    static func legacyLabel(_ entries: [Any], standard: [String: Int]) -> Int {
        for entry in entries.reversed() {
            guard let string = entry as? String else { continue }
            let number = FinderTagColour.number(for: FinderTagReader.parse(entry: string),
                                                standard: standard)
            if number != 0 { return number }
        }
        return 0
    }

    /// `FinderInfo` with only its label bits (the finder flags' 0x000E, byte 9)
    /// changed. Nil means "remove the attribute": nothing else was set in it.
    static func finderInfo(_ info: [UInt8]?, label: Int) -> [UInt8]? {
        var bytes = info ?? [UInt8](repeating: 0, count: 32)
        guard bytes.count >= 10 else { return info }
        bytes[9] = (bytes[9] & ~0x0E) | (UInt8(label & 7) << 1)
        return bytes.allSatisfy { $0 == 0 } ? nil : bytes
    }

    // MARK: Disk

    /// Off the main thread, and concurrent: a share that has stopped answering
    /// parks one thread for its own folder, never the main thread nor another
    /// project's writes. Each project's writes stay in order because its
    /// caller chains them (`ProjectIndex.setFinderTagColour`).
    private static let queue = DispatchQueue(label: "app.bristlenose.finder-tag-writes",
                                             qos: .userInitiated, attributes: .concurrent)

    static func perform<T: Sendable>(_ work: @escaping @Sendable () -> T) async -> T {
        await withCheckedContinuation { continuation in
            queue.async { continuation.resume(returning: work()) }
        }
    }

    /// The attribute's entries exactly as stored, strings and anything else.
    /// No attribute, or an empty one → the tag the system rebuilds from the
    /// legacy label, named as the system names that colour (`labelNames`,
    /// index = colour number), else `[]`.
    static func rawEntries(atPath path: String,
                           labelNames: [String] = FinderTagReader.legacyNames) -> Result<[Any], WriteError> {
        let name = FinderTagReader.attributeName
        let size = getxattr(path, name, nil, 0, 0, 0)
        if size < 0 {
            let code = errno
            return code == ENOATTR ? .success(legacyEntries(atPath: path, labelNames: labelNames)) : .failure(.unreadable(errno: code))
        }
        if size == 0 { return .success(legacyEntries(atPath: path, labelNames: labelNames)) }
        var buffer = [UInt8](repeating: 0, count: size)
        let read = getxattr(path, name, &buffer, size, 0, 0)
        if read < 0 {
            let code = errno
            return code == ENOATTR ? .success(legacyEntries(atPath: path, labelNames: labelNames)) : .failure(.unreadable(errno: code))
        }
        guard let object = try? PropertyListSerialization.propertyList(
            from: Data(buffer.prefix(read)), format: nil),
              let entries = object as? [Any] else { return .failure(.malformed) }
        return .success(entries.isEmpty ? legacyEntries(atPath: path, labelNames: labelNames) : entries)
    }

    private static func legacyEntries(atPath path: String, labelNames: [String]) -> [Any] {
        FinderTagReader.legacyTag(atPath: path).map { tag in
            let name = labelNames.indices.contains(tag.colour) && !labelNames[tag.colour].isEmpty
                ? labelNames[tag.colour] : tag.name
            return "\(name)\n\(tag.colour)"
        }
    }

    /// A folder's entries at one moment, held as plist data so it can cross to
    /// the writer's threads and back, and compared as the entries it holds.
    struct Snapshot: Sendable, Equatable {
        let data: Data

        init?(_ entries: [Any]) {
            guard let data = try? PropertyListSerialization.data(
                fromPropertyList: entries, format: .binary, options: 0) else { return nil }
            self.data = data
        }

        var entries: [Any] {
            (try? PropertyListSerialization.propertyList(from: data, format: nil)) as? [Any] ?? []
        }

        static func == (lhs: Snapshot, rhs: Snapshot) -> Bool {
            (lhs.entries as NSArray).isEqual(to: rhs.entries)
        }
    }

    /// What one write did, for undo and redo.
    struct Change: Sendable, Equatable {
        let before: Snapshot
        let after: Snapshot
    }

    /// Apply or take off one colour on the folder at `path`, re-reading first.
    /// Returns the entries before and after, for undo, or nil when nothing
    /// needed changing.
    @discardableResult
    static func setColour(_ colour: Int, on: Bool, atPath path: String,
                          standard: [String: Int] = FinderTagColour.current,
                          labelName: String,
                          labelNames: [String] = FinderTagReader.legacyNames) -> Result<Change?, WriteError> {
        switch rawEntries(atPath: path, labelNames: labelNames) {
        case .failure(let error): return .failure(error)
        case .success(let before):
            let after = toggled(before, colour: colour, on: on, standard: standard, labelName: labelName)
            if (after as NSArray).isEqual(to: before) { return .success(nil) }
            guard let old = Snapshot(before), let new = Snapshot(after) else { return .failure(.malformed) }
            if let error = write(after, atPath: path, standard: standard) { return .failure(error) }
            return .success(Change(before: old, after: new))
        }
    }

    /// Undo or redo one change: put `target` back exactly if the folder still
    /// holds `expected`, so nothing has touched it since. Otherwise apply just
    /// the colour (`colour`, `on`), so a change made in Finder meanwhile is
    /// kept rather than overwritten.
    static func restore(_ target: Snapshot, expecting expected: Snapshot,
                        orSet colour: Int, on: Bool, atPath path: String,
                        standard: [String: Int] = FinderTagColour.current,
                        labelName: String,
                        labelNames: [String] = FinderTagReader.legacyNames) -> WriteError? {
        switch rawEntries(atPath: path, labelNames: labelNames) {
        case .failure(let error): return error
        case .success(let now):
            if (now as NSArray).isEqual(to: expected.entries) {
                return write(target.entries, atPath: path, standard: standard)
            }
            if case .failure(let error) = setColour(colour, on: on, atPath: path, standard: standard,
                                                    labelName: labelName, labelNames: labelNames) {
                return error
            }
            return nil
        }
    }

    /// Replace the entries wholesale (undo), then the legacy label.
    static func write(_ entries: [Any], atPath path: String,
                      standard: [String: Int] = FinderTagColour.current) -> WriteError? {
        let name = FinderTagReader.attributeName
        if entries.isEmpty {
            if removexattr(path, name, 0) != 0, errno != ENOATTR {
                return .unwritable(errno: errno)
            }
        } else {
            guard let data = try? PropertyListSerialization.data(
                fromPropertyList: entries, format: .binary, options: 0) else { return .malformed }
            let result = data.withUnsafeBytes { setxattr(path, name, $0.baseAddress, data.count, 0, 0) }
            if result != 0 { return .unwritable(errno: errno) }
        }
        return writeLegacyLabel(legacyLabel(entries, standard: standard), atPath: path)
    }

    private static func writeLegacyLabel(_ label: Int, atPath path: String) -> WriteError? {
        var buffer = [UInt8](repeating: 0, count: 32)
        let read = getxattr(path, finderInfoName, &buffer, 32, 0, 0)
        let current: [UInt8]?
        if read < 0 {
            guard errno == ENOATTR else { return .unwritable(errno: errno) }
            current = nil
        } else {
            current = Array(buffer.prefix(read))
        }
        let next = finderInfo(current, label: label)
        if next == current { return nil }
        if let next {
            let result = next.withUnsafeBytes { setxattr(path, finderInfoName, $0.baseAddress, next.count, 0, 0) }
            return result == 0 ? nil : .unwritable(errno: errno)
        }
        if removexattr(path, finderInfoName, 0) != 0, errno != ENOATTR { return .unwritable(errno: errno) }
        return nil
    }
}
