---
status: proposal
date: 2026-12-03
---

# Post a notebook to Slack: the engineering, the plan, and the UX it allows

_Proposal, 3 Dec 2026. Nothing here is built or decided. It turns the Slack half of `docs/research/notebook-video-slack-teams-2026-12.md` (the earlier note, which recommended Slack as the first real integration) into a build plan and a UX, after a second, deeper pass over Slack's developer docs. Related: the notebook mockup `docs/mockups/notebook-lens.html` (generator `notebook-lens.gen.py`), the shipped Send to Miro (`docs/design-miro-bridge.md`, `MiroSheet.swift`, `routes/miro.py`), and the sign-ins the meeting imports already ship (`ZoomOAuth.swift`, `OAuthPKCE.swift`, `CloudGrantStore.swift`, `docs/design-cloud-import.md`)._

_How the claims were checked. **Verified** means read on Slack's own page on 3 Dec 2026, by a fan-out of research agents with a three-vote check per claim, and again by a second agent quoting the page. **Unverified** means a forum post, an SDK's behaviour, or an inference, and says which. **Unknown** means the docs are silent and only a test against a real workspace can answer. No Slack app was registered and nothing was posted._

> **8 Dec 2026: brought up to the owner's rulings in `docs/mockups/notebook-publish-slack-teams.html`.** The engineering below stands.
> - **Withdrawn:** in "The UX it allows", the name check before posting, the clips checkbox (open clips always travel), the reach notice and the long-notebook advice. The owner: "the researcher is a grown up … stop assuming context and making 'helpful' interventions".
> - **Reshaped:** the sheet now follows Send to Miro's two routes, Copy and Paste (no sign-in, built first) and Post as You (this plan).
> - **Now a question for the owner:** "Codes, never names" (Architecture, step 1).

## The answer

A researcher can post a notebook into a Slack channel, as themselves, from the Mac app and from `bristlenose serve`, with no Bristlenose server. Slack's docs support every step: sign-in without a client secret, a user token, a three-call upload, and a message with rich text. The integration is about two weeks of work. It should start with a one-day probe, because three things it depends on are not in the docs:

1. Whether one call can post **several clips in one message**. The method takes an array of files, but no page says they arrive together and no example has more than one. Developers' reports say it works (§ 6).
2. Whether a **publicly distributed** app may use the redirects a no-server app needs. The distribution checklist says redirect URLs must use SSL, and the PKCE page allows custom schemes and `localhost`. Neither page mentions the other.
3. Whether uploaded MP4s **play inline**.

The real limit on reach is not engineering but **workspace policy**: an admin who requires approved apps decides whether a researcher can use this at all. A Marketplace listing, which is what most admins approve from, is out of reach at launch: it needs 10 active workspaces first, and review takes up to 10 weeks.

**So the UX keeps today's hand-off as the floor.** Copy the text and drag the clips in by hand. It always works, needs no sign-in, and is the answer whenever the direct post is refused. The direct post is the better path for a researcher whose workspace allows it.

## What Slack's docs say, step by step

### 1. Sign-in without a secret

