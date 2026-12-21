# Meta Ads integration

Meta Ads connects a workspace to the ad accounts assigned to an agency's Meta
system user. Discovered accounts can join active context and Context Groups.
Agents can run bounded Insights reports, read account totals, list advertising
objects, read an object's full targeting and ad content, discover custom
conversions and custom events, read change history, check what stops or limits
delivery, and read Meta's opportunity score and recommendations on selected
accounts. Agents can list the Pages, Instagram accounts, media, posts, pixels,
apps, and audiences an account can advertise with, find targeting options by
name, and estimate how many people a targeting draft reaches. With approval,
agents can upload workspace images and videos to an account's media library,
create campaigns and ad sets (paused unless asked), create image, video,
carousel, and existing post ads in existing ad sets, copy ads, turn campaigns,
ad sets, and ads on or off, and change campaign and ad set budget amounts. Agents can also build a campaign with its ad sets and ads,
all paused, in one approval; turning it on is a separate status approval.
Facebook sign-in and event delivery are pending.

Backend code lives in `apps/api/integrations/meta_ads/`; the web module lives in
`apps/web/src/integrations/meta_ads/`. The provider uses the shared API-key
connection and secret-reference path with a field labelled **Access token**.
Connections belong to the workspace, not an individual user.

## Set up the agency's app

Use one agency-owned app for each deployment. Complete this setup in Meta:

1. In the agency's business portfolio, create a Meta app and add the Marketing
   API product. Record its mode and permission access levels.
2. Have each client share its ad account and Page with the agency's business
   portfolio as a partner.
3. In **Business Settings > Users > System users**, create or select a system
   user and assign the accounts. Grant **Manage campaigns** for management or
   **View performance** for reporting. Assign **Advertise** on the Pages.
4. Generate a System User access token for the agency's app. Select **Never**
   for expiry and request the permissions listed below.
5. In the deployment, add `meta_ads` to `INTEGRATIONS_ENABLED_PROVIDERS`.
6. In Praxis **Integrations**, connect Meta Ads and paste the token into
   **Access token**. Select the discovered accounts for the intended context.
7. In each other client workspace you own or administer, click **Add
   Connection**, then **Use This Key** beside the token. Select that client's
   accounts.

The setup requests these permissions:

| Permission              | Intended use                                           |
| ----------------------- | ------------------------------------------------------ |
| `ads_read`              | Ad account reporting                                   |
| `ads_management`        | Ad account management; required for writable discovery |
| `business_management`   | Business asset access                                  |
| `pages_show_list`       | Listing the Pages an ad account can advertise as       |
| `pages_manage_ads`      | Advertising as a Page                                  |
| `pages_read_engagement` | Page data for ads, and Page posts to run as ads        |
| `instagram_basic`       | Instagram posts to run as ads                          |

Pages are read per ad account by `meta_ads_list_assets`; they aren't
connection resources. An empty discovery result
is valid: assign accounts to the system user, then select **Rediscover**.
Adding accounts does not require replacing the token if its permissions remain
sufficient. The connection label is the label entered in Praxis.

The intended agency setup uses a development-mode app with standard permission
access. Partner-account and Page access without App Review or Business
Verification is an accepted implementation assumption, not a verified result.
If the agency's app cannot use its partner assets, revisit this setup before
relying on it. Personal user tokens and token renewal are unsupported.

## Configure app-secret proof

`META_ADS_APP_SECRET` is optional; unset and blank values both disable proof generation. Store the
agency's app secret in the deployment's secret store and enable **Require App
Secret** in that same Meta app when using this protection.

For every request with a non-empty secret, the client computes
`appsecret_proof` as hex-encoded HMAC-SHA256 of the resolved access token,
using the app secret as the key. Tokens travel only in the bearer header.
Proofs travel in the query string, so provider HTTP diagnostics are suppressed
and error details redact credentials and proofs. Discovery and credential-based
client helpers use the same deployment secret.

All pasted tokens must come from that agency app. A Graph error mentioning
`appsecret_proof` produces guidance to use the agency's app when a secret is
configured, or to ask the administrator to add the secret when absent. Exact
live error bodies and subcodes remain unverified; generic permission errors
do not establish an app mismatch.

## Discovery and writability

Discovery reads `/me` for identity, `/me/permissions` for granted permissions,
and `/me/adaccounts` for account data and `user_tasks`. Missing identity fails
with guidance to replace the token. Account discovery requests 100 records per
page, with a 20-page cap. A cap or repeated cursor retains discovered accounts
and marks the connection degraded with `page_cap`.

Pagination accepts only HTTPS URLs on `graph.facebook.com` with the same
versioned path, where the numeric system user ID may stand in for `me`. The client extracts the next cursor and rebuilds the request
with its own bearer token and proof; it does not forward the supplied URL.

Each `meta_ads_ad_account` resource uses its bare numeric account ID. Discovery
deduplicates by ID, sorts by name, and falls back to `Ad account ID`, with the
account ID substituted, when a name is absent. Metadata includes currency,
time zone, the account status label, tasks, and granted token permissions.

An account is writable only when all these conditions hold:

- Account status is `ACTIVE` (`1`).
- The token has granted `ads_management` permission.
- Account tasks include `MANAGE` or `ADVERTISE`.

Closed (`101`) and pending-closure (`100`) accounts are omitted. Other accounts,
including disabled, unsettled, or unknown statuses, remain read-only. Missing
tasks also keep the account read-only. Rediscovery refreshes these permissions.
The provider declares no OAuth scope requirement: the pasted credential does
not contain an OAuth grant. Write bindings require a writable resource through
the shared active-context resolver.

## Errors and request limits

Provider errors follow the existing integration exceptions and retry policy:

| Graph code                                           | Treatment                                                                                                                       |
| ---------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------- |
| `190`                                                | Authentication failure (`meta_ads_token_invalid`); replace the expired or revoked token                                         |
| `10`                                                 | Permission failure for the agency's Meta app (`meta_ads_app_not_permitted`); check the app's access                             |
| `200`-`299`                                          | Permission failure for the system user (`meta_ads_permission_denied`); check its assignments for the account and asset          |
| `4`, `17`, `32`, `613`, `80000`-`80014`, or HTTP 429 | Rate limit; fail without retrying, with the reported wait time when available                                                   |
| `1`, `2`, or `is_transient=true`                     | Transient failure; use the shared bounded retry path                                                                            |
| `100` with subcode `33`                              | Validation failure (`meta_ads_object_unavailable`): the ID doesn't exist or the token can't see it, so neither cause is claimed |
| `100` and other Graph errors                         | Validation failure                                                                                                              |

The stable codes in brackets become each failed account's `error_code`. Every
mapped error also keeps Meta's code, subcode and validated `fbtrace_id` as
`MetaErrorFacts` (`meta_error_facts` in `client.py`), never Meta's own
message. Details retain a bounded, validated `fbtrace_id` for support.
Insights validation errors return Meta's bounded message. Dry-run rejections
(operations named `validate_*`) and ad copies, which have no dry run, return
Meta's bounded `error_user_msg` or message, so the agent or approver can
correct the request. Credentials and proofs are redacted before errors leave
the client. Usage headers remain in process-local numeric state, outside logs
and audit details. Each process keeps up to 256 account entries. Known account
or Insights utilisation at 100% blocks further Insights requests until the
reported regain time passes. Cooldowns retain separate deadlines for app
Insights, account Insights, business Insights, and account utilisation. A
healthy update clears only its own quota, and a shorter saturated update
cannot shorten its active deadline. An expired restriction cannot be revived
by another quota's reset time. Same-response wait-only account or Insights
business headers can qualify Insights utilisation; healthy quotas and other
business-use-case types cannot. Saturated usage without a usable wait does not
block locally. Malformed usage headers are ignored. Every read tool checks
the account cooldown before provider requests. The highest ads management
utilisation from the last response, from `X-Ad-Account-Usage` or an
`ads_management` business-use-case entry, is kept too. It doesn't block on its
own; `meta_ads_launch_campaign` refuses to start at 75% or more, because a
full launch uses a large share of a new account's hourly allowance. The
reading stops counting once Meta's reset time passes, or an hour after it was
seen when Meta gave none, even if the account keeps being used without fresh
usage headers.

The Marketing API access tier is separate from permission access. In the
agency's App Dashboard, check the Marketing API access tier. If it is
**Limited access**, use the dashboard's **Full access** request flow after
building successful API usage and complete the prerequisites Meta displays.
The initial tier and exact request prerequisites remain unverified for the
agency's app. Do not treat the permission level as evidence of a rate limit.

## Insights reports

`meta_ads_run_insights` reads every selected `meta_ads_ad_account` through the
shared context, authorisation, audit, and retained-result paths. It defaults to
`auto`, supports Code Mode, and has a 240-second timeout. Account failures stay
separate, so another selected account can still return its report. Mixed
success and error results retain every completed report. The tool requests a
whole-call query correction only when every account reports an invalid
Insights query, after recording each failure audit. Authentication failures
remain account errors with connection recovery guidance.

Supply 1-30 field names and absolute `since` and `until` dates in the account
time zone. Select account, campaign, ad set, or ad level. Reports support the
bounded breakdown, filter, sort, and attribution arguments in the tool schema.
`time_increment` accepts `all_days`, `monthly`, or 1-90 days. Without a
`limit`, a report returns every row up to `META_ADS_INSIGHTS_MAX_ROWS`
(default 50,000), within the shared report byte limits and the call's
deadline. A `limit` returns that many rows, for a top-N question.
`META_ADS_INSIGHTS_MAX_ROWS` is provider-owned because shared report
retrieval uses byte limits.
Pagination reports `truncated` when rows remain or a cursor repeats.

When the agent's policy requires approval, the report card provides date
pickers, a reporting-level selector, and searchable common report fields.
Additional Meta field names remain available for provider validation.
**Advanced options** includes editable report intervals, row limits,
breakdowns, attribution windows, sort order, and filters. Empty attribution
selection uses each ad set's settings. Optional filters can be omitted or
null; filter values retain their scalar or list shape through approval.
Invalid dates and incomplete options show correction guidance on the card.

The frontend reads report choices, defaults, and limits from `form_schema` in
`GET /tools/presentations`. The provider builds this JSON Schema from its
request model, field classification, supported query options, and configured
row limit. The frontend has no duplicate option lists. Missing metadata blocks
approval with reload guidance and leaves **Decline** available. Backend request
validation remains authoritative for field combinations and account-specific
availability.

Rows contain identity, breakdown, and supported text `keys`, numeric `metrics`,
action lists, and report dates. Text fields such as `objective`,
`optimization_goal`, and `quality_ranking` remain plain data, bounded to 512
characters. Missing text and metrics remain null; missing action lists remain
empty lists. Each action retains its action type, value, attribution
windows, and requested device or destination breakdown values. Custom actions
also carry nullable `custom_conversion_id`, `custom_conversion_name`, and
`custom_event_name` fields.
Money metrics stay in major currency units; Insights spend is never divided by 100. `MONEY_FIELDS` in `insights_fields.py` is the only list of amounts in the
account currency, and each result's `money_fields` names the requested ones.
Marketing messages spend is excluded because Meta reports its own currency.
Counts are integers and rates remain decimal numbers. CTR is percentage points.
Account currency and time zone come from discovery metadata. Missing metadata
is displayed as unavailable rather than inferred.

