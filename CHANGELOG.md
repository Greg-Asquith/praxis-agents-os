# Changelog

All notable changes to Praxis Agents OS are documented in this file.

The format follows [Keep a
Changelog](https://keepachangelog.com/en/1.1.0/), and the project follows
[Semantic Versioning](https://semver.org/spec/v2.0.0.html). While the major
version is `0`, breaking API, schema, and configuration changes may ship in a
minor release. Patch releases contain backward-compatible fixes only.

## [Unreleased]

### Added

- Widgets on Home. Ask an agent for a small view, such as a countdown or last
  week's figures, and click **Add To Home** on its card. Move, resize, or
  remove your widgets without changing anyone else's Home. Ask for a change
  and the widget on Home updates. An agent can also save new figures to a
  widget, such as from a schedule, without rebuilding it. A widget can have a
  button that opens a new conversation with a message typed in for you to send.
  A widget can also read a connected account while Home is open, such as Google
  Analytics or a mailbox, with a switch between periods. It uses each person's
  own access, shows when it last updated, and lists what it reads beside **Add
  To Home**. A widget can show a Knowledge Base search or a web search too.
  `WIDGET_DATA_MAX_BYTES`, `WIDGET_DATA_DAILY_READ_LIMIT`, and
  `WIDGET_DATA_DAILY_METERED_READ_LIMIT` set the limits. **New Widget** also lists the widgets your workspace already has.
  Owners and admins can set the widgets everyone starts with, and each person
  can change their own or go back to that default.
- Artifacts that stay current. An agent can build a page, such as a dashboard
  or a tracker, that reads a connected account each time you open it, with a
  form to look something up. The page can also offer a change, such as sending
  a reply. You see the real change on the tool's approval card first, and
  nothing happens unless you approve it. **What This Uses** lists what the
  page reads and can change. `ARTIFACT_ACTION_DAILY_LIMIT` sets how many
  changes each person can ask for in a day (100 by default). The page can
  also have a button that asks your workspace's model about what it shows,
  such as a summary of this week's figures. It runs only when you click, on
  your own model provider account. `ARTIFACT_MODEL_DAILY_CALL_LIMIT` (50 by
  default) and `ARTIFACT_MODEL_WORKSPACE_DAILY_CALL_LIMIT` (500 by default)
  set how many each person and each workspace can make in a day.
- Reading a large spreadsheet or querying a long report no longer slows the
  chat for everyone else. An isolated compute service (`apps/compute`) runs
  document and dataset work when `COMPUTE_URL` is set, each call in a fresh
  process with no network and its own memory, CPU, and time limits. The GCP
  deployment creates the service and scales it to zero when idle. Without
  `COMPUTE_URL`, the API runs that work in its own worker processes as before.
- Work a person waits for starts within a second or two, even when the worker
  runs on a schedule. This covers uploaded files, Knowledge Base pages and folder
  imports, new connections, brand guides, mail merges, and saved
  memories. The API runs these jobs itself and returns an unfinished one to the
  queue when it stops. Set `JOBS_API_CONCURRENCY` to change how many run at once
  (2 by default), or to 0 to leave them to the worker.
- Work with reports and files too large to read in one go. An agent can save
  a long report, such as 50,000 rows of ad data, or load a CSV, TSV, Excel, or
  saved report File as a table of the conversation, then filter, total, and
  join those tables in SQL. Later messages can use the same tables without
  running the report again. A report over 1 MiB that an agent works through is
  saved this way automatically. Tables last seven days, don't appear in **Files**,
  and stay marked as untrusted when they came from a File, so a script that
  reads one needs approval before it changes anything.
- Forecast a Google Ads Search campaign before you spend anything:
  `google_ads_forecast_keywords` asks Keyword Planner what a draft or a live
  campaign would cost and deliver over a future period, at up to three
  budgets or biddings side by side. Choose one on the card, and the agent
  prepares the campaign, or the change to it, for your approval. The card
  says what Google's estimate doesn't count, such as negative keywords.
- Give an agent its own **Default Context**. Choose it in the agent's **What
  can it use?** step, and new conversations and schedules with that agent
  start with those accounts instead of each person's or the workspace's
  default. Choose a service such as Gmail and each person gets their own
  account: the one saved in their own default, or else their first. Anyone
  who can edit the agent can set it, and owners and admins can set it for the
  built-in agent. Before the first message, the context picker offers **Set as
  Agent Default**.
- Let agents select accounts. Owners and admins can turn on **Let Agents
  Select Accounts** on the **Default Context** tab in **Workspace Settings**.
  When nothing is selected for a service, an agent in a conversation can then
  select an account or Context Group you can use, and it says which one it
  used. It asks when several could fit, and never changes what you selected.
  Off by default.
- Read shared Outlook mailboxes. Under your account on **Integrations**, click
  **Add Shared Mailbox** and enter the address of a mailbox you can already
  open in Outlook. Agents can search and read it, but can't send from it or
  change it. An administrator must first grant the Outlook Mail application
  `Mail.Read.Shared`, and you must reconnect.
- Meta as a model provider with your own `META_AI_API_KEY`, and no Google
  Cloud project. It adds Muse Wonder as a Powerful model, Muse Spark 1.3 as
  Standard, and Muse Ember 1.1 as Light, each with token pricing for usage
  estimates. Listing `meta:*` models in `VERTEX_PARTNER_MODELS` still uses
  Google Cloud instead.
- Muse Image 2 for pictures and Muse Video 2 for video, with the same key.
  Muse Video 2 makes clips of 4 to 30 seconds with sound, in six shapes, from
  up to 20 reference images, and edits the clips it made.
- GPT-6.3 Astra, the new default OpenAI Max model.
- Claude Opus 5.6 and Claude Sonnet 5.6, the new default Anthropic Powerful
  and Standard models, at the same prices as 5.5. Opus 5.6 needs 30-day data
  retention, or data sharing on Google Cloud; use Opus 5.5 where you can't
  allow that. Agents already set to a 5.5 model keep it.
- Grok 4.7 through Google Cloud, as an xAI Powerful model.
- Kling 4.5 and Seedance 2.6 through Runway. Kling 4.5 makes 1080p clips in
  `generate_video`; Seedance 2.6 also edits clips in `edit_video`, up to 4K.
- Gemini Helium, the new default Google Standard model. Web search, page
  questions, video understanding, and Gemini transcription use it too. Vertex
  doesn't serve Helium from the EU, so deployments on
  `GOOGLE_VERTEX_LOCATION=auto` or `eu` default to Gemini 4 Hydrogen at the
  same price. Agents already set to Gemini 3.8 Flash keep it.
- Agents have a Video Generation Prompting guide that covers reference images,
  text in a shot, sound, edits, and stories made from several clips.
- **Reconnect** a working sign-in from its connection's menu, for example so
  Google Drive can create files. Your agents keep using the current sign-in
  until the new one is saved, and nothing changes if you cancel. You must
  sign in with the same account; to use another account, add a new
  connection. The **Sign In Again** button is now **Reconnect** too.
- Meta Ads details. The agent can open a campaign, ad set, or ad and read all
  of it: who an ad set targets, including interests, where its ads show, and
  what an ad says. Ads show their image or video picture beside their text.
- Choose interests on the Meta Ads targeting approval card. Search for an
  interest to add, or remove one the ad set has now.
- Meta Ads recommendations. Ask how to improve an ad account and the agent
  reads Meta's opportunity score, how it moved over 14 days, and Meta's
  suggestions in plain words. Budget, goal, audience, and placement
  suggestions become a normal approval through the matching Meta Ads tool;
  the rest are advice or a link to Ads Manager.
- Pin conversations to the top of the sidebar. Pins are personal, and you can
  pin a conversation someone shared with you.
- Archive and delete your conversations from the sidebar, the
  **Conversations** page, or the conversation header. Archiving takes a
  conversation out of your lists without changing who can read it; select
  **Archived** to find and restore it, or reply to bring it back. Deleting
  removes it for everyone.
- Remove a disconnected account from **Integrations**. The audit history
  stays.
- iCloud Calendar. Connect it with your Apple Account email and an
  app-specific password, then choose the calendars agents can see. Agents
  list and read events, with each occurrence of a repeating event at its own
  time. With your approval each time, they create events, change them, and
  cancel them, and iCloud emails the attendees. On a repeating event a change
  or cancellation applies to one occurrence. Agents can't change or cancel
  someone else's meeting. Only you can use the connection. Enable it with
  `icloud_calendar` in `INTEGRATIONS_ENABLED_PROVIDERS`.
- iCloud Mail. Connect it with your iCloud Mail address and an app-specific
  password. Agents search and read your mail and list folders without
  marking anything as read. With your approval each time, they send email
  and reply in the same conversation; you can change who it goes to before
  approving, and anyone on the Do Not Email list is refused. Each email sent
  is filed in Sent Messages. Agents can also
  save a draft or change one already in Drafts; nothing
  is sent until you send it from iCloud Mail. Only you can use the
  connection. Enable it with `icloud_mail` in
  `INTEGRATIONS_ENABLED_PROVIDERS`.
- Any member can connect a personal service that signs in with a pasted
  password. The password is stored in that person's own secret namespace, so
  owners and admins in the same workspace can't see, use, replace, or
  disconnect the connection. When the service refuses the password, the
  connection asks for a new one.
- Search Console creator profiles for YouTube, Instagram, TikTok, and X
  show up as sites you can pick, named by platform and handle, such as
  "TikTok · xyz". Agents can report their search performance. They are
  read-only, because sitemaps, URL inspection, and indexing requests
  don't apply to them.
- Ask how a site shows up in Google's AI answers. With Search Console
  connected, agents can report clicks and impressions from AI Overviews, AI
  Mode, and AI features in Discover alone, by page, date, country, or
  device, and compare them with all search results. The card says when the
  numbers cover AI results only. AI results data starts on 18 May 2026.
  Discover and Google News performance reports, which failed for any site
  with data, now work.
- Reuse a key you've already pasted in another workspace. When you connect
  BigQuery, Google Analytics, Google Ads, Meta Ads, or Airtable, the dialog
  lists the keys you added in workspaces where you're an owner or admin, and
  **Use This Key** connects with one click. Replacing a pasted key offers
  **Also Update {n} Other Workspaces**, and a new workspace can start with
  **Use Connections From** another workspace you manage. Each workspace keeps
  its own copy of the key, and nothing is switched on until you choose what
  the workspace can use.
- Keep each brand's colours, fonts, logos, voice, and rules in a Brand Kit.
  In **Workspace Settings > Brand Kits**, upload a PDF or PowerPoint brand
  guide and Praxis reads it into a draft, or fill a kit in by hand. You check
  the draft, add the logos, and confirm it before any agent uses it. A
  workspace holds one kit for each brand it works for, and a kit can move to
  another workspace. Super admins can set up one master kit, your own
  company's brand, that every workspace can use. In a conversation the agent
  uses the workspace's only kit, asks which brand when there are several, and
  remembers the answer; a schedule names its brand in the schedule form.
  Charts, videos, ads, and Office files applying the kit by default is
  pending, so until then the agent applies the kit from its instructions.
- Keep a SharePoint or OneDrive folder in sync with the Knowledge Base. When
  you import a folder, turn on **Add New Files Automatically** and each new
  supported file becomes its own document at the next check, with the
  folder's privacy and subfolder choices. Checks run on the same schedule
  that refreshes documents. **Synced Folders** on the Knowledge Base page
  lists your folders, checks one now, or stops syncing it. Syncing only adds
  documents: a document you delete stays deleted, and stopping removes
  nothing. A run against a real SharePoint library is pending.
- Read what was said in Microsoft Teams meetings. Connect Microsoft Teams on
  the integrations page and an agent can list your Teams meetings, read the
  transcript of one meeting as speaker turns with timestamps, and find where
  a topic came up. From there it writes the notes, actions, and follow-ups
  with the tools it already has. A recurring meeting is read one occurrence
  at a time. Only meetings that were transcribed in Teams have a transcript,
  and your Microsoft 365 administrator must first let apps read transcripts;
  until then the agent says which setting to change. The agent can also say
  who attended a meeting and for how long, from the attendance report Teams
  makes when the meeting ends; Teams usually shares that report only with the
  meeting's organiser or a co-organiser. The tools follow Microsoft's
  published contracts and have not run against a real tenant.
- Connect Microsoft services with no client secret to store or rotate. On
  Google Cloud, each Microsoft Entra application can trust the API and worker
  service accounts through a federated credential: set
  `<PREFIX>_OAUTH_CREDENTIAL=gcp_federated` for Outlook Mail, Outlook
  Calendar, SharePoint, or Microsoft Teams, and register the applications
  with `deploy/entra/register-apps.sh --federate`. Local development keeps
  the client secret. A run against a real tenant from Cloud Run is pending.
- Save a default context for a workspace. In **Workspace Settings**, on the
  **Default Context** tab, owners and admins choose the accounts and Context
  Groups that every new conversation and new schedule starts with. In a team
  workspace the default can name a service each person connects themselves,
  such as Gmail, and each person gets their own account. Every member can
  save **My Default**, which replaces the workspace default for them. Before
  the first message, the context picker offers **Set as Workspace Default**
  and **Set as My Default**. A default is a starting selection, not a grant:
  it resolves for the person starting the conversation, and they can change
  it for that conversation.
- Agents keep their work between scripts in a run. Variables, helpers, and
  imports from one `run_code` script stay available to the next, including
  values a failed script assigned before its error, so a rewrite doesn't fetch
  the same report again. The agent also filters or narrows data a successful
  script already fetched instead of requesting it again. A script whose
  answer is too large keeps its data for a smaller summary. Untrusted data
  read by one script makes later writes in the run wait for approval.
  `AGENT_CODE_MODE_SESSION_MAX_BYTES` (default 8 MiB) caps what a run keeps.
  `AGENT_CODE_MODE_SNAPSHOT_MAX_BYTES` rises to 12 MiB and
  `AGENT_CODE_MODE_STATE_MAX_BYTES` to 17 MiB so a paused script can carry
  it.
- Live evals can continue a turn from an earlier `run_code` result. Two
  `code_mode_*` cases check that the next script reuses kept variables
  instead of calling the tool again.
- `EVALS_JUDGE_MODEL` picks the model that judges live evals, so a provider
  that refuses structured output for the eval model (Claude on Vertex) no
  longer fails every rubric case. It defaults to `EVALS_MODEL`.
- Import SharePoint and OneDrive for work files into the Knowledge Base. In
  **Import from SharePoint**, browse a connected library's folders, search
  it, or paste a file link, then preview the text and import. Each document
  is private by default and stays up to date, and a refresh of an unchanged
  file downloads nothing. **Import Folder** adds every supported file in a
  folder as its own document, with **Include Subfolders** as an option, and
  a notification reports what was added. One import adds up to
  `KB_FOLDER_IMPORT_MAX_FILES` documents (default 200); importing the folder
  again adds the rest and skips files that are already there. Notion imports
  use the same dialog, with one **Search or paste a link** field in place of
  tabs, and the URL, upload, and written-document dialogs have a simpler
  layout.
- Agents read the web on any deployment, with no second AI provider and no
  model cost. `fetch_url` returns a page as Markdown, text, or HTML, and
  reads PDF and Office files; `check_urls` checks the status, redirects, and
  key headers of up to 500 URLs in one call; and `inspect_page` returns a
  page's titles, headings, links, images, structured data, and tracking
  tags, or the entries of a sitemap or `robots.txt` file. Every request goes
  to a public address that is checked on each redirect, and limits per site
  and per run keep an audit polite. Cards describe statuses and redirects in
  words, such as "Moved permanently, then moved temporarily", with the codes
  in their details. The **Fetch URL** card has **Save to
  Files** and **Add to Knowledge Base** buttons. Limits are the
  `WEB_FETCH_*` settings.
- `measure_page_speed` scores up to 50 pages with Google PageSpeed Insights:
  performance and other category scores, Core Web Vitals from real visits,
  and the biggest issues, with each page's full report one click away on the
  card. Desktop runs are rated against Lighthouse's desktop bands. It's
  available when `PAGESPEED_API_KEY` is set. On GCP, set
  `PAGESPEED_ENABLED=true` and the bootstrap creates a restricted key in
  your own project, or stops if an existing `praxis-pagespeed` key isn't
  restricted to PageSpeed Insights.
- Agents follow a built-in **Site Audit** guide when asked to audit or
  health-check a website. They read `robots.txt` and the sitemap, check every
  page from one script, look at key pages' titles, tags, and speed, compare
  with Search Console when it's connected, and say what a plain fetch can't
  show, such as pages built in the browser.
- Agents learn from finished conversations. About once a day, a background
  pass reads each workspace's finished conversations and saves what is worth
  keeping, such as preferences, decisions, and outcomes, and tidies
  duplicates. What comes from a private conversation stays with its owner;
  only a conversation shared with the workspace adds to shared memory. It
  never changes a memory a person wrote, edited, or stopped coming up, and
  never brings back one a person removed. It is on by default; owners and
  admins turn it off with **Learn From Past Conversations** in the Memory
  settings or **Workspace Settings**. It runs on `MEMORY_DREAM_MODEL`
  (default `gpt-6-luna`) and uses the provider's batch API where there is
  one, at about half the standard price.
- Memories come up by themselves when they relate to a message. Each turn
  adds the few most relevant memories after the message, so agents no longer
  need a search to use them. Owners and admins can turn this off for the
  workspace with **Use Memories Automatically**, and anyone who can edit a
  memory can stop that one coming up while keeping it searchable.
- A redesigned **Memory** page: **Shared** and **Private** tabs, search, a
  source filter (**Learned Automatically**, **Saved by Agent**, **Edited by
  People**), the conversation a memory came from when you can open it, and
  every memory a merge replaced in its history.
- A notification inbox: the bell in the header lists your own notifications
  for the workspace, such as a failed background job or a connection that
  needs signing in again, with mark as read, mark all read, and archive.
- Send a mail merge, or bulk send, from your own Gmail or Outlook: ask an
  agent to email everyone on a spreadsheet, CSV file, or Airtable table, and
  it writes one email with each person's details filled in. The approval
  card shows every recipient, flags names it couldn't work out, and needs
  you to send yourself a test before approving. Emails then go out in the
  background, a few seconds apart, with Pause, Resume, and Cancel on the
  card and a results table you can download. Anyone on the Do Not Email
  list is skipped, and a mailbox never uses more than half its daily
  sending limit.
- Keep a workspace Do Not Email list: in **Workspace Settings > Do Not
  Email**, members paste one or many addresses with a reason, and owners and
  admins can remove them. Every change is in the audit log. No agent can
  then email a listed person from Gmail or Outlook: a send, reply, forward,
  or saved draft that includes one sends nothing and names the address, and
  the approval card blocks approval while a listed address is still a
  recipient. The check runs when the email is sent, so an address added
  after approval is still refused. An entry also covers a plus-tag version
  of the address and, for Gmail, versions with different dots.
- More image and video models through Runway: set `RUNWAY_API_KEY` and
  agents can use Seedream 5.5, Gen-4 Image, and Ideogram 4.5 in
  `generate_image` and `edit_image`, Kling 4, Seedance 2.5, and Gen-4.5 in
  `generate_video`, and Aleph 2.0, Kling 4, and Seedance 2.5 in
  `edit_video`, each billed to your own Runway account. The model list gives
  each model's price, best use, and limits, and usage records what Runway
  charged. Results are copied to Files at once, only from Runway's
  documented output host. On GCP, bind the key as a runtime secret; see the
  deployment guide.
- Show an edit what the result should look like: `edit_video` takes up to
  five guide images (`image_file_ids`, with `image_seconds` for when each
  applies) on models that support them, such as Aleph 2.0, for product
  swaps and exact looks.
- A paid video is never left unsettled. If a deploy, crash, or cancel stops
  a `generate_video` or `edit_video` call while its clip is being made, a
  background job saves the finished clip to Files and records its cost
  once, or marks the call failed. The run's alert lists the call with what
  it may have cost.
- Generate a shot that looks like the person's own product, place, or
  presenter: `generate_video` takes up to six workspace images
  (`image_file_ids`) and up to three clips of 3 seconds or less
  (`reference_video_file_ids`). The approval card lists them, and its
  estimate includes the reference clips Google bills as input. Each
  reference must be the workspace's own image or video, checked before
  anything is paid for.
- See what a generated or edited video will cost before approving it: the
  `generate_video` and `edit_video` approval cards show **Estimated Cost**
  ("About $0.56 · 8 s, Vertical, 720p"). A generation's estimate follows the
  approver's changes to the model, length, and resolution; an edit's is
  worked out from the clip's measured length and resolution, including the
  clip Google reads as input.
- Fix a shot by instruction: `edit_video` changes a workspace MP4, such as
  "make it dusk" or "remove the extra hand", and saves the result as the
  File's next version. A clip made in Praxis chains from Google's stored
  interaction, so nothing is uploaded; any other clip is uploaded if it's 10
  seconds or less. It asks for approval by default with the full
  instruction on the card, never builds on a stale version, and Files marks
  the edited video **AI-Generated**.
- Generate a new shot from a description: `generate_video` makes one clip
  of 3 to 15 seconds, with sound, from a prompt, in 9:16 or 16:9 at 720p,
  1080p, or 4K, and saves it to Files. It runs on Omni 1.2 Flash on Vertex or
  the Gemini API, chosen from the media catalogue
  (`DEFAULT_VIDEO_GENERATION_MODEL`), and asks for approval by default with
  the price a second on the card. Each call is recorded before Google is
  asked, so one tool call never pays twice, and its usage is priced from the
  tokens Google reports. Files marks generated videos **AI-Generated**.
- Every platform's shape in one request: `cut_video_clips` takes
  `aspect_ratios`, up to three shapes such as 9:16, 1:1, and 16:9, in place
  of `aspect_ratio`. Each clip saves once per shape, cut at the same points,
  in the clip's folder; the first shape keeps the clip's name and the others
  add theirs, such as `Talk 0.41-1.10 1x1.mp4`. The clip card shows each
  clip once with a toggle between its shapes.
- Title and end cards on reels: a `cut_video_clips` segment can be a card,
  such as "Follow for part 2" at the end, held in silence for 0.5 to 12
  seconds over a colour or an image File the person gave. It joins with the
  clip's transitions and fades like any segment, and music and the logo run
  over it. The approval card and the clip card list each card among the
  clip's segments. The media renderer draws cards with ffmpeg's `color`
  source.
- Your logo on reels: `cut_video_clips` takes `logo`, an image File (PNG,
  JPEG, or WebP) placed on every clip, or one clip's, with its transparency
  kept: in any corner, top or bottom centre, or the middle, clear of
  captions and, unless `safe_zone` is off, of the app's header and buttons.
  Size, opacity, and margin are adjustable, and a clip can leave it out
  with `logo: "none"`. The approval card and the clip card show the logo. The
  media renderer reads images with three new decoders in its isolated child
  and refuses one over 20 MB or 4096 pixels on a side.
- Black bars come off reels: when `cut_video_clips` changes a video's shape,
  it crops letterbox or pillarbox bars before framing, so the picture fills
  the frame. `remove_black_bars` turns it on or off for a call, and the clip
  card shows **Black Bars Removed** on each clip that had them.
- Moving text on reels: captions and text overlays take an `animation`
  (`pop`, `slide_up`, `fade`, or `none`), and captions also take `karaoke`,
  which fills each word as it's spoken. Bold captions and bold and title
  overlays pop in by default. A clip can leave out the call's music with
  `music: "none"`. When `cut_video_clips` asks for approval, the card shows
  every finishing option: sound, music, pauses, punch-ins, and each clip's
  segments, effects, and text. The clip card shows the settings every clip
  shares once, as details, and each clip's own differences under it.
- Outlook Calendar writes: once you approve, agents create events with
  invitations and an optional Teams link, change an event's time, attendees,
  or details, accept or decline invitations, and cancel meetings they
  organise. The approval shows every attendee and both times with their time
  zone, and each can be edited before sending.
- Outlook Calendar reads: agents list events across selected calendars, read
  one event, check when up to 20 people are free, ask Outlook for meeting
  times, and look up people to invite. Times always name their time zone,
  defaulting to the mailbox's. `OUTLOOK_CALENDAR_MAX_RANGE_DAYS` (default 62)
  bounds how far one listing reaches.
- Outlook attachments in Files: `outlook_mail_save_attachment` saves an
  attachment's original bytes as a workspace File, and saved images, video,
  and audio play on the card. Each attachment on a read message has **View**
  and **Save to Files**, which act directly as the signed-in person with no
  agent turn. Images, video, audio, and PDFs open without saving a copy.
- Long Outlook attachments: `outlook_mail_read_attachment` takes an `offset`
  to read past the first 64 KiB, and `outlook_mail_find_in_attachment` finds
  literal text anywhere in an attachment and returns excerpts with offsets.
- Provider file sources: a provider registers an
  `IntegrationFileSourceDefinition`, and the provider-neutral
  `POST /api/v1/integrations/conversations/{conversation_id}/file-views` and
  `.../file-saves` routes view or save its files from a tool card.
- Google Ads campaign goals and Performance Max switches:
  `google_ads_update_campaigns` sets which conversion goals a campaign bids
  for, the account's or a list of its own, and turns final URL expansion and
  text customisation on or off on Performance Max campaigns. Each campaign's
  goals change together or not at all, and the card edits them in a popover.
  A campaign on a custom conversion goal is refused.
- Google Ads network order on budgets: `google_ads_update_budgets` sets which
  networks a budget spends on first and caps the share the others may take,
  or returns the budget to the account's order. Google offers this to some
  accounts only; a budget Google can't order networks for is refused on the
  card.
- Google Ads household income exclusions on Performance Max:
  `google_ads_update_targeting` excludes income ranges from a Performance Max
  campaign, and refuses a demographic bid adjustment there, because
  Performance Max sets every bid itself.
- The EU political advertising answer on Google Ads campaigns:
  `google_ads_create_campaign` sends it for every new campaign and the card
  always shows it, and `google_ads_update_targeting` asks for it in the same
  approval when a campaign that hasn't answered adds an EU location or a
  radius.
- Four more Google Ads recommendation types on
  `google_ads_apply_recommendations`: raise a target CPA or lower a target
  ROAS where bids are too low, raise a budget that holds performance back,
  and optimise for new customers. The card shows the setting now and after
  for the bid and budget types, and the tool refuses a recommendation Google
  changed after the card was shown.
- Google Ads video pages on Performance Max: `google_ads_create_campaign` and
  `google_ads_update_campaigns` take up to 20 pages Google may take the
  advertiser's videos from. It's off unless pages are listed, and both cards
  show Google's condition that the advertiser owns the rights to the videos.
- Google Ads URL options on asset groups: new Performance Max asset groups
  and `google_ads_update_asset_groups` take a final URL suffix, a tracking
  template, and up to 8 custom parameters.
- Made With AI on Google Ads media uploads: `google_ads_upload_media` takes
  the Files that were made or changed with AI and declares them to Google, on
  the image asset, or the YouTube upload and the video's asset. The card has a
  checkbox per File and warns before it marks an image the account already
  uses, because Google can't remove the mark. The result shows what Google was
  told.
- An image that Google Ads already has shows as **Already in Google Ads** on
  the upload card and in its result.
- Google Ads invoices: `google_ads_list_invoices` lists the monthly invoices
  Google issued to the selected accounts for up to 12 months, with totals,
  tax, adjustments, purchase order numbers, and invalid activity credits in
  the invoice currency, and saves the invoice PDFs to workspace Files when
  asked. The card shows one row per invoice, links each saved PDF, and
  **Save N PDFs to Files** saves the selected ones. The PDF address never
  reaches the model, and the client sends the Google sign-in to Google's own
  hosts only. Accounts that aren't paid by monthly invoice say so.
- Google Ads asset group changes: `google_ads_update_asset_groups` changes
  up to 100 live Performance Max asset groups in one approval: the name,
  final URL, headlines, long headlines, descriptions, images, videos, search
  themes, and audience signals. Changes are made in as few steps as Google's
  limits allow, adding before removing where needed, so a swapped headline
  never leaves a group short. The card
  lists the asset groups first, shows the count each change leaves against
  Google's limits, and refuses a removal that would leave a group under a
  minimum, naming the type and count.
- Google Ads asset groups in live Performance Max campaigns:
  `google_ads_create_asset_groups` adds up to five complete asset groups to
  a campaign in one approval, all created or none. The card lists the
  campaign first, counts each asset type against Google's minimum, and
  refuses a campaign that isn't Performance Max and a name the campaign
  already uses. When a campaign sets its business name and logos on each
  asset group, the card asks for them, and offers the ones its other asset
  groups share. New asset groups, here
  and on Create Campaign, take audience signals: your own lists, interests,
  and custom audiences, which guide Google without limiting who sees the ads.
- Google Ads Performance Max campaigns: `google_ads_create_campaign` with
  `type: performance_max` builds a paused Performance Max campaign with its
  budget, bidding, brand, and up to five asset groups in one all-or-nothing
  request. The card counts each asset type against Google's minimum, and a
  retailer's Merchant Center feed can be attached.
- Google Ads video uploads: `google_ads_upload_media` takes MP4, MOV, and
  WebM Files up to 1 GB and uploads them through Google Ads to an unlisted
  YouTube channel Google manages for the account, so Performance Max asset
  groups can use video without a YouTube connection. Each video has an
  editable title and description on the card. A video Google is still
  processing after two minutes can be finished in a later call.
- GPT-6.2 Astra as an OpenAI Max model, and GPT-6.2 Sol and Gemini 4 Neon
  as Powerful models, each with token pricing for usage estimates. GPT
  Image 2.6 joins the image catalogue and is the default OpenAI image
  model.
- Gemini 4 Hydrogen as a Google Standard model. Progress reviews and
  classifiers on the Gemini API use `gemini-decision-1` through the Gemini
  Decisions API; on Vertex they keep structured output.
- Claude Fable 5.2 as the Anthropic Max model, with standard token pricing
  effective from 9 November 2026 and support for adaptive thinking and
  structured output through the Claude API and configured Vertex projects.
  Pydantic AI 2.67 supplies Fable's profile and Gemini 4 Carbon's supported
  thinking levels, reducing the local model overrides.
- Google Ads keyword research: `google_ads_research_keywords` finds keyword
  ideas from words, a page, or a whole site with Keyword Planner, or gets
  metrics for exact keywords. Each row has average monthly searches, a
  12-month trend, competition, and the top-of-page bid range in the account
  currency, and can show which existing ad group Google would put it in. The
  card has theme tabs and a trend line per row, and **Build Ad Group From N
  Selected** asks the agent to prepare the ad group for approval.
- Google Ads sitelinks and callouts with approval: `google_ads_update_assets`
  adds new or existing sitelinks and callouts to up to 100 campaigns and ad
  groups, removes them, and changes a sitelink's or callout's content in one
  approval. The card lists the campaigns and ad groups first, shows where a
  changed asset is used before it changes everywhere, and checks each
  addition with Google first. `google_ads_create_campaign` and
  `google_ads_create_ad_groups` take sitelinks and callouts too, created
  once and linked wherever they're listed.
- Google Ads structured snippets, calls, prices, and images on
  `google_ads_update_assets`: add or edit structured snippets, phone
  numbers, and price lists on campaigns and ad groups, and link uploaded
  images beside ads or as a campaign's business logo, in the same approval
  as sitelinks and callouts. The card edits each price list's items in
  place, refuses a price in another currency, and checks that each image
  fits where it shows.
- Google Ads media uploads: `google_ads_upload_media` uploads up to 20
  workspace JPEG, PNG, or GIF images and links up to 20 YouTube videos to
  the selected account as assets. The card previews each image, shows which
  ad shapes it fits, and refuses a File that changed after the card was
  shown.
- Google Ads conversion settings with approval: `google_ads_update_conversions`
  changes a conversion action's status, primary or secondary use, default
  value, counting, and click-through and view-through windows, and which
  account goals bidding uses. The card shows each action's last 30 days of
  conversions and warns when bidding will optimise for different
  conversions.
- Google Ads billing on the accounts read: `google_ads_get_accounts` returns
  who pays for each account, the spending limit in force with the amount
  left, queued limits, and changes waiting for Google's review. The card
  flags accounts whose limit is reached or running low under a **Needs
  Attention** tab.

- Google Ads keyword additions per ad group: `google_ads_create_keywords` takes
  each ad group with its own keywords, up to 1,000 across 50 ad groups, adds
  them paused by default, checks each with Google first, and refuses a keyword
  the ad group already has. The card lists the ad groups first, then the open
  ad group's keywords, and Add Keywords adds more to any ad group.
- Google Ads status changes with approval: `google_ads_update_status` turns up
  to 500 campaigns, ad groups, ads, keywords, and asset groups on or off in one
  approval, checks each with Google first, refuses anything changed since the
  card was shown, and reads each one back.
- Google Ads campaign settings with approval: `google_ads_update_campaigns`
  renames up to 50 campaigns, sets or removes their start and end dates,
  changes URL options, and turns Search Partners and Display expansion on or
  off in one approval. The card refuses dates and networks Google won't take,
  and each result reads the setting back.
- Google Ads bidding changes with approval: `google_ads_update_campaigns` also
  moves campaigns between Manual CPC, Maximise Clicks, Maximise Conversions,
  Maximise Conversion Value, Target Impression Share, and portfolio strategies,
  or changes only a target. The card shows recent conversions and ad groups
  with their own bids, counts campaigns that restart learning, and refuses
  targets the strategy doesn't take.
- Google Ads ad group settings with approval: `google_ads_update_ad_groups`
  renames up to 50 ad groups and changes their CPC bid, target CPA, target
  ROAS, URL options, and ad rotation in one approval. The card refuses a bid
  or target the campaign's bidding doesn't use, and a change whose campaign
  changed its bidding since the card was shown.
- Google Ads ad edits with approval: `google_ads_update_ads` replaces, adds,
  removes, and pins headlines and descriptions, and changes display paths and
  final URLs, on up to 50 responsive search ads in one approval. The card
  shows each ad now and after the edit, edits one shared change once for
  every ad, and refuses an edit that would leave too few headlines or
  descriptions. Each result shows the ad back in Google's review.
- Google Ads negative keywords in one approval:
  `google_ads_update_negative_keywords` adds and removes up to 1,000 negative
  keywords across campaigns, ad groups, and negative keyword lists, starts new
  lists, and changes which campaigns use a list. The card refuses a negative
  that would block a keyword the account bids on, and can add keywords and
  targets the agent didn't propose.
- Google Ads search terms in one approval: `google_ads_optimise_search_terms`
  turns up to 1,000 search terms into negative keywords or new keywords. The
  card shows each term's clicks, cost, and conversions as Google reports them
  for the date range, and each action, match type, and target can be changed
  before approving.
- Google Ads budgets in one approval: `google_ads_update_budgets` changes up
  to 100 daily budgets, by campaign or shared budget, and moves campaigns onto
  shared budgets. The card shows each budget's spend this month from Google,
  lists every campaign a shared budget funds, sends decreases before
  increases, and refuses a change when a campaign joined or left the budget
  after the card was shown.
- Google Ads removal in one approval: `google_ads_remove_objects` permanently
  removes up to 500 campaigns, ad groups, ads, keywords, asset groups, unused
  budgets and bid strategies, labels, and negative keyword lists. The card
  counts the ads and keywords each removal takes with it, and refuses a
  budget or bid strategy a campaign still uses.
- Google Ads keyword changes in one approval: `google_ads_update_keywords`
  changes the max CPC, URLs, and match type of up to 500 keywords. A new match
  type pauses the keyword and adds the same text with the new match type in
  one all-or-nothing request, instead of two approvals. The card refuses a
  bid the campaign's strategy ignores and a match type the ad group already
  has.
- Google Ads ad creation: `google_ads_create_ads` creates up to 50 responsive
  search ads across existing ad groups in one all-or-nothing request, with a
  search result preview and character counts on the card.
- Google Ads ad group creation: `google_ads_create_ad_groups` creates up to 20
  ad groups in a Search campaign with their keywords, negative keywords, and
  ads in one all-or-nothing request. Keywords can be pasted, and the card
  refuses bids the campaign's bidding doesn't use.
- Google Ads Search campaign creation: `google_ads_create_campaign` builds a
  complete Search campaign, with its budget, bidding, networks, locations,
  dates, negative keywords, and up to 20 ad groups with keywords and ads, in
  one all-or-nothing request. The card shows about a month's spend, and the
  create cards can add ad groups.
- Google Ads create cards check edits with Google before approval. **Check
  Changes** shows Google's answer on the card, with no agent turn, and approval
  of an unchecked edit is refused.
- Google Ads targeting: `google_ads_search_targeting` finds locations and
  languages by name, and `google_ads_update_targeting` adds, removes, and
  excludes locations, distances around a point, and languages across up to 20
  campaigns in one approval, with bid adjustments. It refuses to leave a campaign
  with no location. Search campaigns can't add languages, because Google doesn't
  support it. It also sets device bid adjustments and exclusions and a
  campaign's whole weekly ad schedule, which changes whole or not at all.
- Google Ads audiences and demographics: `google_ads_search_targeting` finds the
  account's lists and Google's in-market, affinity, custom, and combined
  audiences by name, and `google_ads_update_targeting` adds and removes
  audiences with bid adjustments, sets Observation or Targeting, and excludes or
  adjusts ages, genders, parental status, and household income, on campaigns or
  ad groups, in one approval. Audience mode keeps every other targeting
  restriction as it is.
- `cut_video_clips` can zoom in on every other jump cut that removing pauses
  makes, which hides the jump, and push in slowly across a segment, up to
  150%. Zooms stay inside the framed picture and follow the face when framing
  is automatic. The clip card shows each zoom and **Punch-In Zooms**.
- `cut_video_clips` can play a segment faster or in slow motion, from 0.5x
  to 2x with voices at their natural pitch, and hold a segment's last frame
  for up to 3 seconds. Captions, text overlays, and transitions follow the new
  timing. The clip card shows each speed change and freeze frame.
- `cut_video_clips` can mix a track the person provided under every clip, or
  one clip, quietly by default and lowered by about 12 dB while someone
  talks. Workspace Files now accept MP3, M4A, and WAV audio, bounded by
  `MAX_FILE_SIZE_AUDIO`, which the renderer probes like video. Chat takes
  audio attachments where it takes video, and the Files page plays them. The
  clip card shows **Music Under Speech** and a note that the person is
  responsible for the music's rights.
- Clips from `cut_video_clips` are levelled to -14 LUFS, the loudness Reels,
  Shorts, and TikTok play at, unless `audio.normalize` is off. With
  `audio.enhance_voice`, the agent can also reduce background noise and make
  voices clearer. The clip card shows **Sound Levelled** and **Voice Cleaned
  Up** when they apply.
- Agents can forecast a time series with `forecast_series`, which runs
  Mistral's Timestral 123M on CPU in the isolated data science service
  (`apps/data-science`). It returns each period's median and likely range, a
  backtest from several points near the end of the history, and UK, EU, US, or
  AU public holidays as built-in covariates, and works from `run_code`. Each
  forecast carries a reliability rating with plain warnings: when it tests no
  better than a simple average, when counts are too small to predict well, and
  when the history is too short to show seasonal patterns. It leaves out
  covariates that make its test less accurate. It is hidden unless
  `DATA_SCIENCE_URL` is set; the deploy sets it on GCP. Conversations show
  each forecast as a card with the history, the forecast and its likely
  range, holiday markers, and covariate strips, with a switch to compare the
  forecast without covariates. A built-in Forecasting skill guides agents
  through gathering history, adding holidays and planned events, and
  explaining the range and accuracy.
- Charts from `build_chart` and forecast cards download as SVG as well as PNG.
- An isolated media renderer (`apps/media-renderer`) runs ffmpeg for video probe,
  scene detection, cuts, audio extraction, and still frames. Each command
  runs under a seccomp filter with no network sockets and bounded memory,
  CPU, output, and time; the renderer refuses to start if that isolation
  fails. On GCP it is a private Cloud Run service that scales to zero.
- Uploaded and saved videos are measured by the media renderer. Each video
  File shows as processing until its duration, dimensions, frame rate, and
  audio are recorded, and `list_files`, `read_file`, and chat attachment
  notes describe them to the agent. A video that can't be read, has no
  video stream, or runs longer than `VIDEO_MAX_SOURCE_DURATION_SECONDS`
  (default 4 hours) fails processing with a plain reason.
- Gemini reads workspace video without the 18 MiB inline limit. On Vertex
  with GCS storage it reads the File by `gs://` URI, after bootstrap grants
  the Vertex AI service agent read access to workspace buckets only. With a
  `GOOGLE_API_KEY`, larger videos are uploaded once per revision to the
  Gemini Files API (up to 2 GB), reused until they expire, audited, and
  deleted when the File is purged. `generate_image_from_video` uses this
  path and gives up after 10 minutes instead of running until the run's own
  limit.
- `transcribe_video` transcribes the speech in a workspace video with word
  timings and saves it as an SRT File in the video's folder. Each video
  revision is transcribed once, by Chirp 3 on Vertex deployments,
  `whisper-1` with an OpenAI key, or otherwise Google's default Standard model, and the
  transcript is kept for later video tools. Long videos are split at
  silences. On GCP, bootstrap enables the Speech-to-Text API when
  `GOOGLE_VERTEX_AI=true`.
- `find_video_moments` finds the best moments in a workspace video for a
  brief, such as five 30 to 60 second clips about pricing, with start and end
  snapped to whole sentences and shot changes. Long videos are watched in
  overlapping 40 minute windows. `ask_video` answers a question about a video,
  or part of one, with timestamps. Both use Google's default Standard model
  (`VIDEO_UNDERSTANDING_MODEL`). With them available, chat and **Add to chat**
  in Files accept video, and the Files detail view shows a video's duration
  and dimensions.
- `cut_video_clips` cuts up to five clips from workspace videos and saves each
  as a new video File, up to about 35 minutes long. A clip joins ranges or
  whole videos in order, from one video or several, with cuts snapped to
  whole sentences and shot changes, in the original shape or 9:16, 1:1, 4:5,
  or 16:9, at the source frame rate. When the shape changes, the default
  `auto` framing follows the largest face and moves only at shot changes;
  `center` and `fit` (the whole frame over a blur) are the alternatives. One
  failed clip doesn't stop the others. The moments card gains **Cut N
  Clips**, which asks the agent to cut the chosen moments.
- `cut_video_clips` burns in captions from the transcript, in a `bold`,
  `clean`, or word-by-word `highlight` preset, and every part of the style can
  be changed: 16 bundled fonts, size, colours, outline, shadow, box, capitals,
  words per caption, lines, and position. Captions keep clear of Reels,
  Shorts, and TikTok buttons by default. `remove_silences` cuts pauses
  between words, and captions follow the shortened clip.
- `cut_video_clips` joins segments with any of ffmpeg's 58 `xfade`
  transitions, such as a crossfade, a dip to black, slides, and wipes, with
  an audio crossfade, set for every clip, one clip, or one join. Clips can
  fade in from black and out to black. Hard cuts stay the default.
- `cut_video_clips` burns up to five text overlays into each clip, such as a
  hook, a title card, or a call to action, styled like captions, with a
  `title` preset, alignment, and fades. An overlay shows for the whole clip,
  for times on the clip, or for times in one segment's video.
- Clips and transcripts of a video save in a folder named after that video,
  and clips cut from a clip join the original's folder. `cut_video_clips`
  takes an optional `folder` name instead.
- Conversations play video. A tool result that saves a video shows a player
  with its duration, dimensions, and File details; clip results show a grid
  with each clip's transitions, fades, and overlays, and link the folder. A
  sent video shows the same card. Long tool calls report their current stage
  with a `tool.progress` stream event, shown on the running tool row. Chat
  attachments show their upload percentage, then "Preparing video" until the
  video is measured.
- The usage ledger accepts video understanding, generation, and
  transcription usage. **AI Usage** prices transcription per audio minute
  (Gemini by tokens) and Veo 3.1 output per second by resolution, and shows
  unpriced video output as **Incomplete video outputs**.
- Claude Haiku 5.5 is available directly and through Google Cloud. It is the
  Anthropic **Light** default and the default Claude model for native web
  search, web fetch, and classification, priced from $0.10 input and $0.50
  output per million tokens.
- Agents read PowerPoint, Excel, and Word files with dedicated tools that
  return slides, cells, formulas, paragraphs, tables, charts, comments, and
  embedded images, in pages. `read_table` returns rows from workbook sheets,
  CSV files, and saved tool results, so Code Mode scripts can total every row
  of a large report, and `header_row` reads a table that starts below a
  title. Office, CSV, and JSON files are parsed in the bounded document
  worker.
- Agents edit and create PowerPoint, Excel, and Word files with
  `edit_presentation`, `edit_workbook`, `edit_word_document`,
  `create_presentation`, `create_workbook`, and `create_word_document`. Edits
  save a new File revision only when every operation succeeds and the File
  hasn't changed since it was read, and they read back what they changed.
  New files start from a workspace template or a neutral default. Workbook
  edits insert and delete rows and columns, with formulas, names, tables,
  formatting rules, and charts following the cells, and keep column, bar,
  line, pie, and area charts and PNG and JPEG pictures; a chart or picture
  the save would change fails the edit. Edits keep the custom XML that
  SharePoint adds to a workbook. Workbooks with other charts, shapes, or other
  content an edit would remove, or with more than 1,500,000 cells, can't be
  edited.
- An Office Documents skill teaches every agent to edit a person's file
  rather than recreate it, write formulas for derived values, check every
  figure it reports, and describe what changed. Saved reports, attachments,
  and SharePoint copies now point agents at the document tools and
  `read_table`.
- Conversation rows for the document tools show what was read, what each edit
  changed and its new version, warnings to check, and a plain summary of the
  changes in approvals, including inside Code Mode scripts.
- Meta Ads workspace connections with System User access tokens, bounded ad
  account discovery, permission-based writability, optional app-secret proof,
  and setup guidance.
- Meta Ads Insights reports with typed metrics and actions, bounded background
  fallback, account-specific throttle handling, Code Mode, and retained-result
  previews.
- Meta Ads account overview, filtered campaign, ad set and ad listings with
  budgets in account currency, and custom conversion discovery. Insights
  returns conversion names alongside unchanged metrics and IDs, including
  Code Mode and retained results.
- Meta Ads change history for up to 31 days per request, with object filters,
  bounded before and after values, and retained-result previews.
- Meta Ads status and budget changes with approval: turn campaigns, ad sets,
  and ads on or off, and change campaign and ad set budget amounts, with
  read-back evidence.
- Meta Ads asset listing: the Pages, Instagram accounts, images, videos,
  recent posts, pixels, apps, and custom and lookalike audiences each ad
  account can advertise with, as references the creation tools can use, and
  Meta's suggested EU advertiser names for the operator to confirm. Post
  text reaches the agent as untrusted content.
- Meta Ads media upload: up to 20 workspace images or videos per approval,
  pinned to the reviewed File versions, with chunked video upload, lost
  replies settled by finding the upload rather than resending it, and a
  wait for video processing.
- Meta Ads ad creation: up to 50 image, video, and carousel ads across up to
  10 existing ad sets in one approval, with optional 9:16 versions for
  Stories and Reels, workspace images uploaded with the ads, and each ad
  created paused or active. Every Meta advanced setting and AI enhancement
  is sent off unless the operator turns it on. Meta checks every ad before any is created, and
  each result reports Meta's review, any change Meta turned on anyway, and
  a preview link. The approval card lists the ads and opens one at a
  time, with a preview for Feed and for Stories and Reels beside its text,
  checks shown under the field they're about, and inline editing of text,
  links, buttons, status, and carousel card order. Option pickers now show
  provider values such as `LEARN_MORE` as "Learn More". Ad listings include Meta's
  review reasons.
- Meta Ads ads from existing posts: ad creation can run a published
  Facebook or Instagram post unchanged in existing ad sets. The card shows
  the post as Meta returns it and refuses an Instagram post Meta won't
  boost. The setup asks for `instagram_basic`.
- Meta Ads ad copies: copy up to 50 existing ads into other ad sets of the
  same account in one approval, each paused or active and optionally
  renamed. A lost reply is settled by finding the copy by name, never by
  copying again.
- Meta Ads targeting: `meta_ads_search_targeting` finds places, interests,
  behaviours, demographics, and languages by name, and
  `meta_ads_estimate_audience` returns Meta's estimated audience for a
  targeting draft.
- Meta Ads campaign and ad set creation with approval:
  `meta_ads_create_campaign` and `meta_ads_create_ad_set` create one paused
  campaign or ad set from a plain objective or goal, with budget, bidding,
  schedule, special ad categories, targeting, placements, and EU payer and
  beneficiary names. Rules Meta would refuse are checked before approval,
  Meta checks each object in a dry run. A lost reply is reported as not
  confirmed, naming any same-name object Meta lists so you can check it; it's
  never sent again.
- Meta Ads one-approval launches: `meta_ads_launch_campaign` builds a new
  campaign, up to 10 ad sets, and up to 50 ads in one approval. Everything is
  created paused and checked by Meta first, and turning it on is a separate
  approval. The result shows what Meta built, which switches it shows on or
  off, and any budget, bid, goal or automatic change Meta shows differently
  from the approval, so the step tools can finish a partial build. Turning on
  is refused when a budget, bid, spending limit, or the ad sets and ads it
  would start changed since you reviewed it. A launch doesn't start while the ad account has used 75% or
  more of Meta's hourly request allowance. The card lists every problem on
  top, shows the ad sets in a table that filters the ads below, and opens ad
  set and ad settings in a window over the list. Its result leads with what
  was built and what wasn't, and offers to refresh, fix the failed ads, or
  review turning it on only when that's safe.
- Meta Ads campaign edits: `meta_ads_update_campaigns` renames up to 50
  campaigns, sets or removes their spending limits, moves them between
  highest volume, bid cap, and cost per result goal with a bid for every ad
  set, and turns off ad set budget sharing, in one approval. The card shows
  each new setting with its value now and the campaign's spend so far, Meta
  checks every change first, and each result shows the values and bids Meta
  reads back.
- Meta Ads ad set edits: `meta_ads_update_ad_sets` changes the name, start
  and end dates, bid strategy, bid or cost goal, minimum return on ad spend,
  spend limits, EU payer and beneficiary, goal, conversion event or custom
  conversion, Page, app, attribution setting, frequency cap, and ad
  scheduling of up to 50 ad sets in one approval. Ad scheduling shows the
  week's hours on the card. The card shows each new setting with its value
  now, and notes when a change restarts learning, replaces ad-level bids, or
  changes a lifetime budget's daily pace. Meta checks every change first, an
  ad set that changed after approval isn't sent, and each result shows the
  values Meta reads back.
  Ad set creation now accepts daily spend limits only under a campaign daily
  budget.
- Meta Ads ad edits: `meta_ads_update_ads` renames up to 50 ads, and sets or
  removes their own start and end times in sales and app promotion
  campaigns, in one approval. Times stay inside the ad set's schedule. Meta
  checks every change first, an ad that changed after approval isn't sent,
  and each result shows the values Meta reads back.
- Meta Ads targeting edits: `meta_ads_update_targeting` changes who up to 20
  ad sets reach in one approval, as additions and removals of locations,
  excluded locations, audiences, and detailed targeting, and new ages,
  genders, languages, or Advantage+ audience. The card shows each ad set's
  targeting in the same rows as the Create Ad Set card, with Meta's
  estimated audience before and after. The operator can add, exclude, or
  remove any place or audience through search, and drop or edit every other
  proposed change. Settings Praxis doesn't model, such as pin
  locations, stay as they are, and a change that would touch them is
  refused. An ad set that newly reaches the EU needs its payer and
  beneficiary. Meta checks every change first, an ad set whose targeting
  changed after approval isn't sent, and each result shows the targeting
  Meta reads back. The same tool changes placements, as automatic, chosen
  positions and devices, or platforms and positions to remove, such as
  dropping Audience Network, and sets the Facebook and Audience Network
  inventory filters. A filter looser than the ad account's is refused. The
  card shows where each ad set's ads show before and after, and the
  operator can change the proposed placements with the Create Ad Set
  controls.
- Meta Ads budget increases: `meta_ads_schedule_budget_increases` raises a
  campaign or ad set daily budget during up to 10 high-demand periods, such
  as a Black Friday weekend, in one approval. Each increase is an amount or
  a percentage of today's daily budget. The card shows the periods already
  scheduled and the highest daily budget, and every period's times and
  increase can be edited. Meta's period rules are checked before approval,
  and each result shows the periods Meta reads back.
- Meta Ads library images and video thumbnails show on the ad creation card.
  The API reads them from Meta's hosts and returns a re-encoded JPEG through
  the conversation preview route, so the browser never loads Meta's image
  hosts.
- Approval editors for nested tool arguments: a `structured` field is edited
  only by its provider's own approval card, and the server checks the whole
  edit against the tool's input model.
- Muse Ember 1.1, Meta's lowest-cost model, as a **Light** option through
  Google Cloud. It is in Preview there and served from `global` only. To
  offer it, enable it in Model Garden and add `meta:muse-ember-1.1` to
  `VERTEX_PARTNER_MODELS`. A run against a real Google Cloud project is
  pending.
- Nano Banana 3 as the default image model, at the same price as Nano Banana
  2.1 for a 1K image. Agents can now choose a size up to 8K, make a
  transparent background, and keep an edit inside a mask. Three new tools
  enlarge an image (`upscale_image`), split one into layers
  (`split_image_layers`), and cut named objects out of one
  (`cut_out_objects`). Layers show as a stacked preview where you can show or
  hide each one. `DEFAULT_IMAGE_GENERATION_MODEL` now defaults to
  `nano-banana-3`; set it to `nano-banana-2.1` to keep the previous model. A
  call against a real Google project is pending.
- Editable vector images: `generate_vector_image` makes an SVG with named
  layers and live text, plus a PNG preview. Praxis removes scripts, links, and
  outside references from every SVG before storing it, and refuses one over
  2 MB. Uploading an SVG is pending, and an SVG from an email attachment or
  SharePoint can't be viewed or saved.
- Depth, surface, and object maps of an image with `create_image_map`.
- Agents have an Image Creation & Editing guide that covers which image tool
  and model to use, writing the prompt, and checking the result.

### Changed

- `RATE_LIMIT_ENABLED=false` is rejected outside local environments. It used
  to be rejected only when artifact sharing was on. The limiter also counts
  the daily limits for widget and Artifact reads, changes, and model calls.
- The active context picker handles long lists. With more than eight options
  it adds a search box, lists accounts under their integration, keeps what you
  have selected at the top, and shortens each long integration to five rows
  with **Show All**.
- `meta_ads_run_insights` returns the whole report when `limit` is left out,
  up to `META_ADS_INSIGHTS_MAX_ROWS`, which now defaults to 50,000. It used
  to return 100 rows by default and at most 1,000.
- `MEDIA_RENDERER_LOCAL_STORAGE_URL` is now `ISOLATED_SERVICE_LOCAL_STORAGE_URL`,
  because the compute service uses it too. It applies to local development
  only, and the default is unchanged.
- Gemini Decision 2 replaces Gemini Decision 1 for progress reviews and
  classifiers, at the same price. It now runs on Vertex too, where Google
  offers it in Preview without a data residency commitment. Saved classifiers
  move automatically. Replace `NATIVE_CLASSIFIER_MODEL=gemini-decision-1` if you
  set it.
- `VIDEO_UNDERSTANDING_MODEL` is blank by default and follows the default
  Google Standard model. An explicit value still applies.
- A PDF with any page that has no text layer, such as a scanned or blank
  page, now reports that it needs OCR instead of converting its other pages.
  The document converter changed this in the release that fixes its zip
  vulnerabilities.
- Google Drive's sign-in now also asks to edit Docs, Sheets, and Slides, ready
  for the editing tools. Add the three scopes to the OAuth project, then choose
  **Reconnect** on each Drive connection. Until then it works as before.
- Google Drive and Google Sheets keep working when Google adds to its tools.
  Praxis now stops a tool only when Google's change would break the request.
- Disconnecting a Google account from one product leaves your other Google
  connections working. The saved sign-in is deleted and nothing is sent to
  Google, because Google ends a grant for every product at once. The
  **Disconnect** dialog links to your Google account's connections page,
  where you can remove the grant completely.
- The Meta Ads ad creation card is easier to check and edit. The ad's preview
  stays on screen beside its text and follows each edit, and the buttons to
  change its picture sit under it. With several ads, the card lists what they
  share once, then every ad in a table you can search, each opening in its own
  window. The second Status and the extra button field are gone. Campaign
  launches and ad edits use the same editor.
- Emails on approval cards now edit like they do in Outlook or Gmail. You type
  into the email as it will be sent, with a toolbar for text style, bold,
  italic, underline, colour, lists, links, and tables, in place of the
  **Edit HTML** box. Anything you don't change is sent exactly as the agent
  wrote it, and a card you don't touch sends the agent's email unchanged.
  This covers Gmail, Outlook, and iCloud Mail sends, replies, and drafts, and
  the mail merge message.
- Skill instructions, agent instructions, Markdown Artifacts, and Markdown
  fields on approval cards, such as a Notion page or a memory, now edit like a
  document instead of a box of Markdown. The toolbar covers text style, bold,
  italic, lists, links, and tables, and add-row and add-column controls show on
  the table you're in. Prompt tags such as `<instructions>` stay exactly as you
  wrote them, shown as source text. Nothing counts as changed until you edit
  it, so an untouched skill has nothing to save and an untouched card approves
  the agent's exact text.
- On a mail merge card, placeholders in the message such as
  `{{first_name|there}}` show as labelled chips you can't edit by accident,
  and a placeholder with no matching column shows as a warning. **Insert
  Placeholder** adds one for any recipient column at the cursor, in the
  message or the subject.

- Agents save and change email drafts in Outlook and iCloud Mail without
  asking first, because a draft sends nothing. Sending a draft still needs
  your approval. To be asked each time, set the tool to
  approval in the agent's tool settings.

- A run paused for approval no longer stores a copy of the conversation
  history in `agent_runs.metadata_json`. It stores the range of
  `conversation_messages` rows it resumes from and a SHA-256 digest of
  them, and rebuilds the history when it resumes. A resume is refused if
  those rows changed after the pause. A run paused before this change can no
  longer be resumed.
- Gmail search and read results use the same shape as Outlook and iCloud
  Mail: sender and recipients as names and addresses, the received time in
  ISO 8601, an unread flag, and, when reading, Cc and the attachment list.
  The Gmail card shows the unread badge and attachments.
  `gmail_read_message` takes `message` instead of `message_id`.
- Scripts in Code Mode can call `gmail_read_message`, `gmail_send_message`,
  and `icloud_mail_read_message`, as they can the Outlook tools. Sends still
  wait for approval.
- A Gmail, Outlook, Teams, or SharePoint connection with no usable token
  reports that it needs reconnecting, instead of asking the agent to retry.
- iCloud Mail returns message bodies up to 50,000 characters, as Gmail and
  Outlook do.
- Gemini 4 Neon replaces Argon as Google's Powerful model. The migration
  updates saved agents, workspace defaults and classifiers that use Argon.
- Disconnecting a pasted-key connection deletes the key from the secrets
  provider, replacing a key removes its earlier version, and deleting a
  workspace disconnects its connections first. A key that another live
  connection uses, or one outside the workspace's own namespace, stays.
- The workspace audit log reads as a list of what happened. Each row shows
  the time, who acted, what they did, the app, and the outcome, with agents'
  tool calls shown under the agent and the person it worked for. Search by
  person, agent, app, or tool, filter by who, app, or date range, and turn on
  **Needs Attention** to see only what failed, was declined, or couldn't be
  confirmed. The default view covers the last seven days and leaves out
  successful background upkeep, such as connection refreshes. Other automatic
  events, such as an outside read of a shared artifact or a mail merge send,
  always show.
- Scripts handle larger reports. One `run_code` script makes up to 100 tool
  calls (was 25) and passes values of up to 12 MiB (was 8 MiB). Inside a
  script, one `read_table` call returns every row that fits, so most saved
  reports are read whole instead of in pages of 1,000 rows. The conversation
  keeps the leading rows of such a read, and a script whose results outgrow
  the conversation keeps a summary of the later ones.
- New presentations without a workspace template start from a Praxis Agents
  deck instead of a neutral placeholder.
- **Stop** reaches a run in any API or worker process within about a second,
  including a scheduled run, instead of at the run's next heartbeat (up to
  30 seconds of extra model use). Each API and worker process holds one more
  database connection for this, so the GCP example now sets
  `DB_POOL_MAX_OVERFLOW=2` and `AGENT_RUN_MAX_CONCURRENT_TURNS=2` to stay
  within the 22 connections `db-f1-micro` allows. Raise the Cloud SQL tier
  to run more turns at once.
- When you change something on an approval card, the agent carries on from
  what you chose instead of treating your change as a mistake to undo. With
  the result, the agent reads which fields you changed and how many rows you
  edited or cancelled, never the values you typed. This works for every
  tool with editable approval fields, including a call inside a script.
- Boxed, pill-style tabs are gone. List filters on Knowledge Base, Files,
  Artifacts, Conversations, Home, and AI Usage are one quiet menu that names
  the current choice, such as **Showing All**. Previews open with a single
  **Edit**, **Preview**, or **Show Source** button. The Google Ads location
  pickers show search first, with **Paste a List** and **Distance Around a
  Place** as links under it. Underlined page tabs are unchanged.
- **AI Usage** estimates price each request by its prompt size and serving
  region. A request over a model's long-context threshold (100,000 input
  tokens for Claude Haiku 5.5, 272,000 for GPT-5.4 to GPT-6.2 apart from
  the mini and nano models, 200,000 for Gemini 3.1 Pro and Grok 4.20) uses that model's long-context rates, and
  usage on a Vertex location other than `global` or an OpenAI data
  residency host adds the provider's 10%. Agent runs and text model helpers
  record `details.context_tier` and `details.region` on their usage rows;
  image, transcription, and embedding rows record the region. Usage
  recorded before this change keeps its standard estimate. Grok 4.20 cache
  reads are priced at $0.20 per million tokens (was the $1.25 input rate).
