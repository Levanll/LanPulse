<div align="center">

# LanPulse

**Network diagnostics & one-click repair for Windows**

</div>

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![Release](https://img.shields.io/github/v/release/Levanll/LanPulse?style=flat-square&label=Release&color=success)](https://github.com/Levanll/LanPulse/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/Levanll/LanPulse/total?style=flat-square&label=downloads&logo=github)](https://github.com/Levanll/LanPulse/releases)
[![Stars](https://img.shields.io/github/stars/Levanll/LanPulse?style=flat-square&label=stars&logo=github)](https://github.com/Levanll/LanPulse)
[![CI](https://img.shields.io/github/actions/workflow/status/Levanll/LanPulse/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/Levanll/LanPulse/actions/workflows/ci.yml)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D6?style=flat-square&logo=windows)](https://www.microsoft.com/windows)
[![i18n](https://img.shields.io/badge/i18n-%E4%B8%AD%E6%96%87%20%7C%20English-00E5A0?style=flat-square)](#)

**[Website](https://levanll.github.io/LanPulse/en/)** ｜ [Repository](https://github.com/Levanll/LanPulse) ｜ **English** ｜ [中文](README.md)

![LanPulse](docs/images/hero-banner-en.png)

## Understand it in 10 seconds

LanPulse is a Windows network diagnostic and repair tool. It scans on launch and runs 14 check units, presenting a 0–100 health score and findings when assessable. Partial or unavailable coverage is explicit rather than treated as healthy. It lists relevant repair suggestions backed by recorded evidence. Of 15 registered actions, persistent MTU writes, both full stack resets, both WinINET proxy changes and the NetBIOS write, including their automatic restoration, are paused. **Supported system changes require confirmation and a backup before execution**.

Three things separate it from the usual "one-click fix my network" utilities: **it knows where on Earth it is running** (twelve built-in profiles — mainland China, Hong Kong, Macau, Taiwan, Japan, Korea, Singapore, India, Australia, North America, Europe and a catch-all — so it never judges a European connection by whether `baidu.com` resolves), **configuration backups stay local** (restoration may be attempted from supported records; older `.reg` files are for review only and are not automatically imported), and **no telemetry** (no telemetry, no accounts, no cloud; diagnostic traffic may be disabled, and the optional version-file check is off by default).

**Current stable [v1.7.102](https://github.com/Levanll/LanPulse/releases/tag/v1.7.102)**: this release adds a diagnostic destination for DHCP/APIPA address acquisition issues, leading to the existing local event history. Go never reads; a separate explicit Read is required. Recent releases also add private IPv4 route comparison, scenario layout and language refresh, DoH and connection cost/data-limit diagnostic destinations, plus manual printer, SMB/NTLM, TCP ephemeral port allocation (10055) and RDP guidance. These destinations add no new detection or repair and do not establish an actual fault cause.

## Why it's different

| | Feature | What it actually is | Why it matters |
|---|---|---|---|
| 🌍 | **Region-aware by default** | Twelve profiles — mainland China, Hong Kong, Macau, Taiwan, Japan, Korea, Singapore, India, Australia, North America, Europe and a catch-all — that swap probe domains, ICMP/TCP targets, MTU probe address, recommended DNS presets, and the latency grading thresholds. Auto-detected (latency anchors → timezone → system locale), and pinnable by hand | The classic failure mode of network tools is measuring the whole world with a local ruler. Using `223.5.5.5` as a baseline and `www.baidu.com` as a resolve sample in Frankfurt will report a healthy connection as broken |
| 🛡️ | **Back up before touching anything** | Actions that execute go through a single backup layer. A backup records the available state needed for restoration (including mode flags like `was_dhcp`), not a diff. The MTU active-only record does not establish the original persistent policy; it, incomplete older stack snapshots, older whole-subtree WinINET snapshots and older NetBIOS adapter registry records are for review only, not automatic restoration. If **any required** backup item fails, **nothing is applied at all** | A half-finished backup means half your configuration can never be restored — worse than doing nothing |
| ↩️ | **Rollback with verification** | Backups are a `manifest.json`, raw file snapshots, older `reg export` `.reg` files (review only; no automatic import), and structured `state/*.json`. Supported items are checked by type and restoration is attempted in reverse order; unsupported records are not restored automatically | Local records remain available for manual review of supported settings |
| 🧪 | **Dry-run mode** | "Dry run" walks the entire backup path — creates the session, backs up every item, writes the manifest — but never calls `apply()` | Confirm the backup chain actually works before you let it change anything |
| 🔍 | **Auditable** | Every scan, repair, rollback, export, and HOSTS edit appends one JSON line to `audit.jsonl` with timestamp, action, target, result, and backup session id | "What did this thing do to my PC?" has an answer you can read, not a promise you have to trust |
| 📴 | **No telemetry or cloud sync** | No accounts or report-upload code path. Diagnostics use ICMP/DNS/TCP and related network probes; the optional version check is off by default and GETs a version file | Diagnostic and update requests are not anonymous network communication. Keep full reports local; share only necessary redacted summaries publicly |
| 🌐 | **Bilingual** | Switch language at runtime and open windows repaint immediately — no restart. A missing string renders as `⟦key⟧` instead of silently falling back | Untranslated spots stay visible instead of masquerading as a normal English UI |

## Quick start

### 1. Download

Grab one of these from [Releases](https://github.com/Levanll/LanPulse/releases/latest):

| Artifact | Use it if |
|---|---|
| [`LanPulse-1.7.102-Setup.exe`](https://github.com/Levanll/LanPulse/releases/download/v1.7.102/LanPulse-1.7.102-Setup.exe) | You want a normal install with a Start-menu shortcut |
| [`LanPulse-1.7.102-win64-portable.zip`](https://github.com/Levanll/LanPulse/releases/download/v1.7.102/LanPulse-1.7.102-win64-portable.zip) | You want the portable build — unzip and run without installing |

Before running the installer or extracting the ZIP, download [`SHA256SUMS.txt`](https://github.com/Levanll/LanPulse/releases/download/v1.7.102/SHA256SUMS.txt) from the **same official release**. Open PowerShell in your download folder and run `Get-FileHash -Algorithm SHA256 -LiteralPath ".\filename"` (replace the name with the downloaded EXE or ZIP name). Compare the result with the line for that file. Do not use the download if the checksum is missing or does not match.

> Current builds are unsigned, and SmartScreen may flag the app as unrecognized. A matching checksum only shows that the download matches the file listed on the release page; it does not authenticate the publisher or guarantee safety. Do not disable or bypass Windows protections. On managed devices, follow your organization’s policy.

### 2. Results, immediately

It starts scanning on launch and displays an assessable health score and findings, explicitly identifying incomplete or unavailable coverage. **Basic scanning needs no admin rights**; repairs requiring elevation need separate confirmation.

In diagnostic details, **Skipped and failed** groups those existing result statuses without changing the report, score or repair suggestions. A skip may be intentional; neither status proves network health or a fault.

### 3. When something needs fixing

Click **Restart as administrator** in the bottom-left, accept the UAC prompt, open **One-click repair**, and start with **Dry run**.

### 4. Attempt restoration of supported settings

**Backup & rollback** → pick a session → attempt restoration of supported items. Active MTU values, older full stack reset records, older whole-subtree WinINET registry snapshots and older NetBIOS adapter registry records are for review only, not automatic restoration.

### Requirements

| | |
|---|---|
| OS | Windows 10 **1809+** / Windows 11 / Windows Server 2019+ (the built-in self-check gate is build 10240) |
| Privileges | Scanning: standard user. Repairing: administrator (UAC) |
| Runtime | None. Both artifacts bundle the Python runtime — no .NET, no Node.js |

## Screenshots

> Historical interface illustrations; not verification of every v1.7.102 screen.

| Scenarios · pick by symptom | Overview · health score and root causes |
|---|---|
| ![Scenarios](docs/images/screenshot-scenario-en.png) | ![Overview](docs/images/screenshot-dashboard-en.png) |
| *No jargon needed — pick "slow internet" and go* | *Findings carry confidence and an evidence chain* |

| DNS tuning · current config and presets | HOSTS manager · read-only with risk labels |
|---|---|
| ![DNS tuning](docs/images/screenshot-dns-en.png) | ![HOSTS manager](docs/images/screenshot-hosts-en.png) |
| *Configured DNS and static catalog labels (ownership unverified); presets carry risk hints* | *Read-only by default; editing requires “Advanced edit”* |

| One-click fix · per-item selection and dry run | Backups & rollback · sessions and contents |
|---|---|
| ![One-click fix](docs/images/screenshot-repair-en.png) | ![Backups & rollback](docs/images/screenshot-backup-en.png) |
| *Each item shows before → after; high-risk items start unchecked* | *Every backed-up item is visible; restoration can be attempted for supported items* |

| Diagnostics · all 14 checks with raw evidence | Reports & logs · three formats plus the audit trail |
|---|---|
| ![Diagnostics](docs/images/screenshot-diagnose-en.png) | ![Reports & logs](docs/images/screenshot-report-en.png) |
| *Click a row to expand metrics, advice, and JSON evidence* | *HTML / JSON / TXT and the audit.jsonl trail* |

| Settings · language and region | |
|---|---|
| ![Settings](docs/images/screenshot-settings-en.png) | |
| *Switch Chinese / English in place; region drives probe sets and thresholds* | |

## At a glance

**14 checks · 7 scenarios · 9 root-cause rules · 15 registered actions (persistent MTU writes, both full stack resets, both WinINET proxy changes and the NetBIOS write paused, including automatic restoration)**

- **Symptom-first entry**: pick “slow internet”, not “check DNS” — only relevant checks run
- **Diagnostic display filters**: view results by status, with matched and total counts; filtering does not change reports, scoring or repair suggestions.
- **Root cause analysis**: collapses several anomalies into 1-3 findings with confidence, evidence chain, and what was already ruled out
- **Three deep checks**: layered web timing (which stage stalls), DNS tampering comparison, latency under load
- **Backup and review**: supported repairs are backed up first; restoration can be attempted for supported settings, but not every change is reversible
- **Region-aware**: twelve probe sets and threshold profiles
- **Bilingual**: switch at runtime; missing strings surface explicitly instead of silently falling back
- **Auditable**: \udit.jsonl\ records every system change


## Why this exists

Windows' built-in troubleshooter only performs generic steps: reset the adapter, flush ARP, reset Winsock. It will never tell you "your DNS was pointed at an address that no longer exists", "your HOSTS file has 37 entries pointing at `0.0.0.0`", or "MTU is configured as 1500 but the path only carries 1492" — and those are exactly the causes behind "chat works, web pages don't".

| | Built-in troubleshooter | Manual debugging | LanPulse |
|---|---|---|---|
| Finding the problem | Finishes with "no problems detected" | Read `ipconfig` / `netsh` output one by one | 14 checks, one verdict, one score |
| DNS sanity | Not checked | Requires knowing what to test and how latency looks | Measured lookup samples, with separate configured-address catalog hints (ownership unverified) |
| HOSTS hijacking | Not checked | Manually open `C:\Windows\System32\drivers\etc\hosts` | Parsed line by line, graded: normal / blocked / suspected hijack |
| Seeing changes first | — | Remember it yourself | `before → after` read live for every item, plus dry run |
| Undoing a bad change | System Restore (if enabled) | Reconstruct from memory | Review local backups and attempt restoration of supported items |
| Knowing what changed | Nothing | Nothing | `audit.jsonl`, one line per action |
| Being in Europe | — | Research which targets to test | Switches to the `global` profile automatically |

## Features

### Diagnosis · start from a symptom, not a metric

Users do not know which technical check they need. So the entry point is the symptom:

| Scenario | For | Checks run |
|---|---|---|
| ⏱ Slow internet | Pages crawl, downloads drag, video buffers | DNS lookup / MTU / reachability / stack — 7 checks |
| ⚡ Frequent drops | Drops out now and then; a router restart fixes it | Adapter / IP / gateway / proxy — 6 checks |
| 🌐 Sites won't open | Some or all sites fail while chat apps work | Layered web / HOSTS / proxy / gateway — 7 checks |
| 🎮 Gaming lag | Bandwidth fine, latency not | Bufferbloat / MTU / gateway — 5 checks |
| 🛡 Check for tampering | Sites look altered or redirect to ads | HOSTS / DNS tampering / firewall — 6 checks |
| ◉ Windows says offline | Network icon looks wrong or apps report offline while websites work | Windows profile state (adapter) / connectivity / DNS / proxy / gateway — 6 checks |
| ◎ Full checkup | Everything | 14 checks |

A scenario **only selects which checks run — it never changes how any check decides**. The same check produces identical data in every scenario.

For intermittent dropouts, the scenario page offers an explicit local read of recorded Windows Wi-Fi connection events over the past 24 hours, grouped into less than 15 minutes, 15 minutes to under one hour, one to under six hours, and six to 24 hours. Counts cover at most 200 matching records across adapters, not matched to a particular dropout, wake, VPN or current adapter. Disconnections can be intentional; no matching records read does not prove stable connectivity.

If the Wi-Fi option is missing, explicitly read WLAN AutoConfig status, aggregate direct required-service states, and administrative-state counts for visible physical WLAN-typed adapters on the scenario page. Get manual troubleshooting guidance based on observed states. No Wi-Fi scan, network probe, service start, settings change or saved result; no identified adapter does not prove hardware absent, and administrative Up does not prove a connection. See [Microsoft’s Windows Wi-Fi troubleshooting guide](https://support.microsoft.com/en-us/windows/experience/connectivity-networking/fix-wi-fi-connection-issues-in-windows).

If Windows lists a Wi-Fi adapter but no networks appear, or its Wi-Fi control is missing, open the adjacent “Can't find Wi-Fi networks? Manual guide”. Review device wireless controls, Windows Wi-Fi and Airplane mode separately (Windows may retain prior Wi-Fi preferences), compare another device's expected network list if convenient, and review supported band documentation. Consult the administrator on managed devices; do not bypass restrictions or change settings on this basis. This independent static guide is not a test: it does not read radio state, scan, probe, execute commands, change settings or save data. A listed adapter, running service or displayed switch state does not establish network visibility or reachability.

If a previously used Wi-Fi network is visible but will not reconnect, choose **Review saved Wi-Fi**. Check that you have the necessary sign-in details before forgetting a personal network, and consult IT for managed networks. Forgetting can interrupt connectivity. A separate explicit button requests Windows' Manage known networks page; if it is unavailable, the app gives the manual Settings path. LanPulse neither reads nor changes saved profiles, forgets or reconnects to networks, nor tests connectivity here. The diagnostic index shortcut only locates this control. See [Microsoft's Windows Wi-Fi troubleshooting guide](https://support.microsoft.com/en-us/windows/experience/connectivity-networking/fix-wi-fi-connection-issues-in-windows).

If the Internet works but a NAS, printer or shared folder cannot be found, explicitly read Windows-reported local connection profile categories on the scenario page. Results show only the interface index and Public, Private, Domain authenticated or unknown categories, preserve multiple rows, and count omitted or unverifiable records. No device scan, SMB or port test, network-category or security change. Check the intended connection and permissions; Private does not establish sharing access, and untrusted networks should retain protections. See [Microsoft’s Windows file sharing guide](https://support.microsoft.com/en-us/windows/experience/connectivity-networking/file-sharing-over-a-network-in-windows).

For SMB access denied on Windows 11 24H2 or later, configured SMB NTLM blocking may deny access when Kerberos is unavailable (some IP, workgroup or NAS targets). The existing SMB policy guidance does not read NTLM policy or establish the cause. Ask IT or the server administrator to review naming, authentication and policy; do not disable NTLM blocking or add exceptions just to regain access.

If Windows reports no Internet access while a browser or some applications work, explicitly click Read in the adjacent NCSI probe configuration (read-only) panel; no input is needed. Shows only independently confirmed 0/1 or missing/other/unconfirmed/access denied/unavailable states for the three fixed local DWORD fields EnableActiveProbing, NoActiveProbe and DisablePassivePolling. Not effective GPO, defaults, policy precedence, actual NCSI probe status, reachability or cause. Do not modify probing from this alone; consult an administrator on managed networks. Actual Windows registry-read compatibility is unverified. No network, DNS, registry/settings changes or automatic repair, and no results persisted in app logs, settings, reports or exports. Stop only discards the result; after timeout the worker may continue and another manual read may be busy. An uncertain thread start locks this read for the app process; Clear does not unlock it. See [Microsoft NCSI troubleshooting guidance](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/troubleshoot-ncsi-guidance).

The scenario page also offers an explicit, roughly one-minute local observation of interface-type status counts and Windows-reported connectivity, at most six samples about ten seconds apart. Stop at any time. It adds no connectivity probes, settings changes, saved history, or scoring. No observed change does not prove stability or Internet reachability.

If public Wi-Fi connects but the sign-in page does not appear, explicitly read the aggregate Windows connectivity hint (Windows 10 version 2004 or later). Constrained access can indicate sign-in is required; other levels do not rule out a portal. No additional network probe, URL opening, configuration or scoring changes. Verify the official network and use the Windows sign-in action if offered, or contact the operator/IT. The interface waits about two seconds at most; a pending native local read can outlive stop/timeout and blocks repeat calls until it finishes.

If a single website fails, the scenario page can explicitly check Windows name resolution for one ASCII full hostname (punycode for international names) when network probes are enabled. It shows returned address families, non-global answers or a bounded lookup outcome without displaying addresses. The OS may use HOSTS, cache, or a system resolver; browser Secure DNS and proxy paths can differ. It does not connect to the site, change settings, save/upload the input, or affect the report or score. A timeout does not prove DNS failure; a previous native lookup may still be running.

If Wi-Fi disappears even when WLAN AutoConfig runs, explicitly read problem-code counts for records Windows reports as present Net setup-class devices: 0/10/22/28/43, other nonzero and unknown. This is not Wi-Fi-only or an individual device identifier; missing-driver devices may be under Other devices. No network probe, driver or device change or saved/exported result. See [Microsoft Device Manager error codes](https://support.microsoft.com/en-us/windows/hardware/drivers/error-codes-in-device-manager-in-windows).

If a known NAS, printer or another private IPv4 device is unavailable, explicitly read the interface index, selected prefix length and next-hop category Windows reports for one canonical RFC1918 address. Local route selection only; no ping, TCP or DNS tests, no route change, and no input/result retained in LanPulse reports or logs (Windows command auditing may record the input). A private address may be routed via VPN; selection does not establish device or service reachability, physical adjacency or the actual future traffic path. See [Microsoft Find-NetRoute](https://learn.microsoft.com/en-us/powershell/module/nettcpip/find-netroute).

For a private IPv4 device that behaves differently before and after an approved network change, enter one canonical RFC1918 address in the existing private IPv4 route-selection panel. Manually read the result, choose Keep baseline, then manually read the same address again after the approved change. The comparison shows same or changed for only three existing Windows fields: interface index, prefix length and next-hop category. A valid second reading is required; no stale comparison is shown while reading, after cancellation or when unavailable.

The baseline is temporary in-memory state in the current scenario page. Editing the address (even if changed back), leaving the page or choosing Clear baseline clears it. It is not written to reports, logs or persistent storage. No new provider, request, probe, networking setting change, repair or report behavior. Interface indices can be reused; equal fields do not establish equal actual routes, and differences do not identify a VPN, fault cause, reachability or network recovery. Do not change network settings on this evidence alone.

Native wrapping preserves the full text of the long English labels on six existing scenario Read buttons when available width is insufficient; existing Chinese labels remain unwrapped. The module-card grid uses one or two columns according to the available width, retaining existing actions, keyboard access and text. The scenario page now follows main-window language changes.

Actual formal Windows PR and exact merged-main offscreen Qt synthetic regression covers both languages, widths of 1080 and 813, normal and enlarged fonts, full natural height, zero horizontal overflow, the six existing buttons and card layout, keyboard access, temporary-baseline ownership and language refresh. Both formal CI runs passed 1,468 tests, 248 subtests, zero skips, 3,187 keys per language and all 13 steps. This does not establish real Windows provider behavior, every DPI or assistive technology combination, an actual traffic route or network recovery.

For a network printer that cannot be found, appears offline or has stuck print jobs, open Printer guide under the scenario page's private IPv4 route tool, or search the diagnostic index for printer offline, print queue, IPP or WSD. The guide distinguishes the symptoms, shared-host and direct-printer paths, and how to inspect the existing Windows print queue manually. LanPulse reads no print jobs, sends no print/discovery/network probes, and changes no print services, drivers, ports, security settings or repair plan. A local route observation is not proof of printer reachability or successful printing; consult IT on managed networks. See [Microsoft's printer connection guidance](https://support.microsoft.com/en-us/windows/hardware/printer/fix-printer-connection-and-printing-problems-in-windows).

For an unexpected path in a multi-interface/VPN environment, explicitly select IPv4/IPv6 and one current interface index in the separate IP interface route preferences panel. Read reported IgnoreDefaultRoutes, AutomaticMetric and InterfaceMetric in the ActiveStore/default-compartment request scope. An index may change; fields can be independently unconfirmed, and one matching row is distinct from no rows, multiple rows or failure. Point-in-time configuration only: no route query or actual traffic-path prediction, and no evidence of saved configuration, VPN leaks, policy or reachability. No settings change, network probe or retention in LanPulse reports/logs/exports (Windows command auditing may record the input). Consult an administrator on managed devices. See [Microsoft Get-NetIPInterface](https://learn.microsoft.com/en-us/powershell/module/nettcpip/get-netipinterface).

For computer-name access problems after a VPN reconnect, explicitly enter one current interface index in the separate DNS registration settings panel. Read the reported address registration and use-of-connection-suffix settings independently as enabled, disabled or unconfirmed. An index may change or be reused. Point-in-time configuration only; no suffix text, DNS query or dynamic registration, and no evidence of actual DNS records, successful updates, record removal, effective Group Policy, VPN protection or reachability. No settings change, network probe or retention in LanPulse reports/logs/exports (Windows command auditing may record the input). On managed devices ask IT to check intended settings and actual records separately. See [Microsoft Get-DnsClient](https://learn.microsoft.com/en-us/powershell/module/dnsclient/get-dnsclient).

On the scenarios page, quick navigation and selected action rows adapt to available width in narrow windows or with enlarged fonts; longer labels wrap without changing the action, keyboard focus or diagnostic result. The change was tested with bilingual offscreen Qt stylesheet-font stress on Windows, not every real DPI, font or assistive-technology configuration.

The Overview uses actual content width and effective font metrics to arrange the health panel, status/findings and quick actions. Narrow windows stack panels and can move quick cards from two columns to one, with vertical scroll access and original actions/signals retained. Windows offscreen Qt bilingual synthetic normal/enlarged-font regression passed; not every real display configuration is verified.

To isolate a possible local HOSTS mapping, the HOSTS page can find one exact ASCII hostname (including punycode and local single-label names) in the last successfully loaded saved snapshot. It shows matching line numbers, address categories and the total, without displaying other aliases or specific IPs, performing network requests, modifying the file/settings or changing the score. No match is not proof of successful resolution or connectivity; reload if the file may have changed. Unsaved edits are excluded. Bulk cleanup shares the table diagnostic classifier but permits only more conservatively eligible single-host lines. It refuses the entire operation if a candidate contains another alias, an inline comment or uncertain formatting, or if current bytes differ from the reviewed snapshot or verified backup. Cleanup is confirmed separately on the HOSTS page, never included in a one-click repair selection, and checks the expected output bytes afterward. These point-in-time checks are not atomic compare-and-replace and cannot rule out concurrent edits.

After a repair or settings change, a new checkup can show per-check severity changes and exclusion reasons on the report page when recorded settings and privileges match. Missing, failed, skipped, duplicate and invalid results are not comparable. This uses fixed check IDs without preserving earlier report contents, adding network probes or changing exported fields. Matching settings do not prove the same network or route, or that a repair worked. See [Microsoft wireless troubleshooting baseline guidance](https://learn.microsoft.com/en-us/troubleshoot/windows-client/networking/wireless-network-connectivity-issues-troubleshooting).

When changing public IPv4 DNS or restoring automatic configuration, verify the local target against the backup adapter identifiers and strictly read back configuration source and ordered static addresses. An unconfirmed read is not reported as verified; the original backup is retained for user-directed rollback. Configuration readback does not establish name resolution or Internet reachability, and adapter identity observations are not atomic. Additional local snapshots may increase repair time.

IPv4 DNS write receipts distinguish setting the first static server, adding later servers and switching to automatic mode, with counts of command returns without reported failure and later planned commands not reached. Partial returns do not prove a configuration took effect; a failure or timeout does not prove it remained unchanged. Forward write receipts omit raw setting-command output and execution exceptions; necessary backup adapter identifiers and addresses may remain, so receipts are not anonymized. Keep the backup, original command sequence/target/readback, and consult IT before changing managed networks. No new retry, compensation, probe or automatic rollback; these receipts do not establish actual name resolution or Internet reachability.

HOSTS rollback verifies actual bytes against the backup, and undoing a newly created file checks the original path is absent and the archived file matches. If verification is inconclusive, report failure, retain the backup and do not automatically write again. Path/readback checks are point-in-time, not atomic or a guarantee of subsequent file state or website reachability.

DNS rollback also validates the recorded mode and address list, locates the current adapter by the saved GUID without relying on the old alias or index, and reads back the target configuration. If not confirmed, the backup is retained and the setter is not automatically repeated. This does not verify reachability or guarantee atomicity.

For DNS rollback, when the manifest references a saved state copy, first compare its strict JSON with the inline configuration. A missing or inconsistent copy stops automatic restoration and retains the backup. Valid inline-only legacy backups remain supported; consistency checking is not tamper authentication.

Rollback confirmation lists all configuration items and warns that later manual changes may be overwritten. The selected session is compared again before executing; if its contents change, this restoration is stopped. The transient fingerprint is not retained or a tamper-authentication mechanism and does not replace backup file checks.

Proxy diagnostics distinguish matching, differing and non-comparable reported static endpoint maps, preventing false mismatches from equivalent HTTP/HTTPS map order or representation. This compares explicit endpoints only, not bypass lists, automatic configuration or actual proxy paths. Existing probe and repair safeguards are unchanged.

The explicit active-connection proxy configuration read reuses the existing local automatic detection (WPAD) getter and also reports whether PAC URL and proxy-server address fields were returned. It reads no field contents or addresses, executes no discovery or connection test, and does not establish nonempty, valid or effective settings or an application's path. Failed reads remain unconfirmed, not reported as absent fields. The current process user and active connection (LAN, dial-up or VPN) may differ from other applications; no diagnosis of WSL, browser or network faults, and no change to repairs, scoring or reporting.

The explicit IPv4 MTU store read displays reported active and persistent values only for one uniquely matched visible connected physical adapter across both censuses and two strictly matching IPv4 store records; otherwise it remains unconfirmed. Sequential reads are not atomic and do not establish the traffic path, VPN/WSL MTU, a fault, an explicit persistent override or recoverable rollback baseline. No active probes or settings changes; persistent MTU writes and automatic rollback remain paused.

To investigate one known local Windows UDP port, explicitly read a separate UDP endpoint records panel that counts anonymous returned records by wildcard, loopback, other reported address forms and unconfirmed categories. The existing TCP Listen panel is unchanged. A successful zero-record observation is distinct from a failed read, and actual addresses or process identities are not displayed. No active bind, network probe or settings change; records establish neither port availability, successful binding, ownership, route, firewall access, WSL/container/NAT nor actual reachability.

If a known destination stalls or an application behaves differently from a proxy, enter one known canonical dotted-decimal IPv4 address (first octet 1–223, including a loopback proxy endpoint) and remote TCP port 1–65535 under Remote TCP states (read-only), then explicitly read exact matching rows from the local connection table. Shows only the 12 documented TCP states and unconfirmed counts, including zeros, not unique connections or processes. SYN_SENT is a point-in-time opening stage, not proof of timeout/filtering; Established does not establish application/TLS/Internet success; no matching rows do not prove unreachability. Actual provider compatibility is unverified. No connection attempt, probe, DNS/reverse lookup, process or local endpoint inspection, connection close, route/settings/protection change or automatic repair. Windows command auditing may record inputs; the app does not save inputs or results. Stop only discards this result. See [Microsoft MSFT_NetTCPConnection](https://learn.microsoft.com/en-us/windows/win32/fwp/wmi/nettcpipprov/msft-nettcpconnection).

If new outbound connections to several destinations start failing, Remote TCP states (read-only) includes manual ephemeral-port guidance: 10055 (WSAENOBUFS) indicates insufficient socket buffer space or a full queue, and many TIME_WAIT/CLOSE_WAIT rows for one destination do not establish port exhaustion. Ask the app vendor or IT; do not change port ranges, registry settings or timers, terminate processes, or weaken protections on this evidence.

For Remote Desktop (RDP) trouble, search RDP, Remote Desktop, 3389 or the Chinese equivalents in Find a diagnostic to reach the existing remote TCP panel. Separate failure to connect, access denial at sign-in and freezes/disconnects after sign-in. Ask the remote PC owner or IT to review wake state, built-in Remote Desktop hosting support, remote access configuration and account authorization. For approved direct connections confirm the actual port (TCP 3389 is only the default); gateways, VPNs, UDP, IPv6 and other ports can differ. For recurring freezes note the stage and time and compare client/host Windows builds with official Microsoft Windows release health. Local IPv4 TCP counts do not establish authentication, a working session, reachability or recovery; the guide reads no RDP settings, sessions, accounts or logs. Do not expose RDP to the Internet, disable NLA/firewall protection, change UDP, bypass an approved VPN or reset networking on this evidence.

If dual-stack applications, proxies or VPNs behave differently, click Read under Prefix precedence (read-only) on the scenarios page; no address input is needed. Compares only the two confirmed precedence numbers reported by the local Windows Active store for IPv4-mapped `::ffff:0:0/96` and IPv6 default `::/0`, not a system-wide family preference or actual connection path. Other prefixes, labels, address selection, routes and application behavior may differ. Missing/unconfirmed rows do not establish absence or disablement; do not infer reachability, a VPN leak or a fault, or change configuration based on this alone. Actual provider compatibility is unverified; no network request, probe, DNS lookup or settings change. Stop only discards this result. See [Microsoft MSFT_NetPrefixPolicy](https://learn.microsoft.com/en-us/windows/win32/fwp/wmi/nettcpipprov/msft-netprefixpolicy).

For local application bind errors 10013, 10048 or 10049, open the independent manual bind-error / excluded ranges guide. Only after explicitly choosing the address family and protocol are the two fixed read-only reference commands shown, distinguishing current from saved configuration. LanPulse displays text only, never executes or copies commands, parses or collects output. Excluded ranges differ from dynamic assignment ranges; an error or empty endpoint listing does not establish port availability or ownership. Do not remove exclusions, open ports or weaken protections; consult application documentation or an authorized administrator on failure or uncertainty. Existing TCP/UDP panels, tasks and reports stay unchanged.

If a browser works but a command-line tool or app fails, explicitly inspect the presence (not the values) of HTTP_PROXY, HTTPS_PROXY, ALL_PROXY and NO_PROXY in the LanPulse process, current account saved user settings and saved system settings. No values, credentials, other variables, network probes or changes. Saved settings can differ from an already running process; nonempty is not proof of validity or use. See [Microsoft PowerToys Environment Variables](https://learn.microsoft.com/en-us/windows/powertoys/environment-variables).

Three symptom shortcuts at the top of the scenarios page jump to the existing proxy-variable, known private IPv4 route, or name-resolution policy tools. They navigate only and never start a check or change settings.

Find a diagnostic is a separate local search over fixed bilingual titles, descriptions and symptom aliases for 27 common existing panels. Explicitly choose and go to scroll/focus; search, Enter and cancellation never start a check or repair. No network, query persistence, change to busy tasks, inputs or reports. In narrow windows titles wrap to actual width and details scroll independently; actual Windows offscreen bilingual Qt, enlarged-font and keyboard checks passed, not every DPI or assistive-technology configuration.

If websites still load while Windows updates, Microsoft Store downloads or OneDrive background sync are paused, search metered, background sync, Store download, Windows Update or OneDrive in the scenario page's Find a diagnostic. Explicitly choose Connection cost / data limits and go to locate the existing hint and Read connection cost and data restrictions button. Go does not read, execute, take over a busy task or alter prior results, inputs or reports. Only a separate explicit click on the existing button reads Windows' preferred-connection cost category and independent restriction flags. Metered connections may affect background activity, while OneDrive may also pause for reasons such as battery saving; a result does not establish an application's actual route, available quota, billing, cause or connectivity. The new index entry changes no provider, network probe, security setting, repair, scoring or report. See [Microsoft metered connections](https://support.microsoft.com/en-us/windows/experience/connectivity-networking/metered-connections-in-windows).

If Windows and browser DNS behavior differs, search DoH, secure DNS, encrypted DNS or browser DNS in the scenario page's Find a diagnostic. Choose Windows Secure DNS (DoH) and go to locate the existing local DoH configuration comparison hint and Read DoH configuration summary button. Go does not read, take over a busy task, or alter prior results, inputs or reports. Only a separate explicit click on the existing Read button compares configured Windows DNS server address entries with the local DoH catalog, without sending a DNS query. Results do not establish actual encrypted traffic, browser/VPN resolver paths, reachability or a fault cause; do not disable encrypted DNS or change browser policy or networking on this evidence. See [Microsoft Get-DnsClientDohServerAddress](https://learn.microsoft.com/en-us/powershell/module/dnsclient/get-dnsclientdohserveraddress).

Find a diagnostic on the scenario page adds the 27th fixed destination, DHCP client event history. For address acquisition problems, search DHCP, APIPA, 169.254 or valid IP configuration to locate the existing hint and Read button; the original 26 retain their relative order. Go only scrolls and focuses. It does not read, take over a task or alter existing results, inputs or reports. Only a separate explicit click on View recent DHCP client events reads counts of critical, error and warning records from the local DHCP client Admin log over the past 24 hours (at most 200 matching records; no event message text). Records may cover different adapters and do not establish a specific adapter, current lease, renewal failure, fault cause or network recovery; no records does not establish network health. The new navigation changes no provider, probe, system setting, repair, scoring or report behavior. See [Microsoft DHCP client troubleshooting](https://learn.microsoft.com/en-gb/troubleshoot/windows-server/networking/troubleshoot-problems-dhcp-client).

When short host names fail but fully qualified names work, explicitly inspect two reported global DNS suffix setting flags and the returned list entry count. This does not establish an actual suffix search path or order, and does not inspect connection-specific suffixes, disclose or save suffix values, query DNS or change settings. See [Microsoft Get-DnsClientGlobalSetting](https://learn.microsoft.com/en-us/powershell/module/dnsclient/get-dnsclientglobalsetting).

Web samples report only the destination address family selected by the existing successful TCP connection (IPv4, IPv6, IPv4-mapped IPv6, or unconfirmed). The new family row does not show the address (other existing report evidence is not anonymized by this change) and does not verify the other address family or actual application/VPN path. IPv4-mapped IPv6 does not prove a native IPv6 path. See [RFC 8305](https://www.rfc-editor.org/rfc/rfc8305.html).

Web samples also show the first parsed HTTP status token (such as 401/403/407 or 5xx) to distinguish observed response types. This does not verify a complete response, page availability, or another application’s path; scoring, proxy authentication and access policies are unchanged. See [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html).

Layered web timing describes LanPulse’s own sample requests, not the browser path. Certificate errors or slow DNS/TLS do not independently establish a cause or automatically recommend DNS changes or disabling protection; ask IT to review managed certificate, proxy and security policies.

When a current selected warning or critical web-timing result reports a certificate as not yet valid or expired, **Review Windows date and time** explicitly requests the Windows Date & time Settings page. A certificate in the observed chain may be invalid even with the correct local clock; this observation does not diagnose a clock fault, a browser path or a server fault. Do not set an arbitrary time or bypass certificate verification. Consult IT on managed devices. LanPulse neither reads nor changes time settings here, initiates synchronization, adds a sample, nor changes report or repair logic. Other certificate failures alone do not trigger this control; older or hidden results cannot launch it. See [Microsoft's certificate validity error documentation](https://learn.microsoft.com/en-us/windows/win32/com/com-error-codes-4).

If some names fail after using a VPN, explicitly inspect counts from Windows’ effective name-resolution policy (NRPT). Only exact all-name '.' entries, other namespace text, and unconfirmed records are counted. No names or server addresses are shown, no DNS query or policy changes are made. Legitimate policies may remain after VPN disconnect; counts do not prove an application's actual resolution path or the cause of failure. See [Microsoft Get-DnsClientNrptPolicy](https://learn.microsoft.com/en-us/powershell/module/dnsclient/get-dnsclientnrptpolicy).

For suspected name-resolution differences after VPN reconnects, explicitly enter one dotted ASCII DNS name without a trailing root dot (use already-encoded Punycode for internationalized names) in the read-only Exact DNS cache entry observation. It counts only matching local Windows cache rows reported as Success, NotExist, NoRecords or unconfirmed, without a full-cache query, echoing names, IPs, TTL, records or errors, or saving them in reports/logs (Windows command auditing may record the input). No matching rows is not NXDOMAIN; statuses do not establish actual resolver paths, cache validity or reachability. No new DNS query, automatic flush or settings change. Ask IT on managed networks. See [Microsoft Get-DnsClientCache](https://learn.microsoft.com/en-us/powershell/module/dnsclient/get-dnsclientcache).

For suspected DHCP/APIPA or automatic-address configuration symptoms, explicitly inspect the Windows-reported current state and configured start mode of the local DHCP Client service in the read-only scenarios panel. No service name, interface or address input and no automatic read. Missing, null, wrong-type and unknown values stay unconfirmed independently; no matching row, multiple rows and failure are distinct. Running does not establish a working client, and configured start mode is not runtime state or a fault diagnosis; no inference about DHCP servers, leases, addresses or Internet reachability. No dependency read or service changes. Discard read does not stop the service; no DHCP traffic, release/renewal, network probe or automatic repair. Ask IT on managed devices. See [Microsoft DHCP client troubleshooting](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/troubleshoot-problems-dhcp-client).

For a specific private LAN host symptom, manually enter one canonical RFC1918 IPv4 address and the current Windows interface index you explicitly want to inspect, then read matching local IPv4 neighbor-cache status in the scenarios panel (default compartment, ActiveStore only). No automatic interface selection or route association; an index can change or be reused, so check it yourself (see Microsoft [Get-NetIPInterface](https://learn.microsoft.com/powershell/module/nettcpip/get-netipinterface)); the app does not run this query. No match, multiple rows, unavailable, unconfirmed, and a matching row with unknown reported state are distinct. Even Reachable does not prove device access, MAC correctness, subnet/broadcast, route, guest/VPN path, fault or Internet reachability. No link-layer address read, active ARP refresh, packet probe, cache flush, settings change or automatic repair recommendation; discard does not stop the provider. The app does not save either input or raw records; Windows command auditing may record the address and index. See [Microsoft Get-NetNeighbor](https://learn.microsoft.com/en-us/powershell/module/nettcpip/get-netneighbor?view=windowsserver2025-ps).

For local or VPN/VM-host slow downloads with relatively normal uploads, explicitly read Receive Segment Coalescing (RSC) configured and reported operational status in the scenarios panel. This counts returned rows from Windows' local visible RSC-capable scope, not unique or all adapters. IPv4 TCP and IPv6 TCP each have all nine configured yes/no/unknown × reported operational yes/no/unknown combinations, including zero counts, partial unknown and unusual pairs, without a fault diagnosis. Actual client provider compatibility is unverified; no rows or an unavailable read does not establish lack of support, disabled state or a fault. No adapter identity, raw record or cause is displayed; no inference about speed, CPU bottleneck, actual flow offload, VPN/guest path or which adapter is in use. No packet probe, setting change, automatic offload control or repair recommendation. See [Microsoft Get-NetAdapterRsc](https://learn.microsoft.com/en-us/powershell/module/netadapter/get-netadapterrsc?view=windowsserver2025-ps).

For symptoms such as missing Wi-Fi switches or networks, enter a verified current WLAN interface GUID (canonical lowercase, nonzero, no braces or spaces) in the scenarios panel and explicitly read radio state. If unsure, use Get-NetAdapter | Select-Object Name,InterfaceGuid yourself in Windows PowerShell to verify the target; the app never runs that command, enumerates or auto-selects interfaces. Shows only the nine Windows-reported hardware × software on/off/unknown combinations and PHY record counts, not airplane mode, switch position, hardware defect, actual traffic or cause. Actual WLAN provider compatibility is unverified. No packets, scan, current-connection query, location permission request, toggle, settings change or automatic repair. The GUID and raw output are not saved in reports, settings, logs or exports; local system auditing may still occur. Stop only discards results; timeout or uncertain process state locks radio-state, PHY-capability and AutoConfig reads in this app process, and Clear does not unlock it. See [Microsoft WLAN_RADIO_STATE](https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/ns-wlanapi-wlan_radio_state).

To distinguish wireless-standard-related reported entries from radio state, enter one verified current canonical WLAN GUID in the adjacent WLAN PHY capability (read-only) panel and explicitly click Read. Shows only positive counts of fixed reported PHY types, positive unconfirmed counts and total entries, not unique hardware. HE does not distinguish Wi-Fi 6/6E; EHT does not establish a current Wi-Fi 7 connection. A missing type does not prove a hardware limitation. Do not infer actual bands, 6 GHz, regulatory permission, network visibility or cause. Actual provider compatibility is unverified; no enumeration, scan, traffic, connection, location request, settings write or repair, and identity/results are not persisted. Stop only discards; an uncertain launch or drain locks all three WLAN reads for this app process, and Clear does not unlock them. See [Microsoft WlanGetInterfaceCapability](https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/nf-wlanapi-wlangetinterfacecapability).

Added WLAN automatic configuration (read-only) in Scenarios for investigating a known wireless interface that does not connect or reconnect automatically as expected. Manually enter one verified current WLAN interface GUID (canonical lowercase, nonzero, no braces or spaces) and explicitly click Read. Shows only Windows-reported automatic configuration enabled, disabled or unconfirmed for that interface. This flag is distinct from the WLAN AutoConfig service's running state and is not a saved network profile. When automatic configuration is disabled, Windows does not automatically connect to wireless networks from that interface, but the setting may be intentional or managed policy. The flag alone does not diagnose disconnections, network visibility, an actual connection, reachability or successful reconnection. Review the intended interface and setting; consult IT for managed devices. No automatic settings change or repair. The fixed local Native Wi-Fi query uses only WlanQueryInterface's automatic configuration flag, accepting an exact four-byte BOOL on success. No interface enumeration, scan, connection, network probe, SSID/BSSID read, location permission request or settings write. The GUID goes to the fixed child via stdin only; identity and result are not stored in reports, settings, app logs or exports. Windows may audit activity and OS permission prompts cannot be ruled out. Stop discards the result without guaranteeing immediate native termination. Radio-state, PHY-capability and AutoConfig reads share serialization and the uncertain-launch/drain latch; Clear does not unlock them. See [Microsoft WlanQueryInterface](https://learn.microsoft.com/en-us/windows/win32/api/wlanapi/nf-wlanapi-wlanqueryinterface).

After DHCP renewal, address-layer verification passes only if the original adapter is uniquely confirmed and Windows reports its canonical first non-link-local unicast IPv4 as Preferred. This is not an Internet reachability test. The backup records the old address and gateway; rollback does not automatically restore a DHCP lease.

DHCP renewal receipts retain the selected adapter, release/renew return codes and required address observations, but no longer copy raw ipconfig console output or command/readback exception text. A command-wait timeout or reported execution failure does not prove the command had no effect; a failed command or service state does not establish the cause. Check the intended connection and, if needed, use the existing Read DHCP Client control in Scenarios to review local service state; consult IT or the router administrator before changing settings. No new retries, compensation, probes or service changes; existing command sequence, target checks, backup and readback remain. Selected adapter aliases, GUIDs, addresses and local backup information may still be present; receipts are not anonymized.

For suspected IP conflicts, DHCP/APIPA or single-family problems, explicitly inspect Windows-reported active unicast IPv4/IPv6 address state counts and Duplicate interface indices. This covers returned ActiveStore records in the default network compartment, potentially including virtual or loopback interfaces. Zero records or Preferred do not establish no conflict or reachability; no IPs or device names shown, no DAD disabling or automatic repair. Reported SkipAsSource enabled, disabled and unconfirmed row counts for IPv4/IPv6 are independent of address states; they do not establish the actual source address, DNS registration, routing or reachability. No extra query or settings change. See [Microsoft Get-NetIPAddress](https://learn.microsoft.com/en-us/powershell/module/nettcpip/get-netipaddress).

Adapter and IP checks show the Windows-reported state of the first selected IPv4 address only when its record and interface index can be strictly bound. Known non-Preferred states no longer receive a positive address-format indicator alone; primary adapter selection, scoring and repair suggestions remain unchanged. This state does not establish the actual source address or network reachability.

The IP configuration check neutrally distinguishes the selected first IPv4 address as RFC1918 private, RFC6598 shared, other IPv4 (which may still be special-use), or unconfirmed. This does not establish NAT, carrier-grade NAT, a public endpoint, actual traffic path or external reachability. The new observation is unscored; existing health scores and repair suggestions remain unchanged. Historical observations and the compatible private boolean are not reclassified.

DNS configuration presents nonempty IPv4 address counts and fixed catalog matches neutrally; unmatched labels indicate unconfirmed ownership. It no longer penalizes or suggests trimming a list based solely on count or the former fixed overseas set. Actual operator, resolver, path and performance remain unverified. Independent configuration findings and repair suggestions are unchanged; stored historical observations and evidence are not reinterpreted.

### Root cause analysis · several anomalies, one plain-language finding

Seeing "gateway anomaly + slow DNS + MTU mismatch" leaves a user with no idea what to fix first, or whether these share a cause.

Nine rules aggregate evidence across checks and emit 1-3 findings:

```
Windows Firewall is turned off            [confidence: high]
  This is a security risk and does not cause the current connectivity problem
  → Turn the firewall back on
```

Each finding carries a **confidence** level (high/medium/low rather than a
percentage that cannot be defended), the **evidence chain** that fired the rule,
the **possibilities already excluded**, and the **action to take**.

Anomalies not covered by any rule are listed separately, never force-fitted to a cause.

### Scanning · 14 independent units

| Check | What it inspects |
|---|---|
| Adapter & link state | Enabled/connected state, link speed, virtual adapter detection; Windows-reported connectivity (separate from measurements) |
| IP configuration | APIPA (`169.254.*`), subnet vs. gateway consistency, static vs. DHCP |
| Default gateway & routes | Whether a default route exists, whether it points at this adapter, multi-gateway priority |
| DNS server config | Current server list, manual/automatic source, static catalog matches (ownership unverified) |
| Name resolution & latency | Real timed DNS queries (`dnsapi!DnsQuery_W`, cache bypassed) |
| HOSTS file | Parsed line by line and graded: normal / blocked / suspected hijack |
| System proxy | WinINET proxy state, numeric loopback TCP attempts, PAC configuration |
| TCP/IP stack parameters | Receive-window auto-tuning level, RSS, and related settings |
| MTU & fragmentation | Path MTU measured by DF-ping bisection, compared against the configured value |
| Windows Firewall | Domain / private / public profile states |
| Internet reachability & latency | ICMP plus TCP 443 handshakes, graded against regional thresholds |
| **Web page load speed** | DNS / TCP / TLS / first-byte timed separately, plus certificate checks |
| **DNS tampering** | Two regional reference providers. Different public CDN addresses alone trigger no warning. |
| **Latency under load** | Idle and loaded latency with a 24 MiB read limit. Insufficient overlapping samples skip grading. |

Every unit is wrapped by `run_check()`, which handles timing and isolation. A crashing unit becomes a `SKIP` result with the original exception recorded in the report — **it never fails the whole scan**.

### Repairing · 15 registered actions (persistent MTU writes, both full stack resets, both WinINET proxy changes and the NetBIOS write paused)

| Action ID | What it does | Risk | On by default |
|---|---|---|---|
| `dns.flush_cache` | Flush the DNS resolver cache | Low | ✅ |
| `dns.set_public` | Switch to public DNS servers (preset selectable) | Medium | ✅ |
| `dns.restore_dhcp` | Return DNS to automatic | Low | ✅ |
| `hosts.clean_bad_lines` | Remove only eligible single-host lines (explicit selection) | Medium | ⬜ |
| `hosts.restore_default` | Replace HOSTS with the Windows default template | **High** | ⬜ |
| `tcp.autotuning` | Restore TCP receive-window auto-tuning | Medium | ✅ |
| `tcp.heuristics` | Disable heuristic window scaling (deprecated since Win10 1803 — skipped when run) | Medium | ⬜ |
| `tcp.reset_stack` | Reset the TCP/IP stack (registered, paused; historical restart flag retained) | **High** | Unavailable; review old records only |
| `proxy.reset` | Formerly disabled the manual WinINET proxy and removed its server address (writes paused) | Medium | Old records for review only; no automatic restore |
| `proxy.restore_auto` | Formerly disabled the manual WinINET proxy while keeping its address, auto-detection and WinHTTP settings (writes paused) | Low | Old records for review only; no automatic restore |
| `adapter.renew_dhcp` | Renew DHCP (**interrupts connectivity and may change the IP address**) | **High** | ⬜ |
| `adapter.reset_stack` | Reset Winsock and the TCP/IP stack (registered, paused; historical restart flag retained) | **High** | Unavailable; review old records only |
| `mtu.optimize` | Persistent adapter MTU change (advanced parameters retained; writes paused; requires `target_mtu`) | Medium | Record only; no automatic restore |
| `firewall.ensure_enabled` | Re-enable Windows Firewall | Medium | ✅ |
| `netbios.disable_public` | Formerly disabled NetBIOS over TCP/IP persistently (advanced action; writes paused; may affect legacy names, shares and printers) | Medium | Valid old records for review only; no automatic restore |

Proxy findings do not establish the intended or managed proxy route, so neither proxy repair action is automatically recommended. Both writes and automatic rollback are now temporarily unavailable because older whole-subtree registry backups cannot reliably restore only the changed values and establish the same user. Existing diagnostics and Windows Settings navigation remain unchanged. A failed local TCP attempt is a warning, not proof of a total outage. If you intentionally use a personal proxy/VPN app, reopen it and retry; for work/school contact IT. Review Windows manual proxy settings only for a known abandoned personal proxy. Leave automatic, PAC, VPN and managed settings unchanged. For a current proxy warning with guidance, explicitly choose Open Windows proxy settings in diagnostic details to request the Settings page. LanPulse changes no setting and cannot guarantee the page is available.

**High-risk actions are never pre-selected**, and that is locked by a unit test rather than good intentions.

**Upgrading** — Keep your backups. Older registry snapshots, including those with SHA-256 checksums, are no longer automatically imported; unconfirmed legacy generic registry entries are refused. Ambiguous older entries cannot be restored by individual action. DNS cache contents and DHCP leases cannot be reproduced. Both full TCP/IP / Winsock resets and automatic rollback are paused: older registry snapshots do not establish complete original stack state before or after restart. Old records remain available for local review; historical restoration timestamps do not prove the original state was restored. Both WinINET proxy writes and automatic rollback are also paused: whole-subtree HKCU Internet Settings snapshots do not guarantee restoring only changed values, preserving unrelated later changes or confirming the same user. The advanced NetBIOS write and automatic rollback are also paused: older records cannot distinguish backup-only from an actual write, reliably establish the original state or account for later changes. Valid older records are for local review only; unconfirmed or conflicting records fail and do not establish the actual original state or restoration. Manual backup no longer creates those incomplete stack snapshots, whole-subtree proxy snapshots or NetBIOS adapter registry records. A session containing unrestored entries is not marked fully restored. The DNS cache flush action does not read or save cache entries. A successful command return does not establish that the cache remains empty or that a website works. For mixed backups, only other recorded, independent and supported settings can be considered for rollback; records connected to NetBIOS by conflicting keys or owners are not automatically restored. In the DNS Tuning page, explicitly confirm a standalone flush of the entire dynamic Windows DNS client cache. No checkup, adapter inventory or DNS server change is required. No automatic network recheck; return to the DNS page for a deliberate retry.

When Ethernet and Wi-Fi coexist, adapter and IP checks show neutral observations for other connected, identifiable interfaces whose observed IPv4 addresses are exclusively in 169.254/16. Configured IPv4 DHCP status is distinguished as enabled, disabled or unknown, with interface-specific troubleshooting guidance. No DHCP server-failure, whole-PC offline or IPv6-unavailable conclusion, extra probe, scoring change or repair action follows from the observation.

### Executing · strict ordering

```text
begin()           create the backup session directory
  ↓
backup() × N      back up each item; any failure → abort, nothing is applied
  ↓
store.save()      persist the manifest for later local review and attempted restoration of supported items
  ↓
apply() × N       a failing action is marked FAILED, the rest continue (actions are independent)
  ↓
verify() × N      read back and verify; result lands in ActionResult.verified
  ↓
report partial=True  if anything failed, say "roll back this session"
```

**Why a backup failure aborts everything:** half a backup means half the configuration can't be restored. Better to report "nothing was changed because the backup failed".

**Why an apply failure doesn't:** supported actions touch different objects (such as DNS / TCP settings / HOSTS). One failure shouldn't drag the others down.

### Planning · no blunt force

`RepairEngine.plan()` does three things *before* the backup phase:

1. **Availability probe** (`action.available()`) — unsupported actions are dropped with a reason, instead of exploding during the backup phase
2. **Conflict removal** — `dns.set_public` and `dns.restore_dhcp` are mutually exclusive; the first one wins
3. **Parameter validation** — a missing or out-of-range `target_mtu` raises `ValueError` **at planning time**; no clamping, no silent fallback

Point 3 is deliberate: guessing an MTU creates a PMTU black hole (names resolve, pages never load), which is worse than leaving it alone. The selected adapter configuration and a one-destination IPv4 DF sample are separate observations. A difference is informational, not evidence the selected adapter is faulty, and no persistent MTU change is suggested from an unbound sample. Explicit parameter validation remains compatible, but persistent MTU writes and automatic rollback are paused: the active MTU record does not establish the original persistent policy. Old records remain visible, and other restorable items in mixed backups are unaffected.

### Cross-region · twelve profiles

| Profile | Resolve probes | Reachability anchors | DNS presets (in order) | Resolve grading |
|---|---|---|---|---|
| `cn` Mainland China | baidu / qq / taobao / bilibili | 223.5.5.5 / 119.29.29.29 | Alibaba+Tencent → 114 → overseas public → DHCP | 60 / 150 / 400 ms |
| `hk` Hong Kong | google / cloudflare / yahoo.com.hk | 1.1.1.1 / 9.9.9.9 | Cloudflare+Google → HK local → Quad9 → DHCP | 50 / 140 / 400 ms |
| `mo` Macau | google / cloudflare / gov.mo | 1.1.1.1 / 9.9.9.9 | Cloudflare+Google → Macau local (CTM/MTel) → Quad9 → DHCP | 55 / 150 / 420 ms |
| `tw` Taiwan | google / cloudflare / yahoo.com.tw / pchome | 1.1.1.1 / 168.95.1.1 | Cloudflare+Google → HiNet → Quad9 → DHCP | 50 / 140 / 400 ms |
| `jp` Japan | google / cloudflare / yahoo.co.jp / rakuten | 1.1.1.1 / 202.12.27.33 | JP local → Cloudflare+Google → Quad9 → DHCP | 50 / 140 / 400 ms |
| `kr` South Korea | google / cloudflare / naver / daum | 1.1.1.1 / 168.126.63.1 | KR local → Cloudflare+Google → Quad9 → DHCP | 50 / 140 / 400 ms |
| `sg` Singapore / SEA | google / cloudflare / straitstimes / shopee.sg | 1.1.1.1 / 165.21.83.88 | Cloudflare+Google → SG local → Quad9 → DHCP | 60 / 160 / 450 ms |
| `in` India / South Asia | google / cloudflare / flipkart / rediff | 1.1.1.1 / 49.44.44.44 | Cloudflare+Google → IN local → Quad9 → DHCP | 80 / 220 / 600 ms |
| `au` Australia / NZ | google / cloudflare / abc.net.au / gumtree | 1.1.1.1 / 139.130.4.5 | Cloudflare+Google → AU local → Quad9 → DHCP | 80 / 200 / 550 ms |
| `na` North America | google / cloudflare / wikipedia / github | 1.1.1.1 / 8.8.8.8 | Cloudflare+Google → Quad9 → OpenDNS → NA local → DHCP | 60 / 160 / 450 ms |
| `eu` Europe | google / cloudflare / wikipedia / heise.de | 1.1.1.1 / 9.9.9.9 | EU public (GDPR) → Cloudflare+Google → Quad9 → DHCP | 60 / 170 / 450 ms |
| `other` Other regions | google / cloudflare / wikipedia / github | 1.1.1.1 / 9.9.9.9 | Cloudflare+Google → Quad9 → OpenDNS → DHCP | 90 / 230 / 600 ms |

`other` catches every network we cannot identify, with the loosest thresholds of any
profile — **a user we fail to identify should never be told their network is broken**.

Detection order, strongest signal first — all local, **no geo-IP database and no lookup API**:

1. **Latency scoring** — TCP handshake RTT against a China anchor vs. global anycast anchors; a 60 ms gap is required before it is trusted. This can only answer "am I in mainland China": East Asian regions differ by a dozen milliseconds from each other, and anycast is local everywhere, so latency alone cannot pin down a country
2. **Timezone** — reads `TimeZoneKeyName` (not `StandardName`, which returns un-matchable resource strings like `@tzres.dll,-572` on localized Windows); precise down to the country
3. **System locale** — `zh-CN → cn`, `zh-HK → hk`, `zh-MO → mo`, `zh-TW → tw`, `ja → jp`, `ko → kr`, `en-AU → au`, `en-GB → eu`, European languages → `eu`, everything else → `other`

You can pin the profile at **Settings → Region** and detection follows immediately. **The interfaces and grading logic are universal; only "where to aim" is regional** — and that lives in exactly one module, `core/region.py`.

> Known limitation: mainland China, Hong Kong and Macau all share the `China Standard Time`
> key, so the timezone alone cannot tell them apart; the HK and Macau profiles rely entirely
> on the system region code (`zh-HK` / `zh-MO`).

### Safety · three layers

```text
Layer 1  Privileges   Scanning works unelevated; actions that need elevation are
                      blocked in the UI first, so nothing "does nothing" silently
   ↓
Layer 2  Transaction  Nothing is modified before it is backed up; a failed backup
                      aborts the entire round
   ↓
Layer 3  Verification Every action is read back immediately; backup integrity is
                      checked before rollback
```

Safety written only in the docs doesn't count. It has to be visible while you operate:

| Measure | Where |
|---|---|
| High-risk actions unchecked by default | Repair page (`default_selected` in `action_ids.py`, locked by tests) |
| `before → after` per item | Repair page rows, read live from `preview()` |
| Second confirmation with item list, backup path, risk warning | `_confirm()` on the repair page |
| "Dry run" walks the backup path but changes nothing | Repair page, `dry_run=True` |
| Three-phase per-item state (backup / apply / verify) | Repair page, live |
| Audit trail, viewable and exportable | Reports & logs page |
| HOSTS edits require entering "Advanced edit" and confirming | HOSTS page |

## Architecture

```text
                        ┌──────────────────────────────┐
                        │        main.py entry point    │
                        │  mutex → logging → Qt → window│
                        └───────────────┬──────────────┘
                                        │
        ┌───────────────────────────────┼───────────────────────────────┐
        │                               │                               │
        ▼                               ▼                               ▼
┌───────────────┐             ┌──────────────────┐            ┌─────────────────┐
│  app/ui/      │  read only  │  core/           │ only system │  app/report.py  │
│  9 pages+set. │ ──────────▶ │  check engine    │ write path  │  HTML/JSON/TXT  │
│  widgets/theme│             │  repair + backup │ ─────────▶  │  app/logging_   │
└───────┬───────┘             └────────┬─────────┘             │  setup (audit)  │
        │                              │                       └─────────────────┘
        │  progress / results (Qt)     │
        └──────────────────────────────┘
                                       │
                          ┌────────────▼─────────────┐
                          │  Native Windows APIs      │
                          │  netsh / ipconfig / route │
                          │  reg / winreg / WMI-CIM   │
                          │  dnsapi!DnsQuery_W        │
                          └───────────────────────────┘
```

Two hard boundaries:

- **`core/**` never imports Qt.** The engines run and are tested without a UI (`tools/verify_repair.py` does exactly that).
- **There is exactly one path to writing the system**: changes are captured through `BackupStore.capture*()` in `core/backup.py` and only then applied by an `apply()` in `core/repair/*_actions.py`. No exceptions.

## Project layout

```text
LanPulse/
├── core/                  check & repair engines (no UI dependency)
│   ├── models.py          the single contract: CheckResult / DiagnosticReport / ActionResult
│   ├── registry.py        check registration and exception isolation
│   ├── checks/            14 check units
│   ├── repair/            15 registered actions (including paused items) + transaction orchestration + rollback
│   ├── backup.py          backup/rollback layer (the only path that writes the system)
│   ├── region.py          region profiles and network-environment detection
│   ├── settings.py        persisted settings
│   └── i18n.py            runtime language switching
├── app/
│   ├── ui/                theme, custom widgets, 9 pages
│   ├── report.py          HTML / JSON / TXT report export
│   ├── sysutil.py         elevation / single instance / environment self-check
│   ├── i18n_zh.py / i18n_en.py
│   └── logging_setup.py   runtime log + audit trail
├── installer/             Inno Setup script and license
├── scripts/               build scripts
├── tests/                 unit tests
└── docs/                  design and user documentation
```

Worth knowing about:

| Path | Why |
|---|---|
| `core/context.py` | Read-only snapshot per scan: adapters, HOSTS text, command output are collected lazily and cached, so 11 units don't each spawn PowerShell |
| `core/platform_win.py` | The only exit point for Windows calls (command execution, atomic writes, adapter collection, version checks) |
| `core/action_ids.py` | Single source of truth for all 15 actions; checks emit ids, the UI looks ids up, the engine dispatches on ids |
| `core/repair/rollback.py` | The only rollback implementation; paused and unconfirmed legacy registry entries are blocked first, then supported items are dispatched by `kind` with necessary elevation checks |
| `tools/verify_repair.py` | Engine self-test: planning, parameter validation, `dry_run` execution, rollback — without modifying the system |

## Tech stack

| | Choice | Why |
|---|---|---|
| Language | Python 3.12 | System calls work through `ctypes` and the standard library; no compile step, fast iteration |
| UI | PySide6 6.8 (Qt 6, LGPL) | Strong custom drawing (`QPainter` gradients and glow), high-DPI friendly, clear commercial licensing; an order of magnitude smaller than Electron |
| Packaging | PyInstaller 6.22, **one-directory mode** | One-file mode re-extracts the Qt runtime on every launch (3-6 s cold start) and triggers more AV false positives; one-directory starts in under 1.5 s |
| Installer | Inno Setup 6 | Simple scripts, an official Simplified Chinese language file, and both artifacts come from the same spec |
| System layer | `netsh` / `ipconfig` / `route` / `reg` / WMI-CIM / `winreg` / `dnsapi!DnsQuery_W` / `wininet` | All native, no third-party drivers or services, widest compatibility |
| Data formats | JSON (reports, backup manifests), older `.reg` (historical registry records, review only), HTML (visual report) | No database; records are readable in Notepad. Only supported records can be used to attempt manual restoration |
| Tests | pytest: logic, synthetic providers and bilingual Windows offscreen Qt UI regression | CI needs no interactive window or administrator rights; not proof of actual network recovery or every DPI/assistive-technology combination |

**Zero runtime dependencies.** Development and packaging need exactly three extra packages — `PySide6`, `PyInstaller`, `pytest` (see [CONTRIBUTING.md](CONTRIBUTING.md)). The application itself uses only the standard library plus PySide6.

## Documentation

| Document | Audience | Contents |
|---|---|---|
| [User guide](docs/使用说明.md) (Chinese) | End users | Every page, how to read a verdict, how to restore |
| [Design notes](docs/设计方案.md) (Chinese) | Developers / reviewers | Technology rationale, safety model, 13 real defects and their fixes, validation data |
| [Closed-loop test report](docs/闭环实测报告.md) (Chinese) | Anyone evaluating safety | Historical repair-then-rollback run: 12 state probes, zero difference; not current verification of paused actions or other environments |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Contributors | Dev setup, tests, builds, code rules, commit conventions |
| [SECURITY.md](SECURITY.md) | Security researchers | Reporting channel, response times, supported versions |
| [CHANGELOG.md](CHANGELOG.md) | Everyone | Version history (Keep a Changelog) |

## Changelog

Full history in **[CHANGELOG.md](CHANGELOG.md)**; binaries and per-release notes in **[Releases](https://github.com/Levanll/LanPulse/releases)**.

## Roadmap

### In progress

- [ ] **Code signing** — currently unsigned, so SmartScreen may show a warning; an OV/EV certificate is the plan
- [ ] **Full elevated end-to-end validation** — the current suite covers pure logic and read-only paths; the full apply → rollback loop is still verified by manual dry runs and needs a real administrator environment
- [x] **More region profiles** — done in v1.2.0: 3 coarse profiles split into 12

### Under consideration

- [ ] A standalone CLI over the engines (`core/` is already UI-free; it just needs an entry point)
- [ ] A "repair worksheet" report view grouped by problem type
- [ ] More language catalogs (`t()` and the catalog mechanism are ready; only translations are missing)

### Explicitly out of scope

- ❌ Telemetry, crash reporting, usage statistics
- ❌ Cloud accounts or configuration sync
- ❌ Automatically changing DNS or MTU on VPN / tunnel adapters (that would break your existing configuration)
- ❌ Any form of "silent repair" — every change is selected and confirmed by you

## Contributing

Issues and pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first — three rules are non-negotiable:

1. **No new third-party runtime dependencies** (PySide6 and the standard library are enough)
2. **All user-facing text goes through `t()`** — no hard-coded Chinese or English strings
3. **Anything that modifies the system must go through `core/backup.py`** — never write the system directly

### Reporting a bug

Check [existing issues](https://github.com/Levanll/LanPulse/issues) first. Include your LanPulse version, Windows version, and steps to reproduce. In a public issue, share only relevant, redacted check results or log excerpts. The full-report save confirmation can omit raw evidence for this export only without changing the global setting; when the global option is off, inclusion is unavailable. Omitting raw evidence does not anonymize a report. For public feedback, prefer the in-app redacted summary. Do not upload full reports or full logs.

### Credits

- [PySide6 / Qt](https://www.qt.io/) — the foundation for the UI and custom-drawn widgets
- [PyInstaller](https://pyinstaller.org/) — turns a Python program into a double-clickable exe
- [Inno Setup](https://jrsoftware.org/isinfo.php) — the installer
- Everyone who reported a problem — half of this project's 9 real defects came from actual environment feedback

### Star History

[![Star History Chart](https://api.star-history.com/svg?repos=Levanll/LanPulse&type=Date)](https://star-history.com/#Levanll/LanPulse&Date)

## Privacy at a glance

| Question | Answer |
|---|---|
| Does it upload anything? | **No.** There is no upload code path — no telemetry, no accounts, no sync |
| Does it phone home? | Two cases. **Checkup**: DNS queries and ICMP/TCP probes. **Update check**: only after you enable it, a GET for a version file (`latest.json`). Neither includes an account, device ID or usage statistics; network peers may see the IP address and probe targets |
| What does the update check leak? | The request carries only a fixed `User-Agent: LanPulse/<version>`. Any HTTPS request lets the server see your IP; that is transport reality, not data this app collects. Off by default |
| Does it use the network? | Diagnostic DNS queries and ICMP/TCP and related probes measure resolution and reachability; the version check is optional. Neither is anonymous network communication |
| What device and network details can the report include? | Reports are generated locally but can include hostnames, IP addresses, adapter names, and gateway details. **Share only relevant, redacted excerpts in public issues** |
| Where does data live? | All under `%LOCALAPPDATA%\LanPulse\`: `backups\`, `logs\app.log`, `logs\audit.jsonl`, `settings.json` |
| How do I remove everything? | Delete the program folder, then `%LOCALAPPDATA%\LanPulse\`. **Make sure you no longer need a rollback first** |
| Can I turn probing off? | Yes. **Settings → Scanning → Allow network probing** disables every check that needs the internet; only local configuration is inspected |

## License

Released under the **[MIT License](LICENSE)**, Copyright (c) 2026 LanPulse Contributors.

Use it, modify it, redistribute it, ship it commercially, even closed-source — just keep the copyright notice and the license text.

> **A note on modifying system configuration.** MIT provides this software "as is", without warranty. Supported repairs genuinely change Windows DNS, HOSTS, some TCP/IP parameters, and firewall settings. **Confirm the backup directory is writable first** (the environment self-check tells you), and take responsibility for your own machine.

The environment self-check keeps a system-time row but marks clock accuracy as unverified: a local system-file timestamp is not an independent time reference. This row no longer reads file age or declares a clock fault or a successful clock check, and does not request synchronization or modify settings.

---

<div align="center">

**[⬆ Back to top](#lanpulse)**　｜　[中文](README.md)　｜　[Report an issue](https://github.com/Levanll/LanPulse/issues/new/choose)

</div>
