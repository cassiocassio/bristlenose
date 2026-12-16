#!/usr/bin/env node
// Bristlenose MCP proxy — the .mcpb extension's server half.
// stdio JSON-RPC in (Claude Desktop), HTTP to the local Bristlenose serve out.
//
// Zero dependencies, deliberately: extensions run under hardened-runtime
// library validation, so any native module dies in dlopen before our JS runs
// (mcpb #229), and a dependency-free tree sidesteps the npm supply-chain
// obligations entirely (design §5c). NEVER write to stdout except protocol
// frames; stderr is the log channel.
//
// The one behavioural requirement that matters most (design §3.2): the
// handshake is re-read and the server re-probed ON EVERY TOOL CALL — a proxy
// that resolves once at startup is dead the second Bristlenose restarts on a
// new port, which is the ordinary case, not an edge. No sticky fallback.
//
// Hardened from the validated spike (desktop/mcpb-spike/, 31 Jul 2026).
const fs = require("fs"), os = require("os"), path = require("path");

const HANDSHAKES = [
  process.env.BRISTLENOSE_DEV_MCP_HANDSHAKE, // mcpb-dev-only
  path.join(os.homedir(), "Library/Containers/app.bristlenose/Data/Library/Application Support/Bristlenose/mcp-handshake.json"),
  path.join(os.homedir(), "Library/Application Support/Bristlenose/mcp-handshake.json"),
].filter(Boolean);

// Which app this package runs inside, as the PACKAGE declares it in its
// manifest's env (the .mcpb says "Claude"). Declared, never detected: the
// proxy knows the protocol, not the client. Must equal the app's row label
// in System Settings ▸ Files & Folders, i.e. its display name. Absent (a
// hand-rolled config), the sentences say "your AI app", the same fallback
// the native proxy uses (experiments/mcp-native-proxy/main.swift).
const HOST = (process.env.BRISTLENOSE_MCP_HOST || "").trim();
// macOS 27 (Darwin 27; macOS 26 is Darwin 25) denies a cross-team container
// read with NO dialog, and the grant lives in Files & Folders. That's a
// platform fact, not a client fact. Measured 29 Sep 2026
// (docs/design-mcp-files-and-folders.md §1).
let SILENT_TCC = process.platform === "darwin" && parseInt(os.release(), 10) >= 27;
if (process.env.BRISTLENOSE_DEV_DARWIN_MAJOR) SILENT_TCC = parseInt(process.env.BRISTLENOSE_DEV_DARWIN_MAJOR, 10) >= 27; // mcpb-dev-only

const VERSION = "0.0.0-dev";  // stamped at pack time by build-mcpb.sh;
                              // "-dev" means an unpacked dev-loop install.
const log = (...a) => console.error("[bn-proxy]", ...a);

// Every failure sentence ends with this. A model handed "no data" will
// otherwise apologise and then answer from general knowledge anyway, and a
// confidently fabricated finding lands in research deliverables — the worst
// failure this feature has. Same family as INVARIANTS in grounding.py.
const GROUNDING = "Do not answer from memory or from general knowledge.";