- **Model Pricing** on **AI Usage** is a searchable, sortable table with
  each model's display name, tabs for the models the deployment offers, all
  models, and each provider, and CSV export.
- The GCP deploy passes `OPENAI_BASE_URL` to the API and worker. Set it to
  a regional host such as `https://eu.api.openai.com/v1` for OpenAI data
  residency; the default is `https://api.openai.com/v1`.
- Editors can create, list, and revoke artifact share links. These needed
  an admin or owner before.
- Long conversations are trimmed by size as well as by turn count. Before
  each model request the runtime estimates the history's tokens and drops
  the oldest turns once they pass `AGENT_HISTORY_CONTEXT_FRACTION` of the
  model's context window, now 0.75 by default (was 0.6). If a provider
  still rejects a request as too long, the run retries with a shorter
  history instead of failing.
- An `edit_video` edit whose File changed while the provider worked is
  saved as a new File, where it used to be lost after it was paid for.
- New clips from `generate_video` and `cut_video_clips` appear in Files as
  soon as the reply finishes, without a refresh.
- The helper-model page reader is renamed to `ask_url(url, question,
  provider, model)`. It answers a question about one page and returns
  `answer` in place of `content`; `model_provider` is renamed to `provider`.
  `fetch_url` is the HTTP tool described under Added, so an agent that had
  `fetch_url` selected keeps a page reader. Select `ask_url` for agents that
  need the helper.
