# Changelog

What changed in each version, newest first, in plain English. One entry per release, added just before the owner's go-ahead.

## 0.3.2 - 2026-12-26
- Security hardening release: expanded log and report scrubbing for quoted/JSON secrets, auth headers, and IPv6 addresses; added HTTP security headers, same-origin checks, and refresh throttling/locking; bounded backup log reads; pinned Python dependencies; hardened systemd and CI configurations; and ensured missing Docker or uninitialized state never reports a false green status.

## 0.3.1 - 2026-12-07
- Stopped a false "Cannot read /etc/ups/nut.conf" alert on Fedora servers where `/etc/ups/nut.conf` is locked to `root:nut` (`0640`). When `nut.conf` is permission-restricted and `nut-monitor.service` is already active, NUC Pulse now marks the check healthy instead of demanding weaker file permissions; it still raises an alert if `nut-monitor` is not running, `nut.conf` is missing, or a readable `nut.conf` is not set to `MODE=netclient`.

## 0.3.0 - 2026-12-07
- Added a dedicated Power & UPS Protection panel showing mains or battery status, battery charge, estimated runtime, and power load from a NUT UPS server, plus automatic verification of the NUC's 4 failover checks (`nut-monitor` active/enabled, `wait-network.conf`, `MODE=netclient`, and live NAS NUT link).
- Redesigned the dashboard into compact, one-look collapsible summary bars with green/red tally pills (such as `6/6` or `5/6` + `1/6`) so an all-healthy server fits on a single desktop screen without scrolling, while any section with a fault opens automatically to show full details and logs.
- Raises Attention Required alerts and includes a sanitized UPS summary in the diagnostic report if mains power fails, the battery is low or needs replacing, or any failover check fails, reading the UPS address locally from `.env` (`NUC_PULSE_UPS_TARGET`) or `/etc/ups/upsmon.conf` without storing private addresses or credentials.
- Improved accessibility, contrast, mobile touch targets (44px+ across buttons and drawers), keyboard focus rings, reduced-motion support, and drawer state preservation across 30-second auto-refreshes.

## 0.2.5 - 2026-11-03
- The local preview script no longer loses track of a running preview. It refuses to start if the port is already in use, and `down` can stop a leftover preview from an earlier session. The dashboard itself is unchanged.
- New dev-only screenshot tool for the preview, so PC and phone views can be checked before the owner is asked to look. It's never installed on the server.

## 0.2.4 - 2026-11-03
- The footer shows which version is running, with a "What's new" link that lists that version's changes. It's read from this changelog, so it updates with every release.
- The browser tab shows the 🖥️ computer icon from the header.

## 0.2.3 - 2026-11-03
- Fedora OS updates are now counted using direct package checks rather than advisory bulletins. This stops false "security updates pending" warnings caused by historical advisories for retained fallback kernels or table header rows.
- Routine, non-security package updates (such as Tailscale or Docker Compose plugins) are reported accurately and no longer turn the dashboard red when no security patches are waiting.

## 0.2.2 - 2026-11-02
- Each app is now found by its app name and role, so Sleep Wellness Tracker is checked at its web page and no longer shows a false "HTTP 401". The scrobbler and expense tracker checks no longer depend on the order Docker lists containers in.
- If an app's container is missing, its row shows a cross saying so instead of disappearing.
- Each app row says which container and address it checked, with a note if no Watchtower is keeping it up to date.
- Each Watchtower row lists the containers it looks after. A Watchtower looking after none, or whose last check scanned nothing, shows a cross with the reason.

## 0.2.1 - 2026-11-02
- Watchtowers no longer show a red cross for normal logs. A cross now means a real error or a failed update; warnings appear as a note.
- A note shows when a Watchtower is watching no containers.
- Watchtower log lines no longer start with stray characters.
- Audio Scrobbler is checked at its health-check address, so it no longer shows a false "HTTP 404".
- Backups made by hand or before a deploy or restore (`manual…`, `pre_…`) are shown as one-off copies instead of "stale". An empty one still shows a cross.

## 0.2.0 - 2026-11-02
- The auto-updater installs new dependencies before updating the code. If that fails, the working version stays in place and it tries again on the next run, instead of leaving new code without what it needs.
- The auto-updater only takes a straightforward update from GitHub. It never makes a merge of its own on the server; if the server's copy has drifted, it stops and says so.
- Every pull request now carries a change record and a changelog entry, checked on GitHub before merging.
- A test now uses an example address reserved for documentation instead of a real-looking one.

## 0.1.0 - 2026-11-02
- First version: a dashboard showing at a glance whether the server, apps, containers, Watchtower and backups are healthy, with details behind each tick or cross.
- Diagnostic report export with secrets and addresses scrubbed.
- Fedora update check, and the systemd service set up with the right folder.
- Background auto-updater that checks GitHub every 15 minutes.