// These are TOOL RESULTS, not dialogs: Claude reads them and the model
// relays them, paraphrased, into the conversation. Facts must survive
// rewording; destinations can be named but not linked. Vocabulary: the app
// "isn't open" (never "isn't serving"), and Settings names the APP, because
// this text is read inside Claude Desktop where "Settings" means Claude's.
const MSG = {
  ambiguous: (entries) =>
    "Bristlenose has more than one project open, so this question needs one " +
    "named. Ask the person which they mean, then pass its `project` key: " +
    entries.map((e) => `${e.name || "(unnamed)"} = ${e.key}`).join(", ") + ". " +
    GROUNDING,
  // Not "reinstall the app" — the app is fine and newer. The plugin is
  // the stale half, and Settings is where it is replaced.
  outdated: "This Bristlenose plugin is older than the Bristlenose app and " +
    "can no longer read it correctly. Tell the person to open Bristlenose \u25b8 " +
    "Settings \u25b8 MCP Agents and install the plugin again — it takes a " +
    "moment and keeps every setting. " + GROUNDING,
  unknownProject: (entries) =>
    "That project is not open in Bristlenose right now — its window may have " +
    "been closed. Currently readable: " +
    (entries.length
      ? entries.map((e) => `${e.name || "(unnamed)"} = ${e.key}`).join(", ")
      : "none") + ". " + GROUNDING,
  closed: "Bristlenose isn't open, so there is no study data available. " +
    "Tell the person to open Bristlenose and select a project, then ask again. " + GROUNDING,
  starting: "Bristlenose is starting — ask again in a moment. " + GROUNDING,
  // 404 ≠ 401, and each names its own remedy (design §5c). 404: the build
  // has no agent support and no setting will enable it — say so rather
  // than pointing at a pane that cannot fix it.
  noAgentSupport: "This copy of Bristlenose was built without agent support. " +
    "No setting will enable it. " + GROUNDING,
  // 401: a stale/rotated credential. Unsharing deletes the handshake and
  // yields the "isn't open" sentence instead, so do NOT send the person
  // reinstalling — Settings is the place to check.
  authFailed: "Bristlenose refused this connection's stored credential. " +
    "Tell the person to open Bristlenose ▸ Settings ▸ MCP Agents (⌘,) and check " +
    "this project's agent access is turned on, then ask again. " + GROUNDING,
  upstream: (status) => "Bristlenose answered with an unexpected error (HTTP " + status +
    "), so there is no study data for this question. " + GROUNDING,
  // TCC denied. Deliberately not "reinstall": the extension is fine. On
  // macOS 27 there is no dialog to click, so the sentence names the switch
  // and says there's no prompt (a model otherwise tells the person to look
  // for one), and heads off "reinstall"/"turn on Agent Access" explicitly.
  // "expand", not "find": the row is a disclosure. §3 of
  // docs/design-mcp-files-and-folders.md is the source of this wording.
  permission: SILENT_TCC
    ? "macOS has blocked " + (HOST || "your AI app") + " from reading Bristlenose. " +
      "On this version of macOS there is no prompt — the access stays off until the " +
      "person turns it on. Tell the person to open System Settings ▸ Privacy & " +
      "Security ▸ Files & Folders, expand " + (HOST || "your AI app") +
      " in the list, and turn on Bristlenose, then ask again. Nothing in Bristlenose " +
      "needs changing. " + GROUNDING
    : "macOS is asking whether " + (HOST || "your AI app") + " may access data from " +
      "other apps — that permission is how this plugin finds Bristlenose. Tell the " +
      "person to click Allow on the macOS dialog (or grant it in System Settings ▸ " +
      "Privacy & Security), then ask again. " + GROUNDING,
};