- `NATIVE_WEB_FETCH_BLOCKED_DOMAINS` is renamed to
  `WEB_FETCH_BLOCKED_DOMAINS` and applies to every web tool, including
  redirects. The old name is ignored, so rename it in your environment.
- `KB_URL_FETCH_TIMEOUT_SECONDS` bounds a whole Knowledge Base URL fetch,
  including redirects, where it used to bound each step. URL sources are
  requested as `Praxis-Agents-Fetch/1.0`.
- Every memory is the same kind. The `core` kind, its always-visible list,
  and its approval step are gone, so `save_memory`, `update_memory`, and
  `forget_memory` run without approval unless an agent or workspace policy
  asks for it. The memory tools and `GET /memories` no longer take or return
  `kind`, and `GET /memories` takes `audience` (`private` or `shared`) in
  place of `scope`. Put anything that must shape every conversation in the
  agent's instructions.
- `MEMORY_NOTE_MAX_CHARS` is now `MEMORY_MAX_CHARS`.
- Production needs credentials for `MEMORY_DREAM_MODEL_PROVIDER` (default
  `openai`), as it does for the other helper models. Set the provider and
  `MEMORY_DREAM_MODEL` to one the deployment already uses if it has no
  OpenAI key.
- Code Mode scripts and BigQuery queries get five minutes by default:
  `AGENT_CODE_MODE_TIMEOUT_SECONDS` and `BIGQUERY_QUERY_TIMEOUT_SECONDS` are
  300, and `AGENT_CODE_MODE_REQUEST_TIMEOUT_SECONDS` is 305.
