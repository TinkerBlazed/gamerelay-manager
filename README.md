# GameRelay Manager

**Private developer preview for Windows + an owner-provided Oracle Cloud Ubuntu 24.04 relay.**

Host multiplayer games from your home PC without opening your home router's inbound ports. Players connect to your own public VM address (or a DuckDNS hostname). A WireGuard tunnel carries selected TCP/UDP game traffic back to your Windows PC.

## Start here

1. Install Python 3.13 from [python.org](https://www.python.org/downloads/) (including the Windows Python launcher), Windows OpenSSH Client, and [WireGuard for Windows](https://www.wireguard.com/install/).
2. Download this repository's source ZIP, extract into a local folder you own, and double-click **Start GameRelay.cmd**. It creates a local virtual environment and installs the pinned Oracle CLI and SDK. If first-run setup opens, click **Open step-by-step setup guide**.
3. Follow [SETUP.md](SETUP.md) or open the included **SETUP.html**. You create your own VM, SSH key, network rules and DNS record. The provided Ubuntu bootstrap and guided connection form do the rest of the initial pairing and configuration.
4. Activate WireGuard, connect to Oracle using its official browser session login, refresh, then enable the desired game profile. You may enable before the game starts.

No AI account, personal infrastructure, hosted GameRelay service, or subscription is required by the application. Oracle bills resources according to your account; a free-tier shape or capacity is not guaranteed. DuckDNS is optional.

## Supported in this preview

- Ten generic editable game presets, including Minecraft Java/Bedrock; arbitrary explicitly selected non-admin TCP/UDP ports and grouped mappings.
- Enable while the game is offline; separate **Enabled / Waiting for server** status.
- Temporary OCI browser session, exact managed security-list ingress, pinned SSH, Windows admin confirmation and scoped firewall rules, Linux DNAT/SNAT over WireGuard.
- A dedicated Ubuntu 24.04 VM (public IPv4, own subnet/security list) with one Windows peer and no shared workloads.
- Local settings and profiles under your Windows user profile. Optional one-time DuckDNS update uses your token over HTTPS without storing it.
- No app relay servers, no telemetry, no public admin panels, no unattended cloud provisioning, no automatic login or port exposure on startup.

**Important:** Public forwarding exposes the selected game port to the Internet. Only enable a server you intend to expose; use game authentication/allowlists where supported. Because the VM source-NATs traffic, the game sees the relay tunnel IP rather than each original player's IP. Disable forwarding when finished; closing the UI does not close ports. VM restarts lose temporary Linux game rules; refresh and clean up remaining OCI entries before reopening. Do not use a shared security list/subnet.

## Development

Python 3.13, Tkinter, official OCI CLI/SDK. Run the launcher or install dependencies in your own venv, then run `python relay_manager.py`. Use `python relay_manager.py --setup` (or **Configure GameRelay.cmd**) to reconfigure after disabling all active profiles. The local settings folder is not in the repository. Never copy SSH private keys, WireGuard configurations, OCI tokens, real infrastructure settings, or DuckDNS tokens into issues/releases.

Run `python -m unittest -v test_relay test_catalog test_ui test_settings`. Tests simulate cloud and firewall writes; they do **not** contact a live account. 23 automated checks passed, including a clean source-archive install into a fresh Python 3.13 virtual environment, dependency consistency check, and real first-run launcher open/cancel. Independent-machine/cloud-account onboarding and actual multiplayer remain release gates. See [ROADMAP.md](ROADMAP.md).

Independent project; not affiliated with Oracle, WireGuard, DuckDNS, or any game vendor.