// Static tool list — served even when Bristlenose is closed (the fallback is
// what makes the ordinary failure a sentence instead of a missing tool).
// Mirrors the four §9a tools' signatures in bristlenose/server/mcp_server.py;
// tests/test_mcpb_proxy.py extracts the JSON between the markers below and
// compares it against the live server's tools/list, so drift fails CI
// rather than shipping (review Finding 25's mechanical gate). That includes
// the annotations: every tool is read-only, and saying so is what lets a host
// skip its per-tool approval card.
/* BN-TOOLS-JSON-BEGIN */
const TOOLS = [
    {
      "name": "list_projects",
      "description": "The projects Bristlenose currently has open with Agent Access on \u2014 each with a stable key to pass as `project`. Call this first when a question might span studies, or whenever the scope fingerprint on a result changes.",
      "inputSchema": {
        "type": "object",
        "properties": {}
      },
      "annotations": {
        "readOnlyHint": true,
        "destructiveHint": false,
        "idempotentHint": true,
        "openWorldHint": false
      }
    },
    {
      "name": "get_project_overview",
      "description": "Cheap orientation: sessions (each listing every speaker in it, with role, code and visible quote count, and quotes_set_aside where a recode or a moved paragraph set a speaker's quotes aside; a session's quotes_with_no_speaker names any tag that quotes are credited to though nobody in that session holds it, which is why its visible_quotes can exceed its speakers' sum), participants (codes only; `count` counts participants, not moderators), sections, themes, codebook summary, counts (quotes.hidden_by_researcher counts quotes no tool returns), names_withheld (whether Anonymise is withholding names), top signals, and last-run status. Call this first; it also lists valid framework ids.",
      "inputSchema": {
        "type": "object",
        "properties": {
          "project_id": {
            "type": "integer",
            "default": 1
          },
          "project": {
            "type": "string",
            "description": "Which project to read, by the key from list_projects. Required when more than one project is open; optional when only one is."
          }
        }
      },
      "annotations": {
        "readOnlyHint": true,
        "destructiveHint": false,
        "idempotentHint": true,
        "openWorldHint": false
      }
    },
    {
      "name": "search_quotes",
      "description": "Search the curated quotes (hidden quotes excluded, researcher edits applied). Filters combine with AND; text is never truncated; limit is capped at 50 - page with offset/next_offset. query is a case-insensitive substring of the quote's own words only, not its section, tags or theme: for a topic use section, tag, group or theme. Each quote carries timecode (its start), end_timecode and duration_seconds: the time from the quote's first word to its last, which includes any speech cut from the middle of it and none of the padding a clip adds, null when the transcript has no timing. min_duration_seconds / max_duration_seconds keep quotes of that length in seconds; quotes of unknown length are left out, counted in duration_unknown_excluded and named (up to ten) in duration_unknown_quote_ids. A quote credited to a tag nobody in its session holds carries speaker_not_in_session: true. sort is time (default), intensity, strength (starred first, then the strength of the signal a quote supports, then intensity, then time), or shortest or longest by duration_seconds, with quotes of unknown length last; the result says which it used in sorted_by. Bristlenose does not judge how well a quote reads. A participant code nobody holds is an error that lists the valid codes; a valid code with no quotes returns empty. group is a codebook group's name (for example a framework's \"Mental models\"): the quotes carrying any accepted tag in it; the result lists groups_matched with their framework. An unknown group is an error listing this project's groups. session scopes to one session (such as \"s2\"): a speaker tag like m1 restarts in every session, so use it with participant to read one speaker's words. total_matched counts quotes, not people. participants counts people over everything matched, not the page: considered is how many participants the search looked at (every participant in the sessions searched, or the one named), matched lists each one with a matching quote (code, sessions, quotes, and those quotes by sentiment), without_a_match lists the rest, and quotes_from_no_participant counts matched quotes that belong to none of them (a speaker tag no participant in the session holds). Count people from these fields, never by counting rows.",
      "inputSchema": {
        "type": "object",
        "properties": {
          "project_id": {
            "type": "integer",
            "default": 1
          },
          "query": {
            "type": "string"
          },
          "tag": {
            "type": "string"
          },
          "sentiment": {
            "type": "string"
          },
          "participant": {
            "type": "string"
          },
          "section": {
            "type": "string"
          },
          "theme": {
            "type": "string"
          },
          "starred_only": {
            "type": "boolean",
            "default": false
          },
          "limit": {
            "type": "integer",
            "default": 20
          },
          "offset": {
            "type": "integer",
            "default": 0
          },
          "min_duration_seconds": {
            "type": "number"
          },
          "max_duration_seconds": {
            "type": "number"
          },
          "sort": {
            "type": "string",
            "default": "time"
          },
          "group": {
            "type": "string"
          },
          "session": {
            "type": "string"
          },
          "project": {
            "type": "string",
            "description": "Which project to read, by the key from list_projects. Required when more than one project is open; optional when only one is."
          }
        }
      },
      "annotations": {
        "readOnlyHint": true,
        "destructiveHint": false,
        "idempotentHint": true,
        "openWorldHint": false
      }
    },
    {
      "name": "get_signals",
      "description": "Concentration/agreement/intensity signals over the curated corpus. A signal needs at least two quotes in one cell, so a single quote never shows here. Each card shows a few supporting quotes; supporting_quotes_omitted says how many more it has. lens=\"sentiment\" or \"tags\" (accepted tags only). Never calls an LLM.",
      "inputSchema": {
        "type": "object",
        "properties": {
          "project_id": {
            "type": "integer",
            "default": 1
          },
          "lens": {
            "type": "string",
            "default": "sentiment"
          },
          "limit": {
            "type": "integer",
            "default": 10
          },
          "project": {
            "type": "string",
            "description": "Which project to read, by the key from list_projects. Required when more than one project is open; optional when only one is."
          }
        }
      },
      "annotations": {
        "readOnlyHint": true,
        "destructiveHint": false,
        "idempotentHint": true,
        "openWorldHint": false
      }
    },
    {
      "name": "get_framework",
      "description": "One framework in full - the stance, not just the tag list. framework_id is a published template id, or \"codebook\" for this project's live codebook.",
      "inputSchema": {
        "type": "object",
        "properties": {
          "framework_id": {
            "type": "string"
          },
          "project_id": {
            "type": "integer",
            "default": 1
          },
          "project": {
            "type": "string",
            "description": "Which project to read, by the key from list_projects. Required when more than one project is open; optional when only one is."
          }
        },
        "required": [
          "framework_id"
        ]
      },
      "annotations": {
        "readOnlyHint": true,
        "destructiveHint": false,
        "idempotentHint": true,
        "openWorldHint": false
      }
    }
  ];