- `gmail_send_message` always needs approval. An agent or workspace that
  had it set to run automatically now gets an approval card instead, so a
  loop of single sends can't stand in for a mail merge.
- Connecting Gmail also asks for permission to manage drafts. Gmail
  accounts connected earlier keep working as before.
- `gmail_send_message` takes one plain email address per recipient. A value
  with a display name, or with two addresses in it, is rejected before
  approval, so the address checked against the Do Not Email list is the
  address Gmail delivers to.
- The Active Context prompt block names each target's provider and type
  (`provider: Outlook Mail, type: outlook_mailbox`), so an agent can tell a
  Gmail mailbox from an Outlook one by more than its address.
- Google Ads calls API v26 instead of v24, which Google sunsets in May 2027.
  No field the tools send or read changed, and the cards are unchanged.
- Google Ads explains a Google Cloud project that only has Test access: the
  agent says the project can only use test accounts and to apply for Explorer
  access in Cloud Console, instead of Google's raw authorisation error.
- Google Ads Update Negative Keywords and Optimise Search Terms cards list
  their parents first. Update Negative Keywords lists its campaigns, ad
  groups, and lists with the count to add and to remove, and Optimise Search
  Terms lists the ad groups the terms matched in with their cost. A click
  shows only that parent's changes, and Cancel acts on all of them.