| Fact | Status | Source |
|---|---|---|
| PKCE is self-serve in the app settings since **30 Mar 2026**. The code exchange and every refresh send `client_id`, no secret. | Verified (3-0) | [changelog](https://docs.slack.dev/changelog/2026/03/30/pkce), [Using PKCE](https://docs.slack.dev/authentication/using-pkce), [oauth.v2.access](https://docs.slack.dev/reference/methods/oauth.v2.access/) |
| Turning PKCE on makes the app a public client, and it "is a one-way operation". | Verified | Using PKCE |
| A custom scheme (`myApp://auth`) is "always treated as" a desktop redirect and is rejected without PKCE. `localhost` is a desktop redirect if the app has opted into PKCE. | Verified | Using PKCE |
| "Desktop redirects are not allowed to request bot scopes." The token is a **user token**, so a post is the researcher's own. | Verified (2-1: the dissent was that an HTTPS redirect is not covered) | changelog, Using PKCE |
| Custom-scheme installs always get **rotating** tokens. The access token lasts **12 hours** (`expires_in` 43200). Refresh tokens are **single-use** and, with PKCE, **expire after 30 days**. | Verified (3-0) | Using PKCE, [token rotation](https://docs.slack.dev/authentication/using-token-rotation) |
| Trap: the token-rotation page still says a refresh needs `client_secret`. It predates PKCE. For a public client, follow the PKCE page. | Verified (both pages read) | — |
| Port matching for `localhost`, `127.0.0.1`, and HTTPS redirects for a PKCE app. | **Unknown** (not stated) | — |

### 2. Uploading the clips

| Fact | Status | Source |
|---|---|---|
| `files.upload` is gone: new apps lost it on 16 May 2024, every app on **12 Nov 2025**. | Verified | [changelog](https://docs.slack.dev/changelog/2024-04-a-better-way-to-upload-files-is-here-to-stay) |
| Three steps: `files.getUploadURLExternal` (filename, length) returns a URL and a file ID; POST the bytes there; `files.completeUploadExternal` finishes and shares. Skipping the last call aborts the upload. | Verified (3-0) | [getUploadURLExternal](https://docs.slack.dev/reference/methods/files.getUploadURLExternal), [completeUploadExternal](https://docs.slack.dev/reference/methods/files.completeUploadExternal) |
| Both methods take a user token with `files:write`. `chat:write` is not needed. Both are Tier 4 (100+ a minute). | Verified | same |
| `files` is an "Array of file ids and their corresponding (optional) titles". No maximum is stated. | Verified | completeUploadExternal |
| **Several files in one call land as one message.** | **Unknown.** No page says so, and every example has one file. Slack's SDKs wrap the steps as `uploadV2`. Whether that posts several files as one message was not checked. | — |
| `initial_comment` or `blocks` (rich text) introduces the files. "If the `initial_comment` field is provided, the `blocks` field is ignored." A comment that is too long fails with `msg_too_long`; no length is given. | Verified | completeUploadExternal |
| Without `channel_id` the file stays private. The researcher must be a member of the channel (`not_in_channel`). | Verified | completeUploadExternal |
| Files up to **1 GB** each. An admin can lower that (`file_upload_size_restricted`). Free workspaces stop at 5 GB in total (`storage_limit_reached`). | Verified | [Add files](https://slack.com/help/articles/201330736), getUploadURLExternal |
| The bytes go in a plain HTTP POST, so the app can show its own progress. | Inference (the docs say nothing about progress) | — |
| Slack scans every file for malware before showing it: "the bigger the file, the longer the scan may take". | Verified | [Working with files](https://docs.slack.dev/messaging/working-with-files) |
| Uploaded MP4s play inline, and which encoding they need. | **Unknown** | — |

The errors that a researcher can cause, or that their workspace can, are the ones the UX must put into words (from the method's error table):
- `not_in_channel`, `posting_to_channel_denied`;
- `file_upload_size_restricted`, `storage_limit_reached`;
- `blocked_file_type`, `file_type_not_allowed`, `file_uploads_except_images_disabled`;
- `slack_connect_file_upload_sharing_blocked`, `slack_connect_blocked_file_type`, `user_is_external_guest`;
- `token_expired`, `token_revoked`, `invalid_auth`;
- `ratelimited`;
- `fatal_error` and `internal_error`, where "some part may have succeeded".

### 3. The text

| Fact | Status | Source |
|---|---|---|
| Slack "strongly" prefers `rich_text`. It has four element types: section, list, preformatted and **quote**. A participant quote maps to `rich_text_quote`. **There is no heading element.** | Verified (3-0) | [rich text block](https://docs.slack.dev/reference/block-kit/blocks/rich-text-block/) |
| A `markdown` block (Feb 2025; headers, tables and dividers added **6 Mar 2026**) takes standard Markdown. All markdown blocks in one payload share a **12,000-character** limit, and every heading level renders at one size. | Verified | [markdown block](https://docs.slack.dev/reference/block-kit/blocks/markdown-block) |
| Whether `completeUploadExternal`'s `blocks` accepts a `markdown` block, or only `rich_text`. | **Unknown** (its docs say "rich text blocks") | — |
| A message's `text` is cut at 40,000 characters; Slack recommends about 4,000. | Verified | [2018 changelog](https://api.slack.com/changelog/2018-04-truncating-really-long-messages), chat.postMessage |
| **Canvases** take up to 1 MiB of Markdown with h1–h3, block quotes and tables, and accept a user token (`canvases:write`). No video embed is documented. Free workspaces get one canvas tab per channel and no standalone canvases. | Verified (3-0) | [canvases.create](https://docs.slack.dev/reference/methods/canvases.create/), [canvases](https://docs.slack.dev/surfaces/canvases) |

### 4. The channel picker

| Fact | Status | Source |
|---|---|---|
| `users.conversations` lists only the channels the researcher belongs to. With a user token and `channels:read` it "will similarly supply the channels the calling user is a member of". `types` takes `public_channel`, `private_channel`, `mpim` and `im`. | Verified | [users.conversations](https://docs.slack.dev/reference/methods/users.conversations) |
| Scopes listed for it: `channels:read`, `groups:read`, `im:read` and `mpim:read`. The page does not say whether each type needs its own. | Verified, ambiguous | same |
| Pagination: a cursor in `response_metadata.next_cursor`; `limit` up to 999, 200 recommended. Tier 3 (50+ a minute). | Verified | same |
| It omits `num_members`. Each channel carries `is_private`, `is_shared` and `is_ext_shared` ("part of a Shared Channel with a remote organization"). | Verified | same, [conversation object](https://docs.slack.dev/reference/objects/conversation-object) |

The picker can show public and private channels and mark the ones shared with another organisation. It cannot show a member count without a second call per channel (`conversations.info`); leave that out.

### 5. Distribution and approval

| Fact | Status | Source |
|---|---|---|
| "Activate Public Distribution" gives an install link to any workspace. Its checklist says the app "must support SSL" for OAuth redirect URLs. | Verified | [Distribution](https://docs.slack.dev/app-management/distribution/) |
| **Whether that checklist accepts a custom-scheme or `localhost` redirect from a PKCE app.** | **Unknown.** The two pages don't mention each other. | — |
| No review is needed to distribute an app outside the Marketplace. | Verified in the earlier note ([Distribution](https://docs.slack.dev/distribution)). Today's reading found it "not stated", only that commercial apps "should be submitted" for the Marketplace. | — |
| An app not in the Marketplace shows members a banner saying Slack has not reviewed it. | Verified in the earlier note ([Add apps](https://slack.com/help/articles/202035138)); not re-read today | — |
| Since **29 May 2025**, unlisted commercially distributed apps get 1 request a minute on `conversations.history` and `conversations.replies`. **We call neither.** | Verified | [rate-limit change](https://docs.slack.dev/changelog/2025/05/29/rate-limit-changes-for-non-marketplace-apps) |
| An admin can require approved apps. Members can then request one only if the admin allows requests. Members "cannot install or request" restricted apps. Approving an app approves its scopes. On Enterprise Grid an org policy turns approval on for every workspace. | Verified | [Manage app approval](https://slack.com/help/articles/222386767), [managing app approvals](https://docs.slack.dev/admins/managing-app-approvals) |
| Whether approval applies to an app that asks for user scopes only. | **Unknown** (not stated) | — |
| A Marketplace listing needs **10 or more active workspaces** (used in the past 28 days), a public landing page, a privacy policy, support replies within 2 business days, and a security review. Preliminary review "takes up to 10 business days"; functional review "up to 10 weeks for new submissions". Slack charges nothing. | Verified | [review guide](https://docs.slack.dev/slack-marketplace/slack-marketplace-review-guide), [guidelines](https://docs.slack.dev/slack-marketplace/slack-marketplace-app-guidelines-and-requirements/) |
| Whether a desktop (PKCE, no server) app can be listed at all. | **Unknown** | — |
| Free workspaces are "limited to 10 third-party or custom app installations". | Verified | [free plan limits](https://slack.com/help/articles/27204752526611) |

**What this means.**
- At launch Bristlenose is an unlisted app with a banner.
- A researcher's own workspace, or a small agency's, installs it in one click.
- A client workspace that requires approval needs a request, and an admin who says yes to an app Slack has not reviewed.
- A Marketplace listing is a later decision, made once 10 workspaces use the app and if approval turns out to be the common refusal.

### 6. What small developers report

There is little first-hand writing. No Mac app's postmortem turned up, and no Hacker News or Reddit thread from 2024 on. The evidence is in GitHub issues and the Cursor forum. All of it is unverified: first-hand, but one team's report each.

- **New PKCE sign-ins broke for a month.**
  - Cursor's Slack sign-in got "Must use PKCE to redirect to a non-web URI" from 22 Apr to 19 May 2026. Staff said their parameters were correct and the fault was Slack's. A Slack fix was reported on 18 May, but users still hit the error after it ([forum](https://forum.cursor.com/t/slack-mcp-auth-fails-with-must-use-pkce-to-redirect-to-a-non-web-uri/158746)).
  - Cursor's CLI got "redirect_uri is not registered" for `http://localhost:8787/callback` and fell back to a bot token. Its fix took about four weeks ([forum](https://forum.cursor.com/t/slack-mcp-cli-login-fails-redirect-uri-mismatch-localhost-8787/158400), Apr–May 2026).
  - The feature is eight months old. The probe should try every redirect form, and the copy for a failed sign-in should never blame the researcher.
- **"Completed" is not "posted".** A Slack SDK maintainer wrote that sharing happens asynchronously, after the security scan. Code that needs the message must poll `files.info` or wait for `file_shared` ([dev.to](https://dev.to/seratch/further-tips-on-slacks-filesupload-deprecation-33j6), Apr 2024).
- **Uploads that return `ok` and never appear.** In an issue open since Oct 2024, two users fixed it in Nov 2025 by dropping `alt_text` for non-image files ([python-slack-sdk#1575](https://github.com/slackapi/python-slack-sdk/issues/1575)). Don't send `alt_text` for video.
- **`getUploadURLExternal` wants form encoding.** It rejected a JSON body with `invalid_arguments` ([openrig#298](https://github.com/mvschwarz/openrig/pull/298), Oct 2026).
- **Video inline: one report each way.**
  - "Videos do not play inline and appear empty", from a user on 20 Jan 2026, in the issue above. That user's code had the `alt_text` bug.
  - "Slack plays the videos inline", from the openrig PR. It was tested against a fake Slack only.
  - Still unknown: the owner's hand test and probe step 4 decide it.
- **Several files in one message: the evidence says yes.** slack-go's author says the API supports it: upload each file, then call complete once with every ID ([slack-go#1376](https://github.com/slack-go/slack/pull/1376), 2025). Nobody reported files landing in separate messages. Still to confirm in the probe.
- **The unlisted-app warning blocks some workspaces.** Atlassian's own Rovo connector carried an "not approved by Slack" warning that stopped people using it, in a ticket open from Jun 2025 to Oct 2026 ([AI-1164](https://jira.atlassian.com/browse/AI-1164)). If Atlassian couldn't get past it quickly, a solo developer won't.
- **Marketplace review is slow, and listing brings little.**
  - Two first-hand reports: 6 and 8 weeks ([Indie Hackers](https://www.indiehackers.com/post/have-you-ever-submitted-an-app-to-the-slack-directory-how-was-your-experience-also-would-you-like-to-test-a-new-thing-65a7fbd87e), date unclear). A 2026 write-up reports four months and advises asking for as few scopes as possible.
  - One developer was listed in 7 days and saw no installs from it (2018, old).

Nothing was found on support burden.

## Architecture: who does what

Follow Send to Miro: **Swift is presentation, Python owns the work.** The notebook's rendering into Slack's format, the share encode, anonymise, and the upload calls all live in Python, so the Mac app and `bristlenose serve` post the same message. What differs per host is only how the sign-in happens and where the token lives.

**Sign-in, Mac app.**
- `ASWebAuthenticationSession` with the **HTTPS callback** (`.https(host:path:)`, macOS 14.4+) on `bristlenose.app`, as Zoom import already does (`ZoomOAuth.swift`; the `webcredentials:bristlenose.app` entitlement is on all three entitlements files). It is a static file, not a server.
- Prefer it to a custom scheme, for one reason: it may be the redirect that public distribution's SSL rule accepts. Whether Slack treats it as a desktop redirect, and so gives a user token only, is unknown. The probe asks for user scopes only in any case, so the token is a user token either way.
- If the HTTPS redirect is refused, fall back to a custom scheme (`bristlenose://slack-callback`), which `OAuthPKCE.swift` already handles.

**Sign-in, `bristlenose serve` in a browser.**
- A `localhost` redirect to the running serve: `http://localhost:<port>/slack/callback`, **outside `/api/`** (revised 3 Dec 2026 after a security review). Slack's redirect is a cross-site navigation, so it carries neither the bearer header nor the strict auth cookie, and an `/api/` route would refuse it. The route accepts a request only while a sign-in that this server started is pending. It requires a single-use `state`, bound in memory to the PKCE verifier and expiring within minutes, and it never logs the code or the token. The page it answers with is static and never reflects Slack's `error` parameter: that origin's report HTML carries the bearer token. Python exchanges the code, so the token never reaches page script, and calls Slack from the server, so there is no CORS question about Slack's upload host.
- Whether Slack matches the port exactly is unknown (probe step 6). If it does, register the default port and say plainly that a different port means Copy for Slack instead.

**Tokens.**
- Refresh tokens are single-use and rotate, so **two holders of one grant break each other**: whichever refreshes first leaves the other with a revoked token. So the Mac app and the CLI keep **separate grants**. Unlike the Miro token, the Slack grant is not copied into the login keychain for the CLI to read. A researcher who uses both signs in on each.
- On the Mac, Swift owns the grant: it stores it in the data-protection Keychain **as a non-synchronizable item** (revised 3 Dec 2026). `CloudGrantStore`'s items sync through iCloud Keychain, and two Macs holding one single-use refresh token would revoke each other. It also refreshes it, and writes the new refresh token **before** using the new access token. That is Zoom's rule (`ZoomOAuth.swift` §2, `CloudGrantStore`), for the same reason.
  - Swift passes a fresh access token (12-hour life) to the sidecar **per post**, in the request. It is not baked into the environment at launch, because it would expire inside a long session.
- In the CLI, Python owns the grant in the login keychain through `credentials`, read back after every write (`set_verified`). **Where there is no keystore, the grant is kept for the session only, never written to `.env`**, the plaintext fallback `credentials` uses for other keys.
- The refresh token dies after 30 days unused. The UX treats that as an ordinary "sign in again", never as an error.

**The post, in Python** (a new `routes/slack.py` beside `routes/miro.py`):
1. Build the payload from the notebook: the same block walk as Copy for Slack.
   - Headings become bold lines, since `rich_text` has no headings.
   - Quotes become `rich_text_quote` with the participant code and timecode.
   - Researcher prose becomes sections.
   - Each open clip is referred to by its number.
   - Hidden quotes are left out.
   - **Codes, never names** (revised 3 Dec 2026). Bristlenose does not send a participant's display name to a third-party service itself, the precedent of SECURITY.md's Miro item, so the post is always anonymised for names. There is no checkbox. The copy-and-paste hand-off still follows the researcher's Anonymise choice, because pasting is their own act.
2. Share-encode each open clip: H.264/AAC, `yuv420p`, `+faststart`, at most 1920 px and 30 fps, about 2.5 Mbit/s, subtitles burned in. Name it by its notebook number and participant code (earlier note, § "What the clip export should do for sharing"). Reuse the burned-subtitle path in `clip_backend.py`.
3. For each clip, `files.getUploadURLExternal`, then stream the bytes, reporting progress.
4. One `files.completeUploadExternal` with every file ID, the channel, and the `blocks`. If the probe shows several files do not land as one message, the fallback is:
   - first file plus the text as the message;
   - the rest as replies in its thread (`thread_ts`).

   A thread hides the clips behind a click, so this is worse, but it still works.
5. Wait for the share. Completing is not posting: Slack shares after its malware scan, asynchronously (§ 6).
   - Poll **every** file until each one's `shares` names the channel, with a timeout. Then report the result, with a link built from the share's `ts`.
   - `files.info` may need `files:read`, which the scope list does not have. The probe checks this first. If it does need it, add the scope or watch for `file_shared` some other way.
   - **An error from the poll is never "still pending".** The post ends in one of three states: **Posted** (every file shared), **Sent, not yet confirmed** (timed out), or **Partly posted**, which names the missing clips. Only the first gets a checkmark.
   - Prefer the documented deep link `slack://channel?team=…&id=…` and an `https` permalink. Probe both.
   - Encode the upload calls as forms, not JSON, and send no `alt_text` for video (§ 6).

The work runs as a background job with progress, like clip export, not inside one request: an upload of several clips can take minutes on a slow uplink, and Slack's malware scan adds more.

**Scopes, the whole list:** `files:write`, `channels:read` and `groups:read`. Add `im:read` and `mpim:read` only if direct messages are wanted. **Recommend not:** posting participant clips into a DM is a step the consent gradient would want to be deliberate.

## The UX it allows

The entry stays where the mockup has it: the Export popover's **Publish ▸ Slack**. What changes is the sheet behind it. It follows `MiroSheet.swift`: one constant size, steps that change content but not the window, `checkmark.circle` on success, Cancel and a default button, Escape and Return.

**Step 1, connect (first time, or after 30 days unused).**
- Title "Post to Slack".
- A short intro: Bristlenose posts the notebook's text and its open clips to a channel you choose, as you.
- One default button, **Sign In to Slack…**. Its ellipsis is the HIG's "more to come": it opens the browser sheet.
- A secondary button, **Copy Text Instead**, goes to the hand-off sheet that ships today ("Text copied. 2 clips are ready. Then, in Slack: …"). The researcher is never stuck.
- After a refused sign-in, the copy says what the researcher can't tell apart from here. Follow Teams import's `signInMayAwaitAdminApproval`: "Your workspace may need an admin to approve Bristlenose. You can still copy the text and drag the clips in." Then **Copy Text Instead** becomes the default.

**Step 2, configure.**
- **Account:** "Signed in to *Acme Research* as *Martin*", with **Sign Out**.
  - Same reason as Miro's account line: researchers have their own workspace and their clients', and posting to the wrong one is the foot-gun.
  - The workspace and user come from the token response (`team.name`, `authed_user`). Getting the user's display name may need `users:read`, so probe whether the response is enough first.
- **Channel:** a searchable pop-up of the researcher's channels. Private ones carry a lock. Ones shared with another organisation carry Slack's own shared-channel mark. The last channel used is remembered per project.
- **Text:** the summary line ("4 headings, 5 quotes, about 120 words") with **Show Text**, as in today's sheet. A notebook over about 4,000 characters gets one line: "This is long for a Slack message. Consider posting a shorter summary." The canvas route is a later option, not v1.
- **Clips:** "Include the 2 open clips", ticked by default, with the share-encoded sizes beneath. It follows the notebook's rule that clips are a separate choice from names (`design-notebook.md` §12.2).
- **The name check always runs before posting** (revised 3 Dec 2026, from four reviewers). The post never sends a *name field*, but the researcher's own prose, titles and notes are sent as written. When the check finds a participant's name, the sheet lists each hit inline. **Show** (the default) marks them in the page; **Post Anyway** does not. The check does not read quote text, and says so.
- **Reach notice**, naming who will see it, built from what the API gives:
  - "Everyone in #research-weeknotes can watch these clips, including guests." For a private channel, "Members of #… can watch…".
  - For an externally shared channel, a stronger second line: "This channel is shared with another organisation."
  - "Participant labels show codes. Clips show their faces and voices." This stays in the notice whenever clips are included. It says labels, because the researcher's own words may still name someone (the check above).
- Default button **Post to #research-weeknotes**. The button names the destination: the post widens who can see participant video, and the consent gradient asks for that to be deliberate.
  - A channel name can be up to 80 characters, and a button never truncates. When "Post to #…" doesn't fit, the label is just **Post**, since the Channel pop-up above already shows the name. The Mac decides by `ViewThatFits`, never by counting characters: German phrasing and CJK channel names break any count.
- When Slack refuses in a way the researcher can act on (a shared channel that blocks video), say so in place and make **Copy Text Instead** the default button.

**Step 3, posting.**
- A determinate progress bar over the clips' total bytes: "Preparing clip 1 of 2", then "Uploading 3.1 of 9.1 MB".
- Then an indeterminate last phase, "Slack is checking the clips…", until the share appears. If it hasn't appeared after a minute, finish anyway: "Sent. Slack is still checking the clips; they'll appear in #… shortly."
- **Continue in Background** is the default button (Return and Escape), with the intro "Bristlenose finishes the post and lets you know." The job carries on, as clip export does, with a notification when it lands. Escape is the habit for getting a sheet out of the way, so it must never abort an upload.
- **Stop Posting** stops between files. It does not call complete, so nothing is posted: Slack aborts an upload that never completes. Once complete has been called the post can't be stopped, so Stop Posting goes dim for the last phase.

**Step 4, done.**
- `checkmark.circle`, "Posted to #research-weeknotes." Or, with no checkmark, one of the two other ending states (step 5 of the post).
- **Open in Slack** (default; no ellipsis, since it asks nothing more) and **Done**.

**When Slack says no.** Plain words, each with the hand-off as the way out:

| Error | Copy (draft) | Way out |
|---|---|---|
| `not_in_channel`, `posting_to_channel_denied` | "You can't post in #… . Choose another channel." | picker stays open |
| `file_upload_size_restricted`, `storage_limit_reached` | "Your workspace doesn't allow files this large" / "Your workspace is out of storage." | Copy Text Instead |
| `slack_connect_file_upload_sharing_blocked`, `slack_connect_blocked_file_type`, `user_is_external_guest` | "This workspace doesn't let you share video in #… ." | choose another channel, or copy |
| `blocked_file_type`, `file_type_not_allowed`, `file_uploads_except_images_disabled` | "Your workspace doesn't allow video files." | Copy Text Instead |
| `token_expired`, `token_revoked`, `invalid_auth`, refresh refused | Back to step 1, no error tone: "Sign in to Slack again to post." | Sign In to Slack… |
| `fatal_error`, `internal_error` after upload | "Slack had a problem. Check #… before posting again: part of it may be there." | Open in Slack |

**Settings ▸ Accounts** gets a Slack row beside Miro and the meeting platforms: workspace and name, and **Sign Out**. Sign Out revokes the token (`auth.revoke`) and deletes the Keychain item. One sequence serves both surfaces, as `MiroConnectionStore.disconnect` does.

**The web and CLI.** The same four steps, drawn in the web modal idiom. Same information architecture, same strings, served by the same Python routes. Only the sign-in leg differs (a browser tab back to `localhost`).

## Build plan

**Step 0, owner, about 30 minutes: the hands-on test from the earlier note.** Drag three versions of one clip (stream copy, share encode, burned subtitles) into a DM to yourself, desktop then iPhone. Record whether each plays inline, the thumbnail, and whether `mov_text` subtitles show. This decides the share encode, whatever is built.

**Step 1, one day: the probe.** `experiments/slack-post-probe/`, after `experiments/miro-pkce-probe/`. The owner creates a **throwaway** development app, since PKCE cannot be turned off: user scopes `files:write`, `channels:read`, `groups:read`, and four redirects (`https://bristlenose.app/oauth/slack`, `bristlenose://slack-callback`, `http://localhost:8484/slack/callback` and `http://127.0.0.1:8484/slack/callback`). Pass conditions, each recorded in this doc:
1. Sign-in with PKCE and no secret returns a user token (`xoxe.`), once per redirect form.
2. **Activate Public Distribution** accepts the app with those redirects. If it refuses non-HTTPS ones, note which.
3. `users.conversations` with `types=public_channel,private_channel` returns private channels, `is_ext_shared` set where expected.
4. Three share-encoded clips plus a `rich_text` payload with a quote, in **one** `completeUploadExternal` call: **one message**, three inline players on desktop, web and iPhone. Then try a `markdown` block in `blocks`.
5. Refresh with `client_id` only. Then reuse the old refresh token and confirm it is refused, which pins the single-use rule.
6. The `localhost` redirect from a second port: refused or accepted. serve moves to the next free port when 8484 is taken. If Slack matches ports exactly, refuse to start a sign-in when serve is off its registered port, rather than letting another process on 8484 receive the callback.
8. Whether `files.info` needs `files:read` (step 5 of the post).
7. From a second test workspace with "require approved apps" on, what a member sees, and whether a user-scope-only app is held for approval.

**Step 2, about two weeks: the build**, if the probe passes.
- Python: `routes/slack.py` (status, sign-in for serve, channels, post as a job with progress, sign out); the notebook-to-blocks renderer, sharing the Copy for Slack walk; the share encode in `clip_backend.py`. Tests use recorded fixtures and never reach Slack (the `no_local_llm_config` discipline: fence tests off the network).
- Swift: `SlackOAuth.swift` (HTTPS callback, Keychain grant, refresh-before-use), `SlackSheet.swift` on `MiroSheet`'s pattern, an Accounts row, and the Export popover's Publish ▸ Slack row opening the sheet.
- Web: the same sheet in the SPA's modal idiom.
- Strings in all 21 locales. "Slack" is a product name and is not translated; check `bristlenose/locales/vendor-terms.json` for "channel".
- SECURITY.md, and the website's two privacy pages and terms. A change to what leaves the machine edits all three, with the true sentence: "the upload goes straight from your Mac to Slack; Bristlenose has no server that sees it".
- The production Slack app is created with PKCE on from the start.

**Later, only on evidence:** a canvas for long notebooks, if researchers post long ones and a canvas plays file unfurls. A Marketplace listing, if approval is the common refusal and 10 workspaces use it.

## Decisions for the owner

1. Build the direct post at all, or stay with the hand-off? The engineering is sound. Reach depends on admins.
2. The Mac redirect: HTTPS on `bristlenose.app` (preferred, as Zoom) or a custom scheme. The probe may decide this.
3. Separate sign-ins for the Mac app and the CLI (recommended, because of rotating tokens), against one shared grant that needs a lock.
4. Channels only, or DMs too (adds `im:read` and `mpim:read`).
5. Whether a long notebook gets a warning only (proposed), or a canvas later.
6. The reach notice's wording, and whether an externally shared channel needs a confirmation rather than a notice.
