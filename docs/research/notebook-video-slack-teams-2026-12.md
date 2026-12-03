# Notebook clips into Slack and Teams, playing inline: Slack can be done directly, Teams stays a hand-off (3 Dec 2026)

_Research note, 3 Dec 2026. Scope: getting a notebook's open video clips, with a few lines of quotes and commentary, into a Slack or Microsoft Teams channel the researcher picks, so the clips play where the team works. Google Docs and Word are out of scope (researchers copy and paste for those). Nothing here is decided: this note records the evidence for the owner's ruling. Related: the notebook mockup `docs/mockups/notebook-lens.html` (Export popover: Copy for ▸ Slack / Teams, Show Clips in Finder), clip export `bristlenose/server/routes/clips_export.py` and `bristlenose/server/clip_backend.py`, the Miro precedent `docs/research/miro-integration-2026-11.md`, and the Microsoft sign-in Bristlenose already ships for Teams import, `docs/design-cloud-import.md` and `desktop/Bristlenose/Bristlenose/TeamsOAuth.swift`._

_How the claims were checked. **Measured** means run on the maintainer's Mac on 3 Dec 2026 (macOS 27.0). **Verified** means read on the vendor's own documentation page on 3 Dec 2026, with the page's date where it shows one. Most of the vendor pages were read by research agents; the Microsoft consent-policy page was read twice, independently. **Unverified** means a forum post, a third-party write-up, a search snippet or an inference, and says which. No Slack or Teams workspace was posted to, and no app was registered._

## The answer

| | Slack | Teams |
|---|---|---|
| **1. By hand** (drag the exported MP4s into the composer) | Works today. Up to 10 files and 1 GB each per message, with text in the same message. Inline playback of MP4 is near certain but **not documented** (Slack makes its own MP4, HLS and thumbnail renditions). No way to attach a caption file. | Works today. Channel files go to the team's SharePoint folder; chat files to the sender's OneDrive. Microsoft says an uploaded video becomes "a playable link"; **whether a channel post plays inline needs a hands-on test**. Chat attachments are limited to 100 MB each. SharePoint generates a transcript of every uploaded video **by default**. |
| **2. The Mac's Share menu** | **No.** Slack 4.53.292 (Mac App Store build) registers no share extension (measured). | **No.** Teams 26304.1206 registers only a widget extension (measured). |
| **3. Direct: pick a channel in Bristlenose, then post** | **Feasible with no server.** PKCE with no client secret has been self-serve since 30 Mar 2026. A loopback or custom-scheme sign-in gets a **user token only**, so posts appear as the researcher, which is what we want. One upload flow posts several files with a comment. No Marketplace review is needed. Risk: workspaces that allow pre-approved apps only. | **Not worth building now.** Listing teams and channels and posting a message are user-consentable. Putting a file in a channel folder needs `Files.ReadWrite.All` or `Sites.ReadWrite.All`, which the default tenant policy keeps **for admins only**. Publisher verification is still outstanding. **No Microsoft page says a video attached through Graph plays inline**, and a forum report says it shows as a plain file. |

**Recommendation.** Make Slack the first real integration, starting with a one-day probe (§ "Spike plan"). For Teams, keep the decided hand-off (Copy for Teams plus Show Clips in Finder) and make it better: export clips encoded for sharing, and run a hands-on test in our own tenant. Look at a direct Teams route again only if two things happen. First, publisher verification is done, which Teams import needs anyway. Second, a probe shows a Graph-posted video playing inline. Both platforms gain from the same clip change: a share encode that is small, starts cleanly and has subtitles burned in (§ "What the clip export should do for sharing").

## Measured on this Mac