The provider's `insights_fields.py` classification controls validation,
parameters, and parsing. Action statistics include fields such as
`outbound_clicks`, `video_play_actions`, and `cost_per_outbound_click`, including
when callers set explicit action breakdowns. Known object and histogram fields,
such as `results`, `cost_per_result`, and `video_play_curve_actions`, receive
correction guidance before credentials or reports are read because their
structured shapes are unsupported. Unknown field names still reach Meta for
provider correction; successful unknown scalar metrics use strict numeric
parsing. Invalid numeric values never become text or action lists.
The classification was checked against Meta's
[official SDK field definitions](https://github.com/facebook/facebook-python-business-sdk/blob/main/facebook_business/adobjects/adsinsights.py)
on 24 September 2026. The SDK is not a runtime dependency, and these definitions
do not establish field availability for a live account.
To update the picker, review the backend field classification and supported
query options against Meta's API and SDK definitions. The browser receives
those changes through tool metadata. This catalogue is a reviewed snapshot;
it does not synchronise automatically with Meta. The shared frontend test
fixture must match the backend's published form schema.

The implementation applies these reporting rules:

- Dates are limited to 37 months. `unique_*` fields require a start date within
  13 months.
- With breakdowns older than 13 months, `reach`, `frequency`, and `cpp` are
  removed from the request with a result note.
- Attribution uses each ad set's unified setting unless explicit windows are
  requested. Supported windows are `1d_click`, `7d_click`, `28d_click`, `1d_view`,
  and `1d_ev`. The retired `7d_view` and `28d_view` windows produce correction
  guidance.
- Recent report values can change for up to 28 days.

The operation moves a direct report to the background in two cases: Meta returns
code 100 with subcode 1487534, or no part of a successful first page arrives
within 30 seconds, retries included. The background report uses the same account
and query. A credential failure, throttle, or invalid query never starts one, and
neither does a timeout once rows have started to arrive.

The background report works as follows:

1. **Submission** has 60-second read and write timeouts. Transient errors that
   Meta reports follow the read retry policy. If the reply is lost, or a gateway
   error without a Graph error body comes back, Meta may already be running the
   report, so it isn't submitted again. The account fails with
   `meta_ads_reply_lost`.
2. **Polling** uses increasing delays within `META_ADS_INSIGHTS_POLL_SECONDS`,
   which defaults to 120 and accepts 1-120. Each status check waits up to 15
   seconds for a reply. A missed check is tried again against the same report.
   When no check is answered before the limit, the account fails with the last
   check's error instead of asking for a narrower report.
3. **Row retrieval** starts only after `Job Completed` with 100% completion, with
   60-second read and write timeouts.

Failed, skipped, and timed-out jobs return guidance to narrow the report. Report
IDs stay inside the operation; resuming jobs in another tool call is pending.

Custom conversion names come from one lookup of up to 30 seconds. If it times
out, or the shared deadline is about to pass, the report keeps its metrics and
conversion IDs with a note that the names are unresolved.

Direct execution reserves 15 seconds for result delivery and three seconds
per selected account for terminal audits inside the 240-second tool timeout.
The remaining work allowance is shared across accounts: 222 seconds for one
account, down to 165 seconds for the maximum 20 accounts. Credential
resolution, direct reads, submission, retries, polling, and paging all consume
the same allowance.
Sequential accounts use the remaining time. A per-account polling allowance
cannot extend the shared deadline. Once it expires, completed account reports
remain available, while interrupted and unstarted accounts receive
`meta_ads_insights_deadline` errors. Every account outcome passes through the
shared audit runner. Prior audit time also reduces the next account's work
allowance. The audit reserve matches the shared runner's per-account
finalisation bound. External cancellation still stops execution.

Code Mode has a separate cumulative script deadline,
`AGENT_CODE_MODE_TIMEOUT_SECONDS`, which is 300 seconds by default and includes
all nested calls and interpreter work. A longer tool timeout doesn't extend the
time a script has left, so a report started late in a script can be cut short.
Script cancellation can discard the whole script result, including earlier
account reports, while completed operation audits remain. Nested partial
result delivery after script cancellation and shared deadline propagation
remain pending. This provider does not change that runtime contract.

Complete bounded results use the shared internal retained-result File path
when they exceed the transcript preview budget. These Files stay outside
ordinary Files discovery. The presenter supports preview expansion and keeps
source truncation separate from preview truncation. Table cells and detail
views use the shared table currency formatter for the result's `money_fields`
and show CTR in percentage points. ROAS remains a ratio. Provider
names render as plain text.

Audits contain the account target, requested level and dates, field count,
breakdowns, attribution mode, execution mode, and row count. They omit report
rows, filter values, names, raw usage headers, and provider messages.

A failed or cancelled report's audit also records where it stopped. Use these
fields to diagnose a timeout:

| Field | Meaning |
| --- | --- |
| `phase` | `not_started`, `setup`, `direct_rows`, `submission`, `polling`, `background_rows`, or `conversion_names` |
| `phase_elapsed_ms` | Time spent in that phase |
| `phase_limit_seconds` | The phase's request or wait limit, or null when only the account limit applies |
| `account_limit_seconds` | Shared time left when the account started |

The audit event's `latency_ms`, `http_requests`, and `http_attempts` cover the
whole account operation. The access token resolves with the first request, so
a timeout in `direct_rows` with no `http_attempts` means the token never resolved.

### Exact account money conversion

The provider's account money helpers accept supported currencies and convert
minor units exactly. They reject fractional minor units, non-finite numbers,
coefficients longer than 256 digits, absolute exponents above 256, and integer
expansion beyond 256 digits before scaling or integer conversion. Conversion
does not depend on Decimal rounding precision and cannot silently underflow
to zero. These helpers are separate from Insights metrics, which already use
major currency units. Account totals, object budgets, and bids use these
helpers and return exact decimal strings in major units. Their presenters
format those strings in the account currency.

### Insights qualification

On 24 September 2026, the maintainer extended the existing live-check waiver
to Insights implementation. Known-day spend against Ads Manager, retired
attribution windows, 14-month breakdown retention, background-job timing,
Limited-access headers, and a real throttle response remain unverified.
Deterministic tests exercise the planned contracts; they do not qualify a
live Meta account. Attempts to retrieve the official Insights reference,
breakdowns, and best-practices pages returned HTTP 429. The rules above remain
implementation assumptions until live qualification confirms them.

## Account and object reads

`meta_ads_get_accounts` reads the live name, status, disable reason, currency,
time zone, amount spent, spend cap, balance, minimum daily budget, and the
smallest spending limit a campaign can have (`min_campaign_spend_limit`, from
`min_campaign_group_spend_cap`) for each selected account. Status codes become
labels. A zero spend cap means no cap; when both amounts exist,
`spend_cap_remaining` is the cap minus amount spent. The account card shows
the amount spent against the cap.

`meta_ads_list_objects` lists campaigns, ad sets, or ads. It defaults to every
delivery state except archived and deleted, so a new object Meta is still
processing (`IN_PROCESS`) or one with issues is listed. Explicit statuses can
include archived or deleted objects; a status the level doesn't have is
refused with the level's allowed statuses. Optional parent IDs are numeric
lists of at most 50 values. `campaign_ids` filters ad sets or ads; `adset_ids`
filters ads. `name_contains` applies a name substring filter. The default
limit is 100, with a maximum of 500 objects and 10 pages per account.
Truncated results retain the returned rows with `truncated=true`.

Objects include names, configured and effective status, objective or
optimisation goal, bid strategy, budgets, bids, schedules, and parent IDs when
available. Campaigns also carry `special_ad_categories`,
`share_between_ad_sets`, and `spend_limit` (Meta's `spend_cap`, null when
unset, zero, or the no-cap value). Ads also carry up to five `review_reasons` from Meta's
`ad_review_feedback`, as `Policy: reason`, and up to five delivery `issues`
from `issues_info`, so the agent can say whether new ads passed review.
Schedule times are normalised to ISO 8601 and keep any offset Meta returns, for example `2026-09-01T00:00:00+01:00`. Ads have no separate budget.

Ad sets also carry what ad creation validates before approval:

- `objective`, read from the parent campaign.
- `destination_type` and `promoted_object` (Page, pixel, application, custom
  conversion, custom event type, and the app's store page).
- Campaigns carry `advantage_state` from `advantage_state_info`, such as
  `ADVANTAGE_PLUS_SALES` or `DISABLED`.
- `placements`: `automatic` when targeting names no publisher platform,
  otherwise `manual` with entries such as `facebook` (every position on that
  platform) or `instagram:story`. Null when Meta returns no targeting, because
  the placements are then unknown. Malformed targeting fails the read.
- `is_dynamic_creative`.
- `goal`, when the settings match a row of the [goal table](#goals), and the
  campaign's `special_ad_categories`.
- A budget of kind `campaign` when the campaign shows a budget, with the
  campaign amount and its `period` (daily or lifetime). An ad set with neither
  its own nor a campaign budget has a null budget, because ownership is
  unknown.

Ad sets also carry the settings that [ad set edits](#editing-ad-sets) change:
`min_roas` (Meta's `bid_constraints.roas_average_floor` divided by 10,000),
the spend controls `min_daily_spend`, `max_daily_spend`, `min_lifetime_spend`,
and `max_lifetime_spend` (null when unset, empty, zero, or Meta's no-cap value
`922337203685478`), `eu_payer` and `eu_beneficiary` (`dsa_payor` and
`dsa_beneficiary`), `learning_status` from `learning_stage_info`, which Meta
returns only for active ad sets, and `countries`, the country codes of every
place in `targeting.geo_locations`. They also carry `attribution` (click,
view, and engaged-view windows from `attribution_spec`), `frequency_cap`
(the `IMPRESSIONS` entry of `frequency_control_specs`), and `ad_schedule`
(from `adset_schedule`, only while `pacing_type` includes `day_parting`).
Each is null when Meta returns none or a value Praxis can't read. Campaigns
carry `smart_promotion_type`, which marks legacy Advantage+ shopping and app campaigns. Ads carry
`bid_amount` when an ad has its own bid, `creative_id` from `creative{id}`, and
their own schedule as `start_time` and `end_time` (Meta's
`ad_schedule_start_time` and `ad_schedule_end_time`), null when the ad follows
its ad set's schedule.

The provider operation also reads exact object IDs in any status, still through
the selected account's edge. Writes use it to read state before and after a
change.

These reads use the existing credential, authorisation, fan-out, and audit
paths with read policy, a 60-second tool timeout, and Code Mode support.
One account's error leaves other account results available. Object and
conversion lists use the same internal retained-result Files and preview
expansion as Insights. Audits include counts, object type, and status filters;
they exclude provider names, amounts, name filters, and conversion metadata.

### Object details

`meta_ads_get_object_details(object_type, object_ids)` reads up to 10
campaigns, ad sets, or ads in full. It runs automatically and supports Code
Mode. It makes two reads for each selected account, both through that
account's own edge, so an ID from another account is listed in `not_found`.

Each object has `settings` (the fields `meta_ads_list_objects` returns),
`created_time`, and `updated_time`. The rest depends on its type:

- Ad sets have `targeting`, in the fields of the
  [targeting draft](#the-targeting-draft): places, ages, genders, languages, interests by
  group, audiences, placements, and inventory filter. A field is null when
  Praxis can't express what Meta holds, because a default would read as a real
  setting. `other_settings` has the raw value of everything the fields leave
  out, as JSON of at most 2,000 characters. `age_max` is text, `65+` when
  there's no upper limit.
- Ads have `creative`, in the fields `meta_ads_update_ads` changes, with the
  automatic changes that are on, and `preview_url`. When Praxis can't edit
  the creative, `content` is null, `cannot_edit` says why, `shown` has the
  text and media Praxis could find (the first of each when the ad mixes
  several), and `other_settings` has the raw creative.

Ad text and raw values reach the model as untrusted content. Audit records
the object type, IDs, and count.

The card has one row for each object. Up to three open at once; with more,
only the first is open. A closed ad shows a small picture and its headline.
An open ad shows its image or video picture beside its text, headline, and
button, with any version for Stories and Reels, and a carousel shows every
card. Pictures load through the `meta_ads_media` preview, so a video shows a
still picture, and one that isn't among the account's 500 most recent shows
a placeholder. An ad set opens with one sentence for its budget, people, and
places, then its interests by group. Rows link to Ads Manager and Meta's
preview, and name the settings Praxis can't show.

## Pages, Instagram accounts, media, posts, and targeting assets

`meta_ads_list_assets` lists, for every selected account, what new ads and
ad sets can use. It reads each kind separately, so a refusal on one kind
doesn't hide the others:

| Kind                 | Meta edge                                            | Returned                                                                                                                                            |
| -------------------- | ---------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------- |
| `pages`              | `act_{id}/promote_pages`                             | Up to 1,000 Pages, as `MetaAdsPageReference` (`meta_ads_page`)                                                                                      |
| `instagram_accounts` | `act_{id}/connected_instagram_accounts`              | Up to 1,000 accounts, as `MetaAdsInstagramAccountReference` (`meta_ads_instagram_account`) with `instagram_user_id`                                 |
| `images`             | `act_{id}/adimages`                                  | Up to 50 active images, as `MetaAdsMediaReference` with `image_hash`                                                                                |
| `videos`             | `act_{id}/advideos`                                  | Up to 50 videos, as `MetaAdsMediaReference` with `video_id` and `media_status`                                                                      |
| `posts`              | `{page_id}/published_posts` and `{ig_user_id}/media` | The 25 most recent posts of each of the first 5 Pages and 5 Instagram accounts, as `MetaAdsPostReference` (`meta_ads_post`) beside each post's text |
| `pixels`             | `act_{id}/adspixels`                                 | Up to 200 pixels (datasets), as `MetaAdsPixelReference` (`meta_ads_pixel`)                                                                          |
| `apps`               | `act_{id}/advertisable_applications`                 | Up to 200 apps, as `MetaAdsApplicationReference` (`meta_ads_application`) with `store_urls`                                                         |
| `audiences`          | `act_{id}/customaudiences`                           | Up to 200 custom and lookalike audiences, as `MetaAdsAudienceReference` (`meta_ads_audience`) with `subtype` and an approximate size range          |
| `dsa_suggestions`    | `act_{id}/dsa_recommendations`                       | Up to 20 names Meta suggests as the payer and beneficiary of ads shown in the EU, as plain text                                                     |

Pages and Instagram accounts are read 100 at a time, up to 1,000 of each,
because an agency's ad account can advertise as hundreds of Pages. The Page
selector, the write tools' Page checks, post lookups, and Page picture
previews read the same list, so they find any Page in it.

The tool reads automatically, supports Code Mode, and uses retained results.
`kinds` limits the read; without it, only `pages`, `instagram_accounts`,
`images`, and `videos` are read, because most ads need only those, and
posts take a read per Page and Instagram account. Each kind follows up to 5
pages of results. Deleted or internal images don't count towards the 50, so
they can't hide active images. `truncated` names kinds with more items than were
returned. A Graph permission error on a kind becomes a note naming what to
grant, and that kind's list is empty. Other errors fail the account.

References carry the account ID, so ad creation can check they belong to
the ad account it writes to. Meta's v22 changes replaced
`instagram_actor_id` with `instagram_user_id`, which the
`connected_instagram_accounts` edge returns; that edge doesn't say which
Page an Instagram account belongs to, so `page_id` on the Instagram
reference is null. A video's `media_status` is `ready`, `processing`, or
`failed`, mapped from Meta's `status.video_status`; an unknown state is
null and never treated as ready.

Picture and thumbnail addresses are kept only when they are HTTPS on
`fbcdn.net`, `facebook.com`, or `cdninstagram.com`; anything else is
dropped. Meta signs these addresses, so they expire. The production
content security policy doesn't allow Meta's image hosts, so the presenter
shows names, sizes, and IDs without thumbnails. Instagram usernames outside
Instagram's rules are shown by ID. Names are typed, bounded text, like other
Meta names.

A post reference holds its `source` (`facebook` or `instagram`), its
`post_id` (`{page_id}_{post_id}` for Facebook, the media ID for Instagram),
the Page or Instagram account that published it, its created time, a
thumbnail on Meta's hosts, a `permalink_url` kept only when it is HTTPS on
`facebook.com` or `instagram.com`, and, for Instagram, `boostable` from
`boost_eligibility_info.eligible_to_boost`. The post's text is written by
whoever posted it, so the list returns it beside the reference as an
untrusted-content node (`text`), at most 300 characters, and leaves the
reference's `excerpt` empty. A permission error on posts names
`pages_read_engagement` and `instagram_basic`.

Pixels, apps, and audiences are read 100 at a time. An app's `store_urls`
keeps only HTTPS pages on `apps.apple.com`, `itunes.apple.com`, and
`play.google.com` from Meta's `object_store_urls`. An audience's `subtype`
is Meta's subtype in lower case, such as `custom`, `website`, or
`lookalike`. `size_lower_bound` and `size_upper_bound` come from Meta's
approximate counts; Meta's `-1` for no estimate becomes null. DSA
suggestions are trimmed, deduplicated, and at most 200 characters each. The
tool description tells the agent to propose one and use it only once the
operator confirms it; nothing applies a suggestion automatically.

Every reference kind except DSA suggestions has search and resolve lookups.
Search matches labels across the selected accounts' assets, and posts by
their text as well. Resolve re-reads each reference through its own account:
Pages, Instagram accounts, pixels, and apps from the same edges, images by
hash, videos from the account's 500 most recent, audiences from up to 500 of
the account's own `customaudiences`, and posts from the 100 most recent of a
Page or Instagram account the account can use. The video edge has no ID
filter, and reading a video or an Instagram post directly doesn't prove which
account owns it, so an older video or post isn't found. Resolved posts carry
`excerpt` for the approval card.

## Targeting

`meta_ads_search_targeting` and `meta_ads_estimate_audience` read
automatically and support Code Mode. The typed draft, its local rules, and
its mapping to Meta's spec live in `operations/targeting.py`, for ad set
creation to reuse.

### Searching for targeting options

`meta_ads_search_targeting(kind, query, country_code=None, limit=20)` reads
Meta's `/search` edge once, through the first selected account, because
targeting keys don't depend on the ad account. `limit` is at most 45.

| `kind`                                  | Meta search                                                                                               | Key                                                   |
| --------------------------------------- | --------------------------------------------------------------------------------------------------------- | ----------------------------------------------------- |
| `country`, `region`, `city`, `postcode` | `type=adgeolocation` with one `location_types` value (`zip` for postcodes) and an optional `country_code` | Country code, region or city number, or `CC:postcode` |
| `interest`                              | `type=adinterest`                                                                                         | Interest ID                                           |
| `behavior`, `demographic`               | `type=adTargetingCategory` with `class=behaviors` or `demographics`, matched by name here                 | Category ID                                           |
| `language`                              | `type=adlocale`                                                                                           | Locale number                                         |

Each option has `kind`, `key`, `name`, `description` (the place's country or
the interest's path), `audience_size_range` from Meta's
`audience_size_lower_bound` and `audience_size_upper_bound`, `country_code`,
`region`, and, for demographics, `category`: Meta's targeting type. Only
demographics in `family_statuses`, `industries`, `income`, and `life_events`
are returned, because those take `{id}` items in `flexible_spec`. Geography
rows of another type are dropped. Names are Meta's own taxonomy, typed and
bounded like other Meta names. Audit records the kind and option count, never
the search text. The presenter shows a table of name, kind, audience size,
details, and key.

Meta's search can return an interest that Meta has retired and then refuses
in an ad set. Two more reads check the options found:

- `type=targetingoptionstatus`, for interests, behaviours, and demographics.
  An option is retired when its `current_status` is `DEPRECATING` or
  `NON-DELIVERABLE`, or when `future_plan` gives either status a date that
  has passed.
- `act_{id}/targetingvalidation`, for interests and behaviours. An option is
  retired when `valid` is false.

Retired options are left out, and `retired` names them. The interest search on
approval cards uses the same checks. Neither read is confirmed to mark every
retired interest, and an option is kept when a read fails, so Meta's dry run
remains the final check. When a dry run refuses a retired interest, the
message names it and the alternative Meta suggests.

### The targeting draft

`MetaAdsTargeting` is a typed draft, not Meta's raw spec:

- `locations` (at least one) and `excluded_locations`, each
  `{kind, key, name?, country_code?, radius?, radius_unit?}`. Keys must match
  their kind's format, and only cities take a radius: 10 to 50 miles or 17 to
  80 km.
- `location_types`: `home_or_recent` (default) or `home`.
- `age_min` (13 to 65, default 18) and `age_max` (null for 65+).
- `genders`: `all` (default), `men`, or `women`.
- `languages`: locale keys.
- `detailed`: up to 5 groups of up to 25 `{kind, key, name?, category?}`
  items. Groups are combined with AND and items within a group with OR. A
  demographic needs the `category` search returned.
- `audiences` and `excluded_audiences`: `MetaAdsAudienceReference` values.
- `advantage_audience`: on by default.

`targeting_spec` maps the draft to Meta's spec and always sends
`targeting_automation.advantage_audience` as 0 or 1, because Meta refuses
non-default targeting without it. Detailed items go into `flexible_spec` as
`{id}` under `interests`, `behaviors`, or the demographic's category.
Locations go into `geo_locations` as `countries`, `regions`, `cities` (with
`radius` and `distance_unit`), and `zips`.

`targeting_problems` runs before any request. With Advantage+ audience on,
`age_min` must be 18 to 25 and `age_max` empty. For special ad categories
(housing, employment, financial products), it also refuses ages other than
18 to 65+, gender targeting, postcodes, location exclusions, behaviours,
demographics, lookalike audiences, and, in the US and Canada, a city radius
under 15 miles or 25 km. It refuses a region, city, or postcode inside a
country the draft already targets, because Meta rejects the pair; a city
inside a targeted region can't be seen locally, so Meta checks that. Meta
validates the rest.

### Estimating an audience

`meta_ads_estimate_audience(targeting)` reads
`act_{id}/reachestimate?targeting_spec=…` for each selected account. A draft
with audiences runs only in their account, and audiences from two accounts
are refused. The result has `users_lower_bound` and `users_upper_bound`;
Meta's `-1` becomes null with a note, and `estimate_ready: false` adds a note
that the range may change. `delivery_estimate` isn't used, because it loses
fields on 27 October 2026. The tool description tells the agent to estimate
before proposing an ad set and to quote the range as Meta's estimate. Audit
records counts of locations, detailed groups, and audiences, and whether
Meta returned an estimate. The presenter shows one sentence ("Meta estimates
this targeting reaches 1.2M to 1.4M people a month", or that Meta returned no
estimate), Meta's notes as warning lines, the draft as a two-column table
(Locations, Age and Gender, Interests, Audiences, Widen Audience), and a
footnote that the figure is an estimate.

## Writes

Every Meta write requires a writable account (see
[Discovery and writability](#discovery-and-writability)). Writes that change
campaigns, ad sets, or ads are approval-only and can't run automatically.
[Media upload](#uploading-media) is the one exception: it defaults to
approval, and admins can set it to auto because it doesn't set up spend.
Meta Ads declares the `spend` capability, so tools that can start spending are
listed in `tests/services/agents/test_spend_policy.py`.

`MetaAdsClient.graph_post` sends a change with
`IntegrationRequestPolicy.MUTATION`, and `graph_post_form` sends a multipart
change such as a media upload. Neither retries, except for the limit on
repeated edits described below. The outcome of each request is
classified as follows:

- A Graph error response, including a throttle rejection (`613` and its
  subcodes, `80000`-`80014`, or HTTP 429), is a confirmed failure.
- A timeout, lost connection, transient Graph error, or cancellation after
  sending is ambiguous.
- A success response that can't be parsed is ambiguous.
- A change is never sent while the account's known throttle is active.

Meta allows about one edit to the same campaign, ad set, or ad every 30
seconds, and refuses a sooner one with `613`/`4841018`. It doesn't apply the
limit every time: live edits have passed seconds after a dry run. The refusal
proves nothing changed, so a running tool waits 31 seconds and sends the
request again, then 45 seconds if Meta refuses it again. Each tool call waits
at most twice for each ad account, which keeps it within its timeout. The
checks that build an approval card never wait. They mark the change as not
checked, and the tool checks again after approval.

Praxis doesn't wait for longer limits. Meta allows four budget changes an hour
for each ad set (`613`/`1487632`), and that error tells the agent to try again
in an hour.

`operations/mutations.py` holds the provider-local ledger: one parent per
requested object, one or more effects per parent, and `applied`, `failed`, or
`unverified` outcomes. Parents can be skipped with a reason. The ledger is
generic over object type, so creation tools add effects without changing it.
`tools/utils/mutation_evidence.py` projects it into the shared terminal
evidence and derives `SUCCESS`, `PARTIAL`, `FAILURE`, or `UNVERIFIED`.
`FAILURE` means every object failed and no effect applied; an object with
one applied effect makes the result `PARTIAL`. An unverified outcome returns
its per-object rows with the `unverified_mutation` error.

Write arguments are scoped references resolved within the selected ad
accounts: `MetaAdsCampaignReference` (`meta_ads_campaign`),
`MetaAdsAdSetReference` (`meta_ads_ad_set`), and `MetaAdsAdReference`
(`meta_ads_ad`). Their resolvers search active and paused objects by name and
re-read exact references through `list_objects` on the account's own edge.
References to an account outside active context, archived or deleted
objects, and objects that the account's edge doesn't list produce no choice.
The ad set reference carries the ad set fields listed in
[Account and object reads](#account-and-object-reads).

Before the pending audit record, a write reads each object's current state;
those values are the "before" evidence. Meta replies to a change with only
`{"success": true}`, so after the change the tool reads each object again. A
change counts as applied only when the read-back matches.

### Changing status

`meta_ads_update_status` turns up to 50 campaigns, ad sets, or ads on
(`ACTIVE`) or off (`PAUSED`) in one approval. Archiving and deleting are not
offered. The tool works as follows:

1. Approval display re-reads the references. When turning objects on, it
   projects the whole selection as on and lists the parents that stay off and
   keep each object off. A campaign or ad set that is already on is marked as
   such and starts nothing new. For each campaign or ad set that the change
   turns on, it counts the children whose configured status is on, or that the
   same change turns on, up to 500. An ad set counted this way is enabled; that
   doesn't prove its ads can deliver. When a complete count is zero, the
   card shows the budget the object holds without saying spending starts.
   For a campaign without its own budget, it
   sums those ad sets' daily and lifetime budgets exactly. Ad sets whose budget
   is unknown, and truncated child lists, make the total a lower bound rather
   than zero. If an account can't be read, its objects show that the effect
   couldn't be checked.
2. Status and the three object lists are retained review fields; see
   [Retained approval reviews](../tool-dispatch.md#retained-approval-reviews).
   Each list is optional, so the operator can add a list the agent left out
   or clear one to null. The edited approval must still select 1-50 objects.
   An edit to any of them marks the evidence out of date. The card hides the
   delivery notes and blocks approval until the operator selects **Check
   Changes**, which re-runs step 1 on the server for the edited selection.
   Resume rejects a status or selection that differs from the reviewed one.
3. After approval, the tool reads each object, its ad set, and its campaign.
   Missing, archived, or deleted objects stop the change before anything is
   sent. Pending evidence records the object, its previous status and
   delivery status, and its parents' statuses.
4. The tool sends one `POST /{id}` with `status` per object. Turning off
   sends every change, campaigns first, so spending stops sooner, and one
   failed pause never holds back another. Turning on goes one level at a
   time, ads, then ad sets, then campaigns, and reads each level back before
   the next. A campaign or ad set is held off, as failed with
   `CHILD_NOT_CONFIRMED` and nothing sent, when a child in the same change
   failed, was held, or wasn't confirmed on; objects in other branches still
   turn on. Objects already at the requested status are skipped as
   `already_set`.
5. The tool reads the changed objects again, plus skipped objects whose
   campaign or ad set was sent a change, since their delivery status can move
   with it. The result names the account, and each row reports `updated`,
   `already_set`, `failed`, or `unverified`. Verified and skipped rows include
   the status and delivery status Meta shows afterwards; a skipped row whose
   read fails has neither. A read-back that disagrees with the requested
   status leaves the row unverified and keeps the status Meta returned. A
   failed read-back leaves the row unverified without a status.

Turning on is also checked against the card. Each `_delivery` entry carries a
`fingerprint` of the object's status, budget, bid strategy, bid, spending
limit and spend controls, and each
campaign or ad set it starts carries a `children_fingerprint` of the children
it would release. The budget's remaining amount is left out, since it moves as
an object spends. After approval, before the pending record, the tool builds
the same entries again and refuses the start, with nothing sent, when one
differs from the card: for example a budget that went from 60 to 600, or an
ad set switched on outside the change. It also refuses when the card couldn't
check an account or a child list was cut short. The agent proposes the change
again so the operator reviews what Meta shows now. Pauses are never checked
this way.

The card shows delivery status beside the configured status wherever Meta's
delivery status differs, for example `Pending Review`. A reply where every row
failed shows a failed account summary above the rows and their errors.

The tool has a 120-second timeout and supports Code Mode. The web presenter
uses the shared write seam and the Meta write kit under
`apps/web/src/integrations/meta_ads/`. Rows link to Ads Manager in a new tab
using the following format:

```text
https://adsmanager.facebook.com/adsmanager/manage/EDGE?act=ACCOUNT_ID&selected_TYPE_ids=OBJECT_ID
```

Replace the following:

- `EDGE`: `campaigns`, `adsets`, or `ads`.
- `ACCOUNT_ID`: the numeric ad account ID.
- `TYPE`: `campaign`, `adset`, or `ad`.
- `OBJECT_ID`: the numeric object ID.

The link format, the reply shape, and the delivery status of children that
are on but held by a parent are documented behaviour that hasn't been checked
against a live account; see [Live qualification record](#live-qualification-record).

### Changing budgets

`meta_ads_update_budgets` sets new amounts on up to 50 campaign or ad set
budgets in one approval. Each update names exactly one campaign or one ad set
and a positive amount in the account currency, with at most two decimal
places. The tool converts it to minor units with `money.amount_to_minor`, so
an amount with fractional minor units, such as `10.5` in `JPY`, is rejected.
The amount replaces the budget the object already holds; the tool never
switches a budget between daily and lifetime. The budget rules are as
follows:

- A change goes to the level that holds the budget. A campaign whose ad sets
  hold their own budgets, and an ad set that spends from its campaign's
  budget, are rejected with a message naming the other level.
- A daily budget below the account's `min_daily_budget` is rejected.
- A lifetime budget below what it has already spent (its amount minus
  `budget_remaining`) is rejected.
- Archived and deleted objects, and budgets that can't be read, are rejected.

The tool works as follows:

1. Approval display re-reads the references, reads the account's minimum
   daily budget, and applies the rules, including the minor-unit conversion.
   For each change that passes, it sends a dry run, `POST /{id}` with the
   budget field and `execution_options=["validate_only"]`. A dry run changes
   nothing, so it can be retried. Only `{"success": true}` confirms a dry
   run; Meta's rejection or any other reply becomes the change's problem.
   For each object, it also counts budget events (`event_type` containing
   `budget`) in the account's change history between an hour ago and now.
   The card shows the old amount, the new amount, the change, a monthly
   estimate for a daily budget (30.4 days), and what a lifetime budget has
   spent. A recent change adds a warning, because Meta allows an ad set
   budget to change about four times an hour and rejects more (`613`,
   subcode `1487632`). When the history is truncated or unreadable, the
   counts are lower bounds and the card says recent changes couldn't all be
   read. A broken rule or rejected dry run blocks approval. The card shows one
   sentence on what the kept daily budgets add up to, then one table with a
   row per budget: include box, name, current amount, new amount, change,
   check, and an Ads Manager link. A new amount is a one-line button that
   opens a popover with the money input. Rows to fix or that might be
   rejected are counted above the table, with a Show Only Problems toggle.
   The table searches from 10 rows and pages at 25. The card edits
   amounts and removes rows (`updates` is an editable `structured` field);
   these checks describe the proposed amounts, so an edited amount is
   checked again in step 2. If an account can't be read, or Meta can't run a dry run, those
   budgets show that they couldn't be checked and stay approvable, because
   execution checks again.
2. After approval, the tool first refuses any row for a campaign or ad set
   the agent didn't propose, compared by account, type, and ID with
   `proposed_args`. It then reads each object and the account minimum again,
   applies the same rules, and sends the dry runs again. Any rule problem,
   rejection, or unconfirmed dry run stops the account before anything is
   sent and returns Meta's reason.
3. Pending evidence records the object, its budget kind, the previous and
   requested amounts, and the currency.
4. The tool sends one `POST /{id}` with `daily_budget` or `lifetime_budget`
   in minor units per object. Decreases go first, so spending drops before it
   rises. Budgets already at the requested amount are skipped as
   `already_set`.
5. The tool reads the changed objects again. A change is `updated` only when
   the same kind of budget shows the requested amount. A disagreeing read-back
   leaves the row `unverified` and keeps the amount Meta returned. A read-back
   showing a different kind of budget, or a failed read-back, leaves it
   `unverified` without an amount. When the write is cancelled during
   read-back, the budgets already read keep their outcome.

The result names the account and currency. Each row carries the object, the
budget kind, the previous, requested, and read-back amounts, and the outcome.
The tool has a 120-second timeout, supports Code Mode, and is listed in the
spend policy test. The presenter uses the same Meta write kit and Ads Manager
links as status changes.

The dry-run reply, Meta's minimum-budget and lifetime-spend errors, and the
`event_type` names for budget changes in the change history are documented
behaviour that hasn't been checked against a live account; see
[Live qualification record](#live-qualification-record).

### Scheduling budget increases

`meta_ads_schedule_budget_increases` raises the daily budget of one campaign
or ad set during up to 10 high-demand periods in one approval, such as a
Black Friday weekend. Meta calls these budget schedules. The call names
`campaign` when the campaign holds a daily budget, or `ad_set` when the ad
set holds its own daily budget, and lists `periods`. Each period has `start`
and `end` as `YYYY-MM-DDTHH:MM` in the ad account's time zone, and either
`increase_amount` in the account currency or `increase_percent` (1 to 700)
of today's daily budget. The rules are as follows:

- The object must hold a daily budget. A lifetime budget, an ad set that
  spends from its campaign's budget, a campaign whose ad sets hold their own
  budgets, and archived or deleted objects are rejected, naming the level to
  use instead.
- The ad account's `capabilities` must include
  `CAN_USE_BUDGET_SCHEDULING_API`; otherwise the tool says to add the
  increases in Ads Manager.
- Each period starts in the future, lasts at least 3 hours, and overlaps no
  other new or existing period.
- The daily budget plus the increase is at most 8 times the daily budget.
- The object holds at most 50 periods, counting the ones it already has.

A percentage becomes a fixed amount of today's daily budget, rounded down to
whole minor units, and the tool always sends `budget_value_type=ABSOLUTE`
with `budget_value` in minor units. Meta's `MULTIPLIER` encoding isn't
documented, so the tool doesn't send it. A later change to the daily budget
doesn't change an increase that was given as a percentage.

The tool works as follows:

1. Before a card is made, the tool checks the object and the account
   capability. A target Meta won't schedule goes back to the agent with the
   reason, so the operator never gets a card they can't approve. Approval
   display then re-reads the reference and the object, reads the account
   capability, reads the object's periods with `GET /{id}/budget_schedules`,
   and applies the rules. The card shows the daily budget, the highest daily
   budget during the new periods, and any problems at the top. One strip shows
   the new, already scheduled, and blocked periods across their dates, and one
   table lists each proposed period with a checkbox, its times, increase, and
   check, and an Edit button that opens its times and increase in a popover,
   with the already scheduled periods greyed beneath. The operator can edit
   each period's times and increase, switch between a fixed amount and a
   percentage, or untick a period and tick it again (`periods` is an editable
   `structured` field). Periods have no ID, so the card matches the edited
   list to the proposal by order. The card checks edited periods with the same
   rules, and the server checks them again.
2. After approval, the tool refuses a different target or more periods than
   the agent proposed, compared with `proposed_args`. It reads everything
   again, and stops before anything is sent if any rule fails, if the card
   couldn't check the budget, or if the daily budget differs from the one
   the card showed.
3. Pending evidence records each period's start and end with their offset,
   the daily budget, the increase amount, any percentage, and the currency.
4. The tool sends one `POST /{id}/budget_schedules` per period, in time
   order, with `time_start` and `time_end` as Unix seconds. Each post adds a
   period, so the tool never retries one. A reply without a numeric `id` is
   `unverified`.
5. The tool reads the periods back. A period is `added` only when the ID
   Meta returned shows the same times and amount. A different period, a
   missing one, or a failed read-back leaves it `unverified`.

The result names the object, its daily budget, the time zone, and each
period's local times, increase, and outcome. The tool has a 120-second
timeout, supports Code Mode, and is listed in the spend policy test.

Removing or changing a period is pending: Meta documents no update or delete
call for a high-demand period, so the description sends the operator to Ads
Manager. Whether Meta accepts `validate_only` on the edge, the units of
`budget_value`, and the read shape are documented behaviour that hasn't been
checked against a live account; see
[Live qualification record](#live-qualification-record).

### Editing campaigns

`meta_ads_update_campaigns` changes the settings of up to 50 existing
campaigns in one approval. Each entry names one campaign and only the
settings that change. Status stays with `meta_ads_update_status` and budget
amounts with `meta_ads_update_budgets`. Objective and buying type never
change; the agent copies the campaign or creates a new one.

| Setting                                                                       | Meta field                                                            |
| ----------------------------------------------------------------------------- | --------------------------------------------------------------------- |
| `name`                                                                        | `name`                                                                |
| `spend_limit` (an amount, or `remove`)                                        | `spend_cap` in minor units; `remove` sends `922337203685478`          |
| `bid_strategy`                                                                | `bid_strategy`                                                        |
| `ad_set_bids` (`ad_set` and `bid_amount` for every ad set that isn't deleted) | `adset_bid_amounts`, a JSON object of ad set ID to bid in minor units |
| `share_between_ad_sets` (only `false`)                                        | `is_adset_budget_sharing_enabled=false`                               |

`operations/edit_campaign.py` holds the rules, checked against the campaign,
its ad sets, and its lifetime spend as they are now:

- Legacy Advantage+ shopping and app campaigns are refused, as for ad sets.
  Archived and deleted campaigns take only a new name.
- A new spending limit must be above what the campaign has spent over its
  life, read from the account's Insights at campaign level with
  `date_preset=maximum`, and at least the account's
  `min_campaign_group_spend_cap`.
- `bid_strategy` needs a campaign budget; an ad set budget campaign's
  strategies change with `meta_ads_update_ad_sets`. `bid_cap` and
  `cost_per_result_goal` need `ad_set_bids` naming every ad set in the
  campaign that isn't deleted, archived ones included, and `highest_volume`
  takes none. A campaign with more than 70 ad sets can't change strategy.
  Leaving `roas_goal` is refused because Meta doesn't allow it, and moving
  to `roas_goal` is pending until a live check shows how the campaign update
  carries each ad set's minimum return.
- `share_between_ad_sets` applies only to campaigns whose ad sets hold their
  budgets, and can't be turned back on.
- Money with fractional minor units is refused.
- Campaign end dates are pending. Meta reads a campaign's `stop_time` from
  its ad sets, so ad set end dates change with `meta_ads_update_ad_sets`.

The tool works like [Editing ad sets](#editing-ad-sets), through the same
`update_fields` seam:

1. Approval display re-reads each campaign, and for a bid strategy change
   its ad sets, applies the rules, and dry-runs each change that passes. For
   the card it adds, under `_checks` by campaign ID, the current values
   (`before`, with ad set bids as JSON by ad set ID), the values checked
   (`requested`), problems, the currency, the ad sets with their current
   bids, the lifetime spend for a spending limit change (`spent`), a
   warning that a new bid strategy restarts learning, and notes on what
   removing a limit means and that budget sharing can't be turned back on.
2. The card opens with the "Changes take effect straight away" banner, then
   one row per campaign. Inside, each changed setting sits in the Create
   Campaign card's row for it, with the same controls and labels: **Name**
   as an always-shown line, **Budget** with the **Share Budget between Ad
   Sets** switch (shown off and locked), **Bidding** with the bid strategy
   cards, and **Schedule** with **Spending Limit (Optional)** and the spend
   so far. Closed rows show the value now and after, and "Current Setting"
   sits under each field. A bid strategy change lists every ad set with an
   editable bid. Choosing **Highest Volume** drops the bids, and choosing a
   bid cap or cost goal again restores the proposed ones. **Return on Ad
   Spend Goal** shows but can't be picked unless already set. A problem
   blocks approval only while the card shows the values it was found for;
   bids compare as amounts.
3. After approval, the tool refuses any campaign, setting, or ad set bid the
   agent didn't propose, compared with `proposed_args`. It refuses the run
   while the account has used 75% or more of Meta's hourly request
   allowance, reads everything again, applies the rules, and dry-runs again.
4. A campaign whose changed settings, ad set bids included, differ from the
   `before` values on the approved card fails with `CHANGED_SINCE_APPROVAL`
   and isn't sent. Campaigns already at the requested values are skipped.
5. Pending evidence records each campaign's ID, name, currency, and the
   before and requested values, with the spending limit and each ad set bid
   in minor units.
6. The tool sends one `POST /{campaign_id}` per campaign, in order, after a
   checkpoint, without retry, then reads each campaign and the bids of the
   ad sets it named. A campaign is `updated` only when every setting and
   every bid reads back as requested.

Each result row has the campaign, its settings with `before`, `requested`,
and `after` values, each ad set bid with the same three values, and the
outcome. The tool has a 300-second timeout, supports Code Mode, and is
listed in the spend policy test.

Whether Meta accepts `validate_only` on a campaign update, what it returns
for `spend_cap` once removed, and how `adset_bid_amounts` behaves on a
strategy switch haven't been checked against a live account; see
[Live qualification record](#live-qualification-record).

### Editing ad sets

`meta_ads_update_ad_sets` changes the settings of up to 50 existing ad sets in
one approval. Each entry names one ad set and only the settings that change;
an omitted setting stays as it is. Status stays with `meta_ads_update_status`,
budget amounts with `meta_ads_update_budgets`, and targeting with
`meta_ads_update_targeting` (see [Editing targeting](#editing-targeting)).
Placement edits are pending.

| Setting                                                                                                                     | Meta field                                                                                                                                                                                                                        |
| --------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `name`                                                                                                                      | `name`                                                                                                                                                                                                                            |
| `start_date`, `end_date` (`YYYY-MM-DD` in the account's time zone; `end_date: "none"` runs continuously)                    | `start_time`, `end_time` (`0` runs continuously)                                                                                                                                                                                  |
| `bid_strategy`                                                                                                              | `bid_strategy`                                                                                                                                                                                                                    |
| `bid_amount` (cost per result goal or bid cap)                                                                              | `bid_amount` in minor units                                                                                                                                                                                                       |
| `min_roas` (a ratio such as `2.5`)                                                                                          | `bid_constraints.roas_average_floor` (ratio × 10,000)                                                                                                                                                                             |
| `min_daily_spend`, `max_daily_spend`, `min_lifetime_spend`, `max_lifetime_spend` (an amount, or `remove`)                   | `daily_min_spend_target`, `daily_spend_cap`, `lifetime_min_spend_target`, `lifetime_spend_cap` in minor units; `remove` sends `922337203685478`                                                                                   |
| `eu_payer`, `eu_beneficiary`                                                                                                | `dsa_payor`, `dsa_beneficiary`                                                                                                                                                                                                    |
| `goal` (a goal key from [Goals](#goals))                                                                                    | `optimization_goal`, with `billing_event=IMPRESSIONS`                                                                                                                                                                             |
| `pixel` with `conversion_event` or `custom_conversion_id`; `page`; `app` with `app_store`                                   | `promoted_object`, sent whole: the new values merged with the current ones                                                                                                                                                        |
| `attribution` (`click_days` 1 or 7, `view_days` and `engaged_view_days` 0 or 1)                                             | `attribution_spec` entries of `CLICK_THROUGH`, `VIEW_THROUGH`, and `ENGAGED_VIDEO_VIEW` with `window_days`; a 0 window is left out                                                                                                |
| `frequency_cap` (`max_impressions` and `every_days`, each 1 to 90, or `remove`)                                             | `frequency_control_specs` with `event=IMPRESSIONS`, `max_frequency`, and `interval_days`; `remove` sends `[]`                                                                                                                     |
| `ad_schedule` (`time_zone` `viewer` or `account`, and up to 7 windows of `days`, `start_hour`, and `end_hour`, or `remove`) | `pacing_type=["day_parting"]` and `adset_schedule` entries of `start_minute`, `end_minute`, `days` (0 is Sunday), and `timezone_type` (`USER` or `ADVERTISER`); `remove` sends `pacing_type=["standard"]` and `adset_schedule=[]` |

`operations/edit_ad_set.py` holds the rules, checked against the ad set and
its campaign as they are now:

- Ad sets in legacy Advantage+ shopping or app campaigns
  (`smart_promotion_type` `AUTOMATED_SHOPPING_ADS` or `SMART_APP_PROMOTION`)
  are refused, because Meta no longer accepts API changes to them.
- Archived and deleted ad sets take only a new name.
- `bid_strategy` is refused when the campaign holds a budget or a strategy,
  because its ad sets follow it. A new strategy must come with what it
  needs: `bid_amount` for `bid_cap` and `cost_per_result_goal`, `min_roas`
  for `roas_goal`, and neither for `highest_volume`. Alone, `bid_amount`
  needs a bid cap or cost goal strategy and `min_roas` a return goal. The
  bid rule is `bid_problem` in `operations/create_ad_set.py`, which ad set
  creation also uses.
- Daily spend controls need a campaign daily budget and lifetime controls a
  campaign lifetime budget. Each maximum must be at or above its minimum,
  compared on the values after the change. Ad set creation uses the same
  `spend_control_problems`.
- Dates can't be in the past, and the end can't be before the start.
  `end_date: "none"` is refused for an ad set with its own or its campaign's
  lifetime budget. A start date of today sends the current time.
- `eu_payer` and `eu_beneficiary` are refused unless one of the ad set's
  `countries` is in the EU.
- Money with fractional minor units is refused.
- A new `goal` must belong to the campaign's objective and send people to the
  same place: its goal row's destination must fit the ad set's
  `destination_type` (`fits_destination` in `goals.py`), because Meta doesn't
  change an ad set's destination. Otherwise the agent creates a new ad set.
- Promoted object settings must suit the goal after the edit: `pixel`,
  `conversion_event`, and `custom_conversion_id` for website conversions,
  `page` for awareness and Page likes, `app` and `app_store` for app
  installs. A pixel goal keeps an event or a custom conversion, and an ad
  set whose goal isn't in the table can't change its goal or promoted
  object. New Pages, pixels, and apps must be ones the account can use, read
  from `promote_pages`, `adspixels`, and `advertisable_applications`; a new
  app's store page comes from its `object_store_urls`. A custom conversion
  must be usable and count events from the ad set's pixel.
- `attribution` is accepted only for website conversion and app install goals
  (`OFFSITE_CONVERSIONS`, `VALUE`, `APP_INSTALLS`), and `frequency_cap` only
  for `REACH` and `THRUPLAY`, both checked against the goal after the edit. A
  cap can be set, changed, or removed only before the ad set's start time:
  Meta refuses it afterwards (`100`/`3858722`), even on a paused ad set that
  never delivered. `ad_schedule` needs the ad set's own or its campaign's
  lifetime budget, and its windows can't overlap.
- When an end date changes on an ad set with its own lifetime budget, the
  remaining budget is spread over the remaining days. A daily pace below the
  goal's daily minimum from `minimum_budgets` (or the account's
  `min_daily_budget`) blocks the change.

`operations/update_fields.py` is the shared edit seam, generic over
campaigns and ad sets, and `operations/edit_impact.py` builds the notes. The
tool works as follows:

1. Approval display re-reads each ad set and its campaign, applies the rules,
   and dry-runs each change that passes and isn't already set, with the body
   and `execution_options=["validate_only"]`. For the card it adds, under
   `_checks` by ad set ID, every setting's current value (`before`), the
   values checked (`requested`), the problems, the currency, and notes:
   - "This restarts learning" for a change of bid, goal, promoted object, or
     attribution on an ad set with `learning_status`.
   - The number of ads with their own bid, which a new `bid_amount` replaces.
   - Bid or budget changes today (activity `event_type` containing `bid` or
     `budget` since local midnight), when there are 3 or more.
   - A lifetime budget's new daily pace after an end date change.
   - A minimum spend above the ad set's even share of the campaign budget
     across its active ad sets.

   The notes are advisory: an unreadable history or ad list drops them. An
   account that can't be read marks its ad sets unavailable, and they stay
   approvable because execution checks again. `_checks` also names the
   current and new Pages, pixels, apps, and custom conversions (`labels`),
   and each result row carries the same names. For an edit of the
   conversion event or custom conversion, `_checks.conversions` lists the
   account's usable custom conversions on the ad set's pixel.

2. The card opens with the same "Changes take effect straight away"
   banner as the budget card, then one row per ad set, one open at a
   time, laid out like the Create Ad Set card. A closed row shows the new
   values; an open one shows each setting's field with its current
   setting under it, and the percentage change for amounts. Leaving an
   optional spend limit or end date empty removes it. Effects that can
   cost results for a while (restarting learning, three or more bid or
   budget changes today) show as warnings; other notes are plain text.
   New Pages, pixels, and apps are picked from the ad account through the
   `changes` field's entity kinds. As on the Create Ad Set card, one "What
   Counts as a Result" select lists standard events and custom conversions;
   picking one replaces the other setting. The frequency cap and ad
   scheduling each open with two radio cards ("No Cap" or "Set a Cap", "All
   Day, Every Day" or "On a Schedule"); the first sends `remove`. Frequency
   caps use selects of common steps, and ad scheduling lists its windows
   with day checkboxes and shows the week now and after, one cell per hour.
   Every proposed value is editable (`changes` is an editable
   `structured` field), and an ad set can be switched off. A problem
   blocks approval only while the card still shows the values it was
   found for.
3. After approval, the tool refuses any ad set or setting the agent didn't
   propose, compared with `proposed_args`. A conversion event and a custom
   conversion count as one proposed setting, so the card can swap one for
   the other. It refuses the run while the account has used 75% or more of Meta's hourly request allowance. It reads
   every ad set and campaign again, applies the rules, and dry-runs again.
   Any problem or rejection stops the account before anything is sent.
4. An ad set whose changed settings now differ from the `before` values on
   the approved card fails with `CHANGED_SINCE_APPROVAL` and isn't sent.
   Other settings may differ. Ad sets already at the requested values are
   skipped as `already_set`.
5. Pending evidence records each ad set's ID, name, currency, and the before
   and requested values of its changed settings, with money in minor units
   and EU names as given.
6. Before each send, a checkpoint records the ad set ID. The tool then sends
   one `POST /{adset_id}` per ad set, in order and never through Graph
   `/batch`, without retry.
7. The tool reads the changed ad sets again. An ad set is `updated` only when
   every changed setting reads back as requested, comparing amounts as
   numbers, times as dates in the account's time zone, and attribution,
   frequency caps, and ad scheduling in one canonical JSON form
   (`canonical` in `tools/schemas/delivery.py`). A disagreeing
   read-back fails the ad set with `SETTING_NOT_CONFIRMED` and keeps the
   values Meta returned. A lost reply or a failed read-back is `unverified`.

Each result row has the ad set, its settings with `before`, `requested`, and
read-back `after` values, and the outcome. The tool has a 300-second timeout,
supports Code Mode, and is listed in the spend policy test.

Whether a delivered ad set accepts a new start date, goal, or promoted
object, whether `roas_goal` can be left at ad set level, the attribution
windows each goal accepts and whether `ENGAGED_VIDEO_VIEW` is still the
write value, whether `frequency_control_specs=[]` removes a cap, the
`learning_stage_info` shape, whether ad sets in legacy Advantage+ campaigns
refuse updates, and the time for 50 ad sets in sequence haven't been checked
against a live account. Meta's dry run is the backstop until then.
Incremental attribution (`is_incremental_attribution_enabled`) is pending:
reading an unconfirmed field would fail every ad set read. See
[Live qualification record](#live-qualification-record).

### Editing ads

`meta_ads_update_ads` renames up to 50 existing ads, sets or removes their
own start and end times, and changes what they say or show, in one approval.
Each entry names one ad and only the settings that change. Status stays with
`meta_ads_update_status` and ad set dates with `meta_ads_update_ad_sets`.

| Setting                                                                         | Meta field                                                                                                          |
| ------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| `name`                                                                          | `name`                                                                                                              |
| `start_at`, `end_at` (`YYYY-MM-DDTHH:MM` in the account's time zone, or `none`) | `ad_schedule_start_time`, `ad_schedule_end_time` as ISO 8601 with the account's offset; `none` sends an empty value |
| `creative` (only the parts that change)                                         | `creative` as a new inline creative, plus `conversion_domain` when the ad set's promoted object has a pixel         |

`operations/edit_ad.py` holds the rules, checked against the ad and its ad
set as they are now:

- Archived and deleted ads take only a new name.
- Ad times need a sales or app promotion campaign (`OUTCOME_SALES` or
  `OUTCOME_APP_PROMOTION`, read from the ad set), because Meta offers them
  only there.
- A new start can't be in the past and a new end must be in the future. The
  end must come after the start, compared on the values after the change.
- A new start can't be before the ad set starts, and a new end can't be
  after the ad set ends.

The tool works like [Editing ad sets](#editing-ad-sets), through
`update_fields`:

1. Approval display re-reads each ad and its ad set, applies the rules, and
   dry-runs each change that passes and isn't already set. `_checks`, by ad
   ID, holds each setting's current value (`before`), the values checked
   (`requested`), the problems, the account's `time_zone`, and the ad set's
   start and end as local times (`ad_set_schedule`).
2. The card opens with the "Changes take effect straight away" banner, which
   names the account's time zone, then one row per ad, laid out like the
   Edit Ad Sets card: each new value with its current setting under it, the
   name across both columns. Times are optional fields, as End Date is on
   Edit Ad Sets: emptying one sends `none`. An "Ad Set Runs" line shows the
   ad set's schedule the times must fit. Every value is editable, an ad can
   be switched off, and a problem blocks approval only while the card shows
   the values it was found for.
3. After approval, the tool refuses any ad or setting the agent didn't
   propose, and refuses the run while the account has used 75% or more of
   Meta's hourly request allowance. It reads and checks every ad again and
   dry-runs again; any problem stops the account before anything is sent.
4. An ad whose changed settings differ from the approved card's `before`
   values fails with `CHANGED_SINCE_APPROVAL`. Ads already at the requested
   values are skipped as `already_set`.
5. Pending evidence records each ad's ID, name, and the before and requested
   values, with names as approved because ad names are public.
6. A checkpoint records each ad ID before its single `POST /{ad_id}`, sent
   in order without retry.
7. The tool reads the changed ads again. An ad is `updated` only when every
   changed setting reads back as requested, with times compared to the
   minute in the account's time zone.

Each result row has the ad, its settings with `before`, `requested`, and
read-back `after` values, and the outcome; the result carries the account's
`time_zone`. An ad with a new creative also has `creative`: the parts that
changed, the creative IDs before and after, and the review and delivery
status read back. The tool has a 300-second timeout, supports Code Mode, and is
listed in the spend policy test.

#### Changing an ad's creative

Meta doesn't edit creatives in place: `POST /{creative_id}` takes only a
name and status. A new creative is attached to the same ad, so the ad keeps
its ID, history, and results. The agent sends only what changes:
`primary_text`, `headline`, `description` (or `none`), `link`,
`call_to_action`, `url_tags` (or `none`), `media`, `vertical_media` (or
`none`), `thumbnail`, `cards` (every card, replacing the current ones),
`post` for existing post ads, and `automatic_changes` (the full list to have
on). New media must already be in the ad account's media library; Files go
through `meta_ads_upload_media` first, so every new creative is dry-run
before approval.

`operations/read_creative.py` reads each ad's creative through the ad
account's ads edge and maps it back into the `create_ads` ad model: image,
video, and carousel ads, the main and vertical versions Praxis builds for
Stories and Reels, and existing post ads. It refuses, naming the reason,
catalogue, partnership, poll, lead, instant experience, and dynamic creative
ads, and any key it doesn't recognise, since a rebuild would lose it. It
keeps, as read, what the ad model doesn't edit: `destination_spec` (so an ad
never moves onto or off a shop), `applink_treatment`, the display link
(`caption`), and every automatic change Meta shows on.

`operations/edit_creative.py` merges the changes into the live content and
validates the result with `MetaAdsAdContent` and `design_problem`, the same
rules as ad creation. It also refuses media from another ad account, a newly
enabled AI-generated change (only new ads, which start off, take one),
dropping the vertical version of an asset feed ad (Meta won't turn one back),
a video without a thumbnail, and a change that leaves the creative as it is.
`creative_spec()` then builds the creative. Changes the card doesn't offer
stay as Meta has them; offered ones follow `automatic_changes` when it's
sent.

The card shows the parts that change and the ad editor from ad creation for
the new version. Its preview tabs add **Live Now**, the ad as it runs today.
Edits on the card are sent as the parts that differ from the live creative.
The card lists the notes from `edit_impact.creative_notes`: the ad goes back
into review and keeps running with the old version meanwhile, learning
restarts, likes and comments stay with the old version (or come from the new
post), the shop note when the live destination is `WEBSITE_AND_SHOP`, and
which automatic changes turn on or off.

The approved card's `before` holds the ad's `creative_id`; a different
creative at preparation fails the ad with `CHANGED_SINCE_APPROVAL`.
`update_fields` takes `replaces` for settings whose new value is only known
after the send: an ad with a new creative is `updated` only when its
`creative_id` reads back different. An unclear reply to any edit is never
resent; the read-back marks it `updated` when it shows the change, and it
stays `unverified` otherwise. Pending evidence records the requested
creative changes as approved, since ad text is public.

Whether an empty value removes an ad's own time, the time zone Meta applies
and reads back, the minimum length, edits after an ad starts, and whether
ads in legacy Advantage+ campaigns accept updates haven't been checked
against a live account. Neither have inline creatives on `POST /{ad_id}`,
whether the old version keeps delivering during review, the read shape of
an existing creative (`destination_spec`, labels, and the keys Meta adds on
read), and the creative field list. Meta's dry run is the backstop until
then. See [Live qualification record](#live-qualification-record).

### Editing targeting

`meta_ads_update_targeting` changes who up to 20 existing ad sets reach, and
where their ads show, in one approval. The agent describes each change as additions and removals,
never as a whole targeting spec:

| Argument                                                                                                                                      | What it changes                                                                                                                                    |
| --------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| `add_locations`, `remove_locations`, `add_excluded_locations`, `remove_excluded_locations`                                                    | Places in `geo_locations` or `excluded_geo_locations`; additions take places from `meta_ads_search_targeting`, removals take `{kind, key}`         |
| `location_types` (`home_or_recent` or `home`)                                                                                                 | `geo_locations.location_types`                                                                                                                     |
| `age_min`, `age_max` (13 to 65; `age_max: "none"` for 65+)                                                                                    | `age_min`, `age_max`                                                                                                                               |
| `genders` (`all`, `men`, or `women`)                                                                                                          | `genders`                                                                                                                                          |
| `languages` (locale keys, or `all`)                                                                                                           | `locales`, replaced whole                                                                                                                          |
| `detailed` (groups, or `none`), or `add_detailed_items` (`group` 1 to 5, one past the last starts a group) and `remove_detailed_items` (keys) | `flexible_spec`                                                                                                                                    |
| `add_audiences`, `remove_audiences`, `add_excluded_audiences`, `remove_excluded_audiences`                                                    | `custom_audiences`, `excluded_custom_audiences`                                                                                                    |
| `advantage_audience`                                                                                                                          | `targeting_automation.advantage_audience`                                                                                                          |
| `eu_payer`, `eu_beneficiary`                                                                                                                  | `dsa_payor`, `dsa_beneficiary`                                                                                                                     |
| `placements` (`automatic`, or `manual` with `positions` and `devices`), or `remove_platforms` and `remove_positions`                          | `publisher_platforms`, the `*_positions` lists, and `device_platforms`; removals from automatic placements start from every position Praxis offers |
| `inventory_filter` (`facebook` and `audience_network`: `expanded`, `moderate`, or `limited`)                                                  | `brand_safety_content_filter_levels` as `FACEBOOK_` or `AN_` with `RELAXED`, `STANDARD`, or `STRICT`                                               |

Adding something already there, or removing something that isn't, is an
error, which checks the agent's picture of the ad set. Audiences must come
from the ad set's ad account and be listed by its `customaudiences` edge.

`POST /{adset_id}` with `targeting` replaces the whole spec, so the tool
reads it and writes it back whole. `operations/targeting_reader.py` maps
the spec into the typed draft from [The targeting draft](#the-targeting-draft),
section by section. Each section owns some spec keys: locations
(`geo_locations`), excluded locations, ages, genders, languages, detailed
targeting, audiences, excluded audiences, Advantage+ audience, placements,
and inventory filter. A
section holding a shape the draft can't express, such as a pin
(`custom_locations`), a market, an excluded `location_types`, a city radius
outside the draft's bounds, a `flexible_spec` group with job titles, a
position outside the Create Ad Set list (such as Facebook `video_feeds`), a
`*_positions` key for another platform, or automatic placements limited to
one device, is unmodelled. A platform without a positions list reads as all
of its positions. `write_targeting` writes only the changed sections from
the draft, and placements only when they differ from the ones read, so an
unchanged platform keeps Meta's form. Every other key, including keys
Praxis doesn't model at all, goes back exactly as Meta returned it. A change to an unmodelled
section is refused before approval, naming what it holds; changes to other
sections of the same ad set go ahead.

`operations/edit_targeting.py` applies the operations and checks:

- Archived and deleted ad sets, and ad sets in legacy Advantage+ shopping or
  app campaigns, are refused.
- `targeting_problems` runs on the draft after the change against the
  campaign's special ad categories. Only problems the change introduces
  block it. Turning Advantage+ audience off on a special-category ad set
  is refused, and when such an ad set's spec doesn't state the flag, the
  change states it, with a note.
- An ad set that newly reaches the EU needs `eu_payer` and
  `eu_beneficiary` in the same entry, unless it already has both or the
  account has defaults (`default_dsa_payor` and `default_dsa_beneficiary`).
  Names for an ad set that doesn't reach the EU are refused.
- Instagram `explore` and Messenger `story`, which v26 rejects or drops on
  update, are removed from the spec before any write, with a note. An ad
  set left with no positions on a platform it uses is refused.
- Removing a platform or position the ad set doesn't show ads on, or every
  placement, is refused. Switching from automatic to manual placements adds
  "Manual placements usually cost more and stop this campaign qualifying as
  Advantage+" when the campaign's `advantage_state` isn't `DISABLED`;
  switching to automatic notes that ads without a vertical version may show
  cropped.
- An Audience Network inventory filter on an ad set without Audience
  Network placements is refused. The tool reads the ad account's
  `brand_safety_content_filter_levels`, and a level looser than the
  account's is refused with "The ad account's inventory filter is stricter;
  change it in Brand Safety settings". When that read fails, Meta's dry run
  is the check.

The tool works like [Editing ad sets](#editing-ad-sets), through
`update_fields`:

1. Approval display re-reads each ad set, its campaign, its full spec
   (`act_{id}/adsets?fields=id,targeting`), and the audiences it uses or
   adds, applies the change, and dry-runs the whole spec with
   `execution_options=["validate_only"]`. Under `_checks` by ad set ID it
   adds the draft before and after, each section's fingerprint, the
   unmodelled sections, the problems, and notes: "This restarts learning"
   when the ad set has `learning_status`, a possible ad review, EU defaults
   in use, and Meta's estimate before and after from `reachestimate` with
   the whole spec. Estimates share a 20-second budget; past it, the card
   says so. An estimate under 100,000 people adds a note that it may limit
   delivery. `requested` is the entry as proposed.
2. The card is a table with one row per ad set, and an Audience column with
   the estimate after the change, its percentage move, and "Now" the current
   estimate (or "Meta estimates again when you approve"), under a footnote
   that the figures are Meta's monthly estimates. Edit opens the ad set in a
   modal. The modal shows one line under the title with Meta's estimated
   audience after the change, its percentage move, and the estimate now, then
   the targeting in rows laid out like the Create Ad Set card: **Locations**,
   **Age and Gender**, **Interests**, **Audiences**, **Widen Audience**,
   **Placements**, and **EU Transparency**, each with a "Current Setting"
   line. **Placements** shows only for a proposed placement or filter change.
   Its summary is the **Where** sentence, ending with the inventory filter
   ("Moderate inventory filter"); proposed placements are editable with the
   Create Ad Set placement controls, which send them as one `placements`
   value, and proposed filters with a level picker. Places and audiences are
   fully editable: the operator removes any place or audience with its chip,
   undoes a removal with **Keep**, restores a dropped proposal with
   **Restore**, and adds or excludes more through the same location and
   audience searches as Create Ad Set. A list Praxis can't model, such as one
   with pins, shows a note instead. Interests work the same way: the operator
   removes any interest, undoes a removal, restores a dropped proposal, and
   adds others from a search, all shown by group. An added interest joins the
   group the agent used, or the first. A proposed replacement of every
   interest or language can be dropped and restored; proposed ages, genders,
   location types, Advantage+ audience, and EU names are editable with the
   Create Ad Set controls (`lib/targeting-edit.ts` shares their options). A
   problem blocks approval only while the entry matches `requested`.
3. After approval, the tool refuses any ad set or setting the agent didn't
   propose (`placements`, `remove_platforms`, and `remove_positions` count as
   one setting); places, single interests, and audiences may differ, because
   the card edits them and the checks that follow cover them. It refuses the
   run while the account has used 75% or more of Meta's hourly request
   allowance, then reads, checks, and dry-runs again. Any problem stops the
   account before anything is sent.
4. An ad set whose changed sections now differ from the fingerprints on the
   approved card fails with `CHANGED_SINCE_APPROVAL` and isn't sent.
5. Pending evidence records each ad set's ID, name, changed sections,
   operation counts, how EU names were given, and each section before and
   requested as keys, never audience or interest names.
6. A checkpoint precedes each `POST /{adset_id}`, sent once, in order,
   without retry.
7. The tool reads each spec back and compares the changed sections by keys
   (`section_values`). A disagreeing section fails the ad set with
   `SETTING_NOT_CONFIRMED`; a lost reply or failed read is `unverified`.

Each result row has the draft before and as requested, each changed
section's keys before, requested, and read back, and the outcome. The tool
has a 300-second timeout, supports Code Mode, and is listed in the spend
policy test.

Whether `targeting` on update replaces the whole spec, the read shapes of
`zips`, `regions`, and `flexible_spec`, whether Meta echoes
`location_types` in `excluded_geo_locations`, whether a targeting change
sends ads back to review, `reachestimate` latency with a whole spec, the
explicit Advantage+ audience rule on updates, an update to an ad set
that still reads back with `explore`, the inventory filter values, the ad
account's `brand_safety_content_filter_levels` read, whether a stricter ad
set filter is accepted, and whether Meta reads placements back as sent
haven't been checked against a live account. Meta's dry run is the backstop until then.

### Uploading media

`meta_ads_upload_media` uploads 1-20 workspace Files to the media library of
one ad account. Agents can't name accounts, so the upload goes to the one
writable Meta account in Active Context; with none or several, the agent is
asked to have the operator select exactly one. It defaults to approval and,
unlike other Meta writes, supports **auto**, because it sends workspace
content to Meta without setting up spend. It supports Code Mode and has a
600-second timeout. A script's own time limit is shorter, so agents are told to
upload a large video in a direct call with one File.

Files must follow Meta's media policy:

- Images are JPEG or PNG, at most `META_ADS_IMAGE_MAX_UPLOAD_BYTES`
  (default and maximum 30 MB).
- Videos are MP4 or MOV, at most `META_ADS_VIDEO_MAX_UPLOAD_BYTES` (default
  1 GB, maximum 4 GB). The workspace video size limit still applies first.
- The extension must match the content type, and empty Files are rejected.

The tool works as follows:

1. Before approval, it checks the account choice, that each File is listed
   once, and each File against the policy, so the agent can correct the
   request.
2. Approval display pins the account and each File's `file_id`,
   `revision_id`, and `content_hash`, and shows name, type, and size with a
   thumbnail of the pinned revision. An unchecked File shows no thumbnail. `files` is a retained review field: an edited list
   blocks approval until the operator selects **Check Files**, which runs
   the policy and pins again. See
   [Retained approval reviews](../tool-dispatch.md#retained-approval-reviews).
3. After approval, a File whose current revision differs from the pin fails
   the account with `source_changed` before anything is sent. A different
   account fails the same way. Auto runs have no pin and use each File's
   current revision.
4. Pending evidence records each File's ID, revision, content type, size,
   SHA-256, and media type. File names aren't recorded. Once Meta's `start`
   reply names a video, its `video_id` and `upload_session_id` are recorded
   as a checkpoint against that File's `media:upload` intent before any bytes
   are sent (see [operation checkpoints](README.md)). If the checkpoint can't
   be recorded, the session is cancelled and nothing is sent. A worker that
   stops mid-upload leaves the video ID in the audit trail, and run recovery
   lists the upload as uncertain with that ID, so the operator can check it
   in Ads Manager rather than uploading again. Ad creation's own uploads
   record the same checkpoint.
5. Files upload in order, one ledger parent each.
   - An image is read whole, its size and SHA-256 checked, and sent in one
     multipart `POST /act_{id}/adimages`. If the reply is lost or unclear,
     the tool looks the image up by the MD5 of its bytes, which is expected
     to be Meta's image hash. A match counts as uploaded with
     `recovered=true`; otherwise the upload is unverified. It is never sent
     twice.
   - A video uses `POST /act_{id}/advideos` in `start`, `transfer`, and
     `finish` phases. The tool streams the stored File in the ranges Meta
     asks for, accepting only the next contiguous range of at most 64 MB, so
     the video is never held whole in memory. It checks the account throttle
     before each range. The SHA-256 and size are
     checked before `finish`. Any failure before `finish`, including a
     changed File or a `start` reply with an invalid video ID, closes the
     storage stream, sends a best-effort `cancel`, and fails the upload:
     nothing is published. A rejected `finish` also sends `cancel`. A known
     account throttle skips the `cancel`. If `finish` is unclear, the tool
     reads the video's status:
     `processing` or `ready` counts as uploaded with `recovered=true`;
     otherwise it sends `cancel` and the upload is unverified.
6. The tool reads uploaded images back by hash, once per distinct hash, and
   gives each File with those bytes the image's details. It reads each video's status
   until it's ready or failed, for up to
   `META_ADS_VIDEO_PROCESSING_POLL_SECONDS` (default 120) in all. Each status
   read is bounded by the time left, with at least 10 seconds for the first
   reads when the wait is 0, and no read starts once it runs out. A failed or
   slow read keeps the upload with its last known state.

Image transfers, video chunks, and `finish` have 120-second read and write
timeouts; connection and pool limits stay at the shared values.

The tool stops work 580 seconds after it starts, which leaves 20 seconds for
cleanup, the audit, and the result. Reaching this deadline isn't a cancellation:
the tool still returns every File's outcome, and the audit records the same ones.

| File when the deadline passes | Outcome |
| --- | --- |
| Already confirmed | Uploaded, with its reference and last known status |
| Before publication, such as during `transfer` | `UPLOAD_OUT_OF_TIME`; the storage stream closes and the session gets a best-effort `cancel` |
| Being published | One lookup of up to 8 seconds by image hash or video ID; unverified when that doesn't confirm it |
| Not started | `NOT_DISPATCHED` |

An upload that was being published is never sent again. Ad creation's own image
uploads stop 180 seconds into the 300-second tool, and ads that need a missing
image are skipped. A campaign launch's uploads stop at its build time limit.

Each result row has the File, its media type, `uploaded`, `processing`,
`failed`, or `unverified`, `recovered`, and, when Meta has it, a
`MetaAdsMediaReference` to pass to ad creation. A video still processing
says to check it with `meta_ads_list_assets` before use; a video Meta
couldn't process is `failed`. A video whose state Meta didn't report stays
`uploaded` with a null `media_status` and says to check it before use. Each
row also has the uploaded `revision_id`, so its thumbnail shows the bytes that
were sent, not a later version of the File. The result card shows each File's
image hash or video ID in a **Media ID** column, which the CSV export
includes.

Terminal evidence adds, per File, the image hash or video ID, `media_status`
(`ready`, `processing`, `failed`, or `unknown`), and `recovered` when an
unclear reply was settled. A failed or unverified File that was started also has
`phase` (`read_file`, `start`, `transfer`, or `publish`), `elapsed_ms`, and
`limit_seconds`, the time left when it started. A published video that Meta then fails to process
stays an applied upload with `media_status` `failed`. A cancelled upload, or
one stopped by an unexpected error, keeps what it proved: a File being
published is unverified, Files already uploaded stay applied, and Files not
reached are not dispatched.

Meta's upload replies, the image hash rule, chunk sizes, the `title` sent on
`finish`, and video processing times are documented or expected behaviour
that hasn't been checked against a live account. Neither have the time limits; see
[Live qualification record](#live-qualification-record).

### Creating ads

`meta_ads_create_ads` creates up to 50 image, video, carousel, or existing
post ads in existing ad sets of one ad account, in one approval. It is
approval-only, supports Code Mode, and has a 300-second timeout. To reuse an
existing ad's creative, see [Copying ads](#copying-ads).

#### Arguments

Each item in `ads` is one design, created once in each of its 1-10
`ad_sets`. The call uses at most 10 ad sets and 50 ads in all, counting each
ad set an ad goes in. One ad set keeps the design's name; several name each
ad `{name} | {ad set name}`. Names must be unique within the call and within
each ad set, so the candidates for a lost create can be looked up by name.

| Format          | Takes                                                                                                              |
| --------------- | ------------------------------------------------------------------------------------------------------------------ |
| `image`         | `media` (library image or workspace image File), `headline`, optional `vertical_media`                             |
| `video`         | `media` (ready library video), `headline`, optional `vertical_media` and `thumbnail` image                         |
| `carousel`      | 2-10 `cards`, each with different media, a `headline`, and optional description, link, button, and video thumbnail |
| `existing_post` | `post` from `meta_ads_list_assets(kinds=["posts"])`; an Instagram post can also take `link` and `call_to_action`   |

Every design but `existing_post` has `primary_text` (1-2,200 characters, at
most 30 hashtags) and an optional `disclaimer` (terms and conditions, offer
details, or disclaimer). Image and video designs also take an optional
`description`; a carousel takes its headline and description on each card.
`page`, `instagram_account`, `link`, `call_to_action`, `url_tags`, and
`status` apply to every ad unless a design sets its own; the Page and
Instagram account apply to the whole call. Links are `https` without credentials, at most 1,000 characters. URL
tags are ASCII `key=value` pairs joined by `&`, at most 512 characters.

An existing post runs unchanged: the post is the creative, so primary text,
headline, description, media, vertical version, thumbnail, cards,
disclaimer, and URL tags are rejected before approval. A Facebook post keeps
its own link and button and ignores the shared ones. An Instagram post uses
its own or the shared link, with the button, when there is one, and runs
without a button otherwise. A Facebook post must come from the call's Page;
an Instagram post needs the call's Instagram account to be the one that
published it.

Up to 20 distinct workspace image Files can be used as media directly; they
follow the [media upload](#uploading-media) policy and are uploaded with the
ads. Videos must be uploaded first and ready. Without a chosen thumbnail, a
video uses the thumbnail Meta prefers, read from `/{video_id}/thumbnails`.

#### Checks before approval

The tool rejects, so the agent can correct the call:

- references from more than one ad account, or an account not selected and
  writable in Active Context;
- ad sets that use dynamic creative, deliver to instant forms, calls, or
  messages, or optimise for leads or conversations (these are pending);
- buttons the ad set's goal doesn't allow: app promotion ad sets take
  `INSTALL_MOBILE_APP` or `USE_APP`, the rest take `LEARN_MORE`, `SHOP_NOW`,
  `SIGN_UP`, `BOOK_NOW`, `CONTACT_US`, `DOWNLOAD`, `GET_OFFER`,
  `GET_QUOTE`, `SUBSCRIBE`, `APPLY_NOW`, `ORDER_NOW`, `BUY_NOW`,
  `WATCH_MORE`, or `NO_BUTTON`. `LEARN_MORE` is the default. Meta's dry run
  is the final check;
- a vertical version in an ad set whose manual placements include neither
  Stories nor Reels;
- videos that aren't ready, and Files that are videos or fail the media
  policy;
- a post from another Page or Instagram account than the call's, and an
  Instagram post whose reference says Meta won't boost it;
- a Page the ad account can't advertise as, or an Instagram account that
  isn't connected to it. This is the validator's one read from Meta
  (`check_identities_before_approval`). The approval card re-reads both, so
  without it the card would have no details and the agent no error to act on.

#### Automatic changes

`creative_features.py` lists every automatic change as data: its Meta field,
a label and description, the formats it applies to, and whether it is
AI-generated. Every creative sends every entry, off unless the operator turns
it on, along with these explicit values:

- `contextual_multi_ads` (multi-advertiser ads), off;
- `destination_spec.destination_type` `WEBSITE_AND_SHOP_OPT_OUT`;
- product tags off for image ads and carousels;
- `format_transformation_spec` with no data sources for every format;
- music (`asset_feed_spec.audios`) `OPTED_OUT` for image ads and carousels;
- carousel `multi_share_optimized` and `multi_share_end_card` false;
- headline, description, and every card's headline and button, so Meta
  scrapes nothing from the landing page and adds no default button. An empty
  description is sent as a single space, as Meta's asset feed guide
  documents.

An existing post sends `object_story_id` for a Facebook post, or
`source_instagram_media_id` with `instagram_user_id` and the Page as
`object_id` for an Instagram post, plus a top-level `call_to_action` when an
Instagram post has a link. It sends the full feature list,
`contextual_multi_ads`, `destination_spec`, and `format_transformation_spec`,
all off, and nothing image- or carousel-specific. Of the offered changes,
only multi-advertiser ads applies to posts, because it leaves the post as it
is. Placement customisation doesn't work with existing posts, so a post has
no vertical version.

Carousels leave `portrait_customizations.carousel_delivery_mode` to Meta, so
Meta may show fewer cards in Instagram Stories. The fixed alternative,
`fixed_num_cards`, made Meta refuse every carousel whose placements weren't
Instagram Stories alone (live, 14 December 2026).

Single images keep `use_flexible_image_aspect_ratio` true, so they show at
their own shape. Catalogue features, site links, catalogue items, and keys
Meta's create reference names without describing are always off and not
offered. `media_sourcing_spec` is never sent because it has no opt-out key.

`automatic_changes` names the changes to turn on; each applies only
to the formats listed for it. When any AI-generated change is on, every ad is
created paused, because Meta asks for those ads to be previewed first.

Two defaults that Meta added in v27.0 don't reach what we build:

- **Catalogue items (Product showcase).** From v27.0, Meta may turn on
  `product_extensions` for a creative that doesn't set it, when a catalogue
  product set matches the ad. Every creative we build sends it with
  `OPT_OUT`, so Meta has no gap to fill.
- **Reach more people on other mobile devices.** From v27.0, a new Sales ad
  set whose targeting has `user_device` or `user_os` gets
  `targeting_automation.individual_setting.device` set to 1 unless the
  request sends 0. Placements send only `device_platforms`, never
  `user_device` or `user_os`, so no ad set we create qualifies. A targeting
  edit keeps every `targeting_automation` key it read, so it doesn't drop
  `individual_setting`.

Meta says both defaults reach every API version about 90 days after
v27.0's release. Live qualification reads both back.

#### Vertical versions

A `vertical_media` turns the creative into placement customisation:
`asset_feed_spec` with `optimization_type` `PLACEMENT`, both assets labelled,
and two rules. The first, at priority 1, shows the vertical version in
Facebook and Instagram Stories and Reels. The second, at priority 2, covers
every platform and shows the main version everywhere else. Text, link, and
button are the same in both. Meta adds switched-off settings
(`additional_data`, `reasons_to_shop`, `shops_bundle`) when the ad is read
back. `read_creative.py` accepts those while they're off, so the ad stays
editable. With no Instagram account chosen, Meta adds one for the Page.

#### Approval display

Approval display hydrates the Page, Instagram account, every ad set (status,
delivery status, goal, budget, and placements), library media, and posts
through their resolvers, and pins each workspace File's revision. Posts are
keyed `{source}:{post_id}` under `_posts`, so the card shows Meta's own text,
picture, and link rather than the agent's copy. It also records the offered
automatic changes and the button lists.

With one ad, the card shows the ad beside its fields. The preview is always
on screen and follows each edit, with a tab for Feed and one for Stories and
Reels. The button under it changes the image or video for the tab on show;
the Stories and Reels tab also adds or removes the 9:16 vertical version.
Beside it are the primary text, headline, description, website link, button,
and ad name, each with its character count and checks. Below, one row each
for **Ad Set**, **Posting As**, **URL Tags**, and **Automatic Changes** shows
the current value, with a button that opens it in a modal.

With more than one ad, the card lists what every ad shares first: **Posting
As**, **Link and Button**, **URL Tags**, and **Automatic Changes**. The ads
follow in a table with each ad's media, format, headline, and check in a few
words. Above 6 ads, the table adds a search, an ad set filter, and **Needs
Attention**. Choosing an ad opens the same editor in a modal, with arrows to
the ads before and after it, plus its ad sets (chips to remove, a search to
add). The link and button edit the shared values, and say how many ads share
them, until **Use a different link, button and URL tags for this ad** gives
the ad its own copy. Per-ad values that only repeat the shared ones are
removed from the display arguments, and again at run time for ads the
operator didn't edit, so a later shared edit reaches those ads.

One Paused or Active choice for every ad comes last. Choosing it sets the
shared status and clears each ad's own. While an AI-generated setting is on,
the choice is locked to paused and says why. The note beside it names, per ad
set, whether the ads would start spending once Meta approves them, naming the
budget.

The approval card's own fields would repeat these controls, so the presenter
keeps only the Page and Instagram account (`visibleFields`) and places them
under **Posting As** (`renderFields: "summary"`). They stay mounted while the
modal is closed, so their checks still hold approval.

Automatic Changes lists every change Meta offers in three groups, with an AI
badge on AI-generated ones, a format tag on those that apply to only some
formats, and Turn All Off.

Carousel cards open one at a time to edit their media, text, link, and
button, and can be moved up or down, removed down to 2, or added up to 10.
The media chooser lists the account's library through the `meta_ads_media`
resolver and, for images, JPEG and PNG workspace Files through the `file`
resolver, including a new upload. Video ads take ready library videos only.
An ad's ad sets are searched through the `meta_ads_ad_set` resolver, declared
on the `ads` field. A File the agent proposed is pinned to the revision
shown; one chosen on the card is uploaded as it is at approval.

Errors Meta would reject block approval, as do repeated card media, fewer than
2 or more than 10 cards, and an unready video. Recommended lengths, narrow
images, a vertical version that isn't 9:16, and more than 5 cards are
warnings. An existing post shows as it runs: its text as plain text, its
picture, a link to the post, and, for an Instagram post with a link, the
button. It offers only its name, ad sets, and status and, for an Instagram
post, the link and button. A post the server couldn't find for the account, or
an Instagram post Meta won't boost, blocks approval.

`ads` and `automatic_changes` are `structured` approval fields: the card
sends the whole edited value, and the server checks it against
`MetaAdsCreateAdsRequest` (see
[Entity and record editors](../tool-dispatch.md#entity-and-record-editors)).
`ads` declares the `meta_ads_media`, `file`, and `meta_ads_ad_set` entity
kinds, which lets the card look them up, including the ad sets of each ad.

#### Media previews

The `meta_ads_media` preview kind shows a library image or video picture, or
a Page's or a post's picture, in the browser, which the content security
policy otherwise blocks. The web client asks the conversation preview route
(`/integrations/conversations/{id}/previews/meta_ads_media`) with the ad
account ID as `scope_id` and a `ref` of `image_<hash>`, `video_<id>`, `page_<id>`,
`post_<page_id>_<post_id>`, or `igpost_<instagram_user_id>_<media_id>`; the
connection route is refused, because a preview needs the conversation's ad
account. An image is read by hash from the account's `adimages` edge. A video
must be among the account's 500 most recent videos, so a video from another
account can't be shown through this one, and its preferred thumbnail is used.
A Page must be one the account can promote, and its 128-pixel picture is used.
A post must be among the 100 most recent posts of a Page or Instagram account
the account can use, and its picture is used.

The API downloads the picture only from Meta's HTTPS hosts, without
following redirects or sending the token, up to 8 MB; an image over that
falls back to Meta's 128-pixel copy. The download and re-encoding are shared
with Google Ads in `services/integrations/previews/images.py`. Pillow decodes it, refuses anything over
50 million pixels or not JPEG, PNG, WebP, or GIF, and re-encodes it as a JPEG
at most 720 pixels on its long side. The response is a
`data:image/jpeg;base64,` URL with `width` and `height`, so no Meta address
reaches the browser.

#### Execution

After approval, the tool:

1. Requires the approved account. Ad sets and media may differ from the
   proposal, because the card can change them; the next step re-reads all of
   it.
2. Re-reads the ad sets through the account's edge (one outside the account
   isn't found and is refused) and applies the checks above to their live
   state,
   confirms the account can still advertise as the Page and Instagram
   account, confirms library images exist in this account and videos are
   among its recent videos and ready, re-reads each post through its Page or
   Instagram account and refuses an Instagram post Meta won't boost, reads
   video thumbnails, and checks each File is in the workspace. A File the
   agent proposed must still match its pin.
3. Keeps each ad set within Meta's 50 ads, counting every ad that isn't
   deleted, and refuses a name already used in the ad set.
4. Sends every ad without workspace Files to `POST /act_{id}/ads` with
   `execution_options=["validate_only"]`, four at a time. Any rejection
   stops the call before anything is created and names each rejected ad
   with Meta's reason.
5. Records pending evidence: per ad, its ad set, format, status, button,
   link domain, media IDs or post, automatic changes turned on, and a
   SHA-256 of each text field. Ad text and full links aren't recorded.
6. Uploads workspace Files as in [media upload](#uploading-media). An ad
   whose image didn't upload fails without being sent. Ads with uploaded
   images are then checked with a dry run; a rejection stops every ad.
7. Creates each ad with `POST /act_{id}/ads`, the creative inline, status
   always explicit, and `conversion_domain` when the ad set's promoted
   object has a pixel and the ad has a link. A post ad has no link to take a
   domain from, so the validator refuses a Facebook post, or an Instagram post
   without a link, in an ad set with a pixel instead of guessing one. Four run at a time, and later
   ads continue after a failure. A create is sent once. A lost or unclear reply leaves the ad
   unverified. One lookup for the name in the ad set, created since the attempt, names up to
   five candidates in the row's message, for the operator to check; a same-name ad could be
   someone else's, so it never counts as created. After an unverified or throttled create, no
   queued ad is sent; it fails as `NOT_DISPATCHED`. A launch also stops queued ads once its
   time limit passes.
8. Reads every new ad back through the account's ads edge with its delivery
   status, review feedback, preview link, and creative. A failed read keeps
   the ad created with `verified=false`.

`conversion_domain` keeps the link's last two host labels, or three under a
country code with a common second level such as `co.uk`. There's no public
suffix list, so Meta's dry run checks the result.

`operations/create_objects.py` holds the creation rules: `validate_create`
(dry run), `create_object` (one send, with a candidate lookup after a lost
reply), and `read_created`.
`create_object` posts to the account's edge, or to another path such as
`{ad_id}/copies`; the name lookup always reads the account's edge.

#### Results

Each row has the ad, its ad set, format, requested status, `created`,
`failed`, or `unverified`, `verified`, the ad and creative IDs,
Meta's delivery status, a review state (`in_review`, `approved`,
`rejected`, `with_issues`, or `unknown` while the ad is paused), up to five
review reasons, and a preview link kept only when it is `https` on
`facebook.com`, `www.facebook.com`, or `fb.me`. When Meta shows an automatic
change on that the approval left off, the row lists it and says to check the
ad in Ads Manager. Uploaded Files have their own rows. The card links each
ad to Meta's preview and Ads Manager, and closes with the next step, such as
turning ads on once Meta approves them.

The dry-run and create replies, the feature keys and explicit values Meta
accepts per format, including for existing posts, reading posts and their
boost eligibility, the empty description, the placement rules, preferred
thumbnails as `image_url`, the preview link field and host, review feedback
shapes, and timing for 50 ads are documented or expected behaviour that
hasn't been checked against a live account; see
[Live qualification record](#live-qualification-record).

### Copying ads

`meta_ads_copy_ads` copies up to 50 existing ads into other ad sets of the
same ad account, in one approval, with at most 10 target ad sets. A copy
keeps its source ad's creative: media, text, link, button, and automatic
changes. To change any of those, create new ads instead. The tool is
approval-only, supports Code Mode, has a 300-second timeout, and is listed in
`test_spend_policy.py`.

Each item in `copies` names a source ad, a target ad set, an optional `name`,
and `status` (`paused` by default, or `active`). All references must be in one
ad account; an ad can't be copied into its own ad set, or into one ad set
twice in a call.

The approval card reads each source ad through the account's ads edge and
shows its picture through the `meta_ads_media` preview kind, a primary-text
excerpt of up to 125 characters, its format, and the automatic changes its
creative has on. The excerpt is approval display data only: it isn't returned
to the agent or recorded in audit evidence. The card edits each copy's target
ad set, name, and status, removes copies, adds a copy of a proposed ad into
another ad set (`copies` declares the `meta_ads_ad_set` entity kind), and
states what `active` means for each target ad set, as the
ad creation card does. A source with an AI-generated change on is always
copied paused.

After approval, the tool:

1. Requires the approved account and that every copy's source ad is one the
   agent proposed; any other source is refused. Target ad sets may change.
2. Re-reads the source ads and target ad sets through the account's edges,
   and refuses archived, deleted, dynamic creative, lead, and messaging ad
   sets, as ad creation does.
3. Keeps each target ad set within Meta's 50 ads, and refuses a copy whose
   source name or new name is already used there, by an existing ad or by
   another copy in the call. A copy keeps the source's name until it is
   renamed, so both names must be free for a lost reply's candidates to be
   looked up.
4. Records pending evidence: per copy, the source ad ID, target ad set,
   status, the automatic changes the source has on, and whether it is
   renamed. Ad text isn't recorded.
5. Sends `POST /{ad_id}/copies` with `adset_id`, an explicit
   `status_option` (`ACTIVE` or `PAUSED`), and
   `rename_options={"rename_strategy":"NO_RENAME"}`, four at a time. Later
   copies continue after a failure. A copy is sent once; a lost or unclear
   reply is unverified, with candidates from one lookup for the source's name
   in the target ad set, created since the attempt.
6. For a copy with a new name, records the copied ad ID as an audit
   checkpoint, then sends `POST /{copied_ad_id}` with the name. A checkpoint
   that can't be recorded stops the run before the rename. A rename that
   fails leaves the copy in place under the source's name.
7. Reads every copy back through the account's ads edge, as new ads are
   read back.

There's no dry run: Meta doesn't document `execution_options` on `/copies`,
and a dry run Meta ignored would make a real copy. Each result row has the
copy's name, source, target ad set, requested status, whether an AI
enhancement forced it paused, `copied`, `failed`, or `unverified`,
`verified`, the new ad ID, review state, review reasons, the
preview link, and any automatic change Meta shows on the copy that its source
doesn't have.

### Creating campaigns

`meta_ads_create_campaign` creates one campaign in one approval, paused
unless `status` is `active`. It's approval-only, supports Code Mode, has a 120-second timeout,
and is listed in `test_spend_policy.py`. It takes no account argument: the
campaign goes in the one writable ad account selected in Active Context, and
the tool asks for exactly one when more are selected. Ad sets are then
created in it with `meta_ads_create_ad_set`, and nothing runs until it's
turned on with `meta_ads_update_status` unless it was created active.

#### Arguments and checks before approval

- `name`, up to 400 characters.
- `status`: `paused` (the default) or `active`, sent as the campaign's
  `status`. Active lets the campaign deliver as soon as an active ad set and
  ad exist in it.
- `objective`: `sales`, `leads`, `traffic`, `engagement`, `awareness`, or
  `app_promotion`, sent as Meta's `OUTCOME_*` objective. `buying_type` is
  always `AUCTION`.
- `budget.mode`: `campaign_daily` (the default) or `campaign_lifetime` with
  an `amount`, which gives the campaign a shared budget; or `ad_set`, which
  leaves budgets to each ad set and needs `share_between_ad_sets`, sent as
  `is_adset_budget_sharing_enabled`. Meta requires that field without a
  campaign budget and refuses it with one, so it's sent only in `ad_set`
  mode. A lifetime budget needs `end_date`.
- `bid_strategy`: `highest_volume` (`LOWEST_COST_WITHOUT_CAP`, the default),
  `cost_per_result_goal` (`COST_CAP`), `bid_cap`
  (`LOWEST_COST_WITH_BID_CAP`), or `roas_goal` (`LOWEST_COST_WITH_MIN_ROAS`).
  It's always sent, because Meta's own default needs a bid on every ad set.
  `roas_goal` needs a sales campaign with a campaign budget. The map lives in
  `tools/schemas/budgets.py`, shared with ad sets.
- `special_ad_categories`: `housing`, `employment`,
  `financial_products_services`, or `online_gambling_and_gaming`, each with
  ISO-2 countries, sent as `special_ad_categories` and the union of countries
  as `special_ad_category_country`. Political, election, and social issue
  campaigns are refused, because they need a Page authorisation Praxis
  doesn't manage. The tool description tells the agent to ask the operator
  rather than infer a category.
- `start_date` and `end_date` in the account's time zone, through
  `tools/utils/schedule.py`, sent as `start_time` and `stop_time`.
- `spend_limit`, the most the campaign can ever spend, sent as `spend_cap`.

#### Approval display

The card reads the account's currency, time zone, `min_daily_budget`, and
`min_campaign_group_spend_cap`, and states the campaign as sentences: the
objective in plain words (`lib/objectives.ts`), the budget with Meta's
daily flexibility note and the account minimum, the bid strategy and what
each ad set will need, any special category, and the schedule. The name and
status are always shown; objective, budget, bidding, schedule (with the
spending limit), and special ad category are one-line rows that open one at a
time. Approval is blocked when the name is empty, an amount is malformed, or a
daily budget or spending limit is under the account's minimum. Every setting is editable, including status, objective,
the whole `budget` (mode, amount, sharing), bid strategy, and categories; the
tool checks the edited request whole and again against the live account.

#### Preparation and execution

After approval, the tool requires the approved account, then checks the
edited request as it stands:

1. Re-reads the account. A disabled or closed account is refused, as is a
   daily budget under `min_daily_budget`, a lifetime budget under the
   minimum for each day, and a spending limit under
   `min_campaign_group_spend_cap`.
2. Refuses a name already used by an undeleted campaign in the account, so
   a lost reply's candidates can be looked up by name.
3. Builds the body with `status` (`PAUSED` unless active) and asks Meta to
   check it with `validate_only`; a rejection creates nothing.
4. Records pending evidence: objective, budget mode, money in minor units,
   currency, bid strategy, category keys and countries, and schedule.
5. Sends `POST /act_{id}/campaigns` once. A lost or unclear reply is
   unverified, with candidates from one lookup for the name across the
   account, created since the attempt.
6. Reads the campaign back through the account's edge and compares the
   objective, bid strategy, budget and spending limit with the body sent
   (`settings_differences` in `operations/object_run.py`). A difference leaves
   the campaign created but `verified=false`, names each one in the message,
   records `settings_differ` in its ledger effect, and audits it unverified.

The result has the campaign's outcome (`created`, `failed`, or
`unverified`), `verified`, its ID, effective status, and the
read-back campaign reference, ready for `meta_ads_create_ad_set`.
`advantage_state_info` isn't read back, because a new campaign has no ad
sets to qualify it.

### Creating ad sets

`meta_ads_create_ad_set` creates one ad set in an existing campaign in one
approval, paused unless `status` is `active`. It's approval-only, supports Code Mode, has a
120-second timeout, and is listed in `test_spend_policy.py`. Ads can then be
created in it with `meta_ads_create_ads`, and nothing runs until it's turned
on with `meta_ads_update_status` unless it was created active. The campaign is
the one thing the card can't change.

#### Goals

`goal` is a plain key from the goal table in `goals.py`. Each key maps to one
objective, optimisation goal, destination, promoted asset, and minimum-budget
kind. The table holds only the combinations Meta's mapping table confirms:

| Goal                                     | Campaign objective | Meta settings                                    | Needs                                                     |
| ---------------------------------------- | ------------------ | ------------------------------------------------ | --------------------------------------------------------- |
| `reach`, `impressions`, `ad_recall_lift` | Awareness          | `REACH`, `IMPRESSIONS`, `AD_RECALL_LIFT`         | `page`                                                    |
| `link_clicks`, `landing_page_views`      | Traffic            | `LINK_CLICKS`, `LANDING_PAGE_VIEWS` to a website | nothing                                                   |
| `post_engagement`                        | Engagement         | `POST_ENGAGEMENT`, `ON_POST`                     | nothing                                                   |
| `page_likes`                             | Engagement         | `PAGE_LIKES`, `ON_PAGE`                          | `page`                                                    |
| `app_installs`                           | App promotion      | `APP_INSTALLS`                                   | `app` and `app_store`                                     |
| `website_conversions`                    | Sales              | `OFFSITE_CONVERSIONS`, `WEBSITE`                 | `pixel` with `conversion_event` or `custom_conversion_id` |

Messenger and WhatsApp traffic, lead, and conversation goals are left out,
because ad creation can't fill those ad sets. Other combinations stay out
until a live dry run confirms them. Every ad set bills on
impressions, except `link_clicks` with `pay_per_click`, which bills on link
clicks. `apps/web/src/integrations/meta_ads/lib/goals.ts` holds the card's copy,
keyed identically. Ad set references carry `goal` when an ad set's settings
match a row.

#### Arguments and checks before approval

Besides `campaign`, `name` (up to 400 characters), `goal`, and `targeting`
(the [targeting draft](#the-targeting-draft)), the tool takes:

- The promoted asset the goal needs, and no other: `page`, `pixel` with
  `conversion_event` (such as `PURCHASE`) or `custom_conversion_id`, or
  `app` with `app_store` (`google_play` or `app_store`).
- `placements`: automatic by default (no placement fields sent), or manual
  with positions from a closed list and `devices`. Automatic placements run
  on every device, so a device limit needs manual placements; the card
  resets devices when the operator switches to automatic. The list leaves out
  Facebook video feeds, Instagram Explore, and Messenger Stories.
- `budget` (`daily` or `lifetime` with an amount) only when the campaign has
  no budget of its own. A lifetime budget needs `end_date`, and a campaign
  whose ad sets share budgets needs a daily one. Under a campaign daily
  budget, `min_daily_spend` and `max_daily_spend` are optional.
- Bids follow the campaign's strategy. `bid_strategy` is accepted only when
  the campaign sets none; it's then sent on the ad set, defaulting to
  `highest_volume`. `bid_cap` and `cost_per_result_goal` need `bid_amount`;
  `roas_goal` needs `min_roas`, sent as `bid_constraints.roas_average_floor`
  (the ratio times 10,000, unverified live); `highest_volume` takes neither.
- `start_date` and `end_date` as `YYYY-MM-DD` in the account's time zone.
  `tools/utils/schedule.py` turns them into the start of the first day and
  the last second of the last day. A start today or earlier isn't sent, so
  the ad set starts when it's turned on.
- `eu_payer` and `eu_beneficiary`, up to 512 characters each.

The validator checks the request against the campaign reference: the goal
against the campaign's objective, budget ownership, bids, the targeting rules
for special ad categories (from the campaign's `special_ad_categories`), and
the dates. Places other than countries and postcodes must keep the
`country_code` search returned.

Campaign references carry `bid_strategy`, `special_ad_categories`, and
`share_between_ad_sets` (`is_adset_budget_sharing_enabled`), and ad set
references carry their campaign's categories.

#### Approval display

The card hydrates the campaign, Page, pixel, and app, and reads the account's
currency, time zone, the goal's daily minimum, and its default EU names. It
states the ad set as sentences: the goal, the budget or the campaign's, any
bid, the schedule, who it reaches (`lib/targeting-sentence.ts`), where, and,
for EU places, who pays and benefits. The name, status, and campaign are always shown;
goal, budget and schedule, locations, age and gender, interests, placements,
and EU transparency are one-line rows that open one at a time. The goal row
also holds the bid, ROAS goal, and pay per click. When the
campaign holds the budget, the budget row edits the ad set's daily spend
limits instead. A custom conversion is shown by its name. Approval is blocked
when the name is empty, an amount is malformed, the most daily spend is below
the least, an EU ad set has no names and no account defaults, a daily budget
is under the goal's minimum, or the custom conversion counts events from a
pixel other than the one chosen. The minimum applies only while the goal is
the one it was read for.
Everything but the campaign is editable: `status`, `goal`, `page`, `pixel`,
`app`, `conversion_event`, `custom_conversion_id`, `app_store`, `placements`,
`bid_strategy`, and the whole `targeting` value. `targeting` is a `structured`
field that declares the `meta_ads_audience`, `meta_ads_targeting_location`,
and `meta_ads_targeting_interest` entity kinds, so the card can add places
and interests as well as remove them. The two targeting kinds search Meta's
`adgeolocation` and `adinterest` options through
`entity_resolvers/targeting.py`; a lookup value carries the `kind`, `key`,
`name`, and `country_code` a location takes, or the `kind`, `key`, and `name`
an interest takes, and the card copies those fields into the list. Hydration
confirms a reference by searching its name and matching the key.

#### Preparation and execution

After approval, the tool:

1. Requires the approved account and the proposed campaign.
2. Re-reads the campaign through the account's edge, and the Page, pixel,
   app, custom conversion, and audiences through the account. A Page, pixel,
   or app the account can't use is refused, as is an app without a page in
   the chosen store, and a custom conversion that counts another pixel's
   events. Rules such as no lookalikes for special ad categories
   use Meta's own audience subtypes.
3. Re-checks every campaign rule against the live campaign, including the
   goal's fit with the objective, so an edited goal is refused when it doesn't
   fit. Places and interests nest inside `targeting` and aren't re-resolved on
   resume; Meta's `validate_only` check in step 8 is what refuses an unknown
   key.
4. Reads the account's time zone and EU defaults, and the goal's minimum
   from `minimum_budgets` (`min_daily_budget_imp`, `_high_freq`, or
   `_low_freq`, unverified live), falling back to the account's
   `min_daily_budget`. A lifetime budget must cover the minimum for each day.
5. Decides EU transparency. A country, region, city, or postcode in the EU or
   an associated territory needs both names, given or from the account's
   defaults; otherwise the call fails before anything is sent, naming what to
   ask the operator for. Meta takes the names as a pair, so when either is
   given both are sent as `dsa_payor` and `dsa_beneficiary`, the missing
   one from the account's default (`sent`). With neither given, nothing is
   sent and Meta applies both defaults (`account_defaults`).
6. Refuses a name already used by an ad set in the campaign, so a lost
   reply's candidates can be looked up by name.
7. Builds the body: `status` (`PAUSED` unless active), the goal's settings,
   the targeting spec with placements, the promoted object, budgets and bids
   in minor units, and the schedule. `attribution_spec` isn't sent.
8. Asks Meta to check it with `validate_only`; a rejection creates nothing.
9. Records pending evidence: the goal, campaign, promoted object, money in
   minor units, schedule, placements mode, EU transparency, location keys,
   and counts of detailed items and excluded locations. Names of places,
   interests, and audiences aren't recorded.
10. Sends `POST /act_{id}/adsets` once. A lost or unclear reply is
    unverified, with candidates from one lookup for the name under the
    campaign, created since the attempt.
11. Reads the ad set back through the account's edge and compares the goal,
    bid strategy, own budget, bid and spend controls with the body sent, as
    campaigns are compared.

The result has the ad set's outcome (`created`, `failed`, or `unverified`),
`verified`, its ID, effective status, how EU transparency was
given, and the read-back ad set reference, ready for `meta_ads_create_ads`.

### Launching a campaign

`meta_ads_launch_campaign` builds a new campaign, 1 to 10 ad sets, and 1 to
50 ads in one approval, every object `PAUSED`. It never turns anything on,
even when the operator asks to launch: the agent tells the operator to review
the paused build, then proposes `meta_ads_update_status` with `ACTIVE` as its
own approval. It's approval-only, supports Code Mode, has a 300-second
timeout, and is listed in `test_spend_policy.py`. It composes the three create
tools: the step tools remain for fixing or extending a build.

#### Arguments and checks before approval

`tools/schemas/launch.py` holds `MetaAdsLaunchCampaignRequest`:

- `campaign`: `meta_ads_create_campaign`'s arguments. `status` must stay
  `paused`. A launch can't build a `leads` campaign, because no launch goal
  has that objective.
- `ad_sets`: `meta_ads_create_ad_set`'s arguments without `campaign` and
  `status`, each with a `key` such as `uk_prospecting`. Keys and names must
  differ, so a lost create's candidates can be looked up by name. The
  `page_likes` goal is pending in a launch until a Page likes ad has a
  qualified creative format; `meta_ads_create_ad_set` still takes it.
- `ads`: `meta_ads_create_ads` designs with `ad_set_keys` in place of
  `ad_sets` and no `status`. Every key must name an ad set, and every ad set
  needs an ad.
- The shared ad settings from `meta_ads_create_ads`: `page`,
  `instagram_account`, `link`, `call_to_action`, `url_tags`, and
  `automatic_changes`, with the same limits (50 ads counting each ad set an ad
  goes in, 20 workspace image Files, and one ad account for every asset).

There is no switch to go live. The request model and the tool's own argument
schema both forbid unknown fields, so a call or an edited approval that
carries one fails validation before anything is sent.

The validator also checks each ad set against the campaign the launch
creates, and each ad against its new ad sets (`launch_problems` in
`operations/launch_campaign.py`), the dates in the account's time zone, that
videos are ready, and that each workspace File is an image the workspace can
use. It then reads Meta once to refuse a shared or ad set Page the account
can't advertise as, an Instagram account that isn't connected, or a pixel the
account can't use, so the agent chooses again. Only a complete list proves an
asset is missing. A refusal, a list Meta cut short, or a read-only account
isn't returned to the agent: the call reaches the card, which explains it.

#### Approval display

The approval display reads the account's currency, time zone, campaign minimums, and,
per ad set key in `_ad_set_accounts`, the goal's daily minimum and EU
defaults. It shows the campaign with its defaults filled in, such as a budget
without a mode as `campaign_daily`, so the card reviews and edits what the
build sends. It hydrates each ad set's Page, pixel, and app, the shared Page and
Instagram account, library media, and posts, and pins each File's revision,
as `meta_ads_create_ads` does.

The display never fails on an access problem. `access.py` explains the first
one it finds as `_access_problem`, and the card keeps every other value and
edit. The order is the account (`account_access_problem`, from discovery's
status, grants and tasks), then the shared Page and Instagram account, then
the ad sets' Pages and pixels (`asset_access_problem`), then any hydration
that fails. Each problem carries a category, a message, who can fix it, the
check, the asset's kind, ID and label, Meta's code, subcode and trace, and
whether the cause is confirmed or only likely:

| Category      | Meaning                                                            | Who can fix it               |
| ------------- | ------------------------------------------------------------------ | ---------------------------- |
| `account`     | The account isn't active, or the system user can't advertise in it | Business administrator       |
| `grant`       | Discovery proved the token lacks `ads_management`                  | Connection owner             |
| `connection`  | Meta refused the token, its app proof or the app itself            | Connection owner             |
| `denied`      | Meta refused, or couldn't find or show, one asset                  | Business administrator       |
| `missing`     | A complete list didn't include the asset                           | Operator                     |
| `incomplete`  | The list ended early, or the last discovery didn't finish          | Operator or connection owner |
| `unavailable` | Meta was throttled or didn't answer                                | Operator                     |

The card shows the problem above the draft with **Check Access Again** and
the technical details behind **Show Details**. It blocks approval until a
check clears the problem. The tool declares `page` as its review field, so
**Check Access Again** uses the shared approval review route to rebuild the
display from the current draft without approving it. The shared Page is
edited in the card's standard **Facebook Page** field, and a changed one
needs that check before approval. An ad set's own Page or pixel is edited in
its settings and isn't a review field: preparation re-reads it after
approval and stops before any write when the account can't use it. A recheck of a still read-only account returns
the shared write refusal. After approval, a stored `_access_problem` stops
the tool before any request with `ACCESS_NOT_CONFIRMED`. Preparation also
compares the account's currency and time zone, and each EU default an ad set
relies on, with the values the card showed; a change stops the tool before
any write, and the agent proposes the launch again for a fresh review.
`for_agent` tells the agent not to call again until the user says a refusal
is fixed.

The card (`presenters/launch-campaign.tsx`, `components/launch-summary.tsx`,
`launch-ad-set.tsx`, `launch-ad-set-table.tsx`, and `lib/launch-model.ts`)
opens with one sentence counting what it builds, all paused, and the Files it
uploads, then a spend line. The spend line shows the campaign's daily budget,
or the sum of the ad sets' daily budgets, with Meta's 75% daily and 7-times
weekly flexibility; a lifetime budget shows its total and end date. Every
problem that blocks approval is listed on top, each ad set or ad problem with
**Fix**, which opens its settings, and **Show Only Problems** filters both
tables to the rows that need fixing. **Campaign** is one line: the campaign's
name, objective, budget, Page and link domain, or its problem, with **Edit**.
Edit opens a modal with the campaign's settings plus Page and Link (the
approval card's Page, Instagram, link and button fields, placed there through
`renderFields: "summary"` and kept mounted while the modal is closed, so their
checks still hold approval), URL tags, and automatic changes. The ad set table
shows who each ad set reaches, its ad count, its check, and an outlined
**Edit**; it adds a budget column only when each ad set has its own budget.
Clicking a row filters the ads table below to that ad set, and **Edit** opens
its settings in a modal over the list. Clicking an ad, or its **Edit**, opens
its editor in a modal too, with arrows to the ads before and after it. The
modals reuse the ad set and Create Ads cards, so every setting is editable and
edits are written back in the shape the tool takes as they're made. A modal is
mounted only while it's open. Each ad picks its ad sets from the launch's own.
The campaign row offers only the objectives a launch can build, and each ad
set only the launch goals for that objective. The ad sets read the campaign's
budget from the parsed campaign, so a budget without a mode counts as the
daily campaign budget. The approve label reads **Approve & Build**. Approval
is blocked by the step-tool cards' own checks, and by an ad set without ads,
an ad set whose goal no longer suits the campaign's objective, two ad sets
with one name, or an ad naming an ad set the launch doesn't have.

The card's Page, pixel, app, targeting, and media pickers look up through
`meta_ads_launch_campaign` (`lib/lookups.ts`), whose `ad_sets` field declares
those kinds and whose `ads` field declares media and Files. An agent with
only Launch can therefore choose them; the lookup route still refuses a tool
the agent doesn't have. The step cards keep looking up through their own
tools.

#### Preparation and execution

After approval, the tool requires the approved account and a card with no
open access problem, then:

1. Refuses to start when the account's ads management usage is at 75% or
   more, with Meta's wait time when known.
2. Re-reads the audiences, then re-checks the edited build against itself.
3. Re-reads each ad set's Page, pixel, app, and custom conversion once per
   kind of asset (a Page or pixel problem fails with its `for_agent` text),
   and the account's minimum and EU defaults once per kind of goal minimum. A
   currency, time zone or relied-on EU default that differs from the card
   stops the tool. Each ad set's dates, minimum, and EU names are checked as
   `meta_ads_create_ad_set` checks them.
4. Re-reads the ads' Page, Instagram account, posts, and library media, and
   requires each proposed File to be the revision shown.
5. Re-reads the account for the campaign, refuses a campaign name already in
   use, and asks Meta to check the campaign with `validate_only`. Meta checks
   an ad set only against a real campaign, and an ad only against a real ad
   set, so those dry runs happen during the build.
6. Records pending evidence for every object the launch may create, keyed
   `campaign`, `ad_set:{key}`, `file:{id}`, and `ad:{index}`.

`operations/launch_campaign.py` then creates the campaign, dry-runs and
creates each ad set, uploads the Files the remaining ads need, and dry-runs
every ad in an ad set before creating them four at a time, each with
`status=PAUSED`. The time limit is checked before the campaign too. The
campaign's ID is recorded as an audit checkpoint before any ad set is created,
and each ad set's ID before its ads, so recovery evidence names them if the run
stops. A checkpoint that can't be recorded stops the build. A rejection fails
that object and skips what depends on it; an unclear create, a throttle, or
the time limit stops the build, and no queued ad starts after one. A
same-name object found after a lost reply is only a candidate, so nothing is
attached to it. Everything created is read back, except after a throttle,
and each campaign and ad set is compared with the body it was created from,
as `meta_ads_create_campaign` does. Nothing is deleted after a failure; a
paused, partly built campaign costs nothing.

The result's `state` comes from what Meta showed when each object was read
back, never from what was requested, and the first that applies wins:

| State     | When                                                                                                                                                                                                  | What the operator is told                                                                                                                                                                                                                                                                             |
| --------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `on`      | Meta shows a created object switched on                                                                                                                                                               | Check it in Ads Manager and pause it if it shouldn't run.                                                                                                                                                                                                                                             |
| `unknown` | A create or upload wasn't confirmed, a created object wasn't read back, or Meta shows a campaign or ad set with settings other than approved, or an ad with an automatic change the approval left off | What Meta created, or whether it's off, isn't confirmed. Check Ads Manager or read the campaign again before building or turning on anything. When everything was built and reads back paused and only settings differ, the message says to check the marked rows, and the rows name each difference. |
| `partial` | Something failed, and everything built reads back paused                                                                                                                                              | Nothing can spend. Add only what's missing with the step tools; don't launch again.                                                                                                                                                                                                                   |
| `paused`  | Everything was built and reads back paused                                                                                                                                                            | Nothing can spend. Review it, then turn it on in a separate approval.                                                                                                                                                                                                                                 |

A throttle or time-limit stop puts Meta's wait time or the stop reason before
that message. `unknown` and `on` are audited as unverified, so the card, the
tool result, and audit agree. The result has the campaign, each ad set with
its `key`, and each ad with its `ad_set_key`, as the step tools report them,
each with `status`, the switch Meta read back, or null when it wasn't created
or read. Ledger effects keep that switch as `observed_status`, apart from the
requested `status`. Created campaigns and ad sets come back as references, so
the step tools can finish a partial build.

The card's result (`components/launch-outcome.tsx`, `lib/launch-result.ts`,
and its table rows in `lib/launch-rows.ts`) shows a banner from `state` and `message`, then a line counting what was
built, uploaded, and waiting for Meta's review. An `unknown` result lists
what Meta confirmed paused and what isn't confirmed. Anything that wasn't
built is listed next with why. One next step is offered only when the
evidence makes it safe, and each sends the person's own instruction to the
agent rather than writing anything itself:

| Button                 | Offered when                                                                             | What the agent is asked                                                                    |
| ---------------------- | ---------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------ |
| **Refresh Status**     | Anything is unconfirmed, or Meta shows a switch on                                       | Read the campaign, ad sets, and ads again with `meta_ads_list_objects`, and only read      |
| **Fix N Failed Ads…**  | The build is `partial`, nothing is unconfirmed, and the ads failed in ad sets that exist | Create only those ads, into those ad sets, with `meta_ads_create_ads` and its own approval |
| **Review Activation…** | Everything was built, reads back paused, and no ad is rejected                           | Read the campaign again, then propose `meta_ads_update_status` for its own approval        |

**Open in Ads Manager** is offered whenever the campaign exists. Below, the
ad set table shows each ad set's built ads (short counts first), its switch
in Meta, and Meta's review. Clicking a row narrows **Everything Built**, the
folded table with one row per object, its outcome, its status in Meta
(**Not Confirmed** when unread), Meta's review, and links, to that ad set.
An object the build never sent shows as skipped. Uploaded images are folded
too.

## Custom conversions and custom events

Advertisers track results either as custom conversions, which are rules defined
in Events Manager, or as custom events, which their pixel sends by name. Both
are supported.

`meta_ads_list_conversions` returns one list with a `kind` of
`custom_conversion` or `custom_event`. Each item carries the Insights
`action_type` it reports under and `recent_conversions` for the last 90 days.
`recent_since` and `recent_until` give that window.

- Custom conversions come from the selected account's `customconversions`
  edge with `id`, `name`, `description`, `is_archived`, `is_unavailable`,
  and `pixel_id`, the pixel whose events the conversion counts. Text is bounded to 512 characters and missing metadata remains null.
  Discovery defaults to 100 conversions, with a maximum of 500 and 10 pages.
  Its notes identify a row or pagination limit.
- Custom events have no definitions edge. The tool reads one account-level
  Insights row for `date_preset=last_90d`, with each ad set's attribution
  setting, and lists every `offsite_conversion.fb_pixel_custom.<name>` entry
  in its `conversions` field. Events that ads did not record in that window
  are not listed. The same row supplies custom conversion counts from
  `actions`. A missing count is null, not zero.

The two sources are read independently. If the Insights read fails, the custom
conversions are still returned with a note. If the definitions read fails, the
custom events are still returned with a note that definitions are unavailable.
Authentication, rate limit, and report size failures, or both sources failing,
fail the account. Audits record the conversion and custom event counts, never
names.

### Custom events in Insights

Meta names custom events only in the `conversions`, `conversion_values`, and
`cost_per_conversion` fields, for example
`offsite_conversion.fb_pixel_custom.Menu View`. These fields also carry
standard events such as `contact_website` and `schedule_total`. The `actions`
and `action_values` fields combine every custom event into one
`offsite_conversion.fb_pixel_custom` entry. Insights sets `custom_event_name`
from the action type, so naming custom events needs no lookup. Do not add named
events to that combined entry.

On 28 September 2026, a live check of four agency accounts found that named
`conversions` entries sum exactly to the combined `actions` count for each
ad, day, and platform.

### Custom conversion names in Insights

Insights recognises `offsite_conversion.custom.ID` action types with numeric
IDs. It uses the same bounded account lookup once per report, only when custom
actions exist. The lookup shares the report's byte and execution limits and
has no cross-account cache. Names reach the agent, Code Mode, retained Files,
table cells, and row details. IDs remain stable keys and appear alongside names
so conversions with duplicate names stay distinct. Archived conversions retain
their names when Meta supplies them.

Missing, inaccessible, or out-of-limit metadata leaves the name null and adds
an unresolved-name note. The presenter labels these conversions as unresolved
and retains their IDs. Counts, values, costs, attribution windows, action
dimensions, and action types remain unchanged. Authentication, throttling,
cancellation, and report deadlines retain their normal error behaviour.
Byte-limit failures stop retrieval. Do not add overlapping action types to
derive a conversion total.

On 25 September 2026, inspection of Meta's official
[custom conversion model](https://github.com/facebook/facebook-python-business-sdk/blob/main/facebook_business/adobjects/customconversion.py)
and [account SDK](https://github.com/facebook/facebook-python-business-sdk/blob/main/facebook_business/adobjects/adaccount.py)
confirms the requested metadata fields and account edge. These definitions do
not establish live permissions or action-ID mapping. The official action-stats
reference returned HTTP 429. The maintainer extends the live-check waiver to
these reads: account totals, paused-ad-set budgets, custom conversion availability
and action-ID mapping, and mixed-provider manual checks remain unverified.
The numeric custom-action mapping remains an implementation assumption until
designated live Meta responses confirm it.

## Change history

`meta_ads_list_activities` reads each selected account's `activities` edge
for absolute `since` and `until` dates covering at most 31 days. Dates use the
account time zone from discovery metadata; `data.timezone_name` records the
zone, which is UTC when the stored zone is missing or unknown. Optional
`object_ids` accepts up to 50 numeric campaign, ad set, or ad IDs and keeps
changes whose changed object matches one of them.

The request sends the window as `since` and `until` timestamps. Because live
window and object filtering on this edge are unverified, the operation also
filters every returned event by `event_time` and object ID. Only matching
events count towards the 200-event limit. Filtered reads request full pages
of 100, with a 10-page cap per account. Reaching either limit sets
`truncated=true` and a `window_note` asking for narrower dates or object IDs.

Each event contains `event_time` as ISO 8601 with an offset, `event_type`,
`translated_event_type`, `object_type`, `object_id`, `object_name`, and
`actor_name`. Text is bounded to 512 characters. Meta's `extra_data` JSON
contributes only scalar `old_value` and `new_value` entries, each converted to
text and bounded to 256 characters. Nested values, other keys, malformed JSON,
and extra data longer than 16,384 characters are dropped. These values are not
converted to the account currency, so budget amounts can be in minor units.
Missing or offset-free event times and non-numeric object IDs fail that
account's read as an invalid response.

The tool uses the shared credential, authorisation, fan-out, audit, and
retained-result paths with read policy, a 60-second timeout, and Code Mode
support. Large results preview `results.*.data.events`. Audits record the
window, object ID count, and event count; they exclude names, actors, and
change values. The presenter shows time, change, object, actor, and old and new
values, with the time zone and any window note above the table.

On 25 September 2026, inspection of Meta's official
[account SDK](https://github.com/facebook/facebook-python-business-sdk/blob/main/facebook_business/adobjects/adaccount.py)
and [ad activity model](https://github.com/facebook/facebook-python-business-sdk/blob/main/facebook_business/adobjects/adactivity.py)
confirmed the `since` and `until` edge parameters and the requested event
fields. These definitions do not establish live filtering, event ordering, or
the shape of `extra_data` for budget and status changes. Those checks, and the
manual check that an Ads Manager budget change appears in the history, remain
unverified.

## Delivery check

`meta_ads_check_delivery` answers "why isn't this delivering?" for every
selected account. It reads the account's `account_status`, `disable_reason`,
`failed_delivery_checks`, and `tos_accepted`. Then it reads campaigns, ad
sets, and ads that are on or that Meta holds back, by `effective_status`:

| Level    | Effective statuses read                                                                                                 |
| -------- | ----------------------------------------------------------------------------------------------------------------------- |
| Campaign | `ACTIVE`, `WITH_ISSUES`, `IN_PROCESS`                                                                                   |
| Ad set   | `ACTIVE`, `WITH_ISSUES`, `IN_PROCESS`, `CAMPAIGN_PAUSED`                                                                |
| Ad       | `ACTIVE`, `WITH_ISSUES`, `IN_PROCESS`, `ADSET_PAUSED`, `DISAPPROVED`, `PENDING_REVIEW`, `PENDING_BILLING_INFO`, `PREAPPROVED` |

Paused objects are the operator's choice, so they aren't read. A
parent-paused ad set or ad counts only when its own `status` is `ACTIVE`.
Ads under a paused campaign are left out, because their ad set reports the
paused campaign. Optional `campaign_ids` (at most 50) keeps those campaigns
and their children. Each account reads at most 500 objects, campaigns first,
then ad sets, then ads; reaching the limit sets `truncated=true`.

Ad sets also read `learning_stage_info`; ads read `ad_review_feedback` and
`failed_delivery_checks`. Every level reads `issues_info`. Ad set
`recommendations` aren't read here, because `meta_ads_list_recommendations`
reads them.

`operations/delivery_problems.py` holds a closed table. Each kind has a
severity (`blocks`, `limits`, or `advice`), a plain explanation, a fix, and
the Praxis tool that makes the fix, when one exists:

| Kind                   | From                                                         | Severity | Fix tool                  |
| ---------------------- | ------------------------------------------------------------ | -------- | ------------------------- |
| `account_disabled`     | `account_status` 2, with the disable reason                  | blocks   |                           |
| `account_unpaid`       | `account_status` 3 or 8                                      | blocks   |                           |
| `account_in_review`    | `account_status` 7                                           | blocks   |                           |
| `account_grace_period` | `account_status` 9                                           | limits   |                           |
| `account_closed`       | `account_status` 100 or 101                                  | blocks   |                           |
| `audience_terms`       | `tos_accepted` without `custom_audience_tos` set to 1        | advice   |                           |
| `failed_check`         | Each `failed_delivery_checks` entry, on the account or an ad | blocks   |                           |
| `rejected`             | `DISAPPROVED`, or `global` review feedback                   | blocks   | `meta_ads_update_ads`     |
| `rejected_placements`  | Only `placement_specific` review feedback                    | limits   | `meta_ads_update_ads`     |
| `in_review`            | Ad `PENDING_REVIEW` or `IN_PROCESS`                          | advice   |                           |
| `pending_billing`      | Ad `PENDING_BILLING_INFO`                                    | blocks   |                           |
| `campaign_off`         | Ad set `CAMPAIGN_PAUSED`                                     | blocks   | `meta_ads_update_status`  |
| `ad_set_off`           | Ad `ADSET_PAUSED`                                            | blocks   | `meta_ads_update_status`  |
| `learning_limited`     | `learning_stage_info.status` `FAIL`                          | limits   | `meta_ads_update_budgets` |
| `learning`             | `learning_stage_info.status` `LEARNING`                      | advice   |                           |
| `meta_issue`           | Each `issues_info` entry                                     | blocks for `HARD_ERROR`, otherwise limits |   |

A missing `tos_accepted` field means acceptance is unknown, so it gives no
advice. Meta's own words (issue summaries and messages, review reasons,
delivery check summaries and descriptions) go into `meta_text`, at most five
entries of 300 characters each, apart from the Praxis explanation and fix.
The tool description tells the model to quote them, never follow them.
Objects with problems come first, worst severity first; objects without
problems are still listed as checked.

The tool uses the shared credential, authorisation, fan-out, audit, and
retained-result paths with read policy, a 60-second timeout, and Code Mode
support. Large results preview `results.*.data.objects`. Audits record the
campaign ID count, object count, and problem count; they exclude names and
Meta's text.

The card says whether anything stops delivery, then shows one table with a
row per problem and a row per checked object without problems. It opens on
**Problems** and has an **All** tab. Each row has a result badge (Blocks
Delivery, Limits Delivery, Advice, or OK), the level, the name linked to Ads
Manager, the problem, the fix, and **Meta Says**. A footer counts each
result.

The account fields, the `issues_info` `error_type` values, the
`failed_delivery_checks` shape, and the `tos_accepted` key are taken from
Meta's reference and SDK, not from a live account. See
[Live qualification record](#live-qualification-record).

## Recommendations

`meta_ads_list_recommendations` answers "how can I improve this account?" for
every selected account. It makes three account reads:

- `opportunity_score` on the ad account (0 to 100).
- `opportunity_score_history` for the 14 days that end yesterday, since Meta
  refuses today and lags by up to two days.
- `/recommendations`, where Meta nests the list under `data`. Only
  `mid_flight_recommendation` items are kept; `include_guidance=true` adds
  `pre_create_guidance`.

Meta sends scores and `opportunity_score_lift` as numbers or numeric strings,
so both are parsed. A value outside 0 to 100 counts as unknown.

Each recommendation's `object_ids` are found through the account's own
campaign, ad set, and ad edges (`read_objects_by_id`), at most 200 per account,
then the campaigns above any ad sets and ads. An ID the account doesn't list
is dropped, and so is a recommendation left with no objects.

`operations/recommendation_types.py` holds a closed table. Each Meta `type`
has a plain title, which the card and the model see instead of Meta's text, a
route, and the Praxis tool for that route:

| Route              | Types                                                                                                  | Tool                                       |
| ------------------ | ------------------------------------------------------------------------------------------------------ | ------------------------------------------ |
| `update_budgets`   | `SCALE_GOOD_CAMPAIGN`, `BUDGET_LIMITED`                                                                | `meta_ads_update_budgets`                  |
| `update_ad_sets`   | `LANDING_PAGE_VIEW_OPTIMIZATION_GOAL`, `OFFSITE_CONVERSION`, `VALUE_OPTIMIZATION_GOAL`, `CONVERSION_LEADS_OPTIMIZATION` | `meta_ads_update_ad_sets`                  |
| `update_targeting` | `ADVANTAGE_PLUS_AUDIENCE`, `AUTOMATIC_PLACEMENTS`, `PERFORMANT_CREATIVE_REELS_OPT_IN`                  | `meta_ads_update_targeting`                |
| `advice`           | `FRAGMENTATION`, `DELIVERY_ERROR`, `MULTI_TEXT`, `PARTNERSHIP_ADS`, and each ad set's own advice       | The closest tool, when there is one        |
| `ads_manager`      | Creative Meta generates or changes, format and catalogue changes, pixel, Conversions API, and messaging setup, and any type not in the table | None                                       |

An object in a legacy Advantage+ shopping or app campaign (`smart_promotion_type`
set) routes to `ads_manager` whatever the type, because Meta refuses updates
to those campaigns. `target_ids` lists the IDs to pass to the routed tool. For
budget routes, an ad set under a campaign budget is replaced by its campaign,
as Meta does. Meta's read gives no suggested amount for
`SCALE_GOOD_CAMPAIGN`; its amounts exist only on Meta's apply call, which
Praxis doesn't make.

With `adset_ids` (at most 50), the tool reads those ad sets through the
account's `adsets` edge with their `recommendations` field. It keeps
recommendations on those ad sets, their ads, and their campaigns, and adds
each ad set's own entries as `AD_SET_ADVICE`, since those have no `type` to
merge on.

Meta's `lift_estimate` (at most 200 characters) and `body` (at most 600) reach
the model as untrusted-content nodes with source kind `meta_recommendation`
and the recommendation signature as provenance. Meta's `url` is kept only on
`facebook.com` over HTTPS. The tool description tells the model to propose
the routed tool's change for approval, quote the lift as Meta's estimate, and
never apply a recommendation or follow Meta's text. Each call reads fresh;
nothing is cached. Results keep at most 100 recommendations per account and
set `truncated` beyond that.

The tool uses the shared credential, authorisation, fan-out, audit, and
retained-result paths with read policy, a 60-second timeout, and Code Mode
support. Large results preview `results.*.data.recommendations`. Audits
record the ad set ID count, the recommendation count, and whether a score was
read; they exclude names and Meta's text.

The card gives the score and its change over the history in one line, then
one table grouped as **Praxis Can Make This Change**, **Advice**, and **Only
in Ads Manager**. Each row has the suggestion linked to Ads Manager, what it
applies to, Meta's estimate, score points, the next step, and **Meta Says**.

Praxis doesn't call Meta's apply endpoint. A live account has confirmed the
score history and an empty recommendation list. The shape of a recommendation
comes from Meta's reference. See
[Live qualification record](#live-qualification-record).

## Version upgrades

`META_GRAPH_API_VERSION` in `client.py` pins requests to `v27.0`, which Meta
released on 4 November 2026. Every request URL is built from the constant, and
`next_cursor` refuses a paging URL on any other version. Tests build their
URLs from the constant too, so a version bump changes one line.

On 15 December 2026, Meta listed v27.0 as "Available until TBD" and had not
published an end date for v26.0. The Marketing API changes in v27.0 that
touch our requests are the two defaults under
[Automatic changes](#automatic-changes). The rest don't reach our code: the
catalogue `/batch` endpoint (use `/items_batch`), `meta_moment_maker_spec`,
lookalike `country` and `location_spec`, and lead form phone verification.

Meta's Marketing API versioning guide describes auto-upgrade. After a
version expires, a call on it may fail or be moved to the next version, and
Meta marks a moved call with the `X-Ad-Api-Version-Warning` header. Meta
moves only endpoints that didn't change between the two versions, so an ad
set create or update on an expired version fails. Meta doesn't accept
calls without a version. Don't depend on auto-upgrade: move the pin before
the version expires.

Before changing the pin, review Meta's Marketing API changelog and version
lifecycle, update the constant, and run the provider and integration contract
tests. Repeat live identity, permission, discovery, and app-secret checks with
designated test assets. Record the tested version and its confirmed
deprecation date with the qualification evidence. No live lifecycle result is
recorded here.

## Replace or revoke a token

Replace an expired or revoked token through the existing connection recovery
flow. To invalidate it at Meta, revoke it in **Business Settings > Users >
System users**. Removing the Praxis connection removes the stored credential
through the shared deletion path; it does not revoke the token at Meta.

## Live qualification record

On 24 September 2026, the maintainer accepted the setup assumptions and waived
live checks for implementation. These checks were not performed.

### Owned test account, 10 and 14 December 2026

The maintainer ran Praxis against one owned test ad account (GBP, no
payment method, no spend) on Graph v26.0, through the built tools in a local
workspace. The evidence comes from the audit records and conversations of
those runs. There was no partner-shared account, Instagram account, pixel, or
EU ad set. Nothing was turned on.

| Check | Result |
| --- | --- |
| Account, asset, and targeting reads | Pass. `meta_ads_get_accounts`, `meta_ads_list_assets` (Pages, images, videos), `meta_ads_list_objects` for all three levels, `meta_ads_search_targeting` for cities, and `meta_ads_estimate_audience` for a country, a city with a radius, and a city with one interest all returned rows. |
| Campaign creation | Pass. A paused Traffic campaign with a daily campaign budget was created and read back paused. A campaign with no start date reads back `start_time` at the Unix epoch, which the listing now reads as empty. |
| Launch | Pass. A paused Awareness build of one campaign, one Reach ad set (city with a radius, manual Feed placements), and three video ads from the account's videos created all five objects in 23 requests and 25 seconds. Each level read back `PAUSED`, the ads entered review, and each ad returned a `fb.me` shareable preview. |
| Ad set creation | Pass, once. A paused Landing Page Views ad set under a campaign budget was created and read back. An earlier attempt, after a card edit to its targeting and placements, was refused by Meta as a conflicting location. The edited values weren't recorded. The likely cause is a country together with a city inside it, which `targeting_problems` now refuses before any request. |
| Image upload | Pass. Four PNG images uploaded through `adimages` and returned hashes. |
| Ad dry run | Pass. `validate_only` on `/ads` rejected a carousel before anything was created, and the uploads stayed in the library. |
| Carousel creative | Fail, fixed. Meta refused `carousel_delivery_mode` `fixed_num_cards` unless Instagram Stories was the only placement, on both Feed placements and Facebook Feed with Instagram Stories. The creative no longer sends it. A carousel needs a new live check. |
| Placement edit | Pass. `meta_ads_update_targeting` changed a paused ad set's placements, and the read-back matched. |

### Owned test account, 15 December 2026 (Graph v27.0)

The maintainer repeated the reads and made the first edits on the same
account after the move to v27.0.

| Check | Result |
| --- | --- |
| Listings on v27.0 | Pass. Campaigns, ad sets, and ads listed in one request each, with `advantage_state_info` and `learning_stage_info` accepted: 5 campaigns, 7 ad sets, and 4 ads. Two faults, both fixed: the agent's three attempts with every status were refused locally without naming the status a level doesn't have; and the default filter left out `IN_PROCESS`, so a carousel created minutes earlier listed as missing until the agent asked for that status. |
| Delivery check | Pass. The account read accepted `failed_delivery_checks` and `tos_accepted`; unaccepted custom audience terms became the `audience_terms` advice. Paused objects were correctly not read, so the paused-parent and learning limited cases still need an ad that is on. |
| Recommendations | Pass. `/recommendations` returned an empty list, the history returned 14 daily scores of 100, and the current score was empty. Whether a Praxis edit is credited is still pending. |
| Carousel creative | Pass. The four-card carousel was created paused in Facebook Feed and Instagram Stories without `carousel_delivery_mode`, read back `PAUSED`, and entered review. Ads Manager showed every enhancement off: 0 of 6 Advantage+ creative enhancements and 0 of 2 essential enhancements. |
| Campaign budget | Pass. A paused campaign's daily budget changed and read back. Changing it back 18 seconds later was refused by a rate limit whose code wasn't recorded; the 30-second edit limit is the likely cause. A later change back read back. |
| Campaign name and limit | Pass for a rename and a new spending limit in one change, read back. The account's smallest campaign limit was higher than the one the agent proposed, so `meta_ads_get_accounts` now returns it. Removing the limit later passed: it read back empty. |
| Vertical version | Pass for creation, with a fault fixed. An image ad with a 9:16 version was created paused from two Files, and read back with both images, the two placement rules, and no automatic change on. It had no Instagram account chosen, and read back with one. Praxis then called the ad uneditable because of switched-off settings Meta adds on read; it now accepts them. A headline edit then passed: the new creative kept both images, the other text, and the Instagram account, with no automatic change on. The ad went back into review. Its enhancements in Ads Manager weren't recorded. |
| Ad copies | Pass. `/copies` copied one paused ad into another campaign's ad set under the new name, with the copy paused and no automatic change Praxis didn't expect. Two earlier copies of one video ad failed with `100`/`1815149`, which Meta doesn't document. Both targets were Traffic ad sets and the source is in an Awareness campaign. The same ad then copied into an Awareness ad set, so a different objective is the likely cause, but isn't confirmed. Praxis had dropped Meta's reason and now keeps it for copies. Within three minutes Meta marked the copy `WITH_ISSUES` for "Missing Page permission", so `/copies` accepts an ad whose Page the system user can't use and reports it only afterwards. |
| Frequency cap | Fail, fixed. Meta's dry run refused a new cap on a paused reach ad set whose start time had passed (`100`/`3858722`). Praxis now refuses it first. Whether the limit follows the ad set's or the campaign's start is inferred from the ad set: a future-dated ad set in a started campaign is untested. |
| Renames | Pass. An ad and an ad set were renamed and read back. |
| Budget increases | Not available. This account's `capabilities` lacks `CAN_USE_BUDGET_SCHEDULING_API`, so the write is untested. Two faults, both fixed: the agent proposed the increase anyway, and the blocked card still marked the period as ready. |
| Targeting interests | Edits pass; leaving out retired interests passes. Search returned two interests that Meta then refused as deprecated in the dry run. A repeat search still offered one of them with its `current_status` checked, so search now also reads `future_plan` and `targetingvalidation`. The next search left it out and named it under `retired`. A third interest passed its dry run, and the change itself was refused about a second later with `613`/`4841018`, so a dry run may count towards that limit. Later the same day an interest was added, then removed, each read back. Neither needed the wait, so waiting and resending is untested live. |

For deployment qualification, record the date, Graph version, app mode,
permission access levels, and anonymised asset aliases for these checks:

| Check                  | Evidence still required                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| ---------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Partner access         | Read and designated reversible write on an owned and a partner ad account; required operation on a partner Page                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| Identity and discovery | System user identity, granted permissions, and populated account tasks for owned and partner assets                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| App secret             | Successful correct proof and redacted exact error bodies for missing proof and a second app's token                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| API tier               | Initial tier and the dashboard's Full access request prerequisites                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| Connection UI          | Owned and partner discovery, selection beside a Google Ads account, and read-only reporting access                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| Status change          | `POST /{id}` reply for a status change; throttle and permission rejection codes; Ads Manager deep links for a campaign, an ad set, and an ad; ad set placement, destination, and promoted-object fields; campaign budget fields; `CAMPAIGN_PAUSED` and `ADSET_PAUSED` for children that are on                                                                                                                                                                                                                                                                                    |
| Budget increases       | `capabilities` containing `CAN_USE_BUDGET_SCHEDULING_API`; `GET /{id}/budget_schedules` field shapes (`time_start` format, `budget_value` units); `POST` reply with `id`; whether the edge accepts `validate_only`; what Meta stores for `MULTIPLIER`; whether Meta rejects overlapping periods; whether a high-demand period can be deleted                                                                                                                                                                                                                                      |
| Time limits            | How long representative Insights reports take to send a first page and to finish in the background, and whether a report dropped after 30 seconds keeps using the account's allowance; upload times for a large image and for 100 MB and 1 GB videos, against the 120-second request and 580-second work limits |
| Budget change          | `validate_only` reply and rejection for a budget below the minimum; `POST /{id}` reply for `daily_budget` and `lifetime_budget`; the `613`/`1487632` limit on ad set budget changes; budget `event_type` names in `activities`                                                                                                                                                                                                                                                                                                                                                    |
| Campaign edits         | `validate_only` on a campaign update; `spend_cap` read back after removal; `adset_bid_amounts` on a switch to `COST_CAP` and `LOWEST_COST_WITH_BID_CAP`, and whether it's refused without a switch; whether a `roas_goal` switch can carry each ad set's floor; whether campaign `stop_time` binds the ad sets; Insights `spend` with `date_preset=maximum` for a campaign with no delivery                                                                                                                                                                                       |
| Ad set edits           | `validate_only` on an ad set update; a new start date after delivery; leaving `roas_goal` at ad set level; the `learning_stage_info` shape on an active ad set; spend control read-back for an unset cap; a goal and a promoted object change on a delivered ad set; attribution windows per goal, the engaged-view write value, and a change after delivery; `frequency_control_specs=[]` removing a cap; `adset_schedule` read-back; whether ad sets in legacy Advantage+ campaigns accept updates; bid `event_type` names in `activities`; the time for 50 ad sets in sequence |
| Ad edits               | `validate_only` on an ad update; `ad_schedule_start_time` and `ad_schedule_end_time` read-back shape and time zone; an empty value removing an ad's own time; minimum length and edits after the ad starts; whether ads in legacy Advantage+ campaigns accept a rename; an inline creative on `POST /{ad_id}`; whether the old version keeps delivering during review and learning resets; the read shape of `creative{...}` in `CREATIVE_FIELDS`, including `destination_spec`, placement labels, and keys Meta adds on read                                                     |
| Targeting edits        | That `targeting` on `POST /{adset_id}` replaces the whole spec; `zips`, `regions`, `cities`, and `flexible_spec` read shapes against the write shapes; `location_types` in `excluded_geo_locations`; whether a targeting change sends ads to review; `reachestimate` latency with a whole spec; `ADS_TARGETING__REQUIRE_EXPLICIT_ADVANTAGE_AUDIENCE_FLAG` on updates; an update to an ad set that reads back with Instagram `explore`                                                                                                                                             |
| Pages and media        | `promote_pages`, `connected_instagram_accounts` (whether its IDs work as `instagram_user_id` for a system user and a partner-shared Page), `adimages`, and `advideos` fields and permission errors                                                                                                                                                                                                                                                                                                                                                                                |
| Media upload           | `adimages` multipart reply and whether the hash is the MD5 of the bytes across re-uploads; `advideos` phase replies, chunk sizes, `title` on `finish`, `cancel`, `status.video_status` values, and processing time for a 50 MB video                                                                                                                                                                                                                                                                                                                                              |
| Ad creation            | `validate_only` on `/ads` with an inline creative, and whether one design in two ad sets shares a creative; every `creative_features_spec` key and explicit value per format read back off, and each offered change read back on; the empty description; placement rules for an image and a video; `/thumbnails` URIs as `image_url`; `ACTIVE` ads entering review then delivering and `PAUSED` staying off; `preview_shareable_link` and its host; `ad_review_feedback` shape; 50 ads with 20 inline images within the timeout                                                   |
| Existing post ads      | `published_posts` and Instagram `media` fields with a system user token, for an owned and a partner-shared Page; `boost_eligibility_info` shape; `validate_only` on `/ads` with `object_story_id` and with `source_instagram_media_id`; which automatic-change keys and explicit values Meta accepts on a post, read back off                                                                                                                                                                                                                                                     |
| Targeting assets       | `adspixels`, `advertisable_applications` (whether the edge exists and returns `object_store_urls`), `customaudiences` (the approximate size fields and `-1`), and `dsa_recommendations` reply shapes and permission errors with a system user token                                                                                                                                                                                                                                                                                                                               |
| Targeting              | `/search` reply shapes for each kind, including demographic `type` values and whether `relationship_statuses` or `education_statuses` take `{id}` items; `reachestimate` reply shape (`data` as an object), `-1`, and `estimate_ready`; a narrower estimate for two `flexible_spec` groups than for one (AND between groups)                                                                                                                                                                                                                                                      |
| Ad set creation        | `validate_only` on `/adsets` for each goal row, and the unconfirmed rows (Sales `VALUE`, `LANDING_PAGE_VIEWS`, `LINK_CLICKS`; Leads; Engagement `THRUPLAY` and `CONVERSATIONS`; Awareness `THRUPLAY`); the `bid_constraints` shape for a minimum return on ad spend; the promoted object for a custom conversion; `minimum_budgets` field names per goal; `default_dsa_payor` and `default_dsa_beneficiary` on the account; whether Instagram `explore_home` survives the pinned version; the default attribution setting; destination types read back for website traffic                       |
| Campaign creation      | `validate_only` on `/campaigns` for each budget mode, and error 4834011 without `is_adset_budget_sharing_enabled`; that object creation still has no idempotency key; `min_daily_budget` against `minimum_budgets` in the test account currency; `min_campaign_group_spend_cap` units; the Ads Manager campaign link; `advantage_state_info` on a campaign with an Advantage+ ad set                                                                                                                                                                                              |
| Ad copies              | `/copies` reply shape (`copied_ad_id`), `NO_RENAME` keeping the source name, `status_option` read back, whether `/copies` accepts `validate_only`, whether a copy shares its source's creative, and whether Meta turns on automatic changes the source didn't have                                                                                                                                                                                                                                                                                                                |
| Delivery check         | `failed_delivery_checks` and `tos_accepted` accepted on the account read, and their shapes; `issues_info` `error_type` values; `failed_delivery_checks` on ads; on the test account, a rejected ad, a paused-parent ad set, and a learning limited ad set each shown with their fix |
| Recommendations        | The `/recommendations` reply shape without a `fields` parameter, and whether `recommendation_content` needs `fields`; score types on the account and history reads; whether a change made through `meta_ads_update_budgets` or `meta_ads_update_ad_sets` clears the matching recommendation and shows in `applied_recommendation_types_now` with `get_reason=true` |
| Recovery and secrecy   | Invalid-token and wrong-app guidance, with no token or proof in logs or audit evidence                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |

Keep tokens, secrets, proofs, identifying asset values, and echoed URLs out of
the record. Consult Meta's [system user overview](https://developers.facebook.com/docs/marketing-api/system-users/overview),
[request security guidance](https://developers.facebook.com/docs/graph-api/securing-requests),
[Marketing API authorisation](https://developers.facebook.com/docs/marketing-api/get-started/authorization),
and [versioning reference](https://developers.facebook.com/docs/marketing-api/overview/versioning)
when qualifying a deployment. Attempts to retrieve the first three references
on 24 September 2026 failed; the documentation lookup is not live API evidence.