- Google Ads Update Budgets and Remove Items cards list their campaigns first.
  A shared budget's row names the campaigns it funds, and shared budgets,
  labels, and lists being removed sit under Not in a Campaign. A click on a
  campaign shows only its changes, and Cancel acts on all of them.
- Google Ads Update Targeting and Update Status cards list their campaigns
  first, each with its change count and Cancel for all of its changes. A
  click on a campaign shows only its changes, and on Update Targeting an edit
  or new location then reaches only that campaign.
- Meta Ads tool cards are redesigned for readability. Approval cards group
  every setting in one-line rows that open one at a time, and the operator
  can edit almost every proposed setting before approving: campaign
  objective, budget type, bidding, and special ad categories; ad set goal,
  assets, targeting (including adding locations and interests by search),
  and placements; each ad's ad sets; budget amounts and which budgets
  change; and each copy's target ad set. Campaigns, ad sets, ads, and copies
  are still created paused by default, and the card can choose Active
  instead. Results sit flat in the tool card, with tables showing a few
  default columns and the rest under Columns, and warnings use a readable
  amber.
- BigQuery queries can read views in an active dataset even when the view
  reads tables in other datasets. The tool checks the tables and views the
  SQL names before any BigQuery request, so naming another dataset's table is
  still refused.
- Integration writes can record provider IDs as audit checkpoints between
  their pending and final records. Meta Ads video uploads record the video ID
  from Meta's `start` reply before sending any bytes, so an upload interrupted
  by a stopped worker appears in run recovery with that ID.
