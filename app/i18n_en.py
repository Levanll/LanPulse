"""English language pack.

Conventions mirror app/i18n_zh.py: every user-facing string goes through
core.i18n.t(), and result objects carry *keys* that the UI layer translates.
Placeholder sets must match the Chinese catalog key-for-key
(tests/test_i18n.py enforces this).
"""
from __future__ import annotations

CATALOG: dict[str, str] = {
    # ------------------------------------------------------------------ #
    # Application shell
    # ------------------------------------------------------------------ #
    "app.name": "LanPulse",
    "app.brand": "LANPULSE",
    "app.tagline": "Network Checkup & One-click Fix",

    "nav.overview": "Overview",
    "nav.dns": "DNS Tuning",
    "nav.hosts": "HOSTS",
    "nav.repair": "One-click Fix",
    "nav.backup": "Backups & Rollback",
    "nav.diagnose": "Diagnostics",
    "nav.report": "Reports & Logs",
    "nav.settings": "Settings",

    "side.admin": "Running with administrator rights",
    "side.unprivileged": "Running without elevation\nSome repairs unavailable",

    # ------------------------------------------------------------------ #
    # Severity / risk
    # ------------------------------------------------------------------ #
    "sev.ok": "OK",
    "sev.info": "Notice",
    "sev.warn": "Warning",
    "sev.critical": "Critical",
    "sev.skip": "Skipped",
    "sev.failed": "Failed",

    "risk.low": "Low risk",
    "risk.medium": "Medium risk",
    "risk.high": "High risk",

    # ------------------------------------------------------------------ #
    # Common words
    # ------------------------------------------------------------------ #
    "common.none": "None",
    "common.unknown": "Unknown",
    "common.empty": "(empty)",
    "common.truncated": "… (truncated)",

    # List separators: full-width punctuation in Chinese, half-width + space in English
    "sep.summary": "; ",
    "sep.list": ", ",

    "status.ready": "Ready",
    "status.scanning": "Running checkup…",
    "status.scan_done": "Checkup complete | {n} checks | score {score}",
    "status.score": "Score {score}",
    "status.rolling_back": "Rolling back…",
    "status.task_failed": "Task failed",
    "status.detecting": "Checking: {name}",
    "status.summarizing": "Summarizing results…",
    "status.creating_backup": "Creating backup…",
    "status.phase_backup": "Backup",
    "status.phase_apply": "Apply",
    "status.phase_verify": "Verify",
    "status.progress": "{phase}: {action}",
    "status.yes": "Yes",
    "status.no": "No",
    "status.on": "On",
    "status.off": "Off",
    "status.enabled": "Enabled",
    "status.disabled": "Disabled",
    "status.success": "Succeeded",
    "status.failed": "Failed",
    "status.available": "Available",
    "status.listening": "Listening",
    "status.no_listener": "Nothing listening",
    "status.not_configured": "Not configured",
    "status.not_run": "Not run",
    "status.not_measured": "Not measured",
    "status.no_response": "No response",
    "status.unreachable": "Unreachable",
    "status.connectable": "Reachable",
    "status.unset": "Not set",
    "status.empty_paren": "(empty)",
    "status.empty_all_proxy": "(empty, everything goes through the proxy)",
    "status.direct_access": "Direct access",
    "status.direct_unset": "Not set (direct)",

    "value.static_manual": "Manually configured (static)",
    "value.static": "Static",
    "value.dhcp": "DHCP",
    "value.ipv4_dhcp_enabled": "DHCP enabled",
    "value.ipv4_dhcp_disabled": "DHCP disabled",
    "value.ipv4_dhcp_unknown": "DHCP state unknown",
    "value.dhcp_auto": "Assigned automatically (DHCP)",
    "value.dns_source_unknown": "DNS configuration source unknown",
    "value.dhcp_issued": "Provided by DHCP",
    "value.manual_specified": "Manually specified",
    "value.overseas_only": "Overseas only",
    "value.private": "Private address",
    "value.public": "Public address",
    "value.no_ip": "No IP",
    "value.no_dns": "No DNS",
    "value.no_primary_adapter": "(no primary adapter detected)",
    "value.empty": "—",
    "value.bytes": "{n} bytes",
    "value.bytes_signed": "{n:+d} bytes",
    "value.seconds": "{n} s",
    "value.ms": "{n}ms",
    "value.dnsapi": "Windows DnsQuery API",
    "value.getaddrinfo": "socket.getaddrinfo fallback",
    "value.remote": "Remote",
    "value.inconsistent": "Mismatched",
    "value.consistent": "Matched",
    "value.inbound_unknown": "Inbound policy unknown",
    "value.not_from_adapter": "Not read from the adapter",
    "value.not_read": "Not read",
    "value.netsh_subifaces": "netsh subinterface table",
    "value.mtu_source_adapter": "{name} (IPv4 interface configuration snapshot)",

    "grade.excellent": "Excellent",
    "grade.normal": "Normal",
    "grade.slow": "Slow",
    "grade.very_slow": "Very slow",
    "grade.high_latency": "High latency",
    "grade.icmp_blocked": "ICMP blocked or unreachable",

    # ------------------------------------------------------------------ #
    # Buttons
    # ------------------------------------------------------------------ #
    "btn.scan": "Start network checkup",
    "btn.scanning": "Running checkup…",
    "btn.repair": "One-click Fix",
    "btn.apply_plan": "Apply selected plan",
    "btn.restore_dhcp": "Restore automatic DNS",
    "btn.reload": "Reload",
    "btn.advanced_edit": "Advanced edit",
    "btn.exit_edit": "Exit editing",
    "btn.discard_edit": "Discard changes",
    "btn.save_hosts": "Save (auto-backup)",
    "btn.clean_hosts": "Clean abnormal entries",
    "btn.clean_hosts_n": "Clean abnormal entries ({n})",
    "btn.restore_default": "Restore system default",
    "btn.select_none": "Select none",
    "btn.select_safe": "Low risk only",
    "btn.dry_run": "Dry run first",
    "btn.execute": "Run fixes",
    "btn.execute_high": "Run fixes ({n} high-risk included)",
    "btn.open_backup_dir": "Open backup folder",
    "btn.new_backup": "Create backup now",
    "btn.rollback_session": "Restore to this backup",
    "btn.rollback_to": "Restore state of {time}",
    "btn.no_restorable": "Nothing restorable in this backup",
    "btn.export_html": "Export HTML report",
    "btn.export_json": "Export JSON",
    "btn.export_text": "Export TXT",
    "btn.refresh": "Refresh",
    "btn.yes": "Yes",
    "btn.no": "Cancel",
    "btn.close": "Close",
    "btn.confirm_save": "Save",
    "btn.confirm_execute": "Run",
    "btn.confirm_rollback": "Roll back",
    "btn.restart_admin": "Restart as administrator",
    "btn.env_check": "Environment check",

    # ------------------------------------------------------------------ #
    # Dashboard
    # ------------------------------------------------------------------ #
    "page.dashboard.headline_empty": "No checkup yet",
    "page.dashboard.metrics_title": "Current network status",
    "page.dashboard.metrics_sub": "Taken from the most recent checkup snapshot",
    "page.dashboard.problems_title": "Issues found",
    "page.dashboard.problems_empty": "Issues that need attention will be listed here after a checkup",
    "page.dashboard.problems_ok": "No network issues need attention ✓",
    "page.dashboard.entry_title": "Quick actions",
    "page.dashboard.entry.dns.title": "DNS tuning center",
    "page.dashboard.entry.dns.desc": "Inspect current DNS, test speed, switch to public DNS "
                                     "or restore automatic assignment",
    "page.dashboard.entry.hosts.title": "HOSTS manager",
    "page.dashboard.entry.hosts.desc": "View and edit HOSTS visually; spot blocked and hijacked entries",
    "page.dashboard.entry.backup.title": "Backups & Rollback",
    "page.dashboard.entry.backup.desc": "Snapshots taken before every system change, "
                                        "restorable at any time",
    "page.dashboard.entry.report.title": "Diagnostic reports",
    "page.dashboard.entry.report.desc": "Export HTML / JSON / TXT reports with all evidence "
                                        "from this checkup",
    "page.dashboard.footnote": "All detection and repair runs locally; nothing is uploaded. "
                               "Every system change is backed up beforehand and can be "
                               "restored from Backups & Rollback.",
    "page.dashboard.all_ok": "{n} checks ran, all healthy",
    "page.dashboard.has_problems": "{n} checks ran, {k} issues found",
    "page.dashboard.hostname": "Host name",
    "page.dashboard.admin": "Administrator",
    "page.dashboard.elevated": "Elevated",
    "page.dashboard.not_elevated": "Standard user (some repairs unavailable)",
    "page.dashboard.gauge.ok": "Network looks healthy",
    "page.dashboard.gauge.info": "Mostly healthy",
    "page.dashboard.gauge.warn": "Issues present",
    "page.dashboard.gauge.critical": "Needs attention",
    "page.dashboard.gauge.skip": "Limited by permissions",
    "page.dashboard.gauge.waiting": "Waiting for checkup",
    "page.dashboard.fix_tip": "Applies fixes based on the checkup; the full change list and an "
                              "automatic backup are shown before anything runs",

    "widget.health_score": "HEALTH SCORE",
    "widget.waiting_sample": "Waiting for samples",

    # ------------------------------------------------------------------ #
    # DNS page
    # ------------------------------------------------------------------ #
    "page.dns.subtitle": "Your DNS resolver decides which route every site takes — "
                         "the first place to look when pages won't open",
    "page.dns.current_title": "Current DNS configuration",
    "page.dns.current_sub": "Read from the adapter currently carrying your traffic",
    "page.dns.ipv4_servers": "IPv4 DNS servers",
    "dns.plan_apply_hint": "Change DNS on the current Internet adapter to {servers}. IPv4 source, server list and reported registration mode will be backed up; not all DNS settings.",
    "dns.plan_dhcp_hint": "Restore automatic DNS from DHCP. IPv4 source, server list and reported registration mode will be backed up first.",
    "page.dns.current_hint": "Current DNS servers appear here after a checkup",
    "page.dns.section_plans": "Choose a plan",
    "page.dns.apply_servers": "DNS for the active adapter will be set to {servers}. "
                              "IPv4 DNS source, ordered servers and reported registration mode are backed up first; not all DNS settings.",
    "page.dns.apply_dhcp": "DNS will be restored to automatic assignment by DHCP. "
                           "IPv4 DNS source, ordered servers and reported registration mode are backed up first.",
    "page.dns.plan_dhcp_servers": "Assigned automatically by the router / DHCP server",
    "page.dns.not_included": "This checkup did not include the DNS check",
    "page.dns.no_servers": "Not configured or assigned automatically",
    "page.dns.iface": "Active adapter",
    "page.dns.advice": "· {text}",

    # ------------------------------------------------------------------ #
    # HOSTS page
    # ------------------------------------------------------------------ #
    "hosts.warn": "⚠ Editing HOSTS directly is risky: a bad entry can make some sites "
                  "unreachable. The current file is backed up before saving and can be "
                  "restored from Backups & Rollback.",
    "hosts.lookup.title": "Find exact hostname in HOSTS",
    "hosts.lookup.placeholder": "Hostname only, e.g. intranet or www.example.com",
    "hosts.lookup.find": "Find exact name",
    "hosts.lookup.scope": "Search the last successfully loaded saved file only. Only well-formed ASCII hostname rows are matched. Reload if the file may have changed. No DNS lookup, network request or file change; this does not establish actual website reachability.",
    "hosts.lookup.result": "HOSTS lookup result",
    "hosts.lookup.mutating": "A file-changing operation may be in progress. Reload after it finishes.",
    "hosts.lookup.editing": "Leave Advanced Edit to search the saved snapshot. Unsaved edits are not included.",
    "hosts.lookup.unavailable": "Saved snapshot unavailable. Reload before searching.",
    "hosts.lookup.invalid": "Enter one ASCII hostname (punycode is accepted), not a URL or IP address.",
    "hosts.lookup.idle": "Enter a hostname and select Find exact name.",
    "hosts.lookup.zero": "No matching parsed rows in this snapshot. Unsupported line formats, DNS cache, proxy or browser settings may still affect access.",
    "hosts.lookup.matches": "{n} matching parsed rows in this snapshot; not a resolution or reachability test.",
    "hosts.lookup.row": "Line {n}: {category}",
    "hosts.lookup.omitted": "{n} additional matching rows not displayed.",
    "hosts.lookup.kind.unspecified": "Unspecified address",
    "hosts.lookup.kind.loopback": "Loopback address",
    "hosts.lookup.kind.broadcast": "IPv4 limited broadcast address",
    "hosts.lookup.kind.link_local": "Link-local address",
    "hosts.lookup.kind.mapped": "IPv4-mapped IPv6 address",
    "hosts.lookup.kind.ipv4": "Other IPv4 mapping",
    "hosts.lookup.kind.ipv6": "Other IPv6 mapping",
    "hosts.cleanup.ready": "Clean eligible lines ({n})",
    "hosts.cleanup.nothing": "No matching cleanup candidates.",
    "hosts.cleanup.blocked": "Bulk cleanup is unavailable for this file.",
    "hosts.cleanup.unchanged": "No change will be made.",
    "hosts.cleanup.preview_remove": "Remove {n} eligible single-host lines only.",
    "hosts.cleanup.preview_note": "Full original file is backed up before writing; eligibility and backup bytes are rechecked before cleanup. Review intentional mappings first.",
    "hosts.cleanup.reason.format": "File encoding, line boundaries or mapping format are uncertain; bulk cleanup refused. Review manually.",
    "hosts.cleanup.reason.collateral": "A candidate line contains multiple aliases or an inline comment; bulk cleanup refused to preserve them. Review manually.",
    "hosts.cleanup.reason.legacy_review": "A candidate is outside the conservative bulk-cleanup scope; no lines will be removed. Review manually.",
    "hosts.cleanup.reason.empty": "Cleanup would leave no meaningful text; bulk cleanup refused.",
    "hosts.cleanup.review": "Review the reported HOSTS mappings manually. They may be intentional; bulk cleanup is not recommended for this snapshot.",
    "hosts.cleanup.changed": "The file or backup no longer matches the verified original; cleanup refused.",
    "hosts.cleanup.removed": "Removed {n} eligible single-host lines.",
    "hosts.cleanup.verify_failed": "Current HOSTS bytes do not match the planned output. Review the file before taking further action.",
    "hosts.cleanup.verified": "Current HOSTS bytes match the planned cleanup output.",
    "hosts.cleanup.status_review": "{n} parsed mappings; {blocked} blocked-type and {watched} watched-domain lines. Review intentional mappings.",
    "hosts.cleanup.status_normal": "{n} parsed mappings; no suspicious parsed entries identified.",
    "hosts.cleanup.reload": "The saved view may be outdated; reload after the operation before considering cleanup.",
    "hosts.cleanup.review_required": "Open HOSTS, reload and explicitly review the eligible mappings before confirming cleanup. An unreviewed or changed file will not be cleaned.",
    "hosts.cleanup.confirm_reviewed": "Remove ALL {n} rows marked eligible in the reviewed saved snapshot, not just the highlighted row (line numbers: {lines}). Confirm only if you have reviewed every eligible mapping and know it is unwanted on this computer. Never remove mappings needed for managed networks, security controls or other intentional configurations. If uncertain, cancel.",
    "hosts.cleanup.conflict": "HOSTS bulk cleanup and restore default cannot be combined. Review and run one operation separately.",
    "hosts.cleanup.eligible_row": "Eligible for bulk removal",
    "hosts.tip": "Bulk cleanup removes ALL rows marked eligible, not just the highlighted row. It refuses the entire operation if any candidate is uncertain. Restore default replaces the entire file and loses custom mappings.",
    "hosts.col_line": "Line",
    "hosts.col_ip": "IP address",
    "hosts.col_domains": "Hostnames",
    "hosts.col_verdict": "Verdict",
    "hosts.read_error": "Cannot read the HOSTS file: {err}",
    "hosts.status_ok": "File looks healthy: {n} valid mappings, no suspicious entries.",
    "hosts.status_warn": "{n} valid mappings, of which {blocked} block a hostname "
                         "(typical of ad blockers or cracks). If a site won't open, check here first.",
    "hosts.status_critical": "{hijacked} suspected hijack entries and {blocked} blocked entries "
                             "found. Clean them now and run a full antivirus scan.",
    "hosts.risk.normal": "Normal",
    "hosts.risk.blocked": "Blocked",
    "hosts.risk.hijacked": "Suspected hijack",
    "hosts.note.blocked": "Blocks this hostname (common with ad filters or cracks)",
    "hosts.note.hijacked": "Critical hostname ({domains}) points to {ip}; {effect}",
    "hosts.note.hijack_blocked": "it will be blocked",
    "hosts.note.hijack_hijack": "it may be hijacked",
    "hosts.empty": "This HOSTS file has no custom mappings at all (only comments and blank "
                   "lines), which is usually the normal default state.",
    "hosts.unchanged": "Nothing changed, no need to save.",
    "hosts.judge": "{label} | {note}",

    # ------------------------------------------------------------------ #
    # Repair page
    # ------------------------------------------------------------------ #
    "page.repair.subtitle": "Items are pre-selected from the checkup; adjust them as you like. "
                            "High-risk items start unchecked",
    "page.repair.pledge": "🔒 Before applying fixes, LanPulse creates a backup. If backup fails, no fixes are applied. "
                          "Backups & Rollback can attempt to restore supported settings recorded in the backup; "
                          "protocol stack resets cannot be fully undone after a restart.",
    "page.repair.empty": "Run a network checkup first; suggested fixes will be listed here.",
    "page.repair.nothing": "This checkup found nothing that needs fixing ✓",
    "page.repair.selected": "{n} item(s) selected",
    "page.repair.selected_high": "{n} item(s) selected, {high} of them high risk",
    "page.repair.none_selected": "No fix selected yet",
    "page.repair.state.pending": "Pending",
    "page.repair.state.applied": "✓ Applied",
    "page.repair.state.skipped": "Skipped",
    "page.repair.state.failed": "✗ Failed",
    "page.repair.state.rolled_back": "Rolled back",
    "page.repair.state.rollback_failed": "Rollback failed",
    "page.repair.state.unverified": "Applied (verification failed)",
    "page.repair.state.with_message": "{text} | {message}",
    "page.repair.preview": "{target}: {before}  →  {after}",
    "page.repair.unknown_action": "Unknown action ({id})",
    "page.repair.unknown_action_desc": "This action is not registered in core/action_ids.py. "
                                       "A version mismatch is likely — do not run it.",
    "page.repair.dry_tip": "Runs the full backup and preview flow without changing any setting",
    "repair.dry_result.title": "Dry run finished",
    "repair.dry_result.empty_title": "Dry run finished: no eligible actions",
    "repair.dry_result.unchanged": "The dry run did not change any system settings.",
    "repair.dry_result.empty": "No repair actions were eligible for this dry run.",
    "repair.dry_result.unknown": "The report did not provide the number of eligible actions.",
    "repair.dry_result.planned": "This dry run included {n} planned action(s).",
    "repair.dry_result.skipped": "{n} action(s) were skipped and not included in the dry run.",
    "repair.dry_result.session": "Backup session created: {id}",
    "page.repair.confirm_head": "{n} fix(es) will be applied:",
    "page.repair.confirm_item": "  • [{risk}] {title}",
    "page.repair.confirm_backup": "A backup session is created beforehand (location: {path}).",
    "page.repair.confirm_high": "Warning: {n} high-risk action(s) may require a restart or overwrite custom settings.",
    "page.repair.confirm_high_ack": "I understand the high-risk actions and their effects.",
    "page.repair.confirm_stack_reset": "Resets TCP/IP settings and the Winsock catalog; custom settings may be lost and third-party network software may need recovery. Restart is required for full effect. LanPulse can only attempt to restore saved registry settings before restart; this is not a full system backup or a guarantee of recovery.",
    "page.repair.confirm_recovery_access": "Network access may be lost, including remote control, VPN or file transfers. Save work first. Continue only if you have local physical access or an independent recovery path that does not rely on this connection. On a managed PC consult IT before proceeding.",
    "page.repair.confirm_recovery_ack": "I understand the risks and have independent recovery access.",
    "page.repair.confirm_ask": "Continue?",
    "page.repair.confirm_title": "Confirm applying fixes",

    # ------------------------------------------------------------------ #
    # Backup page
    # ------------------------------------------------------------------ #
    "backup.warn": "Rollback restores only the items recorded in the backup; changes you made "
                   "to the system afterwards are left untouched.",
    "backup.restore_unavailable": "This backup contains no restorable items",
    "backup.confirm_cancel": "Cancel",
    "backup.confirm_dns_registration": "DNS rollback refuses the item if the current registration mode differs from the saved mode or cannot be confirmed, including after a failed setter. Older backups without a saved mode retain the current confirmed mode, not its historical value. Keep the backup and consult IT if restoration is blocked.",
    "backup.confirm_hosts_created": "This will undo the recreated HOSTS file while keeping a copy of the template. If the file has changed, restoration of this item will stop.",
    "backup.accessible.sessions": "Backup sessions",
    "backup.accessible.details": "Backup details",
    "backup.pick_hint": "Select a backup on the left to see details",
    "backup.count": "{n} backup session(s)",
    "backup.col_time": "Time",
    "backup.col_kind": "Type",
    "backup.col_summary": "Contents",
    "backup.restored_suffix": " (restored)",
    "backup.no_changes": "(no persistent state changed)",
    "backup.not_restorable": "This session recorded no restorable state and exists only as an "
                             "audit trail",
    "backup.empty_title": "No backups yet.",
    "backup.empty_hint": "A backup is created automatically before every repair. You can also "
                         "click Create backup now to snapshot the current network configuration.",
    "backup.created": "Created",
    "backup.host": "Host",
    "backup.privilege": "Privilege at backup",
    "backup.privilege_admin": "Administrator",
    "backup.privilege_user": "Standard user",
    "backup.restored_once": "Already restored once at {time}",
    "backup.items": "Backed-up items ({n})",
    "backup.no_persist": "This operation touched no persistent configuration and is recorded "
                         "for audit purposes only.",
    "backup.dir": "Folder: {path}",
    "backup.confirm_summary": "Attempt to restore the following {n} configuration items to the state recorded at {time}.",
    "backup.confirm_items_accessible": "Complete list of configuration items to restore",
    "backup.confirm_changed": "The selected backup or manifest content changed or could not be confirmed. No restoration was started; refresh and confirm again.",
    "backup.confirm_title": "Confirm rollback",
    "backup.confirm_body": "{n} configuration item(s) will be restored to the state of {time}:\n\n"
                           "{items}",
    "backup.confirm_more": "\n  …",
    "backup.confirm_tail": "Rollback may overwrite manual changes made after this backup, and the network may drop briefly. Continue?",
    "backup.open_fail_title": "Cannot open folder",
    "backup.new_tip": "Snapshot the current network configuration before changing anything",

    # ------------------------------------------------------------------ #
    # Diagnose page
    # ------------------------------------------------------------------ #
    "page.diagnose.col_check": "Check",
    "page.diagnose.col_status": "Status",
    "page.diagnose.col_summary": "Conclusion",
    "page.diagnose.col_duration": "Time",
    "page.diagnose.pick": "Select any check on the left to see details",
    "page.diagnose.meta": "{n} checks | {host} | {time}",
    "page.diagnose.chip_tip": "{label}: {n}",
    "page.diagnose.section_metrics": "Metrics",
    "page.diagnose.section_advice": "Recommendations",
    "page.diagnose.section_evidence": "Raw evidence",
    "page.diagnose.error": "Check failed: {err}",

    # ------------------------------------------------------------------ #
    # Report page
    # ------------------------------------------------------------------ #
    "report.export_title": "Export this machine's report",
    "report.export_sub": "Full reports may include hostnames and network configuration. "
                         "For public feedback, paste only relevant redacted excerpts, not the original report.",
    "report.not_yet": "No checkup yet",
    "report.export_confirm.title": "Save full report?",
    "report.export_confirm.message": "Full reports may include hostnames and network configuration. "
                                     "LanPulse does not upload the file. If the save folder is synced or backed up, "
                                     "that service may still copy it. For public feedback, use the redacted summary instead.",
    "report.export_confirm.save": "Save full report",
    "report.export_confirm.historical": "This report is from an earlier checkup and may not reflect current settings. "
                                        "For a current report, run another checkup.",
    "report.export_confirm.historical_json": "The JSON file will not indicate that the app marked this checkup as historical.",
    "report.export_confirm.changed": "The report changed while this dialog was open. Nothing was saved. Review the report and try again.",
    "report.export.audit_write_failed": "The report was saved, but the export could not be recorded in the audit log.",
    "report.export_confirm.cancel": "Cancel",
    "report.export_confirm.evidence_on": "The option to include raw evidence is on. What is included depends on the format and check results.",
    "report.export_confirm.evidence_off": "The raw evidence section is off. Other report fields may still identify your device or network.",
    "report.export_confirm.evidence_changed": "The raw evidence setting changed while this dialog was open. Nothing was saved. Review the setting and try again.",
    "report.tip_html": "Full HTML report for local viewing or private troubleshooting.",
    "report.tip_json": "Full structured data for local processing or archiving.",
    "report.tip_text": ("With raw evidence enabled, TXT only includes excerpts from warnings and critical results. "
                        "Use HTML or JSON for evidence from other checks. Redact before sharing."),
    "report.feedback.preview": "Preview redacted feedback summary",
    "report.feedback.hint": "Includes only the LanPulse version, check IDs, and statuses. Nothing is uploaded automatically; you decide whether to share it.",
    "report.feedback.snapshot": "This preview is a snapshot and does not update while open.",
    "report.feedback.historical": "These results are from a previous checkup and may not reflect the current network.",
    "report.feedback.summary_accessible_name": "Feedback summary text",
    "report.feedback.copy": "Copy summary",
    "report.feedback.cancel": "Cancel",
    "report.audit_title": "Operation audit trail",
    "report.audit_detail_accessible_name": "Audit event details",
    "report.filter.all": "All events",
    "report.filter.repair": "Repairs",
    "report.filter.rollback": "Rollbacks",
    "report.filter.accessible_description": "Audit event filter",
    "report.filter.backup": "Backups",
    "report.col_time": "Time",
    "report.col_event": "Event",
    "report.col_target": "Operation",
    "report.col_result": "Result",
    "report.count": " | {n} record(s)",
    "report.count_recent": " | {n} in the latest {limit} records",
    "report.audit_refresh_failed": "Could not read audit history. Refresh to try again.",
    "report.audit_refresh_failed_cached": "Could not refresh audit history. Showing previously loaded records.",
    "report.ok": "Succeeded",
    "report.fail": "Failed",
    "btn.scan_again": "Run another checkup",
    "report.comparison_scope_differs": "Before/after comparison unavailable: checkup settings or permissions differ, or were not recorded.",
    "report.comparison_scope_reasons": "Before/after comparison unavailable: {reasons}.",
    "report.comparison_reason.missing_scope": "checkup scope was not recorded or is invalid",
    "report.comparison_reason.scenario": "checkup scenario differs",
    "report.comparison_reason.probe_permission": "network probe permission differs",
    "report.comparison_reason.region_setting": "region setting differs",
    "report.comparison_reason.timeout": "time limit setting differs",
    "report.comparison_reason.effective_region": "effective regional profile differs",
    "report.comparison_reason.privileges": "administrator privileges differ",
    "report.comparison_no_match": "Before/after comparison unavailable: no check has a usable result in both checkups.",
    "report.comparison_counts": "Severity before/after: lower {lower}, higher {higher}, same {same}; {excluded} not comparable.",
    "report.comparison_caution": "Compares recorded severity only. Matching checkup settings do not mean the network or route was unchanged, and do not establish that a repair worked.",
    "report.comparison_view": "View check comparison",
    "report.comparison_details": "Check-by-check comparison (previous → current)",
    "report.comparison_row": "{name}: {before} → {after} ({change})",
    "report.comparison_state.missing": "Not recorded",
    "report.comparison_state.failed": "Check failed",
    "report.comparison_state.duplicate": "Duplicate results",
    "report.comparison_state.invalid": "Unrecognized status",
    "report.comparison_change.lower": "Lower severity",
    "report.comparison_change.higher": "Higher severity",
    "report.comparison_change.same": "Same severity",
    "report.comparison_change.excluded": "Not comparable",
    "report.comparison_unknown_records": "{n} unrecognized check records across both scans were not compared.",
    "report.historical_short": "Previous checkup · scan again",
    "report.historical_hint": "Settings may have changed. Run another checkup before using these suggestions.",
    "report.export.historical_notice": "The app marked this checkup as historical. Do not use it to assess current settings.",
    "report.summary": "Latest checkup: {time} | host {host} | {n} assessed, {un} unavailable | "
                      "{score_label} | {k} issues found",
    "report.summary_unelevated": " | ran without administrator privileges",

    # ------------------------------------------------------------------ #
    # Settings page
    # ------------------------------------------------------------------ #
    "settings.section.general": "General",
    "settings.section.scan": "Detection",
    "settings.section.backup": "Backups",
    "settings.section.safety": "Safety",
    "settings.section.report": "Reports",
    "settings.section.data": "Data management",
    "settings.language.title": "Interface language",
    "settings.language.desc": "Applies immediately, no restart needed",
    "settings.language.auto": "Follow system",
    "action.needs_restart": "⚠ Takes effect after a restart; rollback is only valid before restarting",
    "settings.region.title": "Network region",
    "settings.region.desc": "Chooses which probe targets and DNS plans are used",
    "settings.region.auto": "Detect automatically",
    "settings.region.auto_hint": "The region is inferred from time zone, system language and "
                                 "measured latency.",
    "settings.region.detected": "Detected as “{region}”",
    "settings.region.detected_cached": "Last checkup detected “{region}”",
    "settings.region.basis": "Based on: {basis}",
    "settings.region.basis.timezone": "system time zone {tz}",
    "settings.region.basis.latency_cn": "latency pointing to mainland China (China anchor {cn} ms)",
    "settings.region.basis.latency_not_cn": "latency pointing outside mainland China "
                                            "(global anchor {gl} ms)",
    "settings.region.basis.locale": "system language",
    "settings.region.basis.none": "no time zone or latency available; fell back to the "
                                  "most lenient profile",
    "settings.region.shared_tz": "Mainland China, Hong Kong and Macau share one time zone, so "
                                 "the time zone alone cannot separate them — this result relies "
                                 "on the system region code. If it is wrong, pick a region above.",
    "settings.region.fixed_hint": "Pinned to “{region}”; probe targets and DNS plans for that "
                                  "region are used.",
    "settings.autoscan.title": "Checkup on startup",
    "settings.autoscan.desc": "Run a full checkup automatically when the app opens",
    "settings.save_failed": "Could not save settings",
    "settings.offline_session": "The selected network feature is off for this session. Check it again on the next start because the change could not be saved.",
    "settings.probe.title": "Allow network probes",
    "settings.probe.desc": "When off, only local configuration is read and no network request "
                           "is made (connectivity and MTU measuring are skipped)",
    "settings.timeout.title": "Probe timeout multiplier",
    "settings.timeout.desc": "Raise it on slow networks so normal slowness is not reported "
                             "as a fault",
    "settings.backupkeep.title": "Backups to keep",
    "settings.backupkeep.desc": "Older sessions beyond this count are pruned automatically",
    "settings.highrisk.title": "Extra confirmation for high-risk actions",
    "settings.highrisk.desc": "Ask once more before running a high-risk repair",
    "settings.reportfmt.title": "Default report format",
    "settings.reportfmt.desc": "Format used by the export buttons on the report page",
    "settings.reportfmt.html": "HTML (single-file page)",
    "settings.reportfmt.json": "JSON (structured data)",
    "settings.reportfmt.text": "TXT (plain text)",
    "settings.evidence.title": "Include raw evidence in exported reports",
    "settings.evidence.desc": "Turning this off omits the raw evidence section from exported reports. "
                              "Other fields may still contain device or network details.",
    "settings.open_data": "Open data folder",
    "settings.open_settings": "Open config file",
    "settings.reset": "Reset to defaults",
    "settings.reset.confirm.title": "Reset to defaults",
    "settings.reset.confirm.body": "All settings will return to their defaults, including "
                                   "interface language and network region.\n\n"
                                   "This turns on automatic checkups at startup and allows network probes "
                                   "during checkups. It also turns on the option to include raw evidence "
                                   "in reports you export.\n\n"
                                   "Continue?",
    "lang.zh": "Chinese",
    "lang.en": "English",

    # ------------------------------------------------------------------ #
    # Audit events
    # ------------------------------------------------------------------ #
    "audit.scan": "Network checkup",
    "audit.export_target": "{fmt} report",
    "audit.backup": "Manual backup",
    "audit.hosts_edit": "Manual HOSTS edit",
    "audit.hosts_edit_detail": "Saved with backup, session {session}",
    "audit.repair": "One-click Fix",
    "audit.rollback": "Rollback",
    "audit.counts": "{ok} succeeded, {fail} failed",

    # ------------------------------------------------------------------ #
    # Message boxes
    # ------------------------------------------------------------------ #
    "msg.scan_first": "Run a network checkup first",
    "msg.busy": "Another task is running, please wait",
    "msg.need_admin": "This operation needs administrator rights. "
                      "Click “Restart as administrator” first",
    "msg.need_admin_hosts": "Editing HOSTS requires administrator rights",
    "msg.hosts_save_title": "Confirm saving HOSTS",
    "msg.hosts_save_body": "The edited content will overwrite the HOSTS file.\n\n"
                           "The current file is backed up first and can be restored from "
                           "Backups & Rollback.\nWrong content can make some sites unreachable."
                           "\n\nSave now?",
    "msg.backup_done": "Backup snapshot created",
    "msg.backup_empty_title": "No restorable items captured",
    "msg.backup_empty_body": "A backup record was kept for review, but it cannot be used to roll back changes.",
    "msg.hosts_saved": "HOSTS saved; the original file was backed up",
    "msg.task_failed_title": "Task failed",
    "msg.task_failed_body": "The operation could not complete:\n\n{err}\n\n"
                            "If this keeps happening, export a diagnostic report from "
                            "Reports & Logs.",
    "msg.dryrun_title": "Dry run complete",
    "msg.dryrun_body": "The dry run changed no system settings.\n\n"
                       "Backup session created: {session}\n"
                       "{n} action(s), all passed the backup stage.\n\n"
                       "If everything looks right, click Run fixes.",
    "msg.repair_title": "Repair complete",
    "msg.repair_head": "Done: {ok} item(s) succeeded",
    "msg.repair_fail": ", {fail} failed",
    "msg.repair_partial": "⚠ Some actions did not succeed. Consider rolling back this session "
                          "from Backups & Rollback.",
    "msg.repair_session": "Backup session: {session}",
    "msg.rollback_title": "Rollback result",
    "msg.rollback_head": "Rollback done: {ok} item(s) restored",
    "msg.rollback_partial": "Some items could not be restored; see details below and in the log.",
    "msg.export_ok_title": "Export succeeded",
    "msg.export_ok_body": "Report saved to:\n{path}",
    "msg.export_fail_title": "Export failed",
    "msg.export_fail_body": "Could not generate the report:\n{err}",
    "msg.elevate_cancelled_title": "Cancelled",
    "msg.elevate_cancelled_body": "Administrator rights were not granted; the app continues in "
                                  "read-only mode.\nCheckups, report export and backup viewing "
                                  "still work.",
    "msg.unavailable": "Unavailable",
    "msg.elevate_unavailable": "The elevation module is unavailable: {err}",
    "msg.env_unavailable": "The environment check module is unavailable: {err}",
    "msg.env_fail": "Environment check failed",
    "msg.env_title": "Environment check",
    "msg.env_heading": "Runtime environment check",
    "msg.exit_title": "Task in progress",
    "msg.exit_body": "Cancel the current task and exit? An in-progress check may have to finish or time out.",
    "msg.exit_cancel_task": "Cancel task and exit",
    "msg.exit_keep_running": "Keep running",
    "msg.exit_guarded_wait": "Wait for the current task to finish before closing this window.",
    "msg.exit_wait_status": "Waiting for the current task to finish…",
    "msg.no_report": "No checkup result yet — run one first",

    "err.open_failed": "Cannot open the file",

    # ------------------------------------------------------------------ #
    # Metric names
    # ------------------------------------------------------------------ #
    "metric.link_speed": "Link speed",
    "metric.windows_connectivity": "Windows-reported connectivity",
    "check.adapter.windows_connectivity.internet": "At least one profile reports Internet",
    "check.adapter.windows_connectivity.not_reported": "No returned profile reports Internet",
    "check.adapter.windows_connectivity.unknown": "Unavailable or uncertain",
    "check.adapter.windows_connectivity.note": "Windows status only; not a direct connectivity measurement or identification of the active route.",
    "metric.adapter_count": "Adapters",
    "metric.primary_adapter": "Active adapter",
    "metric.ipv4": "IPv4 address",
    "metric.gateway": "Default gateway",
    "metric.ping_target": "Direct IPv4 {target}",
    "metric.loss_rate": "Internet packet loss",
    "metric.tcp_target": "TCP {host}:{port}",
    "metric.dns_resolve": "DNS lookup",
    "metric.total_budget": "Round budget",
    "metric.probe_domains": "Probe hostnames",
    "metric.avg_resolve_ms": "Average lookup time",
    "metric.min_max_ms": "Fastest / slowest",
    "metric.resolve_via": "Lookup method",
    "metric.interface": "Active adapter",
    "metric.dns_count": "DNS server count",
    "metric.config_mode": "Configuration mode",
    "metric.loopback_dns": "Local loopback TCP port 53",
    "metric.dns_route": "DNS route",
    "metric.dns_owner": "DNS owner",
    "metric.dhcp_issued": "Provided by DHCP",
    "metric.return_code": "Command exit code",
    "metric.is_admin": "Administrator",
    "metric.profile_firewall": "{profile} firewall",
    "metric.route_count": "Default routes",
    "metric.adapter_gateway": "Gateway reported by adapter",
    "metric.active_gateway": "Candidate gateway with lowest displayed metric",
    "metric.multi_gateway": "IPv4 default-route candidate count",
    "metric.gateway_latency": "Gateway latency",
    "metric.gateway_loss": "Gateway packet loss",
    "metric.file_path": "File path",
    "metric.file_size": "File size",
    "metric.total_lines": "Total lines",
    "metric.mapping_lines": "Valid mappings",
    "metric.blocked_records": "Blocked entries",
    "metric.hijack_records": "Hijacked entries",
    "metric.suspicious_total": "Suspicious entries",
    "metric.up_adapters": "Connected adapters",
    "metric.current_adapter": "Current adapter",
    "metric.ipv4_dhcp_setting": "IPv4 DHCP setting",
    "metric.acquire_mode": "Address source",
    "metric.address_type": "Address type",
    "metric.gateway_same_subnet": "Gateway on same subnet",
    "metric.ipv4_dns_count": "IPv4 DNS servers",
    "metric.configured_mtu": "Selected adapter configured MTU",
    "metric.measured_mtu": "Largest successful IPv4 test packet size to target",
    "metric.probe_target": "Probe target",
    "metric.probe_attempts": "Probes run",
    "metric.mtu_gap": "Selected adapter configured size minus test packet size",
    "metric.registry_path": "Registry path",
    "metric.proxy_enable": "Proxy switch",
    "metric.proxy_server": "Proxy server",
    "metric.proxy_override": "Bypass list",
    "metric.auto_config_url": "Auto-config script",
    "metric.winhttp_proxy": "WinHTTP proxy",
    "metric.pac_reachable": "Auto-config script reachable",
    "metric.local_proxy": "Local proxy {host}:{port}",
    "metric.remote_proxy": "Unverified proxy endpoint {host}:{port}",
    "metric.consistency": "WinHTTP vs WinINET consistency",
    "metric.tcp_global_rc": "tcp global command exit code",
    "metric.ip_global_rc": "ip global command exit code",
    "metric.autotuning": "Receive window auto-tuning",
    "metric.ecn": "ECN",
    "metric.rss": "RSS receive-side scaling",
    "metric.timestamps": "TCP timestamps",
    "metric.scaling_heuristics": "Window scaling heuristics",
    "metric.param_count": "Parameter count",

    # ------------------------------------------------------------------ #
    # DNS vendors / regions / plans
    # ------------------------------------------------------------------ #
    "dns.vendor.aliyun": "Alibaba Cloud Public DNS",
    "dns.vendor.tencent": "Tencent DNSPod",
    "dns.vendor.dns114": "114DNS",
    "dns.vendor.baidu": "Baidu DNS",
    "dns.vendor.bytedance": "ByteDance DNS",
    "dns.vendor.chinatelecom": "China Telecom DNS",
    "dns.vendor.chinamobile": "China Mobile DNS",
    "dns.vendor.google": "Google Public DNS",
    "dns.vendor.cloudflare": "Cloudflare",
    "dns.vendor.quad9": "Quad9",
    "dns.vendor.opendns": "OpenDNS",
    "dns.vendor.adguard": "AdGuard DNS",
    "dns.vendor.controld": "Control D",
    "dns.vendor.yandex": "Yandex DNS",
    "dns.vendor.korea": "Korean public DNS",
    "dns.vendor.jp": "Japanese public DNS",
    "dns.vendor.hk": "Hong Kong public DNS",
    "dns.vendor.mo": "Macau public DNS",
    "dns.vendor.tw": "HiNet DNS (Taiwan)",
    "dns.vendor.sg": "Singapore public DNS",
    "dns.vendor.in": "Indian public DNS",
    "dns.vendor.au": "Australian public DNS",
    "dns.vendor.eu": "European public DNS",
    "dns.vendor.na": "North American public DNS",
    "dns.vendor.custom": "Custom / ISP",

    "dns.owner.aliyun": "Alibaba Public DNS",
    "dns.owner.tencent": "Tencent DNSPod",
    "dns.owner.dns114": "114DNS",
    "dns.owner.baidu": "Baidu Public DNS",
    "dns.owner.google": "Google Public DNS (overseas)",
    "dns.owner.cloudflare": "Cloudflare DNS (overseas)",
    "dns.owner.quad9": "Quad9 (overseas)",
    "dns.owner.opendns": "OpenDNS (overseas)",
    "dns.owner.chinatelecom": "China Telecom / 360 Public DNS",
    "dns.owner.ct": "China Telecom Public DNS",
    "dns.owner.bytedance": "ByteDance Public DNS",
    "dns.owner.onedns": "OneDNS",
    "dns.owner.loopback": "LAN DNS (router or ISP)",
    "dns.owner.custom": "Custom / ISP DNS",

    "dns.plan.ali_tencent.name": "Alibaba + Tencent",
    "dns.plan.ali_tencent.tag": "Recommended · fastest in China",
    "dns.plan.ali_tencent.desc": "Most accurate CDN resolution inside China with low latency; "
                                 "domains are not resolved to overseas nodes. A good fit for "
                                 "most home broadband.",
    "dns.plan.dns114.name": "114 DNS",
    "dns.plan.dns114.tag": "Stable · long-established",
    "dns.plan.dns114.desc": "Carrier-grade DNS with wide coverage and very stable availability; "
                            "pollution resistance is only average.",
    "dns.plan.global_public.name": "Cloudflare + Google",
    "dns.plan.global_public.tag": "Overseas · use with care",
    "dns.plan.global_public.desc": "Best privacy, but inside China resolution may be scheduled "
                                   "to overseas nodes, making real access slower.",
    "dns.plan.quad9.name": "Quad9",
    "dns.plan.quad9.tag": "Secure · blocks malicious domains",
    "dns.plan.quad9.desc": "Blocks known malicious domains automatically and protects privacy "
                           "well; direct connections from China are slower.",
    "dns.plan.opendns.name": "OpenDNS",
    "dns.plan.opendns.tag": "Content filtering",
    "dns.plan.opendns.desc": "Offers content filtering and parental controls; direct connections "
                             "from China are slower.",
    "dns.plan.hk_local.name": "Hong Kong local DNS",
    "dns.plan.hk_local.tag": "Local · Hong Kong",
    "dns.plan.hk_local.desc": "Hong Kong ISP DNS resolves fastest locally; may slow down "
                              "once traffic leaves the region.",
    "dns.plan.mo_local.name": "Macau local DNS",
    "dns.plan.mo_local.tag": "Local · Macau",
    "dns.plan.mo_local.desc": "Macau has only two fixed-line carriers, CTM and MTel, so local DNS resolves most accurately; international traffic usually exits via Hong Kong and may slow down outside the region.",
    "dns.plan.tw_local.name": "HiNet DNS",
    "dns.plan.tw_local.tag": "Local · Taiwan",
    "dns.plan.tw_local.desc": "Best local resolution in Taiwan with nearby CDN nodes; "
                              "traffic to mainland sites may take a detour.",
    "dns.plan.jp_local.name": "Japanese local DNS",
    "dns.plan.jp_local.tag": "Local · Japan",
    "dns.plan.jp_local.desc": "Japanese public DNS resolves local sites and CDN nodes more "
                              "accurately.",
    "dns.plan.kr_local.name": "Korean local DNS",
    "dns.plan.kr_local.tag": "Local · Korea",
    "dns.plan.kr_local.desc": "Korean public DNS resolves Korean sites faster and more "
                              "accurately.",
    "dns.plan.sg_local.name": "Singapore local DNS",
    "dns.plan.sg_local.tag": "Local · Singapore",
    "dns.plan.sg_local.desc": "Singapore ISP DNS keeps resolution inside Southeast Asia.",
    "dns.plan.in_local.name": "Indian local DNS",
    "dns.plan.in_local.tag": "Local · India",
    "dns.plan.in_local.desc": "Indian public DNS keeps resolution in South Asia; "
                              "international routes vary in quality.",
    "dns.plan.au_local.name": "Australian local DNS",
    "dns.plan.au_local.tag": "Local · Australia",
    "dns.plan.au_local.desc": "Australian public DNS resolves closer within Oceania; "
                              "cross-ocean access still depends on upstream routes.",
    "dns.plan.eu_local.name": "EU public DNS",
    "dns.plan.eu_local.tag": "Privacy-first · inside the EU",
    "dns.plan.eu_local.desc": "Servers are located inside the EU and bound by GDPR, so "
                              "query-log retention policies are more transparent.",
    "dns.plan.na_local.name": "North American public DNS",
    "dns.plan.na_local.tag": "Local · North America",
    "dns.plan.na_local.desc": "North American public DNS resolves closer within the Americas.",
    "dns.plan.dhcp.name": "Automatic (router-assigned)",
    "dns.plan.dhcp.tag": "Fallback",
    "dns.plan.dhcp.desc": "Restores automatic assignment by the router / DHCP. Pick this on a "
                          "company or campus network, or when using your ISP's DNS.",

    "region.cn": "Mainland China",
    "region.hk": "Hong Kong, China",
    "region.mo": "Macau, China",
    "region.tw": "Taiwan, China",
    "region.jp": "Japan",
    "region.kr": "South Korea",
    "region.sg": "Singapore / Southeast Asia",
    "region.in": "India / South Asia",
    "region.au": "Australia / New Zealand",
    "region.na": "North America",
    "region.eu": "Europe",
    "region.other": "Other regions",

    "probe.aliyun": "Alibaba Cloud DNS",
    "probe.tencent": "Tencent DNS",
    "probe.cloudflare": "Cloudflare",
    "probe.google": "Google DNS",
    "probe.quad9": "Quad9",
    "probe.tw": "HiNet DNS",
    "probe.korea": "Korean public DNS",
    "probe.jp": "Japanese public DNS",
    "probe.sg": "Singapore public DNS",
    "probe.in": "Indian public DNS",
    "probe.au": "Australian public DNS",

    "env.vpn_active": "VPN / tunnel adapter detected",
    "env.proxy": "System proxy enabled",
    "env.ipv6_only": "Only an IPv6 address was obtained",
    "env.captive_portal": "Web login required (captive portal)",

    # ------------------------------------------------------------------ #
    # Check: registry fallback
    # ------------------------------------------------------------------ #
    "check.registry.summary_failed": "Check did not complete",
    "check.registry.detail_failed": "This check failed and was skipped.\nReason: {err}",

    # ------------------------------------------------------------------ #
    # Check: adapter
    # ------------------------------------------------------------------ #
    "check.adapter.title": "Adapter and link status",
    "check.adapter.category": "Link",
    "check.adapter.summary_none": "No network adapter found",
    "check.adapter.detail_none": "The system reports no usable network adapters. On a virtual "
                                 "machine or a fresh install, make sure the adapter driver is "
                                 "installed correctly.",
    "check.adapter.problem.all_down": "All network adapters are disconnected",
    "check.adapter.problem.virtual_only": "Only virtual or tunnel adapters are connected; the "
                                          "physical adapter is not",
    "check.adapter.problem.no_ipv4": "Connected adapters have no usable IPv4 address or default "
                                     "gateway",
    "check.adapter.problem.apipa": "The reported IPv4 address {ip} is link-local and cannot reach external IPv4 networks",
    "check.adapter.summary_ok": "Adapter link is healthy and connected",
    "check.adapter.advice.device_manager": "Check Device Manager for a warning icon on the "
                                           "network adapter",
    "check.adapter.advice.check_cable": "Check the cable / Wi-Fi switch and confirm the router "
                                        "has power",
    "check.adapter.advice.physical_disabled": "Check whether the physical adapter is disabled or "
                                              "a virtual adapter took over the route",
    "check.adapter.advice.apipa": "Use “Reacquire IP address” under One-click Fix, or confirm "
                                  "DHCP is enabled on the router",
    "check.adapter.note.adapter_count": "{up} connected / {virtual} virtual",
    "check.adapter.detail.line": "• {name} | {status} | {ip}{virtual}",
    "check.adapter.detail.virtual": " | virtual",

    # ------------------------------------------------------------------ #
    # Check: ip
    # ------------------------------------------------------------------ #
    "check.ip.title": "IP address configuration",
    "check.ip.category": "Link",
    "metric.secondary_ipv4_link_local": "Other adapter: observed IPv4 link-local addresses only",
    "metric.secondary_ipv4_more": "Additional matching adapters not shown individually",
    "check.secondary_ipv4.summary": "The selected adapter was checked; {n} other connected interface(s) reported only IPv4 link-local addresses in this snapshot. Inspect those interfaces; this is not evidence that the whole PC is offline.",
    "check.secondary_ipv4.dhcp_enabled": "IPv4 DHCP is enabled. If this interface should be online, check its cable/port or Wi-Fi connection and confirm address allocation with the network operator. Only 169.254/16 addresses were observed; the cause is not established, and IPv6 or other interfaces may still work.",
    "check.secondary_ipv4.dhcp_disabled": "IPv4 DHCP is disabled. A 169.254/16 address may be intentional for a local-only device. If unexpected, confirm the intended configuration for this interface with its owner or IT. IPv6 or other interfaces may still work.",
    "check.secondary_ipv4.dhcp_unknown": "The IPv4 DHCP configuration could not be determined. Observed 169.254/16 addresses do not establish assignment failure. If unexpected, check this interface with its owner or IT; IPv6 or other interfaces may still work.",
    "check.secondary_ipv4.omitted": "At most eight matching interfaces are shown individually; consult the existing adapter details or raw evidence for the remaining interfaces.",
    "check.ip.summary_none": "No adapter with IPv4 configuration to inspect was found",
    "check.ip.detail_none": "No usable IPv4 configuration was identified on a connected adapter; IPv6 is not assessed here.",
    "check.ip.note.up_adapters": "{n} in total",
    "check.ip.problem.no_ipv4": "Adapter “{name}” has no IPv4 address",
    "check.ip.problem.apipa": "The reported IPv4 address {ip} is link-local and cannot reach external IPv4 networks",
    "check.ip.problem.invalid_prefix": "Subnet prefix {n} is invalid; the subnet cannot be "
                                       "determined",
    "check.ip.problem.gw_diff": "Gateway {gw} and this host {ip}/{prefix} (subnet {net}) are not "
                                "on the same subnet; traffic may not get out",
    "check.ip.summary_ok": "IPv4 configuration is healthy: {ip}/{prefix} ({mode}), gateway on the "
                           "same subnet",
    "check.ip.advice.connect": "Plug in the cable or turn on Wi-Fi, and confirm the router has "
                               "power",
    "check.ip.advice.regain": "Click “Reacquire IP address”, or confirm DHCP is enabled on the "
                              "router",
    "check.ip.advice.apipa": "First confirm DHCP is enabled on the router; if it still fails, "
                             "reset the lease with “Reacquire IP address”",
    "check.ip.advice.invalid_prefix": "Set the adapter to obtain an IP automatically, or re-enter "
                                      "it to match the router subnet",
    "check.ip.advice.gw_diff": "Check whether the subnet mask is wrong; home networks should use "
                               "255.255.255.0 (/24)",
    "check.ip.note.apipa": "APIPA automatic private address",
    "check.ip.note.network": "Subnet {net}",
    "check.ip.note.prefix_invalid": "Abnormal prefix length",
    "check.ip.note.nat": "Outbound traffic is NAT-translated",
    "check.ip.note.public_direct": "Holds a public address directly",
    "check.ip.detail.line": "• {name} | {status} | {ip}/{prefix} | {mode} | gateway {gw}",

    # ------------------------------------------------------------------ #
    # Check: gateway
    # ------------------------------------------------------------------ #
    "check.gateway.title": "Default gateway and routing",
    "check.gateway.category": "Link",
    "check.gateway.summary_skip": "Cannot read the routing table; gateway check skipped",
    "check.gateway.detail_skip": "`route print -4` returned {rc}, output: {out}",
    "check.gateway.problem.no_route": "No IPv4 default route was found; this result does not assess IPv6 reachability",
    "check.gateway.problem.multi_route": "{n} default routes exist; traffic may take the wrong "
                                         "adapter (VPN / virtual adapter taking over)",
    "check.gateway.problem.gw_slow": "Gateway latency {ms}ms is high; the local link quality is "
                                     "poor",
    "check.gateway.problem.gw_mid": "Gateway latency {ms}ms is slightly above what wired networks "
                                    "normally show",
    "check.gateway.problem.gw_icmp": "Gateway {gw} did not answer ping (most routers block ICMP by "
                                     "default; that is normal and not a link failure)",
    "check.gateway.summary_ok": "Default gateway {gw} is configured correctly",
    "check.gateway.summary_ok_extra": "Candidate gateway {gw} has the lowest displayed metric; {n} other "
                                      "candidate route(s). Actual egress not verified.",
    "check.gateway.summary_ok_nogw": "The routing table has no parseable default gateway, but the "
                                     "adapter reports one",
    "check.gateway.advice.no_route": "Check whether the adapter received a gateway; reacquire the "
                                     "IP address if needed",
    "check.gateway.advice.high_metric": "The default route metric is high; if another adapter is "
                                        "also online, confirm the egress is correct",
    "check.gateway.advice.multi_route": "Disconnect unused VPNs or virtual adapters, or adjust "
                                        "adapter metrics",
    "check.gateway.advice.gw_slow": "On wired networks check the cable and connector; on Wi-Fi "
                                    "move closer to the router or use 5GHz",
    "check.gateway.note.route_count": "0.0.0.0/0 entries in route print -4",
    "metric.ipv4_on_link_routes": "On-link IPv4 default routes",
    "check.gateway.summary_ipv4_on_link": "An on-link IPv4 default route was found; reachability and actual egress are unverified",
    "check.gateway.summary_ipv4_unknown": "IPv4 default routes could not be confirmed; this does not mean they are absent",
    "metric.ipv6_default_routes": "IPv6 default-route candidates",
    "check.gateway.note.ipv6_unavailable": "Could not read IPv6 default-route candidates",
    "check.gateway.note.ipv6_observation": "Routing-table observation, not verified egress or reachability.",
    "check.gateway.note.ipv6_candidate": "{interface}: {kind}, route metric {metric}",
    "check.gateway.ipv6_kind.on_link": "on-link",
    "check.gateway.ipv6_kind.link_local": "link-local next hop",
    "check.gateway.ipv6_kind.gateway": "other next hop",
    "check.gateway.note.route_count_fail": "The command did not return successfully",
    "check.gateway.note.route": "metric {metric} | interface {interface}",
    "check.gateway.note.multi": "{gw}(metric {metric})",
    "check.gateway.note.loss": "loss {loss}%",
    "check.gateway.note.icmp": "Routers commonly block ICMP; this is not a link failure",
    "check.gateway.detail.route": "• Default route → {gw} | interface {interface} | metric {metric}",
    "check.gateway.detail.no_route": "• No 0.0.0.0 default route found",

    # ------------------------------------------------------------------ #
    # Check: dns_server
    # ------------------------------------------------------------------ #
    "check.dns_server.title": "DNS server configuration",
    "check.dns_server.category": "DNS",
    "check.dns_server.problem.no_dns": "Adapter “{interface}” has no IPv4 or IPv6 DNS servers configured",
    "check.dns_server.problem.invalid_addr": "The DNS configuration contains an invalid address "
                                             "{ip}",
    "check.dns_server.problem.loopback": "TCP connection to local {ip}:53 did not succeed; UDP and DNS responses were not verified",
    "check.dns_server.problem.too_many": "{n} DNS servers are configured; too many slows down "
                                         "failover when a lookup fails",
    "check.dns_server.problem.overseas": "All DNS servers are overseas; direct lookups from China "
                                         "often take over 100ms",
    "check.dns_server.summary_ok": "DNS configuration is healthy ({mode}): {head}",
    "check.dns_server.advice.restore_dhcp": "Set DNS to automatic; on a company or campus network "
                                            "ask IT for the internal DNS addresses",
    "check.dns_server.advice.invalid_addr": "Review the network’s DNS requirements. If DNS should come from DHCP, restore automatic DNS. Consult IT on managed networks.",
    "check.dns_server.advice.too_many": "Two commonly used DNS servers are enough",
    "check.dns_server.advice.overseas": "Server ownership does not establish slow resolution; review measured DNS samples and the network’s DNS requirements first.",
    'metric.dns_servers_ipv4_count': 'IPv4 DNS count',
    'metric.dns_servers_ipv6': 'IPv6 DNS addresses',
    'check.dns_server.note.ipv6_unverified': '{interface}: configured addresses only; reachability not tested',
    'check.dns_server.summary_no_primary': 'No primary adapter was identified; its IPv4 DNS configuration could not be verified',
    'check.dns_server.summary_ipv6_unverified': 'No IPv4 DNS found; IPv6 DNS is configured but reachability was not tested',
    "check.dns_server.summary_ipv4_unknown_ipv6_configured": "IPv4 DNS configuration is unverified; IPv6 DNS is configured but reachability was not tested",
    "check.dns_server.summary_ipv6_unknown": "No IPv4 DNS is configured; IPv6 DNS configuration is unverified",
    "check.dns_server.summary_configuration_unknown": "DNS configuration on the primary adapter is unverified",
    "check.dns_server.value_configuration_unknown": "Unverified",
    "check.dns_server.note.loopback_skipped": "Probes disabled; TCP connection to {ip}:53 was not checked",
    "check.dns_server.note.loopback_on": "TCP connection to {ip}:53 succeeded; no DNS query was sent",
    "check.dns_server.note.loopback_off": "TCP connection to {ip}:53 did not succeed; UDP was not checked",
    "check.dns_server.note.overseas": "direct lookups to overseas DNS from China can exceed 100ms",
    "check.dns_server.note.owner_custom": "{n} of them are not well-known public DNS",
    "check.dns_server.note.owner_known": "all are well-known public DNS",
    "check.dns_server.note.dhcp": "Assigned by the router and refreshed when joining a new network",
    "check.dns_server.detail.owner": "• {ip} → {owner}",
    "check.dns_server.detail.iface": "• {name}: {servers}",
    "check.dns_server.owner_pair": "{ip}={owner}",
    "check.dns_server.owner_pair_full": "{ip} ({owner})",

    # ------------------------------------------------------------------ #
    # Check: dns_resolve
    # ------------------------------------------------------------------ #
    "check.dns_resolve.title": "Domain resolution and response speed",
    "check.dns_resolve.category": "DNS",
    "check.dns_resolve.summary_skip": "No DNS query could be issued within the time budget; check "
                                      "skipped",
    "check.dns_resolve.detail_skip": "The whole {budget} s budget was used up without producing a "
                                     "judgeable sample.",
    "check.dns_resolve.summary_ok": "DNS resolution is healthy: {n} hostnames averaged {ms}ms "
                                    "({grade})",
    "check.dns_resolve.summary_ok_noms": "{n} hostnames resolved successfully",
    "check.dns_resolve.summary_incomplete": "No conclusive success yet; {n} DNS targets were inconclusive within the time budget.",
    "check.dns_resolve.summary_ok_partial": "DNS targets resolved: {ok}. Inconclusive targets within the time budget: {n}.",
    "check.dns_resolve.budget_unverified": "Inconclusive within time budget",
    "check.dns_resolve.detail.budget": "• {name} → inconclusive within the time budget",
    "check.dns_resolve.detail.incomplete": "• Inconclusive DNS targets within the time budget: {n}",
    "check.dns_resolve.problem.all_fail": "All {n} probe hostnames failed to resolve; domains are "
                                          "unreachable although direct IP traffic may still work",
    "check.dns_resolve.problem.avg_very_slow": "Average lookup time is {ms}ms, which severely "
                                               "slows page loads",
    "check.dns_resolve.problem.avg_slow": "Average lookup time is {ms}ms, slower than normal "
                                          "(should be < {limit}ms)",
    "check.dns_resolve.problem.partial": "{n} hostnames failed to resolve; a single DNS record may "
                                         "be broken",
    "check.dns_resolve.problem.hijacked": "{n} hostnames resolved to invalid addresses (possible "
                                          "HOSTS blocking or DNS hijacking): {names}",
    "check.dns_resolve.advice.flush": "Try “Flush DNS cache” first; if it still fails, review the "
                                      "network's DNS requirements and service status. Do not change DNS based on this result alone.",
    "check.dns_resolve.advice.switch_public": "Check the network link, gateway and current DNS service. "
                                              "Even a healthy link does not establish that public DNS suits private, domain or VPN names. Consult IT on managed networks.",
    "check.dns_resolve.advice.try_ali_tencent": "Review the network’s DNS requirements first. Do not change DNS based on lookup speed alone.",
    "check.dns_resolve.advice.check_hosts": "Review HOSTS for matching local mappings. No match alone does not establish DNS hijacking; the resolver, cache or policy may also affect the answer.",
    "check.dns_resolve.note.probe_domains": "{ok} succeeded / {fail} failed",
    "check.dns_resolve.note.probe_domains_incomplete": "{ok} succeeded / {fail} failed / {n} inconclusive within the time budget",
    "check.dns_resolve.detail.ok": "• {name} → {ips} ({ms}ms)",
    "check.dns_resolve.detail.fail": "• {name} → lookup failed: {err}",
    "check.dns_resolve.no_a_record": "(no A record)",
    "err.resolve_timeout": "lookup timed out (>{sec}s)",
    "err.dnsquery_rc": "DnsQuery returned {rc} ({text})",
    "err.dnsapi_unavailable": "dnsapi is unavailable",
    "err.no_a_record": "No A record returned",

    "rc.0": "Success",
    "rc.9003": "Domain does not exist (NXDOMAIN)",
    "rc.9002": "DNS server failure (SERVFAIL)",
    "rc.9501": "No such record",
    "rc.1460": "Operation timed out",
    "rc.11001": "Host not found",
    "rc.11002": "Cannot resolve; server did not respond",
    "rc.11003": "Non-recoverable error",
    "rc.11004": "No data record",
    "rc.unknown": "Unknown error",

    # ------------------------------------------------------------------ #
    # Check: hosts
    # ------------------------------------------------------------------ #
    "check.hosts.title": "HOSTS file",
    "check.hosts.category": "Resolution",
    "check.hosts.summary_read_error": "Cannot read the HOSTS file: {err}",
    "check.hosts.summary_missing": "The HOSTS file was not found",
    "check.hosts.detail_missing": "Path {path}\nReason: {err}\nRestore the default HOSTS file if you want to recreate it.",
    "check.hosts.detail_read_error": "Path {path}\nReason: {err}\nThe file's contents and state could not be verified.",
    "check.hosts.problem.hijacked": "{n} entries map watched hostnames ({names}); they may override name resolution. Intent and effect have not been established.",
    "check.hosts.problem.blocked": "{n} mappings use blocking-type addresses; these may be intentional.",
    "check.hosts.problem.near_empty": "The HOSTS file is nearly empty; it may have been cleared or "
                                      "replaced (the system default contains at least localhost)",
    "check.hosts.problem.zero": "The HOSTS file is 0 bytes and has been emptied",
    "check.hosts.summary_ok": "{n} parsed custom mappings; no suspicious parsed entries identified.",
    "check.hosts.advice.clean": "Open the HOSTS page, reload and review these overrides first. If you know they are unwanted, explicitly confirm cleanup of the eligible lines there.",
    "check.hosts.advice.blocked": "Open the HOSTS page and review whether the listed mappings are intentional before choosing any cleanup.",
    "check.hosts.advice.restore": "Use “Restore default HOSTS” to rebuild it; the original file is "
                                  "backed up first",
    "check.hosts.note.mapping_lines": "Commented-out or blank lines are not counted",
    "check.hosts.note.blocked": "Mapped to a blackhole such as 0.0.0.0 / 127.0.0.1",
    "check.hosts.note.hijacked": "A major-site hostname was rewritten",
    "check.hosts.reason.blackhole": "Mapped to blocking-type address {ip}; actual resolution was not tested here.",
    "check.hosts.reason.watched": "Matches watched hostname {name}; review whether the mapping is intentional.",
    "check.hosts.detail.suspicious_head": "Suspicious entries (showing at most {n}):",
    "check.hosts.detail.suspicious_line": "  {line}: {raw}  | {reason}",
    "check.hosts.detail.more": "  …and {n} more",
    "check.hosts.detail.none": "No suspicious entries found.",
    "check.hosts.detail.entries_head": "All {n} valid mappings:",
    "check.hosts.detail.entry": "  {line}: {ip} {hosts}",

    # ------------------------------------------------------------------ #
    # Check: proxy
    # ------------------------------------------------------------------ #
    "check.proxy.title": "System proxy settings",
    "check.proxy.category": "Proxy",
    "check.proxy.summary_skip": "User proxy settings could not be verified; this check was skipped",
    "check.proxy.detail_skip": "The user proxy key or a required value could not be read or recognized.",
    "check.proxy.winhttp_unverified": "Classic WinHTTP proxy not verified",
    "check.proxy.summary_winhttp_unverified": "The manual user proxy is off, but classic WinHTTP settings could not be verified",
    "check.proxy.summary_winhttp_configured": "The manual user proxy is off; a classic WinHTTP proxy is configured",
    "check.proxy.summary_winhttp_status_unverified": "User proxy settings were read; classic WinHTTP could not be verified",
    "check.proxy.summary_direct": "Manual user proxy is off; classic WinHTTP reports direct access",
    "check.proxy.summary_auto_only": "Manual user proxy is off and a user configuration script is set; classic WinHTTP reports direct access",
    "check.proxy.summary_ok": "Manual WinINET proxy settings were read; effective routing is unverified",
    "check.proxy.problem.pac_fail": "PAC script address could not be reached: {url}",
    "check.proxy.problem.dead": "TCP connection attempt to configured local manual proxy endpoint(s) {addrs} failed",
    "check.proxy.problem.empty": "Manual WinINET proxy enabled but server setting empty; effective route unknown",
    "check.proxy.problem.local_alive": "TCP connection to configured local proxy endpoint(s) {addrs} succeeded; proxy operation unverified",
    "check.proxy.problem.remote": "Configured endpoint(s) {addrs} were not connection-tested; effective route unverified",
    "check.proxy.problem.pac_lost": "PAC script address could not be reached; effective proxy rules unverified",
    "check.proxy.advice.pac": "Review the intended script with the provider or your organization's IT team; do not change managed or automatic proxy settings based on this test.",
    "check.proxy.advice.dead": "If you intentionally use a personal proxy/VPN app, reopen it and retry. For work/school, contact IT. Only if you know a personal manual proxy is abandoned, review Windows Settings > Network & internet > Proxy > Manual proxy setup. Leave automatic, PAC, VPN and managed settings unchanged.",
    "check.proxy.advice.empty": "Review the intended personal proxy app or Windows Settings > Network & internet > Proxy > Manual proxy setup only for a known abandoned personal proxy. For work/school, contact IT. Leave automatic, PAC, VPN and managed settings unchanged.",
    "check.proxy.static_maps.match": "Reported static endpoint maps match",
    "check.proxy.static_maps.different": "Reported static endpoint maps differ",
    "check.proxy.static_maps.unknown": "Static endpoint maps not comparable",
    "check.proxy.static_maps.scope": "Compares supported explicit static forms only (one unqualified endpoint or HTTP/HTTPS mappings). Bypass lists, automatic configuration, application settings and effective proxy routes were not verified.",
    "check.proxy.advice.consistency": "Browsers and command-line tools can use different proxy paths. Confirm the intended configuration with the provider or IT; this difference alone is not a fault.",
    "check.proxy.problem.manual_unverified": "Manual proxy setting could not be fully interpreted; effective route unverified",
    "check.proxy.status.manual_unverified": "Unverified",
    "check.proxy.status.connected": "TCP connected",
    "check.proxy.status.connect_failed": "TCP connection failed",
    "check.proxy.note.endpoints": "{n} endpoint(s)",
    "check.proxy.note.proxy_running": "Local TCP connection succeeded; proxy operation unverified",
    "check.proxy.note.proxy_dead": "Local TCP connection attempt failed; cause and actual proxy route unverified",
    "check.proxy.note.remote": "Endpoint not connection-tested",
    "check.proxy.note.consistency": "Windows Update and some command-line tools use WinHTTP and "
                                    "may ignore the browser proxy",
    "check.proxy.detail.enable": "• Proxy switch: {value}",
    "check.proxy.detail.server": "• Proxy server: {value}",
    "check.proxy.detail.override": "• Bypass list: {value}",
    "check.proxy.detail.pac": "• Auto-config script: {value}",
    "check.proxy.detail.winhttp": "• WinHTTP: {value}",
    "check.proxy.detail.endpoints": "• Parsed endpoints: {list}",
    "err.file_missing": "File not found: {path}",
    "err.connect_failed": "Cannot connect to {host}:{port} ({err})",
    "err.unsupported_protocol": "Unsupported protocol: {url}",

    # ------------------------------------------------------------------ #
    # Check: tcp
    # ------------------------------------------------------------------ #
    "check.tcp.title": "TCP/IP stack parameters",
    "check.tcp.category": "Protocol stack",
    "check.tcp.summary_unverified": "TCP/IP parameters could not be verified; this does not establish stack damage",
    "check.tcp.reason.tcp_cmd_rc": "The TCP global settings command returned {rc}",
    "check.tcp.reason.ip_empty": "The IP global settings command returned no output",
    "check.tcp.summary_broken": "Cannot read TCP/IP stack state; the stack may be damaged",
    "check.tcp.detail_broken": "{reason}.\nBoth commands normally print a complete global parameter "
                               "table; a failure or an empty table usually means the Winsock or "
                               "stack registry entries are broken.",
    "check.tcp.reason.cmd_rc": "`netsh int ip show global` returned {rc}",
    "check.tcp.reason.parse_fail": "`netsh int tcp show global` produced empty or unparseable "
                                   "output",
    "check.tcp.advice.reset": "Run “Reset TCP/IP stack” first, reboot, then check again",
    "check.tcp.note.autotuning_unknown": "The parameter was not found in the output",
    "check.tcp.note.autotuning_ok": "Lets the window grow with the bandwidth-delay product",
    "check.tcp.note.autotuning_bad": "Restricted; throughput drops on high-latency links",
    "check.tcp.note.ecn": "Explicit congestion notification; being off is a normal default and "
                          "does not affect internet access",
    "check.tcp.note.rss": "Spreads packet reception across cores; disabling caps high bandwidth",
    "check.tcp.note.timestamps": "RFC1323 timestamps for RTT measurement and sequence-wrap "
                                 "protection",
    "check.tcp.note.scaling": "disabled is the recommended value (Windows default)",
    "check.tcp.note.param_count": "Taken from netsh int tcp show global",
    "check.tcp.problem.autotuning_bad": "Receive window auto-tuning is set to {value}; download "
                                        "speed drops noticeably on high-latency links "
                                        "(long-distance or international)",
    "check.tcp.problem.autotuning_unknown": "The receive window auto-tuning level could not be "
                                            "identified in the command output",
    "check.tcp.advice.autotuning": "Restore it to normal: that is the Windows default, and most "
                                   "“optimization guides” that change it make things worse",
    "check.tcp.advice.heuristics": "Window scaling heuristics is enabled; current Windows versions "
                                   "no longer use this parameter, so changing it has no effect — "
                                   "nothing to do",
    "check.tcp.advice.rss": "Disabling RSS caps bandwidth above 1 Gbps; ignore it if it was turned "
                            "off to save power",
    "check.tcp.summary_ok": "Stack parameters are healthy (receive window auto-tuning {auto})",
    "check.tcp.summary_ok_scaling": "Stack parameters are healthy (receive window auto-tuning "
                                    "{auto}, window scaling heuristics {scaling})",
    "check.tcp.detail.kv": "• {key}: {value}",
    "check.tcp.detail.heuristics": "Window scaling heuristics:",

    # ------------------------------------------------------------------ #
    # Check: mtu
    # ------------------------------------------------------------------ #
    "check.mtu.title": "MTU and fragmentation",
    "check.mtu.category": "Protocol stack",
    "check.mtu.summary_not_measured": "No complete target sample ({reason}); selected adapter configured MTU {value}",
    "check.mtu.detail_not_measured": "Could not obtain a complete target packet-size sample: {reason}.\nSelected adapter configured size: {value}.\nICMP may be filtered or responses insufficient; a path or adapter fault cannot be established.",
    "check.mtu.problem.cfg_gt_pmtu": "Selected adapter configured MTU {cfg} exceeds the largest successful test packet {pmtu} to this target (gap {gap} bytes). The route was not bound to that adapter; this does not establish an adapter fault.",
    "check.mtu.problem.cfg_lt_pmtu": "Selected adapter configured MTU {cfg} is below the largest successful test packet {pmtu} to this target. They may reflect different paths; this does not justify raising MTU.",
    "check.mtu.problem.no_cfg": "Selected adapter configured MTU was not available; the largest successful test packet to this target was {pmtu} bytes.",
    "check.mtu.summary_ok": "Selected adapter configured {cfg}; largest successful test packet to this target {pmtu} (configured minus sample {gap:+d} bytes, below the {tol}-byte difference boundary). This is only a sampled observation.",
    "check.mtu.advice.probe": "If only a specific VPN, website or app is affected, share the target and test result with the operator or IT. Do not change adapter MTU based only on this observation.",
    "check.mtu.advice.optimize": "An intermediate link or tunnel may have a different packet-size limit. If a specific VPN, website or app is affected, contact the operator or IT; do not change the selected adapter from this one-target result.",
    "check.mtu.advice.raise": "This test cannot identify the adapter used for the target. Do not raise its configured MTU based on this result; consult the operator or IT if there is an actual problem.",
    "check.mtu.note.probe_target": "Target {target}; test ceiling 1500 bytes, outgoing interface not verified",
    "check.mtu.note.attempts": "budget {n} probes / {sec} s",
    "check.mtu.note.gap": "{n} bytes is a display boundary only, not a fault threshold",
    "check.mtu.note.target_unused": "Only the sampled target is recorded; route not bound to the selected adapter",
    "check.mtu.detail.ok": "• Probe target: {target}\n• {n} DF probes; largest successful tested payload {payload} bytes\n• Sampled IPv4 packet size = payload + {overhead} (20 IP + 8 ICMP) = {mtu} bytes. Test ceiling 1500; outgoing adapter not verified, not a result for all destinations.",
    "check.mtu.skip.ceiling": "Reached the 1500-byte test ceiling; larger or jumbo path limits remain unmeasured",
    "check.mtu.skip.budget": "The probe time budget was used up",
    "check.mtu.skip.large_timeout": "Larger-packet tests did not yield success or an explicit fragmentation response; cause inconclusive",
    "check.mtu.skip.no_icmp": "{ip} did not provide a usable response for establishing the sample",
    "check.mtu.skip.no_target": "No probe target returned a usable small-packet response",
    "check.mtu.skip.too_small": "The sampled target returned a fragmentation-needed response at the lower tested payload {n}; no successful sample in the tested range",

    # ------------------------------------------------------------------ #
    # Check: firewall
    # ------------------------------------------------------------------ #
    "check.firewall.title": "Windows Firewall",
    "check.firewall.category": "Security",
    "check.firewall.summary_denied": "The firewall command reported access denied; check skipped",
    "check.firewall.summary_timeout": "The firewall command timed out; check skipped",
    "check.firewall.summary_unavailable": "The firewall command could not be started; check skipped",
    "check.firewall.summary_failed": "The firewall command returned an error; check skipped",
    "check.firewall.summary_empty": "The firewall command returned no output; check skipped",
    "check.firewall.detail_failed": "Return code: {rc}. This does not establish the firewall state.\nOutput excerpt: {out}",
    "check.firewall.summary_unparsed": "Cannot parse the firewall state output; check skipped",
    "check.firewall.detail_unparsed": "The output of `netsh advfirewall show allprofiles` contains "
                                      "no recognizable configuration block.\nOutput excerpt: {out}",
    "check.firewall.summary_no_state": "No profile on/off state could be identified in the output; "
                                       "check skipped",
    "check.firewall.detail_no_state": "The output of `netsh advfirewall show allprofiles` has no "
                                      "parseable State line.\nOutput excerpt: {out}",
    "check.firewall.summary_all_off": "The firewall is off for all three network profiles: "
                                      "{profiles}",
    "check.firewall.state_unverified": "Unverified",
    "check.firewall.summary_partial_observed_off": "The firewall is confirmed off for {profiles}; {unknown_count} other profiles could not be verified.",
    "check.firewall.summary_partial_without_off": "Could not verify {unknown_count} firewall profiles; the overall state is unconfirmed.",
    "check.firewall.summary_part_off": "The firewall is off for some network profiles: {profiles}",
    "check.firewall.summary_ok": "The Windows Firewall is on for all three profiles",
    "check.firewall.advice.all_off": "A disabled firewall exposes shared ports on public Wi-Fi; "
                                     "turn it back on",
    "check.firewall.advice.part_off": "If you do not need inbound connections on “{profiles}”, "
                                      "turn the firewall back on",
    "check.firewall.detail.line": "• {label}: {state} | {policy}",
    "check.firewall.detail.note": "Note: a disabled firewall does not break internet access; this "
                                  "is a hardening item.",
    "profile.domain": "Domain network",
    "profile.private": "Private network",
    "profile.public": "Public network",

    # ------------------------------------------------------------------ #
    # Check: connectivity
    # ------------------------------------------------------------------ #
    "check.connectivity.title": "Internet connectivity and latency",
    "check.connectivity.category": "Connectivity",
    "check.connectivity.summary_ok": "Sampled TCP connections succeeded: IPv4 ping {ping}; TCP {handshake}. HTTPS and page loads were not verified.",
    "check.connectivity.summary_ok_partial": "At least one TCP connection succeeded. Inconclusive TCP targets: {n}. HTTPS and page loads were not verified.",
    "check.connectivity.ping_no_icmp": "no ICMP reply; this does not prove the target is unreachable",
    "check.connectivity.ping_text": "{ms}ms ({grade})",
    "check.connectivity.ping_detail": "average {avg}ms (min {min} / max {max}, loss {loss}%)",
    "check.connectivity.ping_detail_fail": "no ICMP reply",
    "check.connectivity.handshake_text": "slowest connection {ms}ms",
    "check.connectivity.handshake_none": "no successful target",
    "check.connectivity.handshake_ms": "TCP connect {ms}ms",
    "check.connectivity.problem.ping_loss": "The sampled IPv4 target showed {loss}% ping loss",
    "check.connectivity.problem.budget": "The TCP connection samples were incomplete within the time budget",
    "check.connectivity.problem.tcp_all_fail": "TCP connections to all {n} sampled targets failed; other sites may still work",
    "check.connectivity.problem.tcp_partial": "TCP connections failed for {names}; other sampled targets connected",
    "check.connectivity.problem.latency_high": "IPv4 ping latency to the sampled target is high ({ms}ms)",
    "check.connectivity.problem.latency_mid": "IPv4 ping latency to the sampled target is above the usual range ({ms}ms)",
    "check.connectivity.problem.handshake_slow": "Sampled TCP connections took at least {fast}ms (slowest {slow}ms)",
    "check.connectivity.problem.handshake_fair": "Sampled TCP connections took {fast}–{slow}ms, slower than usual",
    "check.connectivity.problem.dns_fail": "No IPv4 address was resolved for the sampled name. This does not test IPv6 or browser resolution.",
    "check.connectivity.advice.wifi": "On Wi-Fi switch to 5GHz or move closer to the router; on "
                                      "wired check the cable quality",
    "check.connectivity.advice.proxy_firewall": "An IPv4 target replied to ping, but sampled TCP connections failed. Check those destinations and any outbound rules that apply.",
    "check.connectivity.advice.wan": "The IPv4 ping target did not reply, and none of the sampled TCP targets connected. Compare another device or destination before attributing this to the router or ISP.",
    "check.connectivity.advice.dns": "You can flush the local DNS cache and check again. Do not change DNS servers based on one sample.",
    "check.connectivity.note.ping": "loss {loss}% | {grade}",
    "check.connectivity.note.dns": "IPv4 lookup for {name} took {ms}ms",
    "check.connectivity.detail.ping": "• Direct IPv4 {target}: {text}",
    "check.connectivity.detail.tcp_ok": "• TCP {host}:{port}: connected in {ms}ms",
    "check.connectivity.detail.tcp_fail": "• TCP {host}:{port}: failed ({err})",
    "check.connectivity.detail.dns_ok": "• IPv4 lookup for {name}: {ms}ms → {addrs}",
    "check.connectivity.detail.dns_fail": "• IPv4 lookup for {name}: failed ({err})",
    "check.connectivity.detail.elapsed": "• This check took {sec} s (soft budget {budget} s)",
    "check.connectivity.budget_unverified": "Unverified",
    "check.connectivity.note.budget_limited": "No conclusive sample within the time budget",
    "check.connectivity.detail.tcp_budget": "• TCP {host}:{port}: unverified within the time budget",
    "check.connectivity.detail.tcp_incomplete": "• No conclusive result for {n} TCP targets within the time budget",
    "check.connectivity.detail.dns_budget": "• IPv4 name resolution: unverified within the time budget",
    "check.connectivity.no_a_record": "no returned address",

    # ------------------------------------------------------------------ #
    # Repair action metadata
    # ------------------------------------------------------------------ #
    "action.dns.flush_cache.title": "Flush the DNS resolver cache",
    "action.dns.flush_cache.description": "Clears dynamic Windows DNS client cache entries, including negative entries, which may help with stale lookups. Does not change DNS settings or the HOSTS file; previous cache contents cannot be restored, and website access is not guaranteed.",
    "action.dns.set_public.title": "Switch to a public DNS server",
    "action.dns.set_public.description": "Points the active adapter's DNS at public servers "
                                         "(Alibaba 223.5.5.5 / Tencent 119.29.29.29 by default). "
                                         "IPv4 DNS source, servers and registration mode are backed up; "
                                         "this is not a full DNS settings backup.",
    "action.dns.restore_dhcp.title": "Restore automatic DNS",
    "action.dns.restore_dhcp.description": "Puts the adapter's DNS back under router / DHCP "
                                           "control, if DHCP is the intended source. Confirm requirements on managed "
                                           "networks.",
    "action.hosts.clean_bad_lines.title": "Clean abnormal HOSTS entries",
    "action.hosts.clean_bad_lines.description": "Removes only eligible single-host suspect lines after full backup. Any mixed aliases, inline comments or uncertain format block the entire cleanup. Review intentional mappings first.",
    "action.hosts.restore_default.title": "Restore the default HOSTS template",
    "action.hosts.restore_default.description": "Overwrites the current file with the Windows "
                                                "default hosts file. Every custom entry you added "
                                                "is lost, so it is unselected by default and always "
                                                "needs a second confirmation.",
    "action.tcp.autotuning.title": "Restore TCP receive window auto-tuning",
    "action.tcp.autotuning.description": "Sets the TCP autotuning level back to normal. Turning it "
                                         "off manually makes throughput collapse on high-latency "
                                         "links.",
    "action.tcp.heuristics.title": "Disable the window scaling heuristics limit",
    "action.tcp.heuristics.description": "Window scaling heuristics were deprecated after Windows "
                                         "10 1803 and changing them has no effect. The item is "
                                         "kept only for older systems; on current Windows it is "
                                         "skipped automatically.",
    "action.tcp.reset_stack.title": "Reset the TCP/IP stack",
    "action.tcp.reset_stack.description": "Equivalent to netsh int ip reset + winsock reset, used "
                                          "to repair a damaged stack. A reboot is required for it "
                                          "to take full effect, so it is unselected by default.",
    "action.proxy.reset.title": "Disable the manual WinINET proxy and remove its server address",
    "action.proxy.reset.description": "Sets ProxyEnable=0 and removes ProxyServer. PAC, automatic detection and WinHTTP are unchanged; direct browser or Internet connectivity is not guaranteed. Not automatically recommended.",
    "action.proxy.restore_auto.title": "Disable the manual proxy and keep its address",
    "action.proxy.restore_auto.description": "Disable only the WinINET manual proxy. Keep its address, "
                                             "WinHTTP, PAC and automatic detection settings.",
    "action.adapter.renew_dhcp.title": "Reacquire IP address (DHCP renewal)",
    "action.adapter.renew_dhcp.description": "DHCP only. Renewal may interrupt connectivity and cannot guarantee the original IP; the backup records the old address and gateway, but rollback cannot automatically restore the DHCP lease. Address-layer verification does not test Internet reachability.",
    "action.adapter.reset_stack.title": "Reset Winsock and the TCP/IP stack",
    "action.adapter.reset_stack.description": "netsh winsock reset clears third-party network filter "
                                              "driver registrations (some security suites need "
                                              "their components reinstalled) and requires a "
                                              "reboot. Unselected by default.",
    "action.mtu.optimize.title": "Persistent adapter MTU change (not automatically recommended)",
    "action.mtu.optimize.description": "Compatibility for advanced callers with an explicitly confirmed target. Configuration readback does not establish improved connectivity; a single-target path sample does not justify this action.",
    "action.firewall.ensure_enabled.title": "Re-enable Windows Firewall",
    "action.firewall.ensure_enabled.description": "Turns the firewall back on when a profile is "
                                                  "found unexpectedly disabled.",
    "action.netbios.disable_public.title": "Disable NetBIOS over TCP/IP on public adapters",
    "action.netbios.disable_public.description": "Reduces the exposure created by LAN name "
                                                 "broadcasting without affecting normal DHCP / "
                                                 "DNS internet access.",

    # ------------------------------------------------------------------ #
    # Repair actions: shared / base
    # ------------------------------------------------------------------ #
    "repair.result.failed": "Action failed",
    "repair.phase.backup": "Backup",
    "repair.phase.apply": "Apply",
    "repair.phase.verify": "Verify",
    "repair.restart_note": "This operation needs a restart to take full effect",
    "repair.elevation_required": "Administrator rights are required to change system settings. "
                                 "Restart the app as administrator and retry this fix",
    "repair.registry_snapshot_label": "{label} (registry export unavailable; structured state "
                                      "recorded instead)",
    "repair.detail.verify": "Verification: {message}",
    "repair.error.verify_failed": "Verification failed: {message}",
    "repair.error.verify_exception": "Verification raised an error: {err}",

    "err.action_duplicate": "Duplicate repair action registration: {id}",
    "err.action_unregistered": "Action {id} is not registered in core/action_ids.py; add its "
                              "metadata to the authoritative list first",
    "err.action_no_impl": "Repair action not implemented: {id}; implemented: {list}",
    "err.action_missing_param": "Action {id} requires the constructor arguments {list}; pass them "
                                "via plan([( '{id}', {{...}} )])",
    "err.action_unknown_param": "Action {id} does not accept {list}; available: {allowed}",
    "err.no_primary": "No active internet adapter found (none connected with a default gateway or "
                      "valid IPv4); verify the network connection first",
    "err.primary_virtual": "The active adapter “{name}” is identified as a virtual/tunnel adapter; "
                          "it is left untouched to avoid breaking VPN or VM configuration",
    "err.primary_no_guid": "Adapter “{name}” has no InterfaceGuid, so its registry configuration "
                          "cannot be located safely",
    "err.run_failed": "{what} failed (exit code {rc}). Command: {cmd}\nSystem output: {out}",
    "err.run_failed_text": "{what} failed (exit code 0, but the system output contains the error "
                          "“{marker}”). Command: {cmd}\nSystem output: {out}",
    "err.dns_list_empty": "The DNS server list is empty",
    "err.alias_empty": "The adapter alias is empty; cannot run netsh",
    "err.alias_invalid": "The adapter alias contains illegal characters; refusing to build the "
                         "command: {value}",
    "err.reg_backup_path_empty": "The registry backup path is empty",
    "err.firewall_parse": "Cannot parse the on/off state of firewall profiles {list} from netsh "
                          "output; aborted to avoid producing a wrong backup. Raw output:\n{out}",
    "err.unknown_firewall_profile": "Unknown firewall profile: {profile}",

    "what.dns_primary": "setting the preferred DNS for “{alias}”",
    "what.dns_index": "setting DNS #{index} for “{alias}” ({server})",
    "what.dns_dhcp": "restoring automatic DNS for “{alias}”",
    "what.dns_read": "reading the DNS configuration of “{alias}”",
    "what.mtu_set": "setting the MTU of “{alias}” to {mtu}",
    "what.firewall_read": "reading the firewall configuration",
    "what.firewall_set": "setting firewall “{profile}” to {state}",
    "what.tcp_read": "reading global TCP parameters",
    "what.tcp_set": "setting TCP parameter {name}={value}",
    "what.reg_import": "importing the registry backup {path}",
    "what.winhttp_direct": "restoring direct WinHTTP access",
    "what.heuristics_read": "reading window scaling heuristics",
    "what.heuristics_set": "setting window scaling heuristics to disabled",
    "what.heuristics_restore": "restoring window scaling heuristics to {level}",

    # ------------------------------------------------------------------ #
    # Repair action: dns
    # ------------------------------------------------------------------ #
    "preview.dns_flush.target": "Local DNS resolver cache",
    "preview.dns_flush.before": "Windows DNS client cache (contents not read)",
    "preview.dns_flush.before_unknown": "Windows DNS client cache (contents not read)",
    "preview.dns_flush.after": "Clear dynamically cached entries, including negative entries",
    "preview.dns_flush.note": "Does not change DNS settings or the HOSTS file; prior cached entries cannot be restored, and site access is not guaranteed.",
    "msg.dns_flush.failed": "Failed to flush the DNS cache",
    "msg.dns_flush.done": "Windows reported the flush command successful; cache contents and website reachability were not verified.",
    "err.dns_flush_rc": "ipconfig /flushdns returned code {rc} (command output not included in the report)",
    "err.dns_cache_read": "DNS cache contents were not read.",
    "msg.dns_cache_read_ok": "Only the flush command's successful return was confirmed; cache contents, repopulation and website reachability were not independently verified.",
    "msg.no_rollback_needed": "Previous DNS cache contents cannot be restored; this action changes no persistent configuration.",
    "msg.dns_flush.exception": "Could not obtain a valid flush command status; clearing cannot be confirmed.",
    "msg.dns_flush.verify_failed": "A successful return from this command was not recorded; clearing cannot be confirmed.",
    "msg.dns_flush.summary_no_items": "DNS cache clearing does not verify website access, and prior cache contents cannot be restored. This session has no restorable backup items ({session}).",
    "msg.dns_flush.summary_with_items": "DNS cache clearing does not verify website access, and prior cache contents cannot be restored. You may try restoring other recorded and supported settings in backup session {session}.",
    "msg.dns_flush.summary_fallback": "DNS cache clearing does not verify website access; prior cache contents cannot be restored. Only other recorded and supported settings can be considered for rollback.",
    "dns.flush_hint": "If a site still fails after its address changes, or Windows may be using stale DNS results, try clearing the entire dynamic Windows DNS client cache. No checkup or DNS server change is required. Prior cache contents cannot be restored; browsers may use separate caches, Secure DNS or proxies, and website access is not guaranteed.",
    "dns.flush_button": "Clear Windows DNS cache",
    "dns.flush_busy": "Wait for the current task to finish, then retry manually on the DNS page.",
    "dns.flush_changed": "The task or page changed during confirmation. No cache flush was started; confirm again.",
    "dns.flush_receipt_only": "Receipt for this standalone cache clearing action. To retry, return to the DNS page and confirm manually.",
    "dns.flush_not_started": "The task did not start; the cache flush command was not run.",
    "page.repair.confirm_public_dns": "Replaces the selected adapter’s current IPv4 DNS configuration and attempts to retain its reported registration mode. Private, domain or VPN name resolution may stop working; public DNS is not guaranteed to fix the problem. Consult IT first on managed networks.",
    "page.repair.confirm_dns_fresh_snapshot": "The current primary adapter and its settings are read during execution and may differ from the last checkup. The reported registration mode is retained if confirmed; a change detected after backup stops this DNS step. Checks and writes are not atomic. Cancel and run a new checkup if unsure which adapter or settings should be changed.",
    "page.repair.confirm_dns_flush": "Clears the entire dynamic Windows DNS client cache (including negative entries), not just one hostname. Prior cache contents cannot be backed up or restored. DNS servers and the HOSTS file are unchanged; browser or website access is not guaranteed.",
    "err.dns_servers_required": "The DNS server list is empty: at least one IPv4 address is "
                                "required",
    "err.dns_server_invalid": "Invalid DNS server address: {value}; only dotted-decimal IPv4 is "
                              "accepted",
    "value.dns_auto_unknown": "Automatic (the DHCP-provided servers were not recorded)",
    "value.dns_not_configured": "Not configured",
    "value.dns_from_dhcp": "{servers} (provided by DHCP)",
    "value.dns_manual": "{servers} (manual)",
    "preview.dns_target": "{adapter} / DNS servers",
    "preview.dns_set_after": "{servers} (manual, static)",
    "preview.dns_set_note": "IPv4 DNS source, server order and reported registration mode are backed up; not all DNS settings",
    "label.dns_config": "DNS configuration of {adapter}",
    "msg.dns_set_done": "DNS for “{adapter}” is now {servers}",
    "msg.dns_verify_ok": "DNS read back as {actual}, matching the target",
    "msg.dns_verify_fail": "DNS read back as {actual}, which does not match the target {expected}",
    "value.dns_empty": "empty",
    "preview.dns_dhcp_after_keep": "Automatic (keeps the DHCP-provided DNS)",
    "preview.dns_dhcp_after_set": "Automatic (switches to DHCP-provided DNS)",
    "preview.dns_dhcp_after_suffix": ", with the reported registration mode retained if verified",
    "preview.dns_dhcp_note": "IPv4 DNS source, server order and reported registration mode are backed up; not all DNS settings",
    "msg.dns_dhcp_done": "DNS for “{adapter}” is now automatic",
    "msg.dns_dhcp_ok": "Confirmed to be automatic via DHCP",
    "msg.dns_dhcp_switched": "The configuration source is now automatic (no servers handed out "
                             "yet)",
    "msg.dns_still_manual": "Still manually configured: {servers}",

    # ------------------------------------------------------------------ #
    # Repair action: hosts
    # ------------------------------------------------------------------ #
    "preview.hosts.target": "HOSTS file ({path})",
    "preview.hosts.clean.before_none": "{n} valid mappings, no suspicious entries",
    "preview.hosts.clean.after_none": "Unchanged (this action is skipped at run time)",
    "preview.hosts.clean.note_none": "Nothing is written when there is nothing to clean",
    "preview.hosts.clean.sample": "line {line} {ip} {hosts}",
    "preview.hosts.clean.sample_more": "; …{n} lines in total",
    "preview.hosts.clean.before": "{n} valid mappings, {k} of them suspicious: {sample}",
    "preview.hosts.clean.after": "These {k} lines are deleted; the remaining {rest} mappings and "
                                 "all comments are kept as-is",
    "preview.hosts.clean.note": "Only suspicious line numbers are removed; comments, blank lines, "
                                "line endings and BOM are preserved byte-for-byte. The whole file "
                                "is backed up and restorable in one click",
    "label.hosts_raw": "Original HOSTS file",
    "msg.hosts_clean_none": "Nothing to clean",
    "err.hosts_safety_count": "Safety check failed: {n} lines were parsed as removable, but the "
                              "file only has {maps} valid mappings ({lines} lines total). This "
                              "usually means the HOSTS format is abnormal or parsing went wrong, "
                              "so the run was aborted to avoid deleting the whole file.",
    "err.hosts_line_mismatch": "HOSTS line splitting is inconsistent ({a} vs {b}); the file may "
                               "contain unusual control characters, so the run was aborted to "
                               "avoid deleting the wrong lines",
    "err.hosts_empty_result": "Safety check failed: cleaning would leave nothing in the file, which "
                              "points at a line-number mapping bug. Aborted; the original file is "
                              "untouched",
    "err.hosts_still_suspicious": "{n} suspicious entries are still parsed after cleaning; the "
                                  "line mapping may be inconsistent, so writing was aborted (the "
                                  "original file is untouched)",
    "msg.hosts_clean_done": "Deleted {n} abnormal entries; everything else is untouched",
    "detail.hosts_removed": "Removed line {line}: {raw} | {reason}",
    "detail.hosts_removed_more": "…and {n} more of the same kind",
    "err.hosts_missing": "The HOSTS file does not exist: {path}",
    "err.hosts_still_suspicious_verify": "{n} suspicious entries remain",
    "err.hosts_empty_file": "HOSTS became an empty file",
    "msg.hosts_verify_note": " (the file has few lines: {n}; verify it is complete)",
    "msg.hosts_verify_ok": "Confirmed 0 suspicious entries; {n} valid mappings remain{note}",
    "preview.hosts.restore.before": "{n} valid mappings currently",
    "preview.hosts.restore.before_detail": ": {detail}",
    "preview.hosts.restore.detail_more": " and {n} more",
    "preview.hosts.restore.after": "Only the system default template (all comments, no mappings); "
                                   "every custom entry is lost",
    "preview.hosts.restore.note": "This cannot be undone from the undo stack, but it can be rolled "
                                  "back on the backup page. The current file is fully backed up "
                                  "first.",
    "msg.hosts_restore_done": "HOSTS restored to the system default template ({n} mappings cleared)",
    "detail.hosts_restore_written": "Wrote the Windows default template (CRLF line endings, UTF-8 "
                                    "without BOM)",
    "detail.hosts_restore_cleared": "Custom mappings were cleared; roll back this session on the "
                                    "backup page to get them back",
    "err.hosts_restore_left": "{n} valid mappings are still parsed from the template; the write "
                              "may not have taken effect",
    "err.hosts_restore_empty": "HOSTS is an empty file; the default template was not written",
    "msg.hosts_restore_verify_ok": "Confirmed to be the system default template ({n} lines, 0 "
                                   "mappings)",
    "err.hosts_text_type": "new_text must be a string, got {type}",
    "err.hosts_text_empty": "Refusing to write: the new content is an empty file. Overwriting "
                            "would leave HOSTS with no lines at all, which usually means the input "
                            "was truncated or mis-encoded",
    "err.hosts_text_zero": "Refusing to write: the new content is 0 bytes",
    "err.hosts_text_blank": "Refusing to write: the new content is only whitespace and has nothing "
                            "worth keeping",
    "kind.hosts_edit": "Manual HOSTS edit",
    "note.hosts_edit": "The original HOSTS content is backed up before writing",
    "msg.hosts_saved_detail": "HOSTS written ({lines} lines, {maps} mappings)",
    "detail.hosts_before": "Before writing there were {n} valid mappings",
    "detail.hosts_still_suspicious": "Note: the new content still contains {n} suspicious entries",

    # ------------------------------------------------------------------ #
    # Repair action: adapter
    # ------------------------------------------------------------------ #
    "preview.adapter_renew.target": "{adapter} / IPv4 address and lease",
    "preview.adapter_renew.before": "{ip}{flag}, address source={source}",
    "preview.adapter_renew.apipa_flag": " (APIPA invalid address)",
    "preview.adapter_renew.source_dhcp": "DHCP",
    "preview.adapter_renew.source_static": "static or unknown",
    "preview.adapter_renew.after": "Requests an address from the DHCP server again; the resulting "
                                   "IP may differ from the current one",
    "preview.adapter_renew.note": "The connection may temporarily drop; recovery time depends on your network. The backup records the original address and gateway, but cannot automatically restore a DHCP lease. Verification is limited to address state, not Internet reachability.",
    "label.ip_lease": "IP lease information of {adapter}",
    "detail.ipconfig_rc": "ipconfig /{command} \"{alias}\" -> exit code {rc}",
    "detail.release_warn": "Warning: release returned {rc}; continuing with renew (some adapters "
                           "cannot release a lease)",
    "msg.renew_failed": "Failed to reacquire an IP address; the network may still be unusable",
    "err.renew_failed": "ipconfig /renew returned {rc}: {out}\n"
                        "Previous address {ip}; check the cable / Wi-Fi connection and the router's "
                        "DHCP service",
    "msg.renew_adapter_missing": "Cannot locate the adapter after reacquiring an address",
    "err.renew_adapter_missing": "No adapter found by GUID {guid} or alias {alias}",
    "msg.renew_no_ip": "Renewal command completed, but no IPv4 address was observed on the selected adapter.",
    "err.renew_no_ip": "No IPv4 address observed after renewal; check the router's DHCP settings and connection.",
    "msg.renew_apipa": "An address beginning with 169.254 was still observed after renewal; no usable non-link-local IPv4 was confirmed.",
    "err.renew_apipa": "Current address {ip}; check the router's DHCP service and the cable "
                       "connection",
    "msg.renew_done": "Renewal command completed; observed IPv4: {old} → {new}. See address-layer verification; Internet reachability was not tested.",
    "detail.new_ip": "New address {ip}/{prefix}, gateway {gateway}",
    "detail.ip_changed": "The address changed; the old address {old} is recorded in the backup",
    "msg.verify_no_adapter": "Could not uniquely confirm the original adapter in the current readback.",
    "msg.verify_no_ip": "“{name}” currently has no IPv4 address",
    "msg.verify_apipa": "“{name}” still has link-local IPv4 {ip}; no non-link-local IPv4 was confirmed.",
    "msg.renew_verify_invalid_ipv4": "No canonical non-link-local unicast IPv4 address could be verified for the original adapter.",
    "msg.renew_verify_state_unknown": "Windows address state could not be confirmed; address-layer verification did not pass. This does not establish an outage.",
    "msg.renew_verify_tentative": "Windows is still checking the address's uniqueness. Address-layer verification is not yet established.",
    "msg.renew_verify_nonpreferred": "Windows reports {state}; the address was not verified as Preferred for new connections.",
    "msg.renew.mixed_caveat": "DHCP renewal verifies address state only; the backup records the old address, but rollback does not automatically restore a DHCP lease.",
    "msg.renew.receipt": "DHCP renewal verification concerns address state only, not Internet reachability. The backup records the original address; rollback does not automatically restore a DHCP lease. Backup session {session}.",
    "msg.verify_ip_ok": "Windows reports IPv4 {ip} on “{name}” as Preferred. Address-layer verification passed; Internet reachability was not tested.",
    "preview.adapter_reset.target": "Winsock catalog and IPv4 stack",
    "preview.adapter_reset.before": "Current Winsock LSP registrations and IP stack parameters",
    "preview.adapter_reset.after": "Winsock catalog rebuilt and IP stack parameters reset; "
                                   "third-party LSPs are removed, so affected security suites may "
                                   "need their network components reinstalled",
    "preview.adapter_reset.note": "{restart}; the registry is fully backed up and can be rolled "
                                  "back from the backup page before rebooting",
    "label.winsock_params": "WinSock2 parameters registry",
    "label.tcpip_params": "TCP/IP parameters registry",
    "detail.cmd_rc": "{command} -> exit code {rc}",
    "msg.adapter_reset_failed": "The network component reset was not fully applied",
    "err.adapter_reset_failed": "netsh winsock reset returned {winsock_rc}: {winsock_out}\n"
                                "netsh int ip reset returned {ip_rc}: {ip_out}",
    "msg.adapter_reset_done": "Winsock and the IP stack were reset; a reboot is required for full "
                              "effect",
    "detail.adapter_reset_snapshot": "Registry snapshots were recorded around the reset; affected "
                                     "security suites' LSP components should be reinstalled",
    "err.winsock_catalog": "`netsh winsock show catalog` returned {rc} after the reset: {out}",
    "msg.winsock_catalog_ok": "Applied; a reboot is required (the Winsock catalog is only rebuilt "
                              "on restart)",

    # ------------------------------------------------------------------ #
    # Repair action: firewall
    # ------------------------------------------------------------------ #
    "preview.firewall.target": "Windows Firewall (domain / private / public)",
    "preview.firewall.before": "{pairs}",
    "preview.firewall.keep": "Keep all profiles on; nothing to change",
    "preview.firewall.keep_note": "No command runs when all three profiles are already on",
    "preview.firewall.off_note": "Currently off: {profiles}; after enabling you may need to allow "
                                 "specific programs through the firewall",
    "label.firewall_states": "Firewall profile on/off states",
    "msg.firewall_all_on": "All three firewall profiles are already on; nothing to change",
    "detail.firewall_set": "{profile}: {before} -> ON",
    "msg.firewall_enabled": "Firewall enabled: {profiles}",
    "detail.firewall_hint": "Tip: if a program is blocked, allow it under “Allow an app through "
                            "Windows Defender Firewall”",
    "msg.firewall_verify_fail": "Some profiles are still off: {profiles}",
    "msg.firewall_verify_ok": "All three profiles (domain / private / public) are ON",

    # ------------------------------------------------------------------ #
    # Repair action: mtu
    # ------------------------------------------------------------------ #
    "err.mtu_required": "mtu.optimize requires target_mtu (1280-1500), currently None; the caller must independently confirm appropriate adapter configuration.",
    "err.mtu_type": "mtu.optimize target_mtu must be an integer, got {type}: {value}",
    "err.mtu_range": "mtu.optimize target_mtu must be between {min} and {max}, got {value}; values "
                     "outside that range break the link, so this is refused (no clamping)",
    "preview.mtu.after_same": "{value} (same as current; this action is skipped at run time)",
    "preview.mtu.after_atypical": "{value} (unusual value; independently confirm the interface's configuration requirements)",
    "preview.mtu.target": "{adapter} / MTU",
    "preview.mtu.before": "{value} (ifIndex={index})",
    "preview.mtu.before_fail": "Read failed",
    "preview.mtu.note": "Written with store=persistent and kept across reboots; the original value "
                        "is backed up and restorable in one click",
    "err.mtu_read": "Cannot read the current MTU of “{adapter}” (got {value}); without the original "
                    "value rollback is impossible, so the run was aborted",
    "label.mtu": "MTU of {adapter}",
    "msg.mtu_already": "MTU is already {value}; nothing to change",
    "msg.mtu_done": "MTU of “{adapter}” changed from {old} to {new}",
    "err.mtu_no_target": "Cannot determine the target adapter (apply did not record it)",
    "err.mtu_adapter_missing": "Target adapter not found (GUID={guid}, ifIndex={index})",
    "msg.mtu_verify_ok": "Read back “{name}” MTU={value} (ifIndex={index})",
    "msg.mtu_verify_fail": "Read back “{name}” MTU={value}, expected {expected} "
                           "(ifIndex={index})",

    # ------------------------------------------------------------------ #
    # Repair action: netbios
    # ------------------------------------------------------------------ #
    "err.netbios_guid_empty": "The adapter GUID is empty; cannot locate the NetBIOS registry key",
    "err.netbios_read": "Failed to read the NetBIOS configuration ({path}): {err}",
    "preview.netbios.before_unset": "Not configured (equivalent to DHCP-controlled, usually "
                                    "enabled)",
    "preview.netbios.value_dhcp": "0 (DHCP-controlled)",
    "preview.netbios.value_on": "1 (enabled)",
    "preview.netbios.value_off": "2 (disabled)",
    "preview.netbios.after": "{value} (disabled)",
    "preview.netbios.note_public": "Affects LAN name broadcasting only — not internet access, DNS "
                                   "or modern SMB file sharing; the current address looks public",
    "preview.netbios.note_private": "Affects LAN name broadcasting only — not internet access, DNS "
                                    "or modern SMB file sharing; the current address is private, "
                                    "so be careful if you reach shares by name in Network "
                                    "Neighborhood",
    "label.netbios": "NetBIOS adapter configuration",
    "label.netbios_snapshot": "NetBIOS adapter configuration (the registry key did not exist)",
    "msg.netbios_already": "NetBIOS is already disabled on this adapter; nothing to change",
    "msg.netbios_done": "NetBIOS over TCP/IP disabled on “{adapter}”",
    "detail.netbios_value": "NetbiosOptions: {before} -> {after}",
    "detail.netbios_path": "Registry key: HKLM\\{path}",
    "detail.netbios_takes_effect": "This takes effect on the current connection immediately; no "
                                   "reboot needed",
    "msg.netbios_verify_ok": "Read back NetbiosOptions={value} (disabled)",
    "msg.netbios_verify_missing": "The registry value does not exist on read-back; security "
                                  "software may have blocked the write",
    "msg.netbios_verify_fail": "Read back NetbiosOptions={value}, expected {expected}",

    # ------------------------------------------------------------------ #
    # Repair action: proxy
    # ------------------------------------------------------------------ #
    "err.reg_read": "Failed to read the registry value {name}: {err}",
    "err.wininet_load": "Failed to load wininet.dll: {err}",
    "err.wininet_option": "{label} returned failure (GetLastError={err})",
    "err.wininet_call": "{label} raised an error: {err}",
    "msg.wininet_refreshed": "The system was notified to refresh the proxy settings",
    "value.proxy_direct": "Manual proxy settings off or absent",
    "value.proxy_enabled": "Manual proxy settings: {parts}",
    "preview.proxy_reset.target": "Manual WinINET proxy (HKCU Internet Settings)",
    "preview.proxy_reset.after": "Manual proxy disabled (ProxyEnable=0, ProxyServer deleted)",
    "preview.proxy_reset.after_keep": "Manual proxy disabled (ProxyEnable=0, ProxyServer deleted); exception list {keep} kept",
    "preview.proxy_reset.note": "PAC, automatic detection and WinHTTP are unchanged. Original registry configuration is backed up; browser routing and Internet connectivity are not verified.",
    "label.proxy_settings": "System proxy settings (Internet Settings)",
    "detail.proxy_enable": "ProxyEnable: {before} -> 0",
    "detail.proxy_server_deleted": "ProxyServer: {before} -> deleted",
    "detail.proxy_server_absent": "ProxyServer: was not present",
    "detail.proxy_override_kept": "Kept ProxyOverride={value}",
    "detail.proxy_refresh": "Proxy refresh: {message}",
    "detail.proxy_refresh_failed": "Proxy refresh failed (this change is unaffected): {message}",
    "msg.proxy_enable_not_zero": "ProxyEnable still reads non-zero after writing 0",
    "err.proxy_enable_readback": "ProxyEnable read back as {value}",
    "msg.proxy_reset_done": "Manual WinINET proxy disabled; server address removal attempted. Browser routing and Internet connectivity are not verified.",
    "msg.proxy_verify_enable": "ProxyEnable read back as {value}, expected 0",
    "msg.proxy_verify_server": "ProxyServer still exists: {value}",
    "msg.proxy_verify_ok": "ProxyEnable=0 and ProxyServer cleared",
    "preview.proxy_auto.target": "WinINET manual proxy",
    "preview.proxy_auto.before": "WinINET: {wininet}; WinHTTP: {winhttp}",
    "preview.proxy_auto.after": "Manual proxy disabled, address and WinHTTP settings preserved",
    "preview.proxy_auto.note": "The binary “Automatically detect settings” switch "
                              "(DefaultConnectionSettings) is left untouched",
    "label.winhttp_proxy": "WinHTTP proxy configuration",
    "detail.proxy_auto_enable": "ProxyEnable: {before} -> 0 (static proxy disabled)",
    "detail.proxy_auto_unchanged": "Auto-detect (DefaultConnectionSettings byte 9, bit 3) was not "
                                   "changed: editing that binary directly can corrupt connection "
                                   "settings after a version upgrade, so it is left as-is.",
    "msg.proxy_auto_done": "Manual proxy disabled. WinHTTP and automatic detection are unchanged.",
    "msg.proxy_auto_verify_fail": "Manual proxy verification failed: {text}",
    "msg.proxy_auto_verify_ok": "Manual proxy disabled, WinHTTP unchanged",
    "value.winhttp_read_failed": "(read failed, exit code {rc}) {out}",

    # ------------------------------------------------------------------ #
    # Repair action: tcp
    # ------------------------------------------------------------------ #
    "err.autotuning_parse": "Cannot parse the current autotuning level from `netsh int tcp show "
                            "global`; raw output: {values}",
    "preview.autotuning.target": "TCP receive window auto-tuning level",
    "preview.autotuning.note": "Changes a global parameter only; the stack is not reset and no "
                               "reboot is needed",
    "label.autotuning": "TCP auto-tuning level",
    "msg.autotuning_done": "TCP auto-tuning level set to {value}",
    "msg.autotuning_verify_ok": "Read back autotuning = {value}",
    "msg.autotuning_verify_fail": "Read back autotuning = {value}, expected {expected}",
    "msg.heuristics_unreadable": "Cannot read window scaling heuristics; skipping this item: {err}",
    "msg.heuristics_missing": "Window scaling heuristics was not found in the output; nothing to "
                              "fix",
    "msg.heuristics_ineffective": "Current Windows versions no longer use window scaling "
                                  "heuristics (the system itself states that changing these "
                                  "settings has no effect), so nothing needs fixing",
    "preview.heuristics.target": "TCP window scaling heuristics (wsh)",
    "preview.heuristics.read_failed": "Read failed ({err})",
    "preview.heuristics.note": "This setting no longer affects behavior on current Windows and is "
                               "recorded for state consistency; older systems may gain throughput "
                               "on high-latency links",
    "err.heuristics_parse": "Cannot parse the window scaling heuristics level from `netsh int tcp "
                            "show heuristics`; aborted so rollback stays possible. Raw output: "
                            "{values}",
    "label.heuristics": "TCP window scaling heuristics level",
    "msg.heuristics_already": "Window scaling heuristics is already {value}; nothing to change",
    "msg.heuristics_done": "Window scaling heuristics set to {value} (was {before})",
    "detail.heuristics_note": "Note: Windows 10/11 no longer actually use this parameter (the "
                              "system says changing window scaling heuristics settings will have "
                              "no effect); this item only keeps older systems and state "
                              "consistent",
    "msg.heuristics_verify_ok": "Read back window scaling heuristics = {value}",
    "msg.heuristics_verify_fail": "Read back window scaling heuristics = {value}, expected "
                                  "{expected}",
    "preview.tcp_reset.target": "TCP/IP stack and Winsock catalog",
    "preview.tcp_reset.before": "Current stack state (including third-party LSP / filter driver "
                                "registrations)",
    "preview.tcp_reset.after": "Stack parameters reset to system defaults and the Winsock catalog "
                               "rebuilt; third-party LSP registrations are cleared, so affected "
                               "security suites may need their components reinstalled",
    "msg.tcp_reset_failed": "The stack reset was not fully applied",
    "err.tcp_reset_failed": "netsh int ip reset returned {ip_rc}: {ip_out}\n"
                            "netsh winsock reset returned {winsock_rc}: {winsock_out}",
    "msg.tcp_reset_done": "The TCP/IP stack and Winsock were reset; a reboot is required for full "
                          "effect",
    "detail.tcp_reset_rollback": "⚠ Rollback can only restore registry parameters; the applied "
                                 "stack state can only be overwritten by the backup after a reboot",
    "err.tcp_show_global": "After the stack reset, `netsh int ip show global` returned {rc}: {out}",
    "msg.tcp_reset_verify_ok": "Applied; a reboot is required (this process cannot observe the "
                               "result)",

    # ------------------------------------------------------------------ #
    # Rollback
    # ------------------------------------------------------------------ #
    "msg.rollback_item_failed": "Failed to restore “{label}”",
    "msg.rollback_item_done": "Restored “{label}”",
    "msg.rollback_needs_admin": "“{label}” needs administrator rights to restore, and the app is "
                                "running as a standard user. Restart it as administrator and retry "
                                "the rollback; the backup file itself is intact and can be restored "
                                "manually from the backup folder",
    "msg.rollback_dhcp_skip": "“{label}” is not rolled back automatically: a DHCP renewal would "
                              "drop the network again. The backup recorded address {ip} and gateway "
                              "{gateway}; verify manually whether they need restoring",
    "detail.rollback_dhcp_hint": "To restore the address, set a static IP in the adapter properties "
                                 "with the values above",
    "msg.rollback_winhttp_skip": "“{label}” only recorded display text and exported no importable "
                                 "registry snapshot; check the WinHTTP proxy manually using the "
                                 "raw output in the backup folder",
    "msg.rollback_unknown_kind": "Unknown backup kind “{kind}” (key={key})",
    "err.rollback_unknown_kind": "The backup item type does not match any rollback implementation; "
                                 "refusing to guess a restore method",
    "err.hosts_backup_missing": "The HOSTS backup file does not exist: {path}",
    "err.hosts_backup_corrupted": "The backup file is corrupted; refusing to restore: {path}\n"
                                  "expected sha256={expected}\nactual sha256={actual}\n"
                                  "Check whether another program modified this file",
    "detail.hosts_restored": "Restored HOSTS from {path} (sha256 verified)",
    "msg.hosts_restored": "Restored the original HOSTS file ({n} bytes)",
    "err.rollback_adapter_missing": "No adapter with GUID {guid} was found; it may have been "
                                    "disabled or removed, so its DNS configuration cannot be "
                                    "restored",
    "detail.dns_dhcp_restored": "Was automatic via DHCP; restored: {alias}",
    "msg.dns_dhcp_restored": "DNS for “{alias}” is back to automatic",
    "err.rollback_dns_empty": "The backup recorded static DNS but the server list is empty ({key}), "
                              "so it cannot be restored from here; set it manually in the adapter "
                              "properties",
    "detail.dns_static_restored": "Was a static list; restored: {alias} -> {servers}",
    "msg.dns_static_restored": "DNS for “{alias}” restored to {servers}",
    "err.reg_backup_missing": "The registry backup file does not exist: {path}",
    "detail.reg_imported": "Imported {path}",
    "msg.reg_restored": "Imported the registry backup ({hive})",
    "err.rollback_mtu_invalid": "The MTU value in the backup is invalid: {value}",
    "err.rollback_mtu_no_target": "The backup has neither an adapter GUID nor an alias; cannot "
                                  "locate the adapter to restore",
    "detail.rollback_mtu_fallback": "Warning: adapter {guid} was not found by GUID; falling back to "
                                    "the backup alias “{alias}”",
    "msg.mtu_restored": "MTU of “{alias}” restored to {value}",
    "err.rollback_firewall_empty": "The firewall backup has no profile states; cannot restore",
    "msg.firewall_restored": "Firewall restored: {profiles}",
    "err.rollback_tcp_empty": "The backup has no original TCP parameter value ({key})",
    "msg.autotuning_restored": "TCP autotuninglevel restored to {level}",
    "msg.heuristics_restored": "TCP window scaling heuristics restored to {level}",
    "err.rollback_tcp_unknown": "Cannot determine the TCP parameter name from the backup key: {key}",
    "err.rollback_netbios_guid": "The backup has no adapter GUID ({key}); cannot locate the NetBIOS "
                                 "configuration",
    "detail.netbios_already_original": "Neither the value nor the key exists; treated as already "
                                       "original",
    "msg.netbios_original": "NetBIOS configuration is back to its original state (it did not exist)",
    "err.netbios_delete": "Failed to delete NetbiosOptions ({path}): {err}",
    "detail.netbios_deleted": "Deleted {path}\\NetbiosOptions (it did not exist before)",
    "msg.netbios_unset": "NetBIOS configuration is back to “not set”",
    "err.rollback_netbios_snapshot": "This NetBIOS backup contains no restorable registry snapshot "
                                     "({key}, hive={hive}); import the .reg file from the backup "
                                     "folder manually",
    "msg.rollback_nothing": "This backup session has no items from that action; nothing to roll "
                            "back",
    "msg.rollback_done": "Restored {n} backup item(s)",

    # ------------------------------------------------------------------ #
    # Repair engine
    # ------------------------------------------------------------------ #
    "note.plan.duplicate": "“{id}” was submitted twice and merged into one",
    "note.plan.servers_override": "dns.set_public received both params.servers and servers; the "
                                  "servers argument wins",
    "note.plan.no_impl": "“{id}” has no repair implementation and was skipped",
    "note.plan.skipped": "“{id}” skipped: {reason}",
    "note.plan.unsupported": "not supported in this environment",
    "note.plan.probe_error": "availability probe raised an error ({err})",
    "note.plan.conflict": "“{drop}” conflicts with “{keep}” ({why}); “{keep}” was kept",
    "note.plan.dry_run": "Dry-run mode: preview and backup only, no changes are made",
    "err.servers_type": "servers must be a list, got {type}",
    "err.servers_empty": "servers cannot be an empty list: at least one DNS server address is "
                         "required",
    "err.missing_param": "Action {id} is missing the required parameters {list}; pass them as "
                         "('{id}', {{...}})",
    "err.invalid_param": "Action {id} has invalid parameters: {err}",
    "err.action_ids_type": "action_ids must be a list, not a single string; "
                           "write ['dns.flush_cache'] for one action",
    "err.action_id_type": "Action ids must be strings, got {value}",
    "err.action_params_type": "Parameters for action {id} must be a dict, got {type}",
    "err.action_ref": "Unrecognized action description: {value}; expected 'action_id' or "
                      "('action_id', {{...}})",
    "preview.unreadable": "Cannot read the current state",
    "preview.unavailable": "This item cannot run",
    "note.preview_failed": "Preview failed: {err}",
    "note.session_plan": "This plan contains {n} action(s): {list}",
    "note.session_empty": "no actions",
    "kind.auto_backup": "Automatic pre-repair backup",
    "err.backup_failed": "Backup for action “{id}” failed; nothing was modified because of it: "
                         "{err}",
    "hint.aborted": "No action was applied and the system is unchanged, so no rollback is needed. "
                    "Backup session {session} was kept (partial snapshots only); investigate the "
                    "failure and retry.",
    "hint.dry_run": "Dry-run mode: no changes were made. Backup session {session} was created at "
                    "{path} (useful to confirm the backup path works; no rollback needed)",
    "hint.no_actions": "There were no actions to run and nothing was modified; backup session "
                       "{session} is an audit record only (no items)",
    "hint.partial": "{n} action(s) did not complete or failed verification this round. Rolling back "
                    "backup session {session} is recommended to restore the original state. Backup "
                    "path: {path}",
    "hint.all_done": "All actions completed and passed verification. To undo them, roll back backup "
                     "session {session} (path: {path})",
    "err.session_empty": "This session has no backup items (it may only contain stateless actions), "
                         "so there is nothing to restore",
    "kind.manual_backup": "Manual backup",
    "note.manual_backup": "System state snapshot created by the user",
    "label.mtu_snapshot": "MTU of {adapter} (manual backup record)",
    "note.manual_partial": "Manual backup (some items failed, {n} captured):\n{list}",
    "note.manual_ok": "Manual backup succeeded with {n} state snapshot(s)",

    # ------------------------------------------------------------------ #
    # Report rendering
    # ------------------------------------------------------------------ #
    "report.html.title": "LanPulse Network Checkup Report · {host}",
    "report.html.heading": "Network checkup report",
    "report.html.host": "Host name",
    "report.html.os": "Operating system",
    "report.html.time": "Checked at",
    "report.html.elevated": "Administrator",
    "report.html.duration": "Duration",
    "report.html.id": "Report ID",
    "report.html.status": "Overall status · {label}",
    "report.html.overview": "Result overview",
    "report.html.details": "Detailed results ({n} checks)",
    "report.html.empty": "There are no results in this report.",
    "report.html.footnote_privacy": "This report was generated locally and no data was uploaded. "
                                    "It contains no external links, scripts or images, so it opens "
                                    "fine offline.",
    "report.html.footnote_snapshot": "The report is a snapshot taken when it was exported; network "
                                     "configuration changes over time, so a new checkup may reach "
                                     "different conclusions.",
    "report.backups_in_app": "To review or restore local backups, open “{page}” in LanPulse.",
    "report.html.backup_dir": "Configuration backup folder: {path} "
                              "(pre-repair originals are stored here per session and can be "
                              "inspected or restored manually)",
    "report.html.no_backup": "No backup has been produced yet — the folder is only created before a "
                             "repair runs.",
    "report.html.footer": "LanPulse · Report {id} · Generated at {time}",
    "report.html.escaped_error": "This check failed, so its conclusion is unavailable:\n{err}",
    "report.metric.header_name": "Metric",
    "report.metric.header_value": "Value",
    "report.metric.header_note": "Notes",
    "report.advice.label": "Recommended actions",
    "report.evidence.summary": "Raw evidence ({n} characters)",
    "report.evidence.unserializable": "[Evidence could not be serialized to JSON: {err}]",
    "report.elevated_yes": "Yes (administrator)",
    "report.elevated_no": "No (standard user)",
    "report.text.title": " LanPulse Network Checkup Report",
    "report.text.host": " Host name    : {value}",
    "report.text.os": " OS           : {value}",
    "report.text.time": " Checked at   : {value}",
    "report.text.elevated": " Administrator: {value}",
    "report.text.duration": " Duration     : {value}",
    "report.text.id": " Report ID    : {value}",
    "report.text.score": " Health score : {score} / 100      Overall status: {label}",
    "report.text.counts": " Result counts: healthy {ok} | notice {info} | warning {warn} | "
                          "critical {crit} | skipped {skip}",
    "report.text.item": "[{idx}] {sev} | {title} ({category} / {id})",
    "report.text.summary": "  Summary: {text}",
    "report.text.error_head": "  ! This check failed, so its conclusion is unavailable:",
    "report.text.detail_head": "  Details:",
    "report.text.advice_head": "  Recommendations:",
    "report.text.notes_head": " Notes:",
    "report.text.note_privacy": "   This report was generated locally and no data was uploaded.",
    "report.text.note_snapshot": "   The report is a snapshot from export time; a new checkup may "
                                 "reach different conclusions.",
    "report.text.backup_dir": "   Configuration backup folder: {path}",
    "report.text.generated_at": "   Generated at {value}",
    "report.text.truncated": "\n… (truncated; see the JSON / HTML report for the full content)",
    "report.text.seconds": "{n:.1f} s",
    "report.text.minutes": "{n} min {sec} s",
    "report.plan.empty": "There is nothing to change.\n\nNo item on this system needs automatic "
                         "repair, so nothing will be modified.",
    "report.plan.head": "{n} change(s) will be applied:",
    "report.plan.item": "{idx}. {target}",
    "report.plan.before": "Before",
    "report.plan.after": "After",
    "report.plan.note": "Note",
    "report.plan.footnote": "The current configuration is backed up first; restore it with one "
                            "click from the Backups & Rollback page.",
    "report.plan.footnote2": "If a change is not what you expect, cancel and review the raw "
                             "evidence of that check first.",
    "err.report_format": "Unsupported report format: {fmt} (choose html / json / text)",
    "report.file_prefix": "LanPulseReport",

    # ---- 界面骨架与环境提示 ----
    'env.admin_ok': 'Running as administrator',
    'env.admin_limited': 'Limited privileges\nsome repairs unavailable',
    'btn.elevate': 'Restart as administrator',
    'btn.selfcheck': 'Environment check',
    'dns.vendor.unknown': 'Custom / ISP',
    'settings.region.saved': 'Region setting saved',
    'settings.region.rerun_hint': 'Run a new checkup to apply this region.',
    'settings.cleaned': 'Cleaned {n} old backup session(s)',
    "status.checking": 'Checking: {name}',

    # ---- v1.1.0 新增：场景化诊断 / 根因分析 / 网页分层 / 劫持检测 / 缓冲膨胀 ----
    'check.web_timing.title': 'Web page load speed',
    'check.web_timing.category': 'Web',
    "check.web_timing.scope": "These are LanPulse's direct sample requests. They do not use app-level WinINET, WinHTTP or PAC proxy configuration; OS routing, VPN and network intermediaries can still affect them. Results are not another application's path or Internet-wide availability. Timing success is not HTTP success or page availability; the first parsed status token is not proof of a complete response.",
    "check.web_timing.tcp_family_observed": "Destination address family of this sample's successful TCP connect. TLS/HTTP may still fail; other address families were not separately verified. This does not establish browser, application or VPN path.",
    "check.web_timing.tcp_family_mapped": "IPv4-mapped IPv6 destination form from this sample's successful TCP connect; not proof of a native IPv6 path. TLS/HTTP may still fail; other address families were not separately verified.",
    "check.web_timing.tcp_family_unknown": "Could not confirm a destination address family from this sample's existing TCP connection evidence.",
    "check.web_timing.http_unknown": "No HTTP status token could be confirmed from this sample; this is not proof that no HTTP data was received.",
    "check.web_timing.http_1xx": "Informational status; the final response was not assessed.",
    "check.web_timing.http_2xx": "A 2xx status was reported; content and page availability were not assessed.",
    "check.web_timing.http_3xx": "A 3xx status was reported; redirects were not followed.",
    "check.web_timing.http_401": "Authentication was requested by the reported status; do not infer which credentials are required.",
    "check.web_timing.http_403": "Access was refused by the reported status; the cause and local connectivity are not established.",
    "check.web_timing.http_407": "Proxy authentication was requested by the reported status. This does not identify the intended proxy or another application's settings; check approved policy with IT.",
    "check.web_timing.http_416": "The sample's range request was rejected by the reported status; content and reachability beyond this response are unconfirmed.",
    "check.web_timing.http_4xx": "A request or access issue was reported; this does not establish a local network fault.",
    "check.web_timing.http_5xx": "An HTTP error status was reported. The respondent may be an intermediary, not necessarily the origin.",
    "check.web_timing.status_observations": "First parsed status tokens: {statuses}",
    "check.web_timing.location_unfollowed": "Location observed (not followed): {location}",
    "check.web_timing.cert_problem": "Certificate validation failed: {error}",
    "check.web_timing.cert_advice": "Check system date/time and the expected certificate chain or approved enterprise proxy with IT. Do not trust unknown certificates or disable certificate verification or security controls.",
    "check.web_timing.no_sample": "No sample met this check's timing-completion criterion",
    "check.web_timing.no_sample_advice": "Review each observed stage and the expected network, DNS, proxy and VPN settings. This sample does not locate the failure to a physical link or application layer.",
    "check.web_timing.ttfb_problem": "Slow first-byte response ({ms}ms)",
    "check.web_timing.ttfb_advice": "First-byte delay can reflect the server, path or intermediary. Compare with the affected application's expected path; this sample does not rule out a local problem.",
    "check.web_timing.dns_problem": "Slow DNS resolution ({ms}ms)",
    "check.web_timing.dns_advice": "Review the expected DNS, proxy and VPN configuration. A slow sample alone is insufficient reason to change to public DNS.",
    "check.web_timing.tcp_problem": "Slow TCP connection ({ms}ms)",
    "check.web_timing.tcp_advice": "Compare the measured stage with the expected route and managed security settings; the sample does not identify packet loss or security software as the cause.",
    "check.web_timing.tls_problem": "Slow TLS handshake ({ms}ms)",
    "check.web_timing.tls_advice": "Review the expected TLS trust path and approved proxy/security configuration with IT on managed networks. Keep protection and certificate checks enabled.",
    "check.web_timing.some_failed": "{n} samples did not meet the timing-completion criterion",
    "check.web_timing.sample_ok": "LanPulse sample timings: DNS {dns}, TCP {tcp}, first byte {ttfb}",
    "check.web_timing.sample_problems": "LanPulse sample: {problems}",
    'check.web_timing.summary_skipped': 'Network probing disabled',
    'check.connectivity.summary_skipped': 'Network probing disabled',
    'check.dns_resolve.summary_skipped': 'Network probing disabled',
    "check.mtu.summary_skipped": "Network probes disabled; only selected adapter configured MTU shown",
    'check.proxy.note.pac_probe_disabled': 'Network probing disabled; PAC was not verified',
    'check.proxy.note.pac_file_unverified': 'PAC file not verified; only explicit paths on fixed local drives are checked',
    'check.dns_hijack.title': 'DNS tampering check',
    'check.dns_hijack.category': 'Security',
    'check.dns_hijack.summary_skipped': 'Network probing disabled',
    'check.dns_hijack.summary_no_dns': 'No IPv4 DNS server available for comparison',
    'check.dns_hijack.summary_unknown': 'Insufficient DNS responses for comparison',
    'check.dns_hijack.summary_warn': '{n} domains returned only non-public addresses. Check your network policy.',
    'check.dns_hijack.summary_ok': 'Compared {n} domains. No evidence of abnormal DNS redirection.',
    'check.dns_hijack.unknown': 'Insufficient responses for comparison',
    'check.dns_hijack.consistent': 'At least one address matches the reference responses',
    'check.dns_hijack.different': 'Addresses differ. CDN routing can explain this.',
    'check.dns_hijack.suspicious': 'Only non-public addresses returned while both references returned public addresses',
    'check.dns_hijack.advice': 'Check internal routing, parental controls and local filters before changing DNS.',
    'check.bufferbloat.title': 'Lag under download load',
    'check.bufferbloat.category': 'Experience',
    'check.bufferbloat.summary_skipped': 'Network probing disabled',
    'check.bufferbloat.summary_unmeasurable': 'Latency unmeasurable',
    'check.bufferbloat.summary_no_load': 'Could not create download load',
    "metric.web_tcp_address_family": "TCP-connected destination address family",
    "metric.web_http_observed": "First parsed HTTP status",
    'metric.web_target': 'Test site',
    'metric.web_dns': 'DNS lookup',
    'metric.web_tcp': 'TCP connect',
    'metric.web_tls': 'TLS handshake',
    'metric.web_ttfb': 'First byte',
    'metric.web_cert': 'Cert validity',
    'metric.hijack_query': 'Resolution compare',
    'metric.bufferbloat_idle': 'Idle latency',
    'metric.bufferbloat_loaded': 'Loaded latency',
    'metric.bufferbloat_delta': 'Latency increase',
    'metric.bufferbloat_grade': 'Grade',
    'metric.grade_good': 'Good',
    'metric.grade_fair': 'Fair',
    'metric.grade_poor': 'Slow',
    'metric.grade_unknown': 'N/A',
    'scenario.slow.name': 'Slow internet',
    'scenario.slow.desc': 'Pages load slowly, downloads crawl, videos buffer',
    "destination.hint": "Only one website fails? Check Windows name resolution for a full hostname. Windows may use its cache, HOSTS file or system resolver; browsers and proxies may use a different path. LanPulse does not save or upload this input; the system resolver may issue a DNS lookup. No connection to the website is attempted.",
    "destination.input": "Full hostname (ASCII / punycode, e.g. example.com)",
    "destination.button": "Check Windows name resolution",
    "destination.reading": "Waiting for Windows name resolution…",
    "destination.task_busy": "Wait for the current task to finish.",
    "destination.disabled": "Enable network probes in Settings to use this explicit check.",
    "destination.invalid": "Enter a full ASCII hostname (use punycode for international names), not a URL, port or IP address.",
    "destination.ipv4": "Windows returned IPv4 addresses only. This does not establish website reachability; compare the browser’s own error.",
    "destination.ipv6": "Windows returned IPv6 addresses only. This does not establish website reachability; compare the browser’s own error.",
    "destination.both": "Windows returned IPv4 and IPv6 addresses. This does not establish website reachability; compare the browser’s own error.",
    "destination.nonpublic": "Windows returned at least one local, non-global or special address. This can be intentional (HOSTS, VPN or internal DNS). No connection was attempted.",
    "destination.no_address": "Windows returned no usable address for this name. Check the spelling and compare the browser error. This alone does not establish a DNS server fault.",
    "destination.timeout": "Windows did not return within 2 seconds. The underlying lookup may still finish; this is not proof of DNS failure.",
    "destination.busy": "A previous Windows name lookup is still running. Try again later.",
    "destination.unavailable": "Windows name resolution could not be evaluated. No conclusion about DNS or the website can be drawn.",
    "destination.cancelled": "The lookup result was discarded.",
    "portal_hint.hint": "Connected to public Wi-Fi but the sign-in page does not appear? Explicitly read the aggregate Windows connectivity hint. LanPulse adds no network probe, opens no URL and changes no settings.",
    "portal_hint.start": "Read Windows connectivity hint",
    "portal_hint.stop": "Stop waiting",
    "portal_hint.running": "Reading Windows connectivity hint…",
    "portal_hint.stopping": "Discarding the result…",
    "portal_hint.task_busy": "Wait for the current task to finish.",
    "portal_hint.unknown": "Windows reports an unknown connectivity level; this does not determine whether sign-in is needed.",
    "portal_hint.none": "Windows reports no connectivity; this does not establish whether a portal is present.",
    "portal_hint.local": "Windows reports local access only. Network sign-in may still be required.",
    "portal_hint.internet": "Windows reports Internet access. This does not prove a particular website works or rule out a sign-in portal.",
    "portal_hint.constrained": "Windows reports constrained Internet access. Network sign-in may be required; this does not identify a portal.",
    "portal_hint.hidden": "Windows reports hidden connectivity that applications may not normally use; this does not establish whether a portal is present.",
    "portal_hint.unsupported": "This Windows version does not support this hint; sign-in requirements remain unknown.",
    "portal_hint.unavailable": "Could not read the Windows hint. No conclusion about a sign-in portal.",
    "portal_hint.timeout": "Windows did not return within 2 seconds. Its local read may still be running.",
    "portal_hint.busy": "A previous Windows connectivity read is still running. Try later.",
    "portal_hint.cancelled": "The result was discarded.",
    "portal_hint.caution": "This is an aggregate Windows-reported hint, not a reachability test or the status of a specific Wi-Fi network. Verify the official network with the venue; use Windows network sign-in if offered, or ask the operator/IT. Never enter credentials into an unverified page.",

    "adapter_counter.hint": "Games or video freeze while an adapter still appears connected? Start a comparison during the problem: two local Windows adapter error/discard counter reads, waiting about 5 seconds after the first read completes before starting the second. No test traffic, packet capture or saved adapter identifiers.",
    "adapter_counter.start": "Observe adapter error and discard counters",
    "adapter_counter.stop": "Stop observation",
    "adapter_counter.running": "Reading two local counter snapshots; try reproducing the problem now…",
    "adapter_counter.stopping": "Discarding the result; the bounded background read may finish both snapshots…",
    "adapter_counter.busy": "Another task is running. Try the observation again later.",
    "adapter_counter.unavailable": "Could not read or confirm both adapter statistics snapshots.",
    "adapter_counter.capped": "More than 256 adapter statistics rows were returned; no partial comparison was made.",
    "adapter_counter.ambiguous": "Statistics record identifiers were missing, invalid or ambiguous; pairing was not reliable.",
    "adapter_counter.coverage": "Rows: first {before}, second {after}; paired {matched}, second-only {added}, first-only {removed}; pairs with at least one decreasing counter {decreased}.",
    "adapter_counter.row": "{metric}: {increased} rows increased, {unchanged} returned the same value, {unknown} unconfirmed.",
    "adapter_counter.rx_discard": "Receive discards (without errors)",
    "adapter_counter.rx_error": "Receive errors",
    "adapter_counter.tx_discard": "Transmit discards (without errors)",
    "adapter_counter.tx_error": "Transmit errors",
    "adapter_counter.no_pairs": "No comparable statistics records were obtained.",
    "adapter_counter.caution": "Two returned snapshots, not continuous monitoring. Row counts are not packet-loss counts; an increase does not establish a faulty adapter or end-to-end loss. Counters may be unsupported or reset, and intervening changes may be missed; equal values do not rule out loss. A pair with any decreasing counter is treated as unconfirmed for all four counters.",
    "resume.hint": "Network unavailable or adapter missing after sleep? Capture a baseline before sleep, put the PC to sleep and wake it yourself, then capture the comparison. Each capture reads local interfaces/Windows state and present network device codes sequentially, with up to five seconds per read. No sleep action, connectivity probes or settings changes. Only two aggregate snapshots are kept in this app session.",
    "resume.capture_before": "Capture before sleep",
    "resume.capture_after": "Capture after wake",
    "resume.stop": "Stop and discard capture",
    "resume.clear": "Clear both snapshots",
    "resume.details": "View baseline / comparison details",
    "resume.result_name": "Before/after local state comparison",
    "resume.reading": "Reading local state…",
    "resume.stopping": "Discarding this capture; a bounded read already started may still finish.",
    "resume.cancelled": "This capture was cancelled.",
    "resume.failed": "No usable baseline captured. Capture again.",
    "resume.after_unavailable": "No usable comparison data was read. Keep the baseline and retry.",
    "resume.busy": "Wait for the current task before capturing local state.",
    "resume.baseline_ready": "Baseline captured. Sleep and wake the PC yourself, then explicitly capture the comparison.",
    "resume.compared": "Manually captured before/after results:",
    "resume.unavailable": "Unavailable",
    "resume.excluded": "Not comparable",
    "resume.same": "Returned values equal",
    "resume.changed": "Returned values differ",
    "resume.interface_counts": "Up {up} / not up {down} / unknown {unknown}",
    "resume.baseline_row": "{label}: baseline {before}",
    "resume.comparison_row": "{label}: baseline {before} → comparison {after} ({state})",
    "resume.profile_label": "Windows-reported connectivity",
    "resume.devices_label": "Present network device codes",
    "resume.device_counts": "Total {total}; 0:{c0}, 10:{c10}, 22:{c22}, 28:{c28}, 43:{c43}, other:{other}, unknown:{unknown}",
    "resume.caution": "Only manually captured aggregate results are compared. This does not confirm that sleep occurred, device identity or the same network. Fields are not read simultaneously; virtual interfaces and devices may count, and changes can be from replacement or other activity. Equal values do not establish a healthy network; different values do not establish a sleep-related cause. Windows-reported connectivity is not measured reachability. Use existing WLAN/DHCP event summaries and device codes as needed; no repair is started. Recapturing the baseline clears the old comparison; exiting the app or clearing discards both snapshots.",
    "observation.hint": "Frequent dropouts? Observe local Windows interface counts and Windows-reported connectivity, plus preferred Wi-Fi signal bars, while the problem occurs (up to about one minute). No new connectivity probes, settings changes or saved history.",
    "observation.start": "Start local observation",
    "observation.stop": "Stop observation",
    "observation.running": "Observing local status… (up to about one minute)",
    "observation.stopping": "Stopping after the current local read…",
    "observation.busy": "Wait for the current task to finish before observing connections.",
    "observation.finished": "Observation finished.",
    "observation.stopped": "Observation stopped. Completed samples are shown below.",
    "observation.failed": "Observation could not be completed.",
    "observation.coverage": "Samples collected: {n}/{total} · interface counts available: {interfaces}/{n} · Windows profile state available: {profiles}/{n}",
    "observation.interfaces_insufficient": "Fewer than two interface count samples are available for comparison.",
    "observation.interfaces_changed": "Observed interface count changes: {groups}.",
    "observation.interfaces_unchanged": "No change observed in available interface count samples.",
    "observation.profiles_insufficient": "Fewer than two Windows profile states are available for comparison.",
    "observation.profiles_changed": "A change in Windows-reported connectivity was observed.",
    "observation.profiles_unchanged": "No change observed in available Windows-reported connectivity samples.",
    "observation.sample": "~{seconds}s after start · Windows profile: {profile}",
    "observation.group": "{group}: Up {up}, not currently Up {not_up}, unknown {unknown}",
    "observation.ethernet": "Ethernet-type interfaces",
    "observation.wifi": "Wi-Fi-type interfaces",
    "observation.tunnel": "Tunnel-type interfaces",
    "observation.other": "Other interfaces",
    "observation.interfaces_unavailable": "Interface counts unavailable.",
    "observation.profile.internet": "Internet reported",
    "observation.profile.not_reported": "Internet not reported",
    "observation.profile.unknown": "Unavailable",
    "observation.wifi.unknown": "Preferred Wi-Fi signal bars: unconfirmed.",
    "observation.wifi.no_profile": "Preferred Wi-Fi signal bars: Windows returned no preferred connection.",
    "observation.wifi.not_wlan": "Preferred Wi-Fi signal bars: the returned preferred connection is not Wi-Fi.",
    "observation.wifi.no_bars": "Preferred Wi-Fi signal bars: preferred connection is Wi-Fi, but no bar count was returned.",
    "observation.wifi.bars": "Preferred Wi-Fi signal bars: {bars}/5.",
    "observation.wifi.caution": "Signal bars are the Windows-reported count for the preferred Wi-Fi connection at each read. The preferred connection may change; samples are not confirmed to be from the same adapter or access point. These reads are not simultaneous with or linked to interface counts or connectivity state. They do not describe every Wi-Fi adapter, signal-strength percentage, the cause of a dropout, or Internet reachability. Interface, connectivity state and signal reads share one five-second PowerShell process timeout; a timeout may make the entire sample unavailable.",
    "observation.caution": "Samples are from the last observation; start again to refresh. Windows-reported state is not measured Internet reachability. The interface groups may include virtual interfaces; a tunnel is not necessarily a VPN. Profiles are not linked to the interface groups. Changes may be intentional, and changes between samples or interface replacements may be missed. No observed change does not prove stability.",
    "lan_route.hint": "Internet works but a known NAS, printer or other private IPv4 device is unavailable? Read Windows’ selected route for one private IPv4 address. Does not initiate a target connection.",
    "lan_route.input": "Private IPv4 address (e.g. 192.168.1.10)",
    "lan_route.button": "Check Windows route selection",
    "lan_route.cancel": "Cancel route check",
    "lan_route.running": "Reading local route selection…",
    "lan_route.stopping": "Cancel requested; waiting for the local read to finish…",
    "lan_route.busy": "Wait for the current task to finish before checking a route.",
    "lan_route.invalid": "Enter one canonical private IPv4 address in 10/8, 172.16/12 or 192.168/16, not a hostname, URL, port or subnet.",
    "lan_route.unavailable": "Windows route selection could not be evaluated. This does not establish that a route is absent.",
    "lan_route.interface": "Windows reported interface index: {index}. Interface indices may change.",
    "lan_route.prefix": "Selected destination prefix length: /{n} ({scope})",
    "lan_route.default": "default route",
    "lan_route.specific": "specific route",
    "lan_route.on_link": "Reported next hop is the on-link indicator (zero next hop); this does not establish that the physical device is directly reachable.",
    "lan_route.via_next_hop": "Windows reports a nonzero next hop for this route; its reachability has not been tested.",
    "lan_route.caution": "This reads a snapshot of local Windows route selection only. LanPulse does not initiate ping, TCP or DNS tests, change routes, or store this input or result in its reports or logs. Windows command auditing may record the input. A private address may be routed through a VPN or managed network. This does not prove device, service or gateway reachability, authorization or the actual future traffic path. If the route differs from what you expect, inspect Windows network connections or contact the network administrator. Check again to refresh.",
    "msg.hosts_rollback.unsafe_path": "The HOSTS or backup path is not a verifiable regular file path; stopping.",
    "msg.hosts_rollback.readback_failed": "HOSTS rollback state could not be confirmed or bytes differ; preserving the backup and not automatically writing again.",
    "msg.hosts_rollback.created_verified": "Removed the HOSTS file created by this session and checked the original path is absent and archive contents match.",
    "msg.hosts_rollback.bytes_verified": "Backup SHA256 verified and post-rollback bytes matched exactly.",
    "msg.hosts_rollback.restored": "Restored and verified original HOSTS contents ({n} bytes).",
    "msg.dns_rollback.copy_unconfirmed": "Could not confirm the DNS manifest matches its referenced state copy. Preserve the originals; automatic restoration of this DNS item was stopped.",
    "msg.dns_rollback.copy_legacy": "This inline-only backup does not reference a state copy; using the manifest configuration only.",
    "msg.dns_rollback.copy_confirmed": "DNS manifest matches the referenced state copy; this is not tamper authentication.",
    "msg.dns_rollback.invalid_backup": "The DNS backup adapter identifier, mode or server list is invalid; refusing automatic rollback.",
    "msg.dns_rollback.verified": "Restored IPv4 DNS source and ordered static servers where applicable, and checked the intended registration mode. Reachability was not verified.",
    "msg.dns_config.registration_unconfirmed": "Cannot confirm a representable DNS registration setting for this adapter. No DNS setter was started.",
    "msg.dns_config.changed_since_backup": "The observed DNS configuration or registration setting differs from the backup. No DNS setter was started; review the current settings before retrying.",
    "msg.dns_config.registration_mismatch": "The DNS registration setting did not match readback. The configuration may have changed; keep the backup. Automatic rollback may refuse this DNS item; consult IT if restoration is blocked.",
    "msg.dns_rollback.registration_legacy": "This older backup did not capture DNS registration. The current confirmed setting was retained; its historical value was not restored.",
    "preview.dns_config.registration_preserved": "Backs up IPv4 DNS source and ordered servers plus the reported registration mode. Rechecks before applying; this is not a complete DNS configuration backup.",
    "msg.dns_config.target_unconfirmed": "Could not confirm the same adapter identifiers as the backup; this step was stopped. If a command already ran, configuration may have changed; keep the backup and run a new checkup.",
    "msg.dns_config.verify_unconfirmed": "Could not strictly confirm the adapter, IPv4 DNS source, ordered addresses and registration mode. Command success is not confirmation; configuration may have changed. Keep the backup; DNS rollback may refuse this item if registration differs or cannot be confirmed. Consult IT if blocked.",
    "msg.dns_config.auto_confirmed": "Readback confirms automatic IPv4 DNS source and the intended reported registration mode; this does not establish an assigned server, name resolution or Internet reachability.",
    "msg.dns_config.auto_empty": "Readback confirms automatic IPv4 DNS source and registration mode, but no servers were read. DNS and Internet reachability were not verified.",
    "msg.dns_config.static_confirmed": "Readback confirms static IPv4 DNS source, exact server order and intended reported registration mode; name resolution and Internet reachability were not verified.",
    "msg.dns_config.mismatch": "Readback of IPv4 DNS mode or server order does not match the target. Configuration may have changed; keep the backup. DNS rollback may refuse this item if registration differs or cannot be confirmed; consult IT if blocked.",
    "msg.dns_config.command_static": "Static IPv4 DNS configuration command completed; see the verification result.",
    "msg.dns_config.command_auto": "Automatic IPv4 DNS configuration command completed; see the verification result.",
    "metric.ipv4_address_state": "First IPv4 address state on selected adapter",
    "check.ip.state.invalid": "Invalid",
    "check.ip.state.tentative": "Tentative",
    "check.ip.state.duplicate": "Duplicate",
    "check.ip.state.deprecated": "Deprecated",
    "check.ip.state.preferred": "Preferred",
    "check.ip.state.unknown": "Unverified",
    "check.ip.state_note": "Windows-reported state of the first IPv4 address on the selected adapter only, not the actual source address, route or reachability.",
    "check.ip.summary_address_state": "An IPv4 address was observed, but Windows reports a non-Preferred state; its format alone does not establish healthy configuration.",
    "scenario.jump_hint": "Jump to a check (no test runs)",
    "scenario.jump_proxy": "Browser works, apps fail",
    "scenario.jump_lan": "Known local IP fails",
    "scenario.jump_dns": "DNS fails after VPN",
    "scenario.jump_proxy_description": "Navigate to the local proxy environment variable check without running it.",
    "scenario.jump_lan_description": "Navigate to the known private IPv4 route metadata check, not a connection test. No check runs.",
    "scenario.jump_dns_description": "Navigate to the local Windows effective DNS name-resolution policy check without running it.",
    "dns_suffix.hint": "Short host names fail but fully qualified names work? Inspect reported global DNS suffix settings without resolving any names.",
    "dns_suffix.button": "Check global DNS suffix settings",
    "dns_suffix.reading": "Reading local global DNS suffix settings…",
    "dns_suffix.busy": "Wait for the current task to finish before reading DNS suffix settings.",
    "dns_suffix.on": "On",
    "dns_suffix.off": "Off",
    "dns_suffix.unknown": "Unconfirmed",
    "dns_suffix.flags": "Reported Windows fields: UseSuffixSearchList {use}; AppendPrimarySuffixes {append}.",
    "dns_suffix.count": "Returned suffix-list entries: {count} (not unique names).",
    "dns_suffix.capped": "More than 256 suffix-list entries returned; no partial count shown.",
    "dns_suffix.list_unknown": "Suffix-list count could not be confirmed.",
    "dns_suffix.unavailable": "Global DNS suffix settings could not be read or confirmed.",
    "dns_suffix.caution": "These are reported global settings, not proof of the suffix search path or order used by an application. UseSuffixSearchList is not an independent indication of actual use. An empty list or disabled flag may be intentional. Connection-specific suffixes, NRPT rules and application/VPN resolver behavior are not examined by this check. No suffix values are shown or saved, no DNS query or policy/settings change is made. Read again to refresh.",
    "dns_suffix.next": "If your organization provides an approved fully qualified name, use it as directed by its application guidance or ask IT to review suffix settings. Do not infer that a suffix should be added from these counts.",
    "dns_policy.hint": "Some names fail although the network works, especially after using a VPN? Check Windows' effective name-resolution policy (NRPT). This reads local settings only and does not resolve names.",
    "dns_policy.button": "Check name-resolution policy",
    "dns_policy.reading": "Reading effective name-resolution policy counts…",
    "dns_policy.busy": "Wait for the current task to finish before reading the policy.",
    "dns_policy.counts": "Returned policy rows: {total}; exact all-name '.' entries: {dot}; other namespace text: {other}; unconfirmed: {unknown}.",
    "dns_policy.partial": "Some returned rows could not be classified; these counts cannot establish the absence of an all-name policy.",
    "dns_policy.empty": "The command returned no policy rows at this moment.",
    "dns_policy.capped": "More than 256 policy rows returned; no partial counts shown.",
    "dns_policy.unavailable": "Effective policy could not be read or confirmed.",
    "dns_policy.caution": "Policy presence, including an all-name entry, can be intentional and may persist after VPN disconnect. These are returned rows, not unique rules. This does not establish which policy an application used, whether a VPN left a rule behind, or why a name failed. No names or server addresses are shown or saved. No policy changes or DNS queries are made. Read again to refresh.",
    "dns_policy.next": "If work or school names fail, use the approved VPN's troubleshooting guidance or ask IT to review the effective policy. Do not infer that a policy should be removed from these counts.",
    "ip_states.hint": "IP address conflict, DHCP/APIPA or only one address family works? Check Windows' reported address states.",
    "ip_states.button": "Check IP address states",
    "ip_states.reading": "Reading local IP address state counts…",
    "ip_states.busy": "Wait for the current task to finish before reading address states.",
    "ip_states.unavailable": "Could not evaluate address states. No conclusion can be drawn about missing addresses or conflicts.",
    "ip_states.capped": "More than 256 address records returned; no partial counts shown.",
    "ip_states.family": "{family}: {total} records; Invalid {invalid}; Tentative {tentative}; Duplicate {duplicate}; Deprecated {deprecated}; Preferred {preferred}; Unknown {unknown}.",
    "ip_states.indices": "{family} Duplicate records appear on reported interface indices: {indices} ({n} distinct indices).",
    "ip_states.omitted": "{n} additional interface indices not shown.",
    "ip_states.duplicate_help": "Windows reports Duplicate state for some records and does not use those addresses. Check the indicated interface's expected DHCP/static settings and ask the router/network administrator to verify address assignments and conflict logs. This does not identify a second device or prove the cause. LanPulse does not disable duplicate-address detection or automatically repair.",
    "ip_states.empty": "No matching records returned in this read.",
    "ip_states.meanings": "Invalid: not usable. Tentative: uniqueness is being checked, not necessarily a fault. Deprecated: no new connections, existing connections may continue. Preferred: valid and available for use, not proof of reachability.",
    "ip_states.caution": "Only returned ActiveStore unicast records in the default Windows network compartment are counted, including possible virtual/loopback interfaces; counts are not unique devices. Zero or Preferred does not prove there is no conflict or that Internet works; a rejected DHCP address may already be absent. No IP/MAC/interface names displayed, no new probe or change, no saved/exported result. Read again to refresh.",
    "proxy_env.hint": "Browser works but a command-line tool or another app does not? Check whether common proxy environment variables are present in LanPulse's process environment and saved user/system settings.",
    "proxy_env.button": "Check proxy variable sources",
    "proxy_env.reading": "Reading local proxy variable states…",
    "proxy_env.busy": "Wait for the current task to finish before reading proxy variable sources.",
    "proxy_env.row": "{name}: LanPulse process — {process}; User — {user}; System — {system}",
    "proxy_env.state.unset": "Not set",
    "proxy_env.state.empty": "Empty",
    "proxy_env.state.configured": "Nonempty",
    "proxy_env.state.unavailable": "Unavailable",
    "proxy_env.caution": "Only these four names are queried. Process means LanPulse's Python process environment, not another app or shell; User means this running account's saved settings, which may differ from the desktop user. System means saved machine settings. Saved values may differ from an already running process. Nonempty does not mean valid or in use; unset does not exclude application-specific proxy configuration. Unavailable can mean unsupported, timed out, a read still in progress or unreadable. Read again to refresh. No values displayed, network probes, changes, saved or exported results. If an app still fails, inspect its own settings or ask the provider/IT; do not delete variables merely because present.",
    "net_device_codes.hint": "Wi-Fi missing even when WLAN AutoConfig is running? Check reported Device Manager codes for currently present network-adapter-class devices.",
    "net_device_codes.button": "Check network device problem codes",
    "net_device_codes.reading": "Reading local Device Manager code counts…",
    "net_device_codes.busy": "Wait for the current task to finish before reading device codes.",
    "net_device_codes.unavailable": "Present network-adapter-class device codes could not be evaluated. This does not mean no devices or problems exist.",
    "net_device_codes.total": "Present Net setup-class records returned: {n}.",
    "net_device_codes.codes": "Code 0 (no reported Config Manager problem) {c0}; Code 10 (failed start) {c10}; Code 22 (disabled) {c22}; Code 28 (driver not installed) {c28}; Code 43 (device reported failure) {c43}; other nonzero code {other}; code unavailable {unknown}.",
    "net_device_codes.start_failure_help": "Some records report a start or device-reported failure. In Device Manager, inspect the expected adapter's Properties > General > Device status, then consult the device maker or IT. These counts do not establish whether hardware or software is the cause.",
    "net_device_codes.disabled_help": "Code 22 can be intentional. Check whether the expected device is disabled; on a managed PC consult IT before changing it.",
    "net_device_codes.driver_help": "Code 28 indicates drivers were not installed for the reported record. Inspect the device and use its official manufacturer/IT support; LanPulse does not install drivers.",
    "net_device_codes.other_help": "Some codes are nonzero but not interpreted here, or could not be read. Inspect the expected device's status in Device Manager.",
    "net_device_codes.empty_help": "No matching present Net-class records were returned in the last read. Check Network adapters and Other devices in Device Manager.",
    "net_device_codes.caution": "Counts cover all returned present Net setup-class records, including wired, wireless and virtual network devices; they are not Wi-Fi-only and do not identify an individual device. Network-function Bluetooth adapters may be included. Devices lacking drivers may appear under Other devices and be omitted. Code 0 or no matching row does not prove Wi-Fi works or hardware is absent. No network probe, driver install, device enable/disable, service or settings change, or saved/exported result. Read again to refresh.",
    "smb_policy.hint": "A NAS or shared folder is visible but access is denied or the network path is not found? Explicitly read the local SMB client's signing requirement and insecure guest logon configuration. No share connection or settings change.",
    "smb_policy.read": "Read SMB client configuration",
    "smb_policy.stop": "Stop and discard result",
    "smb_policy.clear": "Clear this result",
    "smb_policy.details": "View SMB configuration details",
    "smb_policy.reading": "Reading local SMB client configuration…",
    "smb_policy.stopping": "Discarding the result; a bounded read already started may still finish.",
    "smb_policy.cancelled": "This read was cancelled.",
    "smb_policy.result": "Both local settings were read. View details.",
    "smb_policy.partial": "Only some settings were confirmed. View details.",
    "smb_policy.unavailable": "Neither setting could be confirmed (possibly unsupported, permissions or timeout). View details.",
    "smb_policy.busy": "Wait for the current task before reading SMB configuration.",
    "smb_policy.signing_row": "Local SMB client requires signing: {state}.",
    "smb_policy.guest_row": "Local SMB client allows insecure guest logons: {state}.",
    "smb_policy.unknown": "Unconfirmed",
    "smb_policy.required": "Required",
    "smb_policy.not_required": "Not required",
    "smb_policy.allowed": "Allowed",
    "smb_policy.not_allowed": "Not allowed",
    "smb_policy.signing_help": "Requiring signing is a security protection, not a fault. If the target NAS or share lacks signing support, have its administrator check firmware and server-side signing support, and use a trusted authenticated account.",
    "smb_policy.not_required_help": "The client not requiring signing does not establish that a real connection is unsigned; the server may require signing.",
    "smb_policy.guest_blocked_help": "Disallowing insecure guests is a security protection. Guest-only shares may be incompatible; ask the share administrator to configure a trusted authenticated account and its permissions.",
    "smb_policy.guest_allowed_help": "Allowing insecure guests does not establish that a share can be accessed; guest logons may still conflict with signing or encryption requirements, and are insecure.",
    "smb_policy.caution": "These are only two local SMB client settings from the last read. They do not establish actual server policy, protocol negotiation, permissions, authentication, encryption, reachability, or the cause of failed access. On managed networks consult IT. Do not disable signing, enable insecure guest logons, or disable the firewall to troubleshoot. No share addresses, accounts or connection sessions are read, no target is contacted, and nothing is changed.",
    "network_profiles.hint": "Cannot find a NAS, printer or shared folder? Read the network categories Windows reports for local interfaces. No device discovery, connection attempt or setting change is made.",
    "network_profiles.advice": "Interface index is a local Windows identifier, not the network name. Check the intended connection in Windows Settings > Network & internet. Public is appropriate on untrusted networks; do not switch it merely to make devices visible. On a trusted home network, consult Advanced sharing settings and the device owner. Private does not prove discovery, permissions or open ports. For work/school networks, ask IT. Do not disable the firewall or weaken password protection. Results refer to the last local read; refresh if the connection changes.",
    "network_profiles.start": "Read network profiles",
    "network_profiles.stop": "Stop waiting",
    "network_profiles.clear": "Clear result",
    "network_profiles.busy": "Another task is running; try again when it finishes.",
    "network_profiles.reading": "Reading local Windows profile information…",
    "network_profiles.stopping": "Waiting for the local read to finish; its result will be discarded.",
    "network_profiles.cancelled": "Read cancelled; no result retained.",
    "network_profiles.status.ok": "Windows profile observations (showing {n} rows). An interface may appear more than once; this is not a reachability or sharing test.",
    "network_profiles.status.partial": "Partial Windows profile observations (showing {n} rows). Unverified rows are not evidence of a fault; an interface may appear more than once.",
    "network_profiles.status.empty": "Windows returned no connection profile rows. This does not establish that there is no network connection.",
    "network_profiles.status.unavailable": "Windows profile information could not be verified. Check the intended connection manually.",
    "network_profiles.status.unsupported": "Reading Windows profiles is not supported in this environment.",
    "network_profiles.row": "Interface index {index}: {category}",
    "network_profiles.category.public": "Public",
    "network_profiles.category.private": "Private",
    "network_profiles.category.domain": "Domain authenticated",
    "network_profiles.category.unknown": "Category unknown",
    "network_profiles.invalid_rows": "{n} returned rows had no verifiable interface index and are not shown.",
    "network_profiles.omitted_rows": "{n} additional rows with verified interface index are not shown.",
    "network_profiles.unknown_rows": "{n} returned rows with verified interface index had an unknown category (including any not shown).",
    "network_profiles.public_help": "Public is reported for at least one displayed row. If that is the intended connection, first verify the network is trusted; on public or managed networks leave protections intact.",
    "network_profiles.private_help": "Private is reported for at least one displayed row. This alone cannot establish sharing access; check the intended device, owner and permissions.",
    "network_profiles.domain_help": "A domain-authenticated profile is reported for at least one displayed row. Ask the organization’s IT administrator about the intended share or device.",
    "wifi_availability.hint": "Wi-Fi option missing or unavailable? Check Windows-reported local service and visible adapter state. No connectivity probe or settings change.",
    "wifi_availability.button": "Check why Wi-Fi may be unavailable",
    "wifi_availability.reading": "Reading local Wi-Fi subsystem status…",
    "wifi_availability.busy": "Wait for the current task to finish before checking Wi-Fi availability.",
    "wifi_availability.service_row": "WLAN AutoConfig (WlanSvc): {status}",
    "wifi_availability.service.Running": "Running",
    "wifi_availability.service.Stopped": "Stopped",
    "wifi_availability.service.Paused": "Paused",
    "wifi_availability.service.StartPending": "Starting",
    "wifi_availability.service.StopPending": "Stopping",
    "wifi_availability.service.PausePending": "Pausing",
    "wifi_availability.service.ContinuePending": "Continuing",
    "wifi_availability.service.unavailable": "Unavailable / not read",
    "wifi_availability.service_help": "If you expect to use Wi-Fi, open Windows Services (Win+R, services.msc) and inspect WLAN AutoConfig. On a managed PC, ask your IT administrator before changing service settings.",
    "wifi_availability.pending_help": "The service is changing state. Wait briefly, then read again.",
    "wifi_availability.required_unavailable": "Direct required-service status could not be read. If needed, review the Dependencies tab of WLAN AutoConfig in Services.",
    "wifi_availability.required_row": "Reported direct required-service records: running {running}, stopped {stopped}, paused {paused}, pending {pending}, unknown {unknown}.",
    "wifi_availability.required_help": "Some direct required-service records are stopped or paused. Review the Dependencies tab of WLAN AutoConfig in Services; these readings alone do not identify the cause.",
    "wifi_availability.adapters_unavailable": "Visible physical adapter states could not be read. Check Network adapters in Windows Device Manager if Wi-Fi is missing.",
    "wifi_availability.adapter_row": "Visible physical adapters returned: {total}; media type uncertain {medium_unknown}. WLAN-typed adapter administrative state: Up {up}, Down {down}, Testing {testing}, unknown {unknown}.",
    "wifi_availability.no_identified_help": "No visible physical adapter with a reported WLAN media type was identified. Check Device Manager (Network adapters), any hardware Wi-Fi switch, and official device support. Hidden or unidentified adapters may not be represented.",
    "wifi_availability.admin_down_help": "At least one WLAN-typed adapter reports administrative Down. Inspect the expected adapter in Device Manager or Network settings; on a managed PC ask IT before changing it.",
    "wifi_availability.caution": "These are local observations from the last read. No Wi-Fi scan, Internet reachability test, service start or settings change is performed. A stopped service may be intentional; direct dependency records are not a full dependency chain. Administrative Up is not evidence of a connection. No device found here is not proof of absent hardware. Read again to refresh.",
    "dhcp_history.hint": "Intermittent loss during IP lease renewal or after waking? Explicitly view counts of critical, error and warning records from the DHCP client Admin log in the past 24 hours. Local log reading only; no test traffic or settings changes.",
    "dhcp_history.button": "View recent DHCP client events",
    "dhcp_history.reading": "Reading the local DHCP client event summary…",
    "dhcp_history.busy": "Wait for the current task to finish before viewing DHCP client events.",
    "dhcp_history.total": "Matching records read and counted: {n}.",
    "dhcp_history.band_1h": "Within the last hour",
    "dhcp_history.band_6h": "1–6 hours ago",
    "dhcp_history.band_24h": "6–24 hours ago",
    "dhcp_history.row": "{band}: Event ID 1001 — {id1001} · ID 1002 — {id1002} · others — {other}",
    "dhcp_history.limited": "Only the first 200 matching records in reverse log order were counted; further records are excluded.",
    "dhcp_history.empty": "No matching records were read in this time range.",
    "dhcp_history.missing": "This DHCP client Admin log is not present on this device.",
    "dhcp_history.disabled": "This DHCP client Admin log is disabled; history was not read.",
    "dhcp_history.unavailable": "Could not read or confirm the DHCP client Admin log (access, timeout or format issue).",
    "dhcp_history.caution": "Time bands use the system clock at the last read; clock changes may affect them. Records can cover different adapters, including virtual ones. The Operational log and event message text are not read. Event IDs are record categories only and do not establish current lease state, renewal failure or the cause of a dropout. Logs may be incomplete; no records does not establish network health.",
    "wlan_history.hint": "Frequent dropouts? View Windows' recorded Wi-Fi connection events from the past 24 hours. Reads local logs only; no network access or settings changes.",
    "wlan_history.button": "View recent Wi-Fi connection records",
    "wlan_history.reading": "Reading the local Wi-Fi event summary…",
    "wlan_history.busy": "Wait for the current task to finish before reading Wi-Fi history.",
    "wlan_history.band_1h": "Last hour",
    "wlan_history.band_6h": "1–6 hours ago",
    "wlan_history.band_24h": "6–24 hours ago",
    "wlan_history.band_row": "{band}: successful connection records {connected} · failed connection records {failed} · disconnection records {disconnected}",
    "wlan_history.limited": "Only the latest 200 matching log records are counted; earlier records are excluded.",
    "wlan_history.empty": "No matching records were read in this time range.",
    "wlan_history.missing": "This Wi-Fi event log is not present on this device.",
    "wlan_history.disabled": "The Wi-Fi event log is disabled; history was not read.",
    "wlan_history.unavailable": "The Wi-Fi event log could not be read (access, timeout or format issue).",
    "wlan_history.caution": "Time bands are relative to the last read; click again to refresh. Disconnection records include intentional disconnects. Connection failures do not establish Internet failure. Logs may be incomplete; no recorded events does not prove stability.",
    'scenario.disconnect.name': 'Frequent disconnects',
    'scenario.disconnect.desc': 'Drops out now and then; a router restart fixes it',
    'scenario.web.name': "Websites won't open",
    'scenario.web.desc': 'Some or all sites fail, but chat apps still work',
    'scenario.gaming.name': 'Gaming / video lag',
    'scenario.gaming.desc': 'Bandwidth is fine but games lag and calls stutter',
    'scenario.security.name': 'Check for tampering',
    'scenario.security.desc': 'Sites look altered or redirect to ad pages',
    'scenario.windows_offline.name': 'Windows says offline',
    'scenario.windows_offline.desc': 'The network icon looks wrong or some apps report offline while websites work.',
    'scenario.full.name': 'Full checkup',
    'scenario.full.desc': 'Run all 14 checks (about 10-15 seconds)',
    "rootcause.dhcp_failed.title": "The adapter has an IPv4 link-local address",
    "rootcause.dhcp_failed.impact": "A 169.254 address only works on the local link. It does not establish reachability through other addresses or IPv6.",
    "rootcause.dhcp_failed.advice": "Check this adapter’s IPv4 configuration. If it is managed by an organization or VPN, review its requirements first.",
    'rootcause.hosts_hijack.title': 'Suspicious entries in the HOSTS file',
    'rootcause.hosts_hijack.impact': "HOSTS mappings may override normal name resolution; their intent and effect are not established by this snapshot.",
    'rootcause.hosts_hijack.advice': "Open the HOSTS page to reload and review the mappings before confirming unwanted entries. If unexpected, consider a security scan.",
    'rootcause.dns_hijack.title': 'Possible DNS filtering or redirection',
    'rootcause.dns_hijack.impact': 'Public domains resolve only to non-public addresses. This may be intentional network policy.',
    'rootcause.dns_hijack.advice': 'Check internal routing, parental controls and local filters before changing DNS.',
    "rootcause.proxy_residual.title": "Possible manual proxy configuration issue",
    "rootcause.proxy_residual.impact": "The configured local endpoint connection attempt failed, or the enabled manual proxy has no server setting. This may affect applications using that setting; the effective route is unknown.",
    "rootcause.proxy_residual.advice": "If you intentionally use a personal proxy/VPN app, reopen it and retry. For work/school, contact IT. Only if you know a personal manual proxy is abandoned, review Windows Settings > Network & internet > Proxy > Manual proxy setup. Leave automatic, PAC, VPN and managed settings unchanged.",
    'rootcause.gateway_poor.title': 'The link to the router is poor',
    'rootcause.gateway_poor.impact': 'Packet loss or high latency makes the whole connection unstable',
    'rootcause.gateway_poor.advice': 'On Wi-Fi try 5 GHz or move closer; on Ethernet check the cable and port',
    'rootcause.dns_slow.title': 'DNS lookups are slow',
    'rootcause.dns_slow.impact': 'Every new site waits on resolution first, which feels like a stall',
    'rootcause.dns_slow.advice': 'Check the network link and gateway first, then follow the suggestions below.',
    'rootcause.web_break.title': 'Web probe stage observation',
    'rootcause.web_break.impact': 'A LanPulse sample was slow or did not complete; this does not establish the cause or another application’s path.',
    'rootcause.web_break.advice': 'Review the measured stages and expected DNS, proxy and security settings; consult IT on managed networks.',
    "rootcause.mtu_mismatch.title": "MTU sample differs (cause not established)",
    "rootcause.mtu_mismatch.impact": "A path may include an intermediate link or tunnel; a difference does not establish a fault in the selected adapter.",
    "rootcause.mtu_mismatch.advice": "Do not change adapter MTU based only on a one-target sample.",
    'rootcause.bufferbloat.title': 'Latency rises sharply under download load',
    'rootcause.bufferbloat.impact': 'Bandwidth is fine but latency spikes, which gaming and video calls feel first',
    'rootcause.bufferbloat.advice': 'Enable SQM / QoS on the router, or limit large background transfers',
    'rootcause.firewall_off.title': 'Windows Firewall is turned off',
    'rootcause.firewall_off.impact': 'This is a security risk and does not cause the current connectivity problem',
    'rootcause.firewall_off.advice': 'Turn the firewall back on',

    # ---- 场景页 ----
    'scenario.intro': 'Pick whatever matches your situation; only the relevant checks will run',
    'scenario.checks_count': '{n} checks',
    'scenario.advanced_hint': 'View individual results from the most recent checkup in Diagnostics.',

    # ---- 根因分析展示 ----
    'nav.scenario': 'Scenarios',
    'dashboard.no_problems': 'No network problems found ✓',
    'dashboard.other_issues': 'Other issues ({n}, not covered above)',
    'dashboard.confidence': 'Confidence: {level}',
    'rootcause.confidence.high': 'High',
    'rootcause.confidence.medium': 'Medium',
    'rootcause.confidence.low': 'Low',

    # ---- UI 骨架文案（v1.1.0 补齐）----
    'dashboard.not_scanned': 'Not scanned yet',
    'dashboard.metrics_title': 'Current network state',
    'dashboard.metrics_desc': 'Taken from the most recent scan',
    'dashboard.problems_title': 'Findings',
    'dashboard.entries_title': 'Quick actions',
    'dashboard.scanning': 'Scanning…',
    'dashboard.no_problems': 'No network problems found ✓',
    'dashboard.footer': 'All checks and repairs run locally with zero upload. Every change is backed up first and can be rolled back at any time.',
    'dashboard.all_ok': 'All {n} checks passed',
    'dashboard.with_problems': '{n} checks, {m} issues found',
    'dashboard.coverage_unavailable': 'No checks could be assessed ({n} unavailable)',
    'dashboard.coverage_partial': '{n} assessed, {k} unavailable, {m} issues found',
    'dashboard.coverage_full': '{n} assessed; no warnings or critical issues',
    'dashboard.coverage_none_found': 'No issues requiring action in the assessed checks',
    'dashboard.coverage_unavailable_hint': 'There were no usable results. Run the checkup again to assess the network.',
    'dashboard.assessed_score': 'Based on assessed checks',
    'dashboard.status_coverage': 'Checkup ended | {n} assessed, {k} unavailable',
    'dashboard.status_no_score': 'Score unavailable',
    'dashboard.status_partial_score': 'Partial score {score}',
    'dashboard.status_score': 'Health score {score}',
    'dashboard.confidence': 'Confidence: {level}',
    'dashboard.other_issues': 'Other issues ({n}, not covered above)',
    'btn.one_click_fix': 'One-click fix',
    'btn.manual_backup': 'Create backup now',
    'btn.discard': 'Discard',
    'btn.restore_hosts': 'Restore default',
    'btn.execute_repair': 'Run repair',
    'diagnose.pick_one': 'Select a row on the left to see details',
    'diagnose.accessible.results': 'Diagnostic results',
    'diagnose.accessible.details': 'Selected diagnostic details',
    "diagnose.proxy_settings.open": "Open Windows proxy settings",
    "diagnose.proxy_settings.tip": "Only requests opening Settings; does not change configuration. On managed devices, ask IT before making changes.",
    "diagnose.proxy_settings.unavailable": "Could not request Windows proxy settings. Open Settings → Network & internet → Proxy manually. If unavailable or managed, contact your IT administrator.",
    'diagnose.metrics': 'Metrics',
    'diagnose.metric_indicator.expected': 'As expected',
    'diagnose.metric_indicator.attention': 'Needs attention',
    'diagnose.advice': 'Advice',
    "diagnose.evidence_truncated": "… (truncated)",
    'diagnose.evidence': 'Raw evidence',
    'backup.restore_btn': 'Restore to {ts}',
    'backup.rollback_hint': 'Rollback only restores the items recorded in this backup; later unrelated changes are untouched.',
    'dns.subtitle': 'DNS decides the route to every site you visit — the first thing to check when pages fail to open',
    "dns.historical_title": "DNS configuration at previous checkup",
    'dns.current_title': 'Current DNS configuration',
    "dns.current_desc": "Shows observed adapter settings; DNS resolution is not verified here",
    'dns.choose_plan': 'Choose a plan',
    'hosts.no_change': 'No changes to save.',
    'repair.subtitle': 'Preselected from the scan; adjust as you like — high-risk items start unchecked',
    'repair.plan_changed_title': 'Repair plan changed',
    'repair.plan_changed': 'Review the repair plan and confirm again.',
    'repair.empty_hint': 'Run a scan first and the suggested fixes will appear here.',
    'scenario.intro': 'Pick whatever matches your situation; only the relevant checks will run',
    'scenario.checks_count': '{n} checks',
    'scenario.advanced_hint': 'View individual results from the most recent checkup in Diagnostics.',
    'nav.scenario': 'Scenarios',

    # ---- UI 骨架补充 ----
    'backup.restore_default': 'Restore to this backup',
    "repair.nothing_to_fix": "No automatic repair is recommended for this scan. Review any findings and manual guidance.",

    # ---- 仪表盘细节 ----
    'dashboard.hostname': 'Host',
    'dashboard.privilege': 'Privileges',
    'dashboard.elevated_yes': 'Administrator',
    'dashboard.elevated_no': 'Standard user (some repairs unavailable)',
    'gauge.accessible_name': 'Network health gauge',
    'gauge.waiting': 'Waiting',
    'gauge.waiting_sample': 'Waiting for samples',
    'dashboard.entry_dns': 'DNS tuning',
    'dashboard.entry_dns_desc': 'Inspect current DNS, test speed, switch to public resolvers, or fall back to DHCP',
    'dashboard.entry_hosts': 'HOSTS manager',
    'dashboard.entry_hosts_desc': 'View and edit HOSTS with blocked and hijacked entries flagged',
    'dashboard.entry_backup': 'Backups & rollback',
    'dashboard.entry_backup_desc': 'Every snapshot taken before a change lives here; restore in one click',
    'dashboard.entry_report': 'Reports',
    'dashboard.entry_report_desc': 'Export HTML / JSON / TXT with the full evidence of this scan',
    'dashboard.severity_ok': 'Network looks healthy',
    'dashboard.severity_info': 'Mostly fine',
    'dashboard.severity_warn': 'Issues found',
    'dashboard.severity_critical': 'Needs attention',
    'dashboard.severity_skip': 'Limited by environment',

    # ---- 诊断页表头与状态 ----
    'diagnose.col_check': 'Check',
    'diagnose.col_state': 'State',
    'diagnose.col_result': 'Result',
    'diagnose.col_time': 'Time',

    'diagnose.meta': '{n} checks | {host} | {ts}',

    # ---- Update check ----
    # These strings have a specific job: explain why a tool that promises
    # "zero upload" still makes an outbound request. Be concrete — "only a
    # version file" — never vague, or every other promise looks doubtful.
    'update.consent.title': 'Check for updates',
    'update.consent.body': 'LanPulse can check for new versions from time to time. Turn this on?',
    'update.consent.detail': (
        'The check only requests a version file from the official site. '
        'Nothing about you is sent: no account, no device ID, no usage statistics. '
        'You can turn it off in Settings at any time.'
    ),
    'update.consent.yes': 'Enable',
    'update.consent.no': 'No thanks',
    'update.available': 'Version v{version} is available',
    'update.view': 'View',
    'update.open_failed': 'Couldn’t open the update page in your browser.',
    'update.dismiss': 'Dismiss update notice',
    'update.check_now': 'Check now',
    'update.checking': 'Checking…',
    'update.up_to_date': "You're up to date",
    'settings.update.title': 'Check for updates',
    'settings.update.desc': 'Requests only a version file from the official site; nothing is uploaded',
}

__all__ = ["CATALOG"]
