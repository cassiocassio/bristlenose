import Testing
@testable import Bristlenose

/// `PipelineRunner.runArguments`: every run carries the sidebar's name, so the
/// study's own copy of it (metadata.json, the manifest, the report filename)
/// follows a rename instead of resetting to the folder's name
/// (docs/design-project-name.md §1).
@Suite("PipelineRunner.runArguments")
struct PipelineRunnerArgumentsTests {

    @Test("The sidebar name goes as --project, after the path and --no-serve")
    func namesTheRun() {
        #expect(PipelineRunner.runArguments(path: "/s/Opholdsstue", name: "Opholdsstue renamed", clean: false)
            == ["run", "/s/Opholdsstue", "--no-serve", "--project=Opholdsstue renamed"])
    }

    @Test("A name starting with a dash stays one argument")
    func dashNameIsNotAnOption() {
        let args = PipelineRunner.runArguments(path: "/s/x", name: "-draft", clean: false)
        #expect(args.last == "--project=-draft")
    }

    @Test("Trimmed as the serve trims; an empty name is left out")
    func trimsAndOmitsEmpty() {
        #expect(PipelineRunner.runArguments(path: "/s/x", name: "  Acme \n", clean: false).last == "--project=Acme")
        #expect(PipelineRunner.runArguments(path: "/s/x", name: "   ", clean: false) == ["run", "/s/x", "--no-serve"])
    }

    @Test("Re-analyse keeps --clean")
    func clean() {
        #expect(PipelineRunner.runArguments(path: "/s/x", name: "X", clean: true)
            == ["run", "/s/x", "--no-serve", "--project=X", "--clean"])
    }
}