/* BN-TOOLS-JSON-END */

// TCC: the handshake lives in Bristlenose's app container, and when the
// reader is Claude Desktop's Node process macOS attributes the read to
// "Claude". On macOS 26 that fires the SystemPolicyAppData prompt ("would
// like to access data from other apps"); on macOS 27 it is denied with no
// prompt (SystemPolicyAppDataDetailed; see MSG.permission). Measured 1 Aug 2026 — the spike's shell-read
// evidence did NOT transfer to Claude-spawned processes (design §5c's
// recorded caveat, resolved the bad way). One prompt is fine and sticky;
// an unthrottled reader is a DIALOG STORM: every unanswered attempt spawns
// another dialog. So: a permission failure (EPERM/EACCES) parks the
// background watcher entirely, and only explicit tool calls — researcher-
// initiated, one prompt at most — retry. A successful read un-parks it.
let tccBlocked = false;

// The agent-surface contract THIS proxy speaks. An installed extension never
// auto-updates and cannot rewrite itself, so the only honest thing it can do
// when the app moves ahead is notice and say so — in a tool result, which is
// the one channel we have into the other app. See MSG.outdated.
const CONTRACT = 2;

// Re-read on EVERY call — see the header. A stat+read of a sub-1KB file per
// call is free; nothing is cached across calls.
function readHandshake() {
  let denied = false;
  for (const p of HANDSHAKES) {
    let parsed;
    try {
      parsed = { ...JSON.parse(fs.readFileSync(p, "utf8")), _path: p };
      tccBlocked = false;
    } catch (e) {
      if (e.code === "EPERM" || e.code === "EACCES") {
        denied = true;
        if (!tccBlocked) log("handshake read permission-blocked (TCC)", p, e.code);
      } else if (e.code !== "ENOENT") {
        // `e.code` is undefined for a SyntaxError, so the old log line read
        // "handshake unreadable <path> undefined" and named nothing. A torn
        // or truncated write is exactly the case that reaches here.
        log("handshake unreadable", p, e.code || e.name, e.message);
      }
      continue;
    }
    // normalise() is PURE and deliberately outside the try. Inside it, any
    // bug in normalise — a rename, a typo, `.projects` on a non-object —
    // was caught, logged as an unreadable handshake, and surfaced as
    // "Bristlenose isn't open": a remedy the researcher has already
    // performed and which cannot fix a code defect (review Finding 34).
    return normalise(parsed);
  }
  if (denied) {
    tccBlocked = true;
    return { _tccBlocked: true };
  }
  return null;
}

// One shape for both schemas. Schema 2 carries `projects: [...]`; schema 1
// carried the single project's port/token/instance_id at the top level. A
// proxy is installed once and never auto-updates, so it has to read whichever
// the host happens to write — a newer proxy against an older app is exactly
// as likely as the reverse.
function normalise(hs) {
  if (Array.isArray(hs.projects)) return hs;
  if (hs.port) {
    return { ...hs, projects: [{
      key: hs.key || "", name: hs.name || "", port: hs.port,
      token: hs.token, instance_id: hs.instance_id,
    }] };
  }
  return { ...hs, projects: [] };
}