**Neither app offers a Share menu entry.** The macOS Share menu lists the extensions registered for the `com.apple.share-services` point. `pluginkit -m -p com.apple.share-services` lists 26 of them, among them OneNote, Telegram, Dropbox, Things and Evernote. **Neither Slack nor Teams is among them.**
- `/Applications/Slack.app` is version 4.53.292, the **Mac App Store** build (it has `_MASReceipt`), bundle `com.tinyspeck.slackmacgap`. It has no `PlugIns` folder and no `.appex` at all. It declares no `NSServices`. Its only document type is `.slacktoken`, and its only URL scheme is `slack`. Slack's direct-download build was not checked. A Slack support reply from Dec 2020 said the Mac app has no share extension (unverified, old; [Apple Community](https://discussions.apple.com/thread/252156158)).
- `/Applications/Microsoft Teams.app` is version 26304.1206.5384.1209, bundle `com.microsoft.teams2`, not from the App Store. It contains one extension, `TeamsWidgetExtension.appex` (`com.apple.widgetkit-extension`). It declares no `NSServices` and no document types. Its URL schemes are `msteams`, `web+msteams`, `sip`, `sips` and `tel`.

So `NSSharingService` cannot hand a post to either app, and neither app can be made to "Open" an MP4 either.

**Our clips are not shaped for sharing.** The clean clip is a stream copy (`-c copy`, `clip_backend.py:173`), so it inherits whatever the recording was. Across 41 clips exported from the maintainer's own test projects:
- All are H.264 with AAC audio. Heights: 720 (16 clips), 1080 (10) and **2234 (15)**. The 2234-high ones are Mac screen recordings at 3456×2234 and 120 fps.
- Size: median **20.8 MB a minute**, range 5.8 to **495 MB a minute**. One screen-recording clip is 140.6 MB for 17 seconds.
- Duration: 5 to 256 seconds, median 23. Adjacent quotes merge into one longer clip.
- A clip cut from a Zoom recording (43 s, 4.6 MB): H.264 Constrained Baseline 1080p. Its top-level atoms are `ftyp free mdat moov`, so the index is **at the end** (no faststart). It also carries an **edit list** (`elst`) for the frame-exact start.
- The burned-subtitle copy is already a re-encode: `yuv420p`, `-movflags +faststart`, scaled to fit the encoder (`clip_backend.py:323–334`).

## Slack

### 1. By hand, today

