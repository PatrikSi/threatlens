# Dashboard Page

## Purpose

Unified triage workspace combining RSS intelligence, alert matches, and persistent notes in a multi-window layout.

All API paths on this page are relative to the published `/api/v1` base. Dashboard layout state, read markers, and scratch notes are stored in the browser's local storage per user and are not encrypted on the workstation.

## Top Bar Controls

- Add window dropdown:
  - `RSS Feed Window`
  - `Alerts Window`
  - `Notes Window`
  - `Daily Brief Window` (shown when AI daily briefing is enabled)
- Save current dashboard view (name + full state)
- Load saved view
- Manage views modal:
  - export saved layouts to JSON with scratch notes cleared from every panel. Review searches, names, filters and saved references before sharing. Existing personal notes remain saved. Older exports may contain private notes.
  - import saved views JSON
  - delete views
  - thumbnail previews of saved window layouts with window-type counts

## Article details on small screens

Every article has a visible **Open article details** action, including read
articles in compact mode. The title and original-preview action remain separate.
On narrow screens, details open as a managed dialog: focus moves inside, the
background is isolated, Escape closes the top dialog, and closing returns to the
article action. Nested review confirmations use the same dialog stack. An open
inspector keeps its initial inline or dialog presentation until it closes, so
resizing the window cannot discard a local evidence-review draft.

## Window System

### Window types

- `rss`
- `alerts`
- `notes`
- `daily_brief`

### Snap options

- `Free`
- `Full`
- `Left Half`
- `Right Half`
- `Top Left`
- `Top Right`
- `Bottom Left`
- `Bottom Right`

### Drag/Resize behavior

- Free windows can be dragged and resized on wide layouts.
- Soft magnetic snapping during drag:
  - nearby window edge threshold: `12px`
  - viewport midline threshold: `8px`
- Snapped windows render flush (no side/bottom margin).
- In layout edit mode, focus **Move** or the resize handle and use arrow keys;
  Shift makes larger steps. Geometry stays inside the workspace and respects
  minimum sizes. Focus inside a panel brings it to the front.

Layout editing and saved-view controls wait until the existing local layout or
workspace defaults finish loading, so initialization cannot overwrite a first edit.

### Per-window controls

- Rename window
- Collapse/expand controls panel
- Remove window
- Z-order bring-to-front on click
- `Mark Seen` control for alert windows
- `What changed` badges (`+N new`)
  - RSS windows use the current user's last-open timestamp in that browser
  - alert windows use per-window seen timestamps
- RSS and alert filters operate independently per window
- Daily Brief selection is stored per Daily Brief window

## RSS Window

### Filter controls

- Feed chips (`All` + per-feed) with source-health status dots
- Tag chips (`All` + per-tag, excludes hidden tags)
- Search query
- Time range: `all`, `24h`, `7d`, `30d`, `custom`
- Custom date range (`since`, `until`)
- Read status: `all`, `read`, `unread`
- Star status: `all`, `starred`, `unstarred`
- Sort: `published_at_desc`, `published_at_asc`, `first_seen_desc`, `first_seen_asc`
- View mode: `expanded`, `compact` (default compact)
- Page size: `10`, `25`, `50`, `100`

### Item interactions

- Expand/collapse article row
- Open source link
- Preview a backend-fetched, sanitized copy of the original article in a right-side iframe drawer
- Mark read/unread
- Star/unstar
- Edit note
- Retry article fetch when extraction is missing or errored
- Rendered summary/article with sanitized rich text
- Optional AI insight block:
  - AI summary text
  - relevance label / score
  - relevance reasons or AI error when enrichment failed

### Article browsing

Fresh RSS browsing uses count-free cursor pages. **Next** and **Prev** retain
the browsing position; the footer shows the current page without inventing a
global result count. **First** or **Refresh dashboard** starts from current
matches. New arrivals after the accepted cutoff appear after that refresh;
existing articles, filters and access can still change, so this is not a frozen
database snapshot. Visible first pages keep their existing refresh cadence.

Expired positions or changed access require **Restart article browsing** and a
fresh authorized read. Very long sessions can release older positions; First
remains available to restart. Cursors stay in session memory and do not enter
saved views or shared URLs. Restored older numbered pages retain the legacy
numbered-page API until browsing is explicitly restarted. Saved filters and
page-size preferences keep their existing contracts.

Original previews block external resources in the browser by default. Select
**Load external resources for this preview** to allow publisher images, styles,
and other permitted resources. To remember this choice for your account, enable
**Always load external resources in original article previews** under
**Settings → My account → Article previews** and save. The default remains off
until you explicitly change it. Loading external resources exposes your browser's
IP address and viewing activity to the publisher and any third-party hosts.
The per-preview switch overrides your saved default for that preview only; it
resets to your account preference when selecting another article or reopening
the preview. Scripts, forms, and nested frames remain blocked.
Opening the preview still fetches the publisher page from the backend; the
consent control governs subsequent requests from the analyst's browser.

## Alerts Window

### Filter controls

- Alert interest chips (`All` + configured interests)
- Category chips (`All` + normalized category set)
- Search query
- Time range + custom date range
- Read/star status filters
- Sort order
- View mode (`expanded|compact`)
- Page size (`10|25|50|100`)

### Match rendering

- Each item includes matched alert references:
  - alert name
  - alert category
  - matched keyword list

## Notes Window

- Freeform scratch note textarea
- Note text persists in dashboard local storage and saved views

## Daily Brief Window

- Lists retained AI-generated daily briefings
- Per-window selector for recent retained brief records
- Compact coverage header:
  - generated timestamp
  - item count
  - covered window
- Body content:
  - brief text
  - key points
  - recommended actions

## Persistence and State

- Local storage key: `threatlens.dashboard.windows.v2`
- Local storage key: `threatlens.dashboard.window-seen.v1`
- Local storage key: `threatlens.user-last-open.v1`
- Session authentication itself remains cookie-based; dashboard storage does not contain the session JWT
- Effective workspace dashboard-panel preferences seed the first local layout
  only when the user has no existing dashboard window state. Existing local
  layouts and saved views remain authoritative and are not rewritten when role
  policy or personal defaults change.
- The dashboard waits for workspace preference resolution before creating that
  first layout. If workspace services are unavailable, trusted local defaults
  initialize once, a degraded-state notice is shown, and subsequent recovery
  does not replace the user's in-session or persisted layout.
- Saved view payload includes:
  - per-window RSS filter state
  - per-window alerts filter state
  - Window list (type, title, rect, snap, collapse, scratch note, selected daily brief)
  - UI state (`show_advanced_filters`)

## Dashboard API Calls

- `GET /feeds`
- `GET /views`
- `GET /tags`
- `GET /alerts?include_disabled=false`
- `GET /ai/daily-briefs`
- `POST /views`
- `DELETE /views/{id}`
- `GET /items/library?...` (fresh cursor browsing)
- `GET /items?...` (restored legacy numbered pages)
- `GET /items/{id}`
- `POST /items/{id}/read`
- `POST /items/{id}/star`
- `POST /items/{id}/note`
- `POST /items/{id}/retry-article-fetch`
- `GET /alerts/matches?...`