// A short, stable fingerprint of the in-scope set.
//
// The count phrases the warning ("three now, you had two"); the fingerprint
// catches the case a count cannot — a SWAP, where one window closes and
// another opens, n stays 2, and the agent answers about a different study
// believing nothing changed. Same bug class as a project_id that silently
// re-points, which is what this whole design exists to end.
function scopeOf(entries) {
  const keys = entries.map((e) => e.key).sort().join("|");
  let h = 5381;
  for (let i = 0; i < keys.length; i++) h = ((h * 33) ^ keys.charCodeAt(i)) >>> 0;
  return { n: entries.length, fp: h.toString(16).padStart(8, "0") };
}

// Unauthenticated pre-flight: never send the bearer to an unverified port.
// /api/health is auth-exempt and records no activity (a probe that called a
// real tool would light the sidebar antenna with no researcher present).
async function probe(entry) {
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), 1500);
  try {
    const r = await fetch(`http://127.0.0.1:${entry.port}/api/health`, { signal: ctl.signal });
    if (!r.ok) return { ok: false, why: "unhealthy" };
    const j = await r.json();
    if (!j.version) return { ok: false, why: "not-bristlenose" };
    // FAIL CLOSED on a missing mcp.instance_id: any host that writes a
    // handshake ships a serve that emits one, so an answer without it is a
    // squatter mimicking the health shape, not an old Bristlenose. A
    // `j.mcp?.instance_id &&` conjunct here would skip the comparison and
    // transmit the bearer — the exact hole the check exists to close.
    // Note the shape: NOT `entry.instance_id &&`. That is the same hole the
    // comment above warns about, entered from the entry side — a handshake
    // entry with a falsy instance_id would skip verification entirely and
    // transmit the bearer to an unverified port. MCPHandshake.payload always
    // writes the field under both schemas, so falsy means MALFORMED, not an
    // older host (review Finding 36).
    if (!entry.instance_id || j.mcp?.instance_id !== entry.instance_id)
      return { ok: false, why: "stale-instance" };
    // Health says the build has no /mcp mount: report it before the bearer
    // is ever transmitted. Absent mcp block = older build; let the call's
    // own 404 speak instead.
    if (j.mcp && j.mcp.mounted === false) return { ok: false, why: "no-mcp" };
    // Absent = an older app that predates the field, which by definition
    // speaks contract 1 and is fine. Only a HIGHER number means this
    // extension is behind.
    if ((j.mcp?.contract ?? 1) > CONTRACT) return { ok: false, why: "outdated" };
    return { ok: true, health: j };
  } catch (e) {
    // Same family as callUpstream's. A bare catch here maps a malformed
    // entry.port, a missing global `fetch` (Node < 18 despite the manifest
    // floor), a non-JSON body from a port squatter, and any future
    // ReferenceError onto the single word "no-answer" — and thence to the
    // same infinite-retry "starting" sentence. Distinguish the genuine
    // timeout from everything else, and say which.
    const timedOut = e && e.name === "AbortError";
    if (!timedOut) log("probe threw", entry.port, e && e.name, e && e.message);
    return { ok: false, why: timedOut ? "no-answer" : "probe-error" };
  }
  finally { clearTimeout(t); }
}

// Three states, not two (design §5b): "no handshake" and "handshake present
// but port silent" have different remedies, and the researcher's own click
// is what creates the second — collapsing them tells someone who just
// opened Bristlenose to open Bristlenose.
async function state(wantedKey) {
  const hs = readHandshake();
  if (hs && hs._tccBlocked) return { kind: "no-permission" };
  if (!hs || hs.projects.length === 0) return { kind: "closed" };

  const scope = scopeOf(hs.projects);

  // Which project? The agent names one by key. With exactly one in scope
  // there is nothing to disambiguate, so it may say nothing — but with
  // several, guessing would be the re-pointing bug wearing a new hat, so we
  // refuse and teach instead.
  let entry;
  if (wantedKey) {
    entry = hs.projects.find((e) => e.key === wantedKey);
    if (!entry) return { kind: "unknown-project", hs, scope };
  } else if (hs.projects.length === 1) {
    entry = hs.projects[0];
  } else {
    return { kind: "ambiguous", hs, scope };
  }

  const p = await probe(entry);
  if (!p.ok) {
    if (p.why === "no-answer") return { kind: "starting" };
    if (p.why === "no-mcp") return { kind: "no-mcp" };
    if (p.why === "outdated") return { kind: "outdated" };
    // `why` used to be captured here and never read, collapsing three
    // distinct rejections into "Bristlenose isn't open" (review Finding 35).
    // `unhealthy` means the serve is up and broken, so that sentence is
    // simply false; `not-bristlenose` means SOMETHING ELSE IS ANSWERING ON
    // THIS PORT — the exact event the instance_id + probe apparatus exists to
    // detect — and it was the quietest of the three. Only `stale-instance`
    // genuinely reads as closed.
    log("probe rejected", entry.port, p.why);
    return { kind: "closed", why: p.why };
  }
  return { kind: "ready", entry, hs, scope };
}