- **Size and count.** "Members and guests can add files up to 1 GB in size". You can drag "up to ten files into the Slack message field" on desktop. Verified, [Add files to Slack](https://slack.com/help/articles/201330736-Add-files-to-Slack). The text you type goes in the same message as the files (inference from the composer flow).
- **Inline playback and formats: not documented.** No Slack help page lists the video containers or codecs that play inline. The API's file object carries `mp4`, `mp4_low` ("URL to low-bitrate MP4 video"), `hls`, `thumb_video` and `vtt` fields, so Slack makes its own playback renditions and its own thumbnail (verified fields, [file object](https://docs.slack.dev/reference/objects/file-object/); "it transcodes" is our inference). Third-party guides say MP4 plays inline (unverified). We send H.264/AAC MP4, the safest case.
- **Poster frame.** Slack makes `thumb_video` itself. No documented way to supply one, and which frame it picks is not documented.
- **Captions.** Slack's own help covers only Slack-recorded *clips*: "Closed captions are available for all video clips". Transcripts are generated on demand. An existing video can be uploaded "as a clip" of up to five minutes. Verified, [Record audio and video clips](https://slack.com/help/articles/4406235165587-Record-audio-and-video-clips-in-Slack). Since Oct 2025, desktop transcripts are opt-in and an admin can turn on auto-transcription for a workspace (verified, [Accessibility changelog](https://slack.com/intl/en-gb/help/articles/50668520513939-Accessibility-changelog)).
  - **There is no documented way to attach a `.vtt` to an uploaded file.** The `vtt` field is read-only as far as any doc shows.
  - Whether Slack shows our embedded `mov_text` track is unknown.
  - **Burned-in subtitles are the only captions we can be sure arrive.**
- **Pasting the notebook's text.** With the "Format messages with markup" preference on, "Messages that you copy and paste will appear in plain text" (verified, [message formatting preference](https://slack.com/help/articles/360039953113-Set-a-preference-for-message-formatting)). How the default WYSIWYG composer treats pasted HTML is **undocumented**. The toolbar has bold, italic, strikethrough, block quote, lists and code (verified, [Format your messages](https://slack.com/help/articles/202288908-Format-your-messages)). Forum reports disagree. The mockup's "Copy for Slack" puts Markdown on the clipboard. **Test both Markdown and rich text by hand** before settling.
- **Free workspaces** show "the most recent 90 days of message and file history" and delete data "more than one year old". They are "limited to 10 third-party or custom app installations". Verified, [free plan limits](https://slack.com/help/articles/27204752526611-Feature-limitations-on-the-free-version-of-Slack). A weeknotes post that disappears after 90 days is fine. The 10-app cap matters for § 3.

### 2. The Share menu

None (measured, above). Slack's deep links cannot attach a local file or pre-fill text either. The documented paths are `open`, `channel`, `user`, `file`, `app` and `share-file`, and `share-file` re-shares a file that is already in Slack. "Unrecognized paths will fall back to slack://open." Verified, [Deep linking](https://docs.slack.dev/interactivity/deep-linking/).

### 3. Direct: pick a channel, post

**The flow** (verified, [Working with files](https://docs.slack.dev/messaging/working-with-files)):
1. For each clip, call `files.getUploadURLExternal(filename, length)`. The reply carries an upload URL and a file ID.
2. POST the bytes to that URL.
3. Make one `files.completeUploadExternal` call with the array of file IDs, one `channel_id`, and an `initial_comment` *or* `blocks` (rich text), plus `thread_ts` if wanted.

Details of the method ([files.completeUploadExternal](https://docs.slack.dev/reference/methods/files.completeUploadExternal), verified):
- "This method can only be called once."
- "If initial_comment is provided, the blocks field is ignored."
- Without a channel "the file will be private".
- A comment that is too long fails with `msg_too_long`.
- No maximum is stated for the file array. The by-hand limit is 10, so assume 10.
- Whether `initial_comment` renders mrkdwn is undocumented. Use `blocks` with `rich_text` for quotes and emphasis.
- The `title` per file is from memory of the method's `files` shape, not checked today.

Other API facts:
- Slack scans files for malware, and "the bigger the file, the longer the scan may take". Processing is asynchronous (verified, [files.getUploadURLExternal](https://docs.slack.dev/reference/methods/files.getUploadURLExternal)).
- `files.upload` is gone. It was sunset on **12 Nov 2025**, moved from 11 Mar 2025 (verified, [changelog](https://docs.slack.dev/changelog/2024-04-a-better-way-to-upload-files-is-here-to-stay)).
- No doc says an API upload renders differently from a dragged one. Both produce the same file object (inference; the probe checks it).

**Scopes and identity** (verified, [tokens](https://docs.slack.dev/authentication/tokens), [conversations.list](https://docs.slack.dev/reference/methods/conversations.list)):
- `files:write` covers the upload and the post. `chat:write` is not needed.
- For the channel picker, `channels:read` and `groups:read` (private channels). Add `im:read` / `mpim:read` only if DMs are wanted.
- `users.conversations`, which lists only the channels the user belongs to, takes the same scopes. That is from memory, not checked today, and it is the better picker source.
- With a user token, "Write actions with user tokens are performed as if by the user themselves". **The post is the researcher's own.**
- `not_in_channel`: a user can post only where they are a member, and a bot must be invited.
- Errors to handle: `posting_to_channel_denied`, `blocked_file_type`, `file_uploads_except_images_disabled`, `slack_connect_file_upload_sharing_blocked`.

**Sign-in without a secret: confirmed.** "PKCE is now generally available!" is dated **30 Mar 2026**. It "can now be enabled directly in your app settings without contacting Slack support", and "This is a one-way operation; it cannot be undone without contacting Slack support". Verified, [changelog](https://docs.slack.dev/changelog/2026/03/30/pkce).

Details, verified on [Using PKCE](https://docs.slack.dev/authentication/using-pkce):
- Turn it on under OAuth & Permissions, or with the manifest key `pkce_enabled: true`. Only S256 is supported.
- Custom schemes (`myapp://auth`) are allowed, and they require PKCE. `http://localhost` counts as a desktop redirect "if the app has opted into PKCE".
- **"Desktop redirects are not allowed to request bot scopes."** So the Mac and CLI flows get a **user token only**. Good: we wanted the researcher's own identity anyway.
- Custom-scheme installs "will always receive rotating tokens". Refresh tokens "expire in 30 days instead of lasting indefinitely". "Refreshes for those tokens do not require a client_secret": send `grant_type=refresh_token`, the refresh token and `client_id` to `oauth.v2.access`.
- In practice: a researcher who posts at least monthly stays signed in, and one who doesn't signs in again. The access-token lifetime isn't stated for user tokens (12 hours for other rotating tokens, unverified).

**Mac app and browser differ only in the sign-in leg.**
- **Mac app:** `ASWebAuthenticationSession` with a custom scheme. This is the mechanism `OAuthPKCE.swift` and `TeamsOAuth.swift` already use for Teams, Google and Zoom import, so it works in the App Sandbox and the OS routes the callback to the session that started it.
- **CLI, report in a browser:** a `http://localhost:<port>/…` redirect served by the local `bristlenose serve`.
  - Whether Slack matches the port exactly is **not documented**. A researcher who runs serve on a non-default port may need a redirect that does not depend on it, so test it in the probe.
  - The token exchange and the upload can run in the local Python process, not in browser JavaScript. That avoids any CORS question about Slack's upload host, and the token never reaches page script.
  - That process is on the researcher's own machine, so it is not a Bristlenose server.

**Distribution without the Marketplace: yes.** "Activate Public Distribution" gives an install URL and an "Add to Slack" button, with no review. Review applies only to a Marketplace listing (verified, [Distribution](https://docs.slack.dev/distribution)). The costs of staying unlisted:
- Members see a banner that Slack has not reviewed the app: "Any app not listed in the Slack Marketplace will display a banner" (verified, [Add apps](https://slack.com/help/articles/202035138-Add-apps-to-your-Slack-workspace)).
- Since 29 May 2025, unlisted apps get 1 request a minute on `conversations.history` and `conversations.replies`. We call neither (verified, [rate-limit change](https://docs.slack.dev/changelog/2025/05/29/rate-limit-changes-for-non-marketplace-apps)).

**Admin approval is the real risk, as with Miro.** Workspace owners can turn on "Only allow pre-approved apps", approve apps or restrict them. A member of such a workspace goes Add to Slack → a request with a comment → owners notified → told the decision. Members "can't install or request restricted apps". On Enterprise Grid an org-level policy turns approval on for every workspace. Verified, [Manage app approval](https://slack.com/help/articles/222386767-Manage-app-approval-for-your-workspace).
- Small agencies and freelancers' own workspaces are usually open.
- A client's Grid usually is not. Our main market is not corporates, so this narrows the reach rather than blocking the feature.
- The copy for a refused install can follow the Teams import precedent (`CloudPlatform.signInMayAwaitAdminApproval`, `adminApprovalHelpURL`).

**Rate limits are no constraint** (verified, same pages). Both file methods are Tier 4 (100+ a minute). `conversations.list` is Tier 2 (20+ a minute).

**Effort, rough:**
- **One day:** the probe.
- **About one to one and a half weeks to ship it properly:** the sign-in on both hosts, a channel picker, uploads with progress and the error cases above, and disconnect in Settings ▸ Accounts. Also strings in 21 locales, SECURITY.md, and the website's privacy pages and terms (a change to what leaves the machine edits all three).
- **The owner registers the app**, once: a Slack app with PKCE on, user scopes only, public distribution activated. Because turning PKCE on cannot be undone, try it on a throwaway development app first, and create the production app with PKCE from the start.

## Teams

### 1. By hand, today

- **Where the files go.** "Files you upload to a channel are stored in your team's SharePoint folder", and "Files you send in chat are stored in your OneDrive for Business and only shared with the people in that conversation". Verified, [File storage in Teams](https://support.microsoft.com/en-US/teams/files/file-storage-in-microsoft-teams). Each channel has a folder in the team site's document library (verified, [limits](https://learn.microsoft.com/en-us/microsoftteams/limits-specifications-teams), 9 Nov 2026).
- **Limits** (same page):
  - Chat: "Number of file attachments: 10" and "File size limitation: 100 MB".
  - SharePoint takes files up to 250 GB.
  - A post is about 100 KB of text.
  - **The 100 MB chat limit is one our screen-recording clips already exceed** (140.6 MB, measured).
- **Inline playback: partly documented, untested by us.**
  - Microsoft says uploading a video to a chat stores it "in OneDrive putting a playable link into the chat", and that a pasted link "will unfurl into the video player" (verified, [video playback in Microsoft 365 apps](https://support.microsoft.com/en-gb/clipchamp/stream-pages/video-playback-directly-in-microsoft-365-apps), no date).
  - A 4 Nov 2026 Q&A thread shows a 20-second clip playing in an inline player whose controls never hide (unverified, [Q&A](https://learn.microsoft.com/en-us/answers/questions/6061674/)).
  - Channel posts aren't described anywhere. **Test by hand.**
- **Transcripts by default.** "Transcription and Closed Captions are automatically generated for video files that are uploaded to SharePoint". "By default, this feature is set as enabled", and an admin turns it off with PowerShell. Captions inherit the file's permissions. Verified, [Microsoft support](https://support.microsoft.com/office/3cb9acb6-05b2-4f59-a50d-7df61123aa20), no date (the page gives both 1 GB and 4 GB as the size ceiling).
  - Good for accessibility.
  - **It is also a fresh machine transcript of a participant's voice, made in the client's tenant.** See § "Who sees the clips".
- **Teams' own clip recorder** records up to a minute in chats and channels (unverified, search snippet of [Microsoft's article](https://support.microsoft.com/en-us/teams/chat/record-a-video-or-audio-clip-in-microsoft-teams)).
- **Pasting rich text plus dragged files.** Not documented. The mockup's "Copy for Teams" puts rich text on the clipboard. **Test by hand.**

### 2. The Share menu

None (measured, above). The deep links don't help either:
- The chat deep link `https://teams.microsoft.com/l/chat/0/0?users=…&message=…` only pre-fills text in a chat. There is no file parameter and no compose link for channels (verified, [deep links](https://learn.microsoft.com/en-us/microsoftteams/platform/concepts/build-and-test/deep-link-teams), 13 Jul 2026).
- "Share to Teams" takes a URL and up to 200 characters of text, no files. It runs only in desktop Edge and Chrome (so not Safari), and "Freemium or guest accounts isn't supported" (verified, [Share to Teams](https://learn.microsoft.com/en-us/microsoftteams/platform/concepts/build-and-test/share-to-teams-from-web-apps), 13 Jul 2026).

### 3. Direct: pick a channel, post

**The flow Graph documents.** All verified unless marked:
1. List the user's teams with `GET /me/joinedTeams` (`Team.ReadBasic.All`), then their channels with `GET /teams/{id}/channels` (`Channel.ReadBasic.All`).
2. Find the channel's folder with `GET …/filesFolder` (least privilege `Files.Read.All`). Since 2025–26, migrated private channels return the site root ([filesFolder](https://learn.microsoft.com/en-us/graph/api/channel-get-filesfolder), 7 Mar 2026).
3. Upload each clip there with an upload session (`Files.ReadWrite.All` or `Sites.ReadWrite.All`).
4. `POST /teams/{id}/channels/{id}/messages` (`ChannelMessage.Send`) with `<attachment id="GUID"></attachment>` in the HTML body, plus one `reference` attachment per file. The GUID comes from the driveItem's `eTag`, and `contentUrl` is its `webDavUrl`, which must be asked for with `$select`. Example 4 on [chatmessage-post](https://learn.microsoft.com/en-us/graph/api/chatmessage-post) (19 May 2026), and [channel-post-messages](https://learn.microsoft.com/en-us/graph/api/channel-post-messages) (16 May 2026).
5. A chat takes `POST /chats/{id}/messages` (`ChatMessage.Send`) and can't create a chat.

Graph limits Teams HTML: `<div>` and inline styles may not render.

**Whether it plays: undocumented, and the one report says no.**
- No Microsoft page says a `reference` attachment of an MP4 renders as a player. A Q&A report says an attached MP4 shows "with no thumbnail or ability to play" (unverified, [Q&A](https://learn.microsoft.com/en-us/answers/a/1599462)).
- `hostedContents` is for images and code snippets only. "File attachments aren't hosted content" ([hosted content](https://learn.microsoft.com/en-us/graph/api/resources/chatmessagehostedcontent)).
- The only documented inline video in a posted message is an **Adaptive Card `Media` element** pointing at a OneDrive or SharePoint *share link*, with `mimeType` set ([media in Adaptive Cards](https://learn.microsoft.com/en-us/microsoftteams/platform/task-modules-and-cards/cards/media-elements-in-adaptive-cards), 20 Jul 2026, marked legacy). Desktop plays it inline; mobile plays it full screen.
- That page's samples send the card from a *bot*. **Whether a card posted by a user through delegated Graph plays is undocumented**, and Graph cards allow only `OpenUrl` actions.

**Consent: the file upload is the gate.** The permissions reference marks all of these "admin consent: No" ([permissions reference](https://learn.microsoft.com/en-us/graph/permissions-reference)):
- `Team.ReadBasic.All`, `Channel.ReadBasic.All`, `ChannelMessage.Send` and `ChatMessage.Send`;
- `Files.ReadWrite` and `Files.ReadWrite.All`, and `Sites.ReadWrite.All`.

The tenant's policy overrides that flag:
- **"Let Microsoft manage your consent settings" is the default for new tenants.** "End users can consent for any user consentable delegated permissions EXCEPT" a list that includes `Files.Read.All`, **`Files.ReadWrite.All`**, `Sites.Read.All`, **`Sites.ReadWrite.All`**, `Chat.Read`, `Chat.ReadWrite`, and the mail, calendar and meeting scopes. The list updates itself. Verified twice, [consent policies](https://learn.microsoft.com/en-us/entra/identity/enterprise-apps/manage-app-consent-policies), updated 19 Nov 2026.
- So a channel post with files needs an admin in almost every tenant. The team, channel and send scopes, and `Files.ReadWrite` (the user's own OneDrive), are not on the list.
- `docs/design-cloud-import.md` §3 already records this policy catching `Calendars.Read` in Nov 2025 (`MC1163922`).

**The chat-only route** stays user-consentable: upload to your own OneDrive (`Files.ReadWrite`), share with the chat's members, then `ChatMessage.Send`. But it reaches chats, not channels, and has the same open question about playback. `Files.ReadWrite.Selected` (preview) might reach a channel folder. Unknown.

**A second gate is ours: publisher verification.**
- The Entra UI said on 16 Aug 2026: "End users cannot grant consent to newly registered multitenant apps without verified publishers" (`docs/design-cloud-import.md` §5). That registration is still unverified, so no researcher outside our tenant can consent to *anything* yet. Teams import is held by the same gate.
- Verification is free, but needs a Microsoft AI Cloud Partner Program account and a verified domain (verified, [publisher verification](https://learn.microsoft.com/en-us/entra/identity-platform/publisher-verification-overview), 15 Jun 2026).

**Admins can be asked.** A user can "send a request for admin approval" if a Global Administrator has turned the workflow on (verified, [admin consent workflow](https://learn.microsoft.com/en-us/entra/identity/enterprise-apps/configure-admin-consent-workflow), 19 Feb 2026). Teams app permission policies govern *Teams apps*. A Graph-only Entra app is not one, so Entra consent is the control that applies (unverified inference, [app permission policies](https://learn.microsoft.com/en-us/microsoftteams/teams-app-permission-policies)).

**Sign-in without a secret already exists on the Mac.**
- `TeamsOAuth.swift` signs in as a public client with PKCE through `ASWebAuthenticationSession`. It uses the `common` tenant and the redirect `msauth.app.bristlenose://auth`. The app registration lives in `bristlenose.onmicrosoft.com` (`docs/design-cloud-import.md` §5).
- MSAL isn't needed. Posting would add scopes to the same registration, or use a second one if posting should not widen import's consent screen.
- **For the CLI:** "Mobile and desktop" registrations accept `http://localhost` with the port ignored (verified, [redirect URI rules](https://learn.microsoft.com/en-us/entra/identity-platform/reply-url), 15 Jun 2026). The exchange should run in the local serve process.
- Avoid the SPA platform: its refresh tokens last "24 hours for single-page applications" against 90 days otherwise (verified, [refresh tokens](https://learn.microsoft.com/en-us/entra/identity-platform/refresh-tokens), 15 Jun 2026).

**Throttling is no constraint** for one post: 1 request a second per channel and per user for a channel message (verified, [throttling limits](https://learn.microsoft.com/en-us/graph/throttling-limits), 19 Nov 2026).

**Effort, rough.**
- The sign-in is mostly built on the Mac.
- The rest is about a week, about as much as Slack:
  - the picker, the upload session and the message;
  - consent-refusal copy, extending the Teams import precedent;
  - the CLI's sign-in leg.
- **It buys a post that admins must approve in most tenants, and that may arrive as file chips rather than players.** Not worth building before the probe below answers the playback question.

## What the clip export should do for sharing

Both destinations are best served by one "for sharing" encode, made when a clip is handed off or posted. The clean archive clip stays as it is. The burned-subtitle path already re-encodes with `yuv420p` and `+faststart` (`clip_backend.py:323–334`), so this is a variant of existing code, not a new pipeline:

- **H.264 + AAC in MP4, `yuv420p`, `+faststart`, re-encoded from the first frame.** The re-encode leaves no edit list. A player streaming the file can start at once, and no transcoder has to honour our `elst`.
  - Whether Slack or Teams mishandle the stream copy's index at the end, or its edit list, is untested (unverified).
  - A share encode removes the question rather than answering it.
- **Cap the size.** At most 1920 pixels on the long side (1280 is worth comparing), at most 30 fps, a bitrate near 2.5 Mbit/s.
  - That brings the 495 MB-a-minute screen recordings down to about 20 MB a minute.
  - The 140 MB clip comes in under Teams' 100 MB chat limit.
  - Six clips upload in seconds, not minutes.
- **Burned-in subtitles by default for sharing.** Neither platform takes a caption file from us. Slack captions only its own clips. Teams makes its own transcript, which is a machine transcript, not the researcher's corrected one. Offer an off switch, as Extract Video Clips does today.
- **Names for the channel, not the archive.** Today's names carry the speaker's name unless Anonymise is on (`build_clip_filename`, `clip_manifest.py:126`), and Slack and Teams both show the filename. A shared clip should be named by its place in the notebook and the participant code, e.g. `1 p3 checkout was confusing.mp4`. The files then sort in notebook order, and no participant's name lands in a channel by accident.
- **Poster frame.** Neither platform documents a way to supply one. Slack makes `thumb_video` itself, and SharePoint makes its own thumbnail. Clips start 3 seconds before the quote (`apply_padding`, `pad_before=3.0`), so the thumbnail is whatever is on screen then. Check in the hand test that this is acceptable before inventing anything.
- **Audio-only clips** (`.m4a`) were not researched. Check whether each platform plays them inline.

## Who sees the clips

The clips carry participants' faces and voices, and Anonymise removes neither. Posting copies them out of the researcher's control into the destination's storage, under its rules.

**Slack:**
- Everyone who can see the channel can see the clips, guests included.
- In a **Slack Connect** channel, other organisations see them too. The API reports `slack_connect_file_upload_sharing_blocked` when an admin forbids that.
- The picker should mark shared channels. The conversation object's `is_ext_shared` field is from memory, not checked today.
- Retention is the workspace's: a free workspace hides files after 90 days and deletes them after a year.
- If an admin turned on auto-transcription, Slack may transcribe the clip. Whether that covers uploaded files or only Slack clips is unverified.

**Teams:**
- A channel's files sit in the team's SharePoint site, readable by every team member, guests included. They are kept by the tenant's retention policies, and deleting the post is not documented to delete the file (unverified).
- SharePoint transcribes every uploaded video by default, in the client's tenant.

**Both:** the upload goes straight from the researcher's machine to Slack or Microsoft. Bristlenose has no server to see it. That is the true sentence for SECURITY.md and the privacy pages, and both need it when a direct integration ships.

For the design: the post action should name its destination and its reach before sending ("Post to #research-weeknotes", with members and an external flag where the API gives them). Widening a clip's audience is the kind of step `docs/methodology/consent-gradient.md` asks to be deliberate. How to say it is a UX decision for the mockup, not this note.

## Spike plan

**Step 0: a hands-on test, about 30 minutes, the owner's own accounts.** Not run: it needs the owner's permission and accounts. Use a DM to yourself, or a private test channel, in the owner's Slack, and a test team in `bristlenose.onmicrosoft.com`.
1. Make three versions of one notebook clip: today's clean stream copy, a share encode (above), and the burned-subtitle copy.
2. In Slack, desktop and then web: paste "Copy for Slack" text and drag all three clips into one message. Then repeat with rich text instead of Markdown. Record:
   - which formatting survives;
   - whether each clip plays inline;
   - the thumbnail frame;
   - the time until it plays;
   - whether the `mov_text` subtitles show;
   - how the post looks on the iPhone app.
3. In a Teams channel and a Teams chat, do the same with "Copy for Teams". Also record whether a channel video plays inline or opens a viewer, and whether a SharePoint transcript appears.

This decides the share encode's defaults and the clipboard formats, whatever is built later.

**Step 1: the Slack probe, about one day.** The first thing to build. It goes in `experiments/slack-post-probe/`, modelled on `experiments/miro-pkce-probe/probe.py`:
1. The owner creates a **throwaway development** Slack app in a test workspace, with PKCE on and user scopes only: `files:write`, `channels:read`, `groups:read`. Two redirects: `http://localhost:<port>/slack/callback` and a custom scheme.
2. The probe signs in with PKCE in the browser. **Pass:** a user token comes back with no client secret anywhere.
3. It lists the channels the user belongs to (`users.conversations`). **Pass:** private channels are included.
4. It uploads three share-encoded clips and completes them in one call with a `rich_text` block of two quotes and a line of commentary. **Pass:** one message, posted as the user, three inline players on desktop, web and iOS, and the formatting intact.
5. It refreshes the token with `client_id` only. **Pass:** no secret needed.
6. It tries a second port for the localhost redirect, to learn whether Slack matches the port.

Record the results in this note, as the Miro note records its probe. If it passes, the product work is the Mac sign-in leg (`ASWebAuthenticationSession`, as Teams import does), the CLI's loopback leg in serve, the picker, and the post. The production Slack app gets PKCE from creation.

**Step 2: Teams, only if wanted later. A half-day probe in our own tenant, where our own admin can consent to `Files.ReadWrite.All`.** Post one clip to a test channel twice: as a `reference` attachment, and as an Adaptive Card `Media` element with a SharePoint share link. If neither plays inline, close the direct Teams route and keep the hand-off. If one does, the remaining price is publisher verification (owed for Teams import anyway) plus admin consent in each client tenant. Weigh it then.

## Open questions

- Which formats Slack plays inline. Whether the stream copy's `moov` at the end and its edit list matter. Which frame becomes the thumbnail. (Step 0)
- What formatting survives a paste into each composer, Markdown or rich text. (Step 0)
- Whether a Teams channel post with a dragged MP4 plays inline. (Step 0)
- Whether Slack matches the localhost redirect's port. (Step 1)
- Whether a user's delegated-Graph Adaptive Card with `Media` plays in Teams. (Step 2)
- Whether `Files.ReadWrite.Selected` can reach a channel folder without admin consent. (Not planned)
- Whether Slack's auto-transcription applies to uploaded videos. Whether deleting a Teams post deletes its file. (Docs silent)
- Slack's direct-download Mac build was not checked for a share extension. The App Store build has none.