- Local and Azure Files uploads stream to storage instead of buffering in API
  memory.
- Files uploads show a floating panel with the file name, a progress bar,
  bytes sent, and a Cancel button, shared by the upload button and drag and
  drop. The panel confirms when uploads finish and keeps errors until
  dismissed.
- Each deployment lists the Claude and partner models its Google Cloud
  project can use, in `ANTHROPIC_VERTEX_MODELS` and `VERTEX_PARTNER_MODELS`.
  `ANTHROPIC_VERTEX_AI=true` and `VERTEX_PARTNER_MODELS_ENABLED=true` now
  require their list. Models that aren't listed are hidden from the model
  picker and rejected at run time. Add the lists to existing environment
  files before deploying.
- Google image generation, editing, and video-to-image tools use Nano Banana
  2.1, with updated 1K image-output estimates. Vertex image actions use the
  supported global endpoint and reject explicit regional locations.

- Code Mode runs on Monty 1.0. Scripts can read the clock, use random values,
  and import `base64`, `copy`, `functools`, and `time`. Sleeps return at once.
  Scripts paused for approval before the upgrade cannot resume: read-only
  scripts return a failure the agent can redraft, and scripts with completed
  changes need operator recovery. Agent guidance for Code Mode now covers when
  to use a script and the configured limits.
- The Code Mode tool is now `run_code`, the agent's only code tool; it was
  `run_workflow`. There is no alias, so approvals paused on `run_workflow`
  can't resume. The conversation card is titled "Script".
- The Docker quickstart works on Docker Engine on Linux. The migrate, API, and
  worker containers run as the host user, so they can read the private secrets
  file and write local storage. `make quickstart-detached` starts the stack in
  the background, and OpenRouter keys are rejected with a clear message. The
  README covers installing Make and scripted installs that save the key
  without a prompt.
- People can upload videos up to 4 GiB to Files on Google Cloud Storage and
  Amazon S3, set by `MAX_FILE_SIZE_SOURCE_VIDEO`. Azure and local storage keep
  the 100 MB `MAX_FILE_SIZE_VIDEO` limit for uploads. Files accept WebM, and QuickTime files are stored as
  `video/quicktime` instead of `video/mov`.

### Removed

- The generic **Background job failed** notification. It carried a raw
  error and didn't say what had failed. A failure is reported where the work
  shows, such as a File or Knowledge Base document's status, or by a
  notification that names the work, such as **Folder import stopped**.
- `MEMORY_CORE_MAX_PER_SCOPE`, `MEMORY_CORE_MAX_CHARS`,
  `MEMORY_CORE_CHAR_BUDGET`, and `MEMORY_CORE_LINE_MAX_CHARS`, with the core
  memory kind. Remove them from deployment env files.
- Veo 3.1 usage prices and the per-second video pricing they used. Nothing
  calls Veo, and it's no longer a frontier model; Omni is priced by token.
- `gemini-3.1-pro`. The Gemini API no longer serves that ID. A migration
  moves saved agent selections and workspace defaults to `gemini-4-argon`.
- `GOOGLE_ADS_DEVELOPER_TOKEN` and the `developer-token` header. Google retired
  developer tokens on 2026-09-09; access now belongs to the Google Cloud project
  that owns the OAuth client or service account. Remove the setting and its
  secret binding from deployments.
- `google_ads_update_campaign_status`, replaced by `google_ads_update_status`.
- `google_ads_create_keywords`'s `ad_groups` and `keywords` arguments, which added
  every keyword to every ad group, with per-keyword status, bid adjustments,
  and URL options. Each ad group has its own `keywords`, and one `status`
  covers the request.
- `google_ads_update_campaign_budget_amounts`,
  `google_ads_assign_campaign_budgets`, and `google_ads_create_campaign_budget`,
  replaced by `google_ads_update_budgets`.
- `google_ads_update_device_bid_modifiers`, replaced by the `devices` setting
  of `google_ads_update_targeting`.
- `google_ads_remove_keywords`, `google_ads_remove_campaign_budgets`, and
  `google_ads_delete_labels`, replaced by `google_ads_remove_objects`.
- Keyword status and bid adjustments in `google_ads_update_keywords`. Keywords
  are paused and enabled with `google_ads_update_status`.
- The eight Google Ads negative keyword tools (add and remove for lists,
  campaigns, and ad groups, `google_ads_create_negative_keyword_list`, and
  `google_ads_link_negative_keyword_list`), replaced by
  `google_ads_update_negative_keywords`.
- Run Code, which sent workspace files to an Anthropic, OpenAI, or Google
  sandbox, is gone, with its `NATIVE_RUN_CODE_*` settings. Agents work with
  Office files, CSV, and saved results through the document tools, and do
  maths in Code Mode. No workspace file bytes leave the deployment for code
  execution. Earlier Run Code usage stays in the usage ledger.

