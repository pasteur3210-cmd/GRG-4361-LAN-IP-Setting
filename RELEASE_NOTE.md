# V1.0.7 — Network readiness and adapter conflict safeguards
- Base V1.0.6; field reports: empty IP discovery on Web Reset and Default Check; PC secondary adapter .15 caused false multi-IP detection.
- Shared restore discovery/login retry budget 30s, 2s interval, up to 5s per HTTP request. Immediate block on multiple IPs or non-transient login failure.
- Read-only adapter enumeration via psutil, block active reserved IPv4 addresses at batch load and production actions, recheck before writes. Same-subnet multi-adapter warning in diagnostics.
- Existing layout, button labels, timing, identity checks, payloads, Excel schema unchanged. New status messages and error dialogs only.
- 90 baseline + 33 new tests passed at 1080p. 121 passed, 2 high-DPI skips at 768p; both passed at 1080p. Native Windows and hardware pending.

# V1.0.6 — Initial connection retry hotfix
- Base: V1.0.5. Field record 2026-12-08 PB1 initial GET /admin/login.asp timed out after 5 seconds before any configuration write. Underlying ARP/link cause not established.
- Retry only transient RouterError transport failures during initial login/identity connection for LAN Setting. New session per attempt; 30s retry budget, 2s interval, up to 5s per HTTP request. Multi-request transport can overrun the retry budget; late successful initial connection is closed without writing.
- Windows targeted read-only ARP diagnostics on transient failures; no deletion, no privilege elevation. HTTP connection itself is the readiness check, not a separate physical link check.
- Authentication/CSRF/session semantic errors and identity mismatch still fail immediately. Configuration POST is never retried by the new loop; existing new-IP verification is retained.
- Existing status area displays connection progress. No layout/button changes. Restore modules, HTTP client, records and timing modules unchanged. Existing test_gui version expectation updated; test_observe_mismatch filters the new connection status events while retaining the identity assertion.
- Local regression: baseline 77 passed; new 13 passed; total 90 passed at 1920x1080, 88 passed and 2 high-DPI skips at 1366x768 (passed at 1080p). Compileall PASS. Windows CI, Ruff and hardware pending.

## Previous release history
# V1.0.5 — Windows timestamp compatibility hotfix
- Base V1.0.4. Windows CI reported test_record_method and test_milestone_excel failures in local_stamp for epoch seconds 100.
- Convert via aware UTC epoch arithmetic, then convert to system local timezone. If OS rejects the local date, retain UTC with explicit +00:00 offset. Missing timestamps remain blank. Existing workbook headers and UTC columns unchanged.
- Keep both original failing tests unchanged. Add 12 timestamp tests including simulated OSError, OverflowError, ValueError, and Excel append under OS conversion failure.
- No changes to LAN, identity, reset, timing, layout, batch logic or HTTP modules. main.py only version text changed; workflow only output name changed.
- Local results: 77 passed at 1920x1080 Xvfb; 75 passed and 2 high-DPI skips at 1366x768 (both pass at 1920x1080); 14 targeted tests pass with TZ=America/Los_Angeles. Compileall passes.
- Windows Python 3.11, Ruff and EXE remain pending GitHub CI; Linux simulated exception is not native Windows validation. Hardware acceptance remains pending.

## Previous release history
# V1.0.4 release note — engineering validation
- Base V1.0.3. 18 core Python files (LAN, restore, timing, device identity and router_oqc modules) byte-for-byte unchanged.
- Fixed factory login credentials supplied by user; no username/password fields. Keep repository and distribution private; embedded credentials are not encrypted. No password logging intended; exception/log text redacts the configured password.
- Compact main window: batch load at top, three distinct action buttons, no A/B notebook, separate Diagnostics menu and operation log window. Eight rows and all original columns retained. Batch result READY / IN PROGRESS / FAIL / PASS; PASS only when all selected rows have both Setting and Reset PASS. Power Cycle remains independent.
- Append-only Excel adds Batch Overall, Reset Method, Verification Method, confirmation wait and command duration, local milestone timestamps while retaining UTC and legacy columns. A read-only check does not imply a manual reset; Web method inferred from recorded Web reset intent, otherwise Unknown / external. Reset POST duration includes local intent persistence and request; confirmation wait measured separately.
- Local tests: Python 3.13.5, Linux Xvfb 1920x1080: 65 passed (54 baseline + 11 new). 1366x768: 63 passed, 2 high-DPI tests skipped there and passed at 1920x1080. Simulated Tk scaling 1.333 / 1.667 / 2.0 (approx. 100/125/150%); table geometry confirms eight rows and column extents fit. Not a Windows DPI or font rendering certification. Compileall PASS. Actual records(6).zip workbook copy: six historical rows unchanged after append; summary PASS.
- Pending: Ruff unavailable locally (installation failed), Python 3.11 Windows CI and EXE, Windows GUI at real DPI, physical V1.0.4 acceptance. Eight physical DUTs not tested; two simultaneous countdowns not yet confirmed on hardware. Keep 5-second cable release / 62-second estimated readiness; timers are not PASS. Do not deploy before acceptance.