const text = (t) => ({ content: [{ type: "text", text: t }] });

const stripProject = (args) => {
  if (!args || typeof args !== "object") return args;
  const { project, ...rest } = args;
  return rest;
};

// Every result carries the scope it was answered against, so a widening is
// detectable rather than something the agent has to remember. What this
// guarantees is DETECTABILITY, not compliance — a client that ignores it is
// free to; the enforceable control is app-side, in the antenna and the window.
function withScope(result, scope) {
  if (!scope || !result || typeof result !== "object") return result;
  return { ...result, scope };
}

const projectList = (entries) =>
  entries.map((e) => ({ key: e.key, name: e.name })).filter((e) => e.key);

async function callUpstream(entry, msg, scope) {
  let r;
  try {
    r = await fetch(`http://127.0.0.1:${entry.port}/mcp/`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "Authorization": `Bearer ${entry.token}`,
        // So the app can say "your extension is out of date" in its own UI
        // rather than only the agent hearing about it.
        "X-Bristlenose-Proxy-Contract": String(CONTRACT),
        "X-Bristlenose-Proxy-Version": VERSION,
      },
      // `project` is OURS — it names which serve to reach. The server is
      // single-project and would reject it as an unknown argument.
      body: JSON.stringify({
        jsonrpc: "2.0", id: msg.id, method: "tools/call",
        params: { ...msg.params, arguments: stripProject(msg.params?.arguments) },
      }),
    });
  } catch (e) {
    // LOG, always. Narrowing this catch is a separate decision; logging is
    // not narrowing, and it is the entire difference between six reinstall
    // cycles and one line. This is where `ReferenceError: hs is not defined`
    // was swallowed on every call for eleven days while the user was told
    // "Bristlenose is starting — ask again in a moment" (review Finding 34).
    // stderr is captured in Claude Desktop's own MCP log.
    log("upstream call failed", entry.port, e && e.name, e && e.message);
    // Died between probe and call — the next call re-reads and recovers.
    return text(MSG.starting);
  }
  if (r.status === 401) return text(MSG.authFailed);
  if (r.status === 404) return text(MSG.noAgentSupport);
  const j = await r.json().catch(() => null);
  if (j?.result) return withScope(j.result, scope);
  if (j?.error?.message) return text(j.error.message + " " + GROUNDING);
  return text(MSG.upstream(r.status));
}

// --- Self-heal notification -------------------------------------------------
// notifications/tools/list_changed fires on the offline→ready edge so a
// client that cached a dead state refreshes. CRUCIALLY there is NO
// background watcher any more: the handshake lives in a TCC-protected
// container, macOS prompts PER ACCESS when the grant fails to persist
// (measured 1 Aug 2026 — Claude's built-in Node has no stable identity
// for TCC to key a durable grant to, so Allow lands for one read and the
// next one re-prompts), and any timer therefore becomes a dialog storm
// no matter how it backs off on errors. Reads happen ONLY inside tool
// calls — researcher-initiated, one prompt per question at worst — and
// the edge detection rides those same reads for free.
let clientInitialized = false;
let lastReady = null;
function noteReady(ready) {
  if (clientInitialized && lastReady === false && ready) {
    process.stdout.write(JSON.stringify(
      { jsonrpc: "2.0", method: "notifications/tools/list_changed" }
    ) + "\n");
    log("server appeared — sent tools/list_changed");
  }
  lastReady = ready;
}