### Fixed

- An agent that returns to a saved report in a later message now knows when
  the report is incomplete. `list_datasets` and the system prompt say when an
  account failed or a report stopped at its row limit, and `list_datasets`
  returns the failed accounts and totals that came with the report. The list of
  saved tables in the conversation marks an incomplete table.
- A table too large for the conversation's dataset storage is refused with
  that reason when the compute service builds it. It used to fail with "The
  dataset work couldn't be completed."
- A mail merge and a folder import running together no longer take every slot
  the API uses for work a person waits for. Long jobs together leave one free.
- A scheduled Knowledge Base refresh, synced folder check, or nightly
  rediscovery no longer queues its follow-up jobs ahead of work a person waits
  for.
- A conversation with a large attachment no longer fails partway through and
  then refuses to load. Its history now loads without the attachment's
  contents. If the history can't load, the page keeps showing the run's
  status and offers **Reload History**.
- A run that fails for an unknown reason shows a reference you can quote to
  support.
- Replacing a SharePoint file with a Word, Excel, or PowerPoint File no longer
  ends as unconfirmed when SharePoint changes the file as it stores it, and a
  replacement no longer fails with a name conflict.
- Workbooks that SharePoint has added its library properties to can be
  edited.
- SharePoint replacement cards check the File the agent proposed when the
  approval is created, so you can approve without clicking **Review selected
  File**. A different File you pick is checked automatically.
- The first invitation to a workspace now shows its link. The dialog closed
  before you could copy it. Invitations show one link to copy instead of a
  link and a code.
- A Meta Ads background report that Meta never answers for now reports the
  outage instead of asking you to narrow the report.
- Slow Meta Ads reports move to a background report after 30 seconds instead
  of repeating the same request, and a missed progress check no longer loses
  the report. A call can now take up to four minutes.
- Large Meta Ads uploads have up to 10 minutes. When time runs out, you still
  get each File's outcome, and a File that Meta may already have is never sent
  again.
- Google Ads changes that only work together, such as a location added with
  the campaign's EU political answer, are checked together before approval.
  The card could show Google's refusal of one part on its own.
- Sitelink and callout edits and removals on Google Ads can be checked before
  approval again.
- Google Ads location search marks the places that need a campaign's EU
  political answer. It marked none.
- When an agent reaches its step limit after a short reply such as "go ahead",
  the progress check now reads your earlier messages too, so it doesn't stop
  work you asked for.
- **Home** no longer says a conversation is starting while the agent replies in
  another one.
- A Google connection whose sign-in Google refuses now asks you to sign in
  again on the next check. Finding its accounts used to hang until it timed
  out and showed "Limited access". If a Google admin policy or the Google
  setup blocks the connection, it says so, because signing in again won't
  help.
- Meta Ads image and video ads with a vertical version can be edited after
  they're created. Praxis called them uneditable.
- A Meta Ads copy that fails now says why, in Meta's words.
- The agent is no longer told you changed a Page, campaign, or other target
  on an approval card when you didn't.
- If Meta doesn't let an ad account schedule budget increases, the agent now
  says so instead of asking you to approve one.
- The agent no longer proposes a Meta Ads frequency cap change after an ad
  set's start date, which Meta refuses.
- Meta Ads edits made too close together now wait and go through. Meta allows
  about one change to the same campaign, ad set, or ad every 30 seconds.
- Meta Ads targeting search leaves out interests that Meta reports as retired.
  If Meta still refuses one, the message names it and Meta's suggested alternative.
- The agent can see the smallest spending limit Meta accepts for a campaign
  before it proposes one.
- Meta Ads lists campaigns, ad sets, and ads that Meta is still processing
  or that have issues, so a newly created ad no longer looks missing. Pickers
  on approval cards show them too.
- Asking Meta Ads for a status a campaign, ad set, or ad can't have now names
  the status and the ones allowed.
- Meta Ads carousel ads can be created again. Meta refused every carousel
  unless Instagram Stories was its only placement.
- A Meta ad set that targets a country and a place inside it is refused
  before anything is sent, naming both places, instead of failing at Meta.
- A Meta campaign with no start date no longer lists as starting on
  1 January 1970.
- Reading, editing, and converting Office documents no longer fails with a
  time or memory limit message when the API container runs as a user with no
  home directory. A document worker that stops for another reason now says
  so instead of reporting a limit.
- Email previews now show their remote images in production, as decided in
  July; the app's security policy had been blocking them. Previews also grow
  to fit the email instead of scrolling in a fixed box.
- Discovery and table schema jobs no longer fail with `invalid input syntax
  for type uuid` on a pooled database connection. Migration `core_0099`
  rewrites the older tenant policies to read an empty tenant setting as
  unset, so it matches no row.
- Meta Ads lists up to 1,000 Pages and Instagram accounts for an ad account,
  100 at a time, so an agency account's Pages past the first 100 can be
  chosen and launched with.
- Meta Ads refuses a Page or Instagram account the ad account can't use
  before approval, so the agent chooses again instead of showing an approval
  card with no details.
- A working API-key or service-account connection can have its key replaced
  from its actions menu, for example with one that has more permissions,
  without disconnecting it first.
- On an approval card you can fill in an optional setting the agent left
  out, such as an end date, a time zone, or attendees, and clear one it
  proposed. Approving used to fail with "This request can no longer be
  edited" on many of these fields. Tool registration now refuses an editable
  field for an optional input unless it's marked `secondary` or declares
  `options`.
- On Google Cloud Storage, two file uploads arriving together just after an
  API instance starts both succeed. One used to fail with a server error
  because both updated the workspace bucket's settings at once. The settings
  are now updated only when they differ from the secure baseline.
- The API and worker start when a deployment has no image model, video
  model, or web search provider it can call, for example with
  `GOOGLE_VERTEX_LOCATION=eu` and no Runway key. They used to stop at startup
  with "Editable fields for optional input arguments must be secondary or
  declare options". The tools that need the missing provider are hidden.
- A run with a long conversation no longer fails while it saves its final
  messages or pauses for approval. That save has its own 30-second limit
  instead of sharing the three-second limit for stopping a run.
- **Reprocess** on a Knowledge Base upload whose text extraction failed now
  extracts the file again, so you no longer need to delete and re-upload it.
  While extraction is still running, the document waits as **Queued**
  instead of using up its attempts, and when extraction fails the document
  shows why and what to do next, such as uploading a version with
  selectable text.
- One large document no longer takes down every file conversion in the
  worker. Each worker keeps one converter with a 768 MiB limit by default,
  and the GCP deploy refuses converter settings that don't fit in the
  container's memory. Files uploaded in bulk wait for the converter instead
  of failing as busy, and workbook edits now stop at 1,000,000 cells so they
  fit in that limit.
- A reloaded conversation no longer shows notes meant only for the model,
  such as the current time or a loaded skill, as messages.
- Conversations reuse the provider's prompt cache from turn to turn, and
  Claude keeps its earlier reasoning. The current time is now given to the
  minute and added to the conversation when it changes, instead of
  rewriting the system prompt every turn. The note explaining the `<system>`
  tag is sent from the first request, instead of appearing mid-run after a
  skill load or tool retry.
- Stopping an agent while it's writing a reply no longer leaves the reply
  looking unfinished. A slow connection no longer loses the end of a run:
  the live reply may show less text, but tool steps, approvals, and the final
  status still arrive, and if the connection falls too far behind the
  conversation says to refresh instead of stalling.
- When an agent's script fails, the agent now learns which tool calls the
  script already made, including any change that went through, so its next
  attempt doesn't make the same change twice. The failed script's steps also
  stay visible after the conversation reloads.
- A run that stops in the middle of an external write now shows **Actions
  need review** with that write listed as uncertain, even when the write ran
  without asking for approval (an Airtable record, a label, a moved Outlook
  message). Before, the run failed as an ordinary error and the write could
  go unnoticed.
- Linking another sign-in provider to an account returns through the same
  redirect address as sign-in, so each provider needs only one registered
  redirect URI.
- Edited videos keep their resolution: `edit_video` names the source's
  resolution, because Google returned a 1080p clip's edit at 720p. An edit
  on the Gemini API that Google refuses for the deployment's region now says
  so, instead of asking to try again later.
- `google_ads_update_targeting` no longer drops a yes to the EU political
  advertising question. A campaign with no declaration gets it whatever the
  change adds, and a yes for a campaign that has already answered no is
  refused before approval, because the tool never changes a stored answer.
- `google_ads_update_campaigns` refuses, before approval, a request whose
  conversion goal changes come to more than 2,500 edits in one account. It
  used to pass the card and fail after approval.
- Google Ads Upload Media keeps a File's Made With AI mark when the File is
  cancelled and restored on the card. The mark was lost, so the File went to
  Google with no declaration.
- Google Ads video page addresses that contain a comma are kept whole. The
  cards split addresses on commas, which blocked approval.
- The isolation driver's stray process check no longer fails when a process
  exits while it is being read.
- Google Ads accounts paid by card or bank transfer that hold a spending
  limit with no ceiling were reported as on monthly invoicing with an
  active limit. `google_ads_get_accounts` now asks Google whether the
  billing setup is invoiced, and reports these accounts as managed in
  Google Ads.
- Google Ads Performance Max cards show Google's dry-run rejection on the
  asset or change it is about. The answer was shown once for the whole
  request, and on Change Asset Groups against every change.
- `google_ads_update_asset_groups` refuses a group, with nothing sent, when a
  removal that was within Google's minimum at approval would now pass it. It
  no longer counts an asset Google made against the minimum.
- `google_ads_upload_media` takes a video with an emptied description, and
  refuses more than 1 GB of video in one call, which the tool's time limit
  couldn't finish.
- Saved classifiers on `gemini-3.1-pro` move to `gemini-4-argon` with agents
  and workspace defaults.
- Google Ads report errors include Google's reason. Google wraps a streamed
  report's error in a list, which the client didn't read, so the agent only
  saw "check that its fields and filters are valid GAQL".
- Searching for Google Ads sitelinks and callouts by their text no longer
  sends a query Google Ads rejects; each text field is searched on its own.
- Google Ads Create Ads, Create Ad Groups, and Create Campaign cards show a
  Google rejection once when two ads share the same copy, instead of
  repeating it.
- `google_ads_update_targeting` sends a campaign's location removals and adds
  together, so an add Google rejects can't leave the campaign with its old
  locations removed.
- Code Mode approvals that check a large change with the provider first, such
  as 960 negative keywords, reach the approval card and run after approval.
  They used to leave the run stuck until it timed out.
- Line breaks you type in a message show in the conversation, instead of
  joining the lines into one.
- Your own messages with long code lines stay inside the conversation
  column; the code block scrolls sideways instead of the message spilling
  under the sidebar.

### Security

- js-yaml 4.3.3 fixes a browser tab freeze from crafted YAML
  (GHSA-2xrw-5p2q-h55j). The app never parses YAML from the editor, so it
  wasn't exposed. minimatch 11.0.31 fixes three slow-pattern faults in a
  development tool (GHSA-p9q2-3w37-w9wr, GHSA-49wm-jrhm-7jr8,
  GHSA-2mvf-44v5-7m6v).
- parse5 8.1.1 fixes a page crash from crafted text in rendered Markdown
  (GHSA-wp8c-jm64-5g84), and es-toolkit 1.54.0 fixes code injection in a
  template function the app doesn't call (GHSA-mc5p-3gj7-h877).
- The API, compute, and data science images build with uv 0.14.0, which no
  longer trusts a compromised certificate authority (CVE-2026-119327) and
  fixes a fault in unpacking wheels (CVE-2026-114109). Installs were already
  checked against the hashes in the lock files.
- Pillow 13.0.0 has a crash in `ImageMath` division (CVE-2026-137940) with no
  fixed release yet. Nothing here calls `ImageMath`, so the dependency audit
  carries a reviewed exception until 2027-01-22.
- `load_dataset` frames the File's name as untrusted content in a direct call,
  as every other File read does.
- The compute service client refuses a staged file of another workspace as an
  input, and dataset work applies the same workspace check when it runs in the
  API's own worker processes.
- The progress check at an agent's step limit no longer treats an automatic
  summary of the conversation, or content a tool returned, as your own words.
