# GRG4361 LAN Setting V1.0.5 — Engineering validation

Base: V1.0.3. Factory capacity 1–8 (default 8). This release separates Web Reset submission from independent Default Check so up to eight DUTs can reboot concurrently while only one DUT is physically connected to the PC. No new device access path or LAN setting payload is introduced.

## Build
Extract Clean GitHub Upload and upload all files including `.github/workflows/build.yml` to the existing LAN Tool repository. Actions → GRG4361 LAN Windows Build → Run workflow. Python 3.11, Ruff, pytest, compileall and PyInstaller are CI gates. Download EXE only after success. Back up existing `records` and retain it beside the EXE. Close Excel and Edge DUT sessions. Never run two instances on the same records.

## Operation
1. Set PC static IPv4 192.168.1.100/24. Isolate the network; connect ONLY ONE DUT at a time for setting, reset submission and checking. Keep DUT DC power connected throughout reset, even after RJ-45 removal. TCP/Ping cannot reliably detect devices sharing the same IP or silent devices.
2. Enter PO, Batch, Operator, Quantity 1–8. Login credentials are fixed; keep repository private. Load / Resume Batch. Existing batch quantity is fixed by `.quantity`. PB0–PB7 are logical relay indexes, not electrical relay controls.
3. LAN IP Setting: scan MAC and GPON SN, connect default-IP DUT, assign .11–.18 sequentially. PASS advances to next uncompleted slot. Verify all selected DUTs are Setting PASS before Web Reset.
4. Perform Power Cycle Test using separate Cycle_V1.5.2.exe. The LAN tool does not track or certify Power Cycle results.
5. After Cycle testing, isolate the DUTs. Connect any one assigned DUT, click Auto Web Restore Default and confirm identity/isolation. The tool scans .1 and .11–.18; exactly one responding address is required. MAC and GPON SN must both uniquely match a Setting PASS record, and assigned IP must match. It rechecks identity and default-IP occupancy, reads live reset form and submits the Reset POST once. If already at .1 it runs read-only verification, not another POST. An uncertain reset blocks another POST; inspect the DUT and use read-only verification. No automatic retry of reset POST.
6. Each accepted Reset gets its own 62-second countdown starting at confirmed response (HTTP 200 + rebooting marker). Keep RJ-45 and power connected for at least the first five seconds after acceptance. When yellow and controls become available, unplug ONLY RJ-45 and move to another DUT. Do not remove DC power. No network worker waits for the entire reboot. Red/uncertain is not permission to unplug. No PASS is inferred from a timer.
7. Blue Ready for Check indicates estimated readiness, not actual boot confirmation. Connect only one blue DUT at a time in any order and click Default Check (Read-Only). Auto-match the actual MAC/GPON SN to the original Batch, check six LAN/DHCP defaults at .1. Failed login can retry with fresh session; an early check is blocked during the countdown. A slow-boot DUT can be checked again. No reset POST is sent by this button; login POST is normal. A repeat check updates the identified slot without incrementing completion count twice; prior attempts retained.
8. Green row requires Setting PASS and Default Check PASS. Grey: not started; pale red: keep cable; yellow: rebooting / RJ-45 removal allowed after release; blue: ready for check; red: error/uncertain. A later identified failed check updates Reset to FAIL. Complete all selected slots in both stages before declaring LAN tool completion. Cycle result remains separate.

## Data and resume
Reset submission intent is stored before the POST. Acceptance and expected ready timestamps are stored separately in the batch JSON. Closing/reopening the application after submission ends is supported; reload the original batch to reconstruct the timers from timestamps. Keep the PC system clock correct; wall-clock changes can affect estimated readiness. A reset interrupted before acceptance is uncertain and not replayed. Legacy pending reset markers are also treated as uncertain. Do not delete records to bypass safeguards.
Excel Test Record is append-only, including Web Reset (Reset accepted is not PASS) and independent Reset check. Added Reset Start UTC, Reset Accepted UTC, Ready Time UTC, Check Time UTC. Batch Summary is a snapshot refreshed when an attempt is recorded, not a live timer. GUI countdown is live. Three logs per attempt. All old history retained. Golden: MAC and GPON SN match original identity; br0, .1, 255.255.255.0, IPv6 Link-Local Auto, IGMP Snooping Disabled, DHCP NONE. This is not a full factory configuration audit.

## V1.0.4 GUI and result
Load / Resume Batch is in Production Information. Read DUT Identity and Operation Log are in Diagnostics, not required for normal operation. All eight rows remain in the main table. Batch Overall is PASS only if every selected DUT has both LAN Setting and Default Check PASS; FAIL has priority, otherwise READY or IN PROGRESS. The Cycle result is independent. Historical Excel rows remain unchanged; new rows include Reset Method, Verification Method and local timestamps alongside UTC. See RELEASE_NOTE.md and VALIDATION.txt for actual test results and limitations.


V1.0.5: Windows-compatible milestone time conversion. If OS local conversion fails, the timestamp retains its exact UTC instant with explicit +00:00 offset. No change to DUT operations.

V1.0.5 local regression: 77 passed; Windows CI and Ruff pending. Prior V1.0.4 results are historical.