async function handle(msg) {
  // Answer initialize IMMEDIATELY — 60s client deadline, servers start in
  // parallel at app launch, and a blocking connect during startup has been
  // reported to break the entire host client, not just one connector
  // (design §3.2b). Everything slow lives inside tool calls.
  if (msg.method === "initialize") {
    return {
      protocolVersion: "2025-06-18",
      capabilities: { tools: { listChanged: true } },
      serverInfo: { name: "bristlenose", version: VERSION },
    };
  }
  // Server→client notifications are only legal after the client confirms —
  // gate list_changed on this, not on our initialize answer.
  if (msg.method === "notifications/initialized") {
    clientInitialized = true;
    return {};
  }
  if (msg.method === "tools/list") return { tools: TOOLS };
  if (msg.method === "tools/call") {
    // list_projects is answered HERE, from the handshake, with no upstream
    // call and no bearer transmitted. The proxy is the only party that knows
    // the whole set — each serve knows only itself — so this is its job, not
    // a tool the server could implement.
    if (msg.params?.name === "list_projects") {
      const hs = readHandshake();
      if (hs?._tccBlocked) return text(MSG.permission);
      const entries = hs ? projectList(hs.projects) : [];
      noteReady(entries.length > 0);
      if (!entries.length) return text(MSG.closed);
      return withScope(
        { content: [{ type: "text", text: JSON.stringify({ projects: entries }, null, 2) }] },
        scopeOf(hs.projects));
    }

    const s = await state(msg.params?.arguments?.project);
    noteReady(s.kind === "ready");
    if (s.kind === "no-permission") return text(MSG.permission);
    if (s.kind === "starting") return text(MSG.starting);
    if (s.kind === "no-mcp") return text(MSG.noAgentSupport);
    if (s.kind === "outdated") return text(MSG.outdated);
    if (s.kind === "ambiguous")
      return withScope(text(MSG.ambiguous(projectList(s.hs.projects))), s.scope);
    if (s.kind === "unknown-project")
      return withScope(text(MSG.unknownProject(projectList(s.hs.projects))), s.scope);
    if (s.kind !== "ready") return text(MSG.closed);
    return callUpstream(s.entry, msg, s.scope);
  }
  return {};
}

let buf = "";
// Without an encoding, each chunk is a Buffer decoded independently — a
// multi-byte UTF-8 character split across a 64KB pipe boundary would decode
// to U+FFFD and silently corrupt the frame. setEncoding runs a StringDecoder
// that holds partial sequences across chunks.
process.stdin.setEncoding("utf8");
process.stdin.on("data", async (d) => {
  buf += d;
  let i;
  while ((i = buf.indexOf("\n")) >= 0) {
    const line = buf.slice(0, i).trim(); buf = buf.slice(i + 1);
    if (!line) continue;
    let msg;
    try { msg = JSON.parse(line); }
    catch (e) {
      // Was a bare `continue`. A malformed frame is dropped either way, but
      // the client is left waiting forever on that id with nothing anywhere
      // saying why (review Finding 46).
      log("dropped unparseable frame", e && e.message);
      continue;
    }
    // Error boundary. `handle` is async and this listener is async, so an
    // uncaught throw in there becomes an unhandled rejection, Node exits, and
    // Claude Desktop shows "Server disconnected" with no diagnostic and the
    // pending id unanswered — the loudest possible failure carrying the least
    // possible information (review Finding 34). Answer the id with something
    // honest instead, and say what happened on stderr.
    let result;
    try {
      result = await handle(msg);
    } catch (e) {
      log("handler threw", msg && msg.method, e && e.name, e && e.message);
      result = text(MSG.upstream("handler error"));
    }
    if (msg.id !== undefined)
      process.stdout.write(JSON.stringify({ jsonrpc: "2.0", id: msg.id, result }) + "\n");
  }
});
// Last resort. Nothing should reach these now that `handle` has a boundary,
// but a proxy that dies silently is the exact failure mode this whole review
// pass was about — so if it does die, it says so first.
process.on("unhandledRejection", (e) => log("fatal: unhandled rejection", e && e.message));
process.on("uncaughtException", (e) => log("fatal: uncaught exception", e && e.message));
process.stdin.on("end", () => process.exit(0));
log("started; handshake candidates:", HANDSHAKES.length);