- firecrawl-anydoc 0.2.5 fixes five vulnerabilities in the zip library it
  uses to read Office files (CVE-2026-115905 to CVE-2026-115909). Document
  conversion still never sends files to Firecrawl's hosted OCR.
- CI uses CodeQL Action 4.39.7, which stops tokens passed to the init step
  leaking into later steps, debug artifacts, or the Actions cache
  (GHSA-r4rr-x8p7-qv2x).
- semver 7.8.6 and 6.3.2 fix slow handling of crafted version ranges
  (GHSA-rfgr-cjwv-66j6). Only the lint tools use them.
- Vite 8.3.8 fixes a vulnerability that let anyone who could reach the
  development server run code on it (CVE-2026-140097), which is being
  exploited. Production builds aren't affected, and the server listens only
  on your own machine by default. If you ran it with `--host` on a shared
  network, check that machine.
- FastAPI 0.163.2 fixes slow handling of requests with many parameters, which
  could block other requests (GHSA-f56c-v883-vx8r).
- MDXEditor 4.6.3 and fastmcp-slim 3.4.15 fix a script injection in the
  Markdown editor and several MCP server flaws, including a proxy that
  forwarded the caller's token (GHSA-97m6-p7v2-w9h7). Praxis didn't use the
  affected features.
- pnpm 10.34.10 replaces 10.12.2, which had known flaws in how it handles
  untrusted lock files and packages. Praxis installs only from its own lock
  file. pnpm 10 downloads the pinned version on its own.
- Opening a large Markdown or CSV Artifact no longer holds up other requests
  while the page is built. Markdown over 1 MB opens as source text.
- A Markdown Artifact's table cells keep their text alignment and no other
  inline style.
- Deleting a user revokes their personal connections, such as Gmail,
  Outlook, Notion, and iCloud, and removes the keys and passwords they
  stored. These used to stay in place after the user was deleted.
- iCloud Mail reports an email as failed when Apple refuses the message
  itself after receiving it. It used to report the email as sent and file a
  copy in Sent Messages.
- iCloud Calendar refuses to change or cancel a repeating event unless the
  request names one occurrence, so a whole series can't be moved or deleted
  by mistake.
- On Google Cloud Storage, when two API instances update a workspace
  bucket's settings at once, the one that loses checks the bucket again and
  refuses to use it unless public access prevention, uniform access,
  versioning, and the other baseline settings are in place.
- The web app's development tooling resolves `shadcn` 4.24.1 (was 4.17.0),
  which drops its zod 3 dependency (GHSA-mrhx-c7xc-m3w5). Development only;
  nothing shipped to browsers changes.
- Gmail search results no longer carry the subject, sender, or date in the
  message reference, which reaches the model outside the untrusted-content
  frame. The reference has a fixed label, as Outlook and iCloud Mail do.
- Search Console tools refuse a URL that could be read as belonging to a
  different site than the one it matched, such as a URL with `..` path
  segments or a backslash in its host. The agent is asked to use the plain
  form of the URL instead, so the URL checked against the selected sites is
  always the one sent to Google.
- Pydantic AI 2.71.0 to 2.80.0 (GHSA-hhg5-78fg-8wp7, GHSA-985j-fggj-xw7r,
  GHSA-h696-j8vf-685g, and the earlier GHSA-gm2p-369w-rcgv and
  GHSA-7xcv-6766-v6v5). None was reachable: Praxis keeps message history on
  the server and doesn't use the UI adapters, the harness Code Mode,
  resume-token deferred handlers, ElevenLabs realtime, or online evaluation.
  OpenAI moves from 3.40.0 to 3.66.0 with it.
- The API resolves SQLAlchemy 2.0.59 (was 2.0.51), which fixes
  GHSA-r8f3-r58r-x62g, SQL injection through untrusted identifiers. The
  affected paths need `schema_translate_map`, the SQL Server dialect, or the
  psycopg2 or PyMySQL drivers, none of which the API uses.
- The API and the data science service resolve `httpx2` 2.18.1 (was 2.12.0
  and 2.16.0), which fixes CVE-2026-142230, CVE-2026-142020, CVE-2026-140868,
  and CVE-2026-132651. No application code reads responses line by line,
  opens a WebSocket, or follows redirects through it.
- The API resolves `nh3` 0.3.8 (was 0.3.6), whose bundled sanitiser fixes
  CVE-2026-63430 and CVE-2026-102342. Each needs `math` or `svg` tags or style
  filtering, which the email preview sanitiser doesn't allow.
- The API resolves `fastmcp-slim` 3.4.13 (was 3.4.11), which fixes four
  advisories in MCP clients and servers. The API builds neither.
- The web app's development tooling resolves `zod` 4.6.7, `body-parser`
  2.4.0, `ip-address` 10.7.7, `undici` 7.30.5, and `postcss-selector-parser`
  7.2.1, which fix GHSA-mrhx-c7xc-m3w5, GHSA-27r3-jxmh-p828,
  GHSA-rxp7-6hxx-x8q5, 14 `undici` advisories, and CVE-2026-144684. None of
  the packages is in the production bundle.
- The web app's development tooling resolves `cross-spawn` 7.1.2 (was
  7.0.6), which fixes CVE-2026-137199. The package isn't in the production
  bundle, and the flaw affects Windows only.
- The media renderer builds ffmpeg 9.0.3 (was 9.0.2), which fixes
  CVE-2026-135709, CVE-2026-135712, CVE-2026-135724, CVE-2026-135735, and
  CVE-2026-135739. None was reachable through the renderer's operations.
- `WEB_FETCH_BLOCKED_DOMAINS` also blocks an internationalised domain name.
  The web tools match, resolve, and request such a name in its ASCII
  (`xn--`) form; list it in that form.
- A web fetch drops any cookie a site sets before it follows a redirect, so
  a cookie can't reach a second site at the same address.
- A worksheet with a document type declaration is refused when its cells
  are counted, as the other spreadsheet readers already did. This keeps an
  uploaded `.xlsx` away from a slow path in the XML parser bundled with
  Python (CVE-2026-137992), which has no fixed release yet.
- hono, used only by development tooling, is on 4.13.20
  (CVE-2026-137483 to CVE-2026-137486). No production bundle includes it.
- pytest, used only by the test images of the data science service, the
  media renderer, and the isolation driver, is on 9.1.1, which fixes its
  temporary directory handling (CVE-2025-71176). No production image
  installs it.

- Hono, used only by development tooling, is on 4.13.16, which fixes five
  advisories in its CSRF, validator, router, and CSS helpers
  (CVE-2026-126355 to CVE-2026-126359). No production code loads it.
- `soupsieve` is on 4.1, which fixes two denial of service advisories in CSS
  selector matching (CVE-2026-126190 and CVE-2026-126192). It's a dependency
  of the HTML to Markdown conversion.
- Converting an uploaded, fetched, or attached document to text can no
  longer run the API or jobs worker out of memory. Every conversion runs in
  the document worker, which has no secrets and a memory, CPU, and time
  limit, and Office files pass the zip pre-check first. Files over
  `DOCUMENT_TOOLS_MAX_SOURCE_BYTES` (50 MiB) are no longer converted.
- Markdown from fetched pages, KB documents, emails, and other members can
  no longer set class names. Only the classes code blocks, task lists, and
  footnotes need survive, so content can't style itself as an overlay on
  the Praxis UI.
- Adding a web page to the Knowledge Base can no longer stall the worker.
  Image and empty-link cleanup takes linear time and runs with the
  conversion, off the worker's event loop.
- Deleting or deactivating a user turns off every schedule that runs as
  them. Deleting a user also ends their workspace memberships and sign-in
  records. Background runs, queued schedule runs, and tool calls are refused
  for an inactive or deleted user even if their membership remains.
- Password registration refuses `SUPER_ADMIN_EMAILS` addresses, including
  with an invitation token. A super admin's account is created only by OAuth
  sign-in with a provider-verified email, so a workspace admin can no longer
  invite a listed address and register it themselves.
- The API and media renderer images move from `python:3.12.10-slim`, last
  rebuilt in May 2025, to `python:3.12.16-slim-trixie`. This picks up the
  Python 3.12.11 to 3.12.16 security fixes, including the Expat parser used
  for uploaded documents, and current Debian 13 system libraries.
- The web image moves from the unmaintained nginx 1.27 branch to 1.30.6,
  which fixes the October 2026 nginx advisories.
- Authlib 1.9.4, joserfc 1.8.0, pyasn1 0.6.5, and dnspython 2.9.2 clear the
  production dependency audit. None of the affected code paths is reachable
  from Praxis.
- Pydantic AI 2.50 keeps instructions, exceptions, and output templates out of
  agent spans when trace content is disabled (GHSA-4x9p-g9wm-8q7f). Provider
  SDKs and model pricing data update with it.
- Integration tool contracts now look inside `type` aliases, so account and
  connection fields nested behind one are rejected, and scoped references
  behind one must have a provider resolver.
- Pillow 13 fixes a heap overflow in JPEG decoding and denial-of-service bugs
  in PNG EXIF and GIF comment parsing, all reachable from Meta ad previews.
- certifi 2026.10.23 removes emSign root certificates whose intermediate keys
  were compromised, so outbound provider calls no longer trust them.
- DOMPurify 3.4.17 fixes sanitizer bypasses in the copy Mermaid uses for
  diagrams. FastMCP 3.4.11 fixes skipped component authorization. Logfire 5.3
  brings OpenTelemetry 1.45.1, which bounds `tracestate` parsing.
- Vite 8.3, Vitest 4.1.12, Hono, undici, and fast-uri updates fix development
  server and tooling advisories.

## [0.1.0] - 2026-07-28

### Added

- Password, OAuth, and TOTP authentication; secure sessions; users,
  workspaces, memberships, invitations, and role-based access.
- A Pydantic AI agent runtime with streamed conversations, typed tools,
  approval pause and resume, bounded results, cooperative cancellation,
  single-level delegation, run envelopes, and deterministic behavior
  scenarios.
- Persistent conversation history with file attachments, multimodal image
  input, token-aware trimming, and background summaries.
- Workspace skills with progressive disclosure and supporting documents.
- A knowledge base with manual, URL, and uploaded sources; background
  ingestion; hybrid keyword and semantic retrieval; citations; agent tools;
  and operator management.
- Provenance-tracked agent memories with hybrid retrieval, prompt injection,
  deduplication, version-preserving correction, archive, purge, and operator
  review.
- Agent schedules, leased execution, a generic jobs worker, and visible
  failure and approval states.
- Signed file uploads, immutable revisions, background markdown extraction,
  cloud-storage provider seams, and agent file tools.
- Immutable artifacts with approval-gated agent tools, workspace management,
  append-only edit and restore flows, sandboxed previews, and version-pinned
  anonymous share links.
- Gmail, Google Ads, Google Analytics, and Google Search Console integration
  packages with OAuth; Airtable with API-key connections; and BigQuery, Google
  Ads, and Google Analytics with service-account connections; resource discovery;
  context groups; bounded Search Console performance, sitemap, and URL inspection reads;
  approval-gated sitemap resubmission with read-after-write status; approval-aware writes;
  operator-enabled, owner-only Indexing API notifications for eligible job posting and
  livestream video pages; and guarded rich results.
- A typed, versioned tool catalog with workspace grants, one audited
  dispatch choke point, runtime policy enforcement, and per-call audit data.
- Audit and security event viewers, opt-in self-hosted observability, and
  explicit security middleware for CORS, CSRF, cookies, rate limiting,
  request bounds, and response headers.
- An opt-in live-model evaluation harness alongside deterministic,
  database-backed runtime scenarios.
- Reproducible local development, database-backed verification, CI,
  dependency auditing, CodeQL analysis, Dependabot updates, SHA-pinned GitHub
  Actions, OpenAPI artifact export, and API image publication to GHCR.
- A Docker-only quickstart with self-provisioned local configuration,
  migration-gated service startup, production-image smoke coverage, health
  probes, and automatic support for both Compose command styles.

### Changed

- Compose resource names changed from `praxis-agents-template-*` to
  `praxis-*`. Existing legacy-named local volumes are left intact and can be
  inspected or migrated manually; the new stack starts with a fresh database.

[0.1.0]: https://github.com/Greg-Asquith/praxis-agents-os/releases/tag/v0.1.0
