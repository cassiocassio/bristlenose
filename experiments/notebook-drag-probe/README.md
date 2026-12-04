# Notebook drag probe (P0, `docs/design-notebook.md` §13)

The question: when a quote is dragged out of the report's WKWebView, which
pasteboard types reach a native drop target? The answer decides how "drop on the
Notebook row" is built:
- **`text/uri-list` arrives as a URL** (`public.url`): the row reads the
  `bristlenose://` URL.
- **Nothing usable arrives:** the native side builds the drag from a bridge
  message instead.
- **N24:** if `public.url` arrives, check that it lights no project row.

`DragProbe` is a standalone app, with its own name and bundle id
(`local.scratch.dragprobe`): it shares no settings, data or Keychain with
Bristlenose, so it is safe to run beside it. It has two halves:
- **Left: a WKWebView** with one draggable card. Its `dragstart` sets
  `text/uri-list` (a `bristlenose://` URL), `text/plain` and
  `application/x-bristlenose-ref`.
- **Right: a native view** that logs every pasteboard type and value it is
  offered, on entry and on drop.

Built and launched on macOS 27 on 4 Dec 2026. Not yet dragged: a pointer drag
needs a hand (or a computer-use grant for the probe app).

## Run it (about a minute)

```bash
cd experiments/notebook-drag-probe && mkdir -p DragProbe.app/Contents/MacOS && cp Info.plist DragProbe.app/Contents/ && swiftc -O probe.swift -o DragProbe.app/Contents/MacOS/DragProbe
```

```bash
open -n experiments/notebook-drag-probe/DragProbe.app --args "$PWD/drag.log"
```

1. Drag the grey card onto the yellow area and let go.
2. Quit the probe.
3. Read the log: `cat drag.log`.

On macOS 15, do the same in the `sequoia` Tart guest on Iona. The log's first
line names the macOS version, so the logs can sit side by side.

## What to record

Paste each log into `docs/design-notebook.md` §13 under "Drag from the web
view", then mark the probe done there.
