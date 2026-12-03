# GRG4361_LAN_Setting_V1.0.0
Engineering validation build — not yet qualified on physical DUT.

## GitHub / Windows
Create a new repository, upload all files including `.github/workflows/build.yml` (preserve directory structure). Actions → GRG4361 LAN Windows Build → Run workflow. Download artifact, extract EXE to a writable local folder. Python is not required on factory PC. CI uses Python 3.11, Ruff (new code), pytest and compileall before PyInstaller. Do not use a failed build.

## SOP
1. Isolate the test network. PC Ethernet static 192.168.1.100 / 255.255.255.0; no gateway required. Disable other network connections using the same subnet. Connect only the selected DUT. Ensure target IP is unused; the software's TCP/ping probe cannot prove that silent devices are absent.
2. Enter PO and Batch (letters, numbers, hyphen, underscore), operator and authorized Web GUI username/password. Load / Resume Batch. Use a unique Batch per PO.
3. Select PB0–PB7, scan MAC and GPON SN. PB0 maps to 192.168.1.11, PB7 to 192.168.1.18. Click LAN IP Setting. The program checks actual identity and factory LAN values, probes target, sends one logical LAN apply and reconnects at new IP to read back identity and configuration. PASS requires successful readback. Repeat for each DUT. Never attach multiple default-IP DUTs at once.
4. After eight Setting PASS, connect DUTs to Power Cycle network. Use the independent Power Cycle Test Tool.
5. Disconnect all but one DUT, manually Restore Default according to approved DUT instructions, wait for boot. Load the original Batch, select matching PB port, click Restore Default Check. The check logs in at 192.168.1.1, verifies identity and six LAN/DHCP values. No configuration write or reset command in Stage B (login uses HTTP POST).
6. Repeat for all eight DUTs. Review Excel and logs under records/ next to EXE. JSON tracks batch state; retain it with Excel and logs. Do not edit JSON or run multiple instances on the same batch. Close Excel before testing. If a write may have succeeded but verification failed, isolate DUT, manually check its actual IP and identity, restore default if needed, then retry the same Setting slot. Do not reset a DUT merely to recover a record without checking its test status.

## Golden / Scope
br0; 192.168.1.1; 255.255.255.0; IPv6 LLA Auto (0); IGMP snooping Disabled (0); DHCP NONE (0). Stage A requires these values before writing; after writing only IP may differ, and submitted hidden fields are also compared. DHCP inactive values and non-LAN factory defaults are outside scope. Unknown form layouts fail closed.

## Release status
HAR checksum replay matches captured 26543, 19 fields. Sanitized fixture tokens are placeholders. Existing HTTP transport and identity parser are derived from WAN V1.1.8. Local pytest: 10 passed; compileall passed (Python 3.13.5). Ruff unavailable locally, Windows Python 3.11 CI and EXE build not executed here. GUI and physical DUT not exercised. The inherited HTTP transport retains legacy fallback for reads and login, but disables retransmission fallback for LAN configuration POST. No claim of full factory reset or manufacturing release.
