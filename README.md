# GameRelay Manager

**Developer preview for Windows + an owner-provided Oracle Cloud Ubuntu 24.04 relay.**

Host multiplayer games from your home PC without opening your home router's inbound ports. Players connect to your own public VM address (or a DuckDNS hostname). A WireGuard tunnel carries selected TCP/UDP game traffic back to your Windows PC.

## Start here — first-run wizard (v0.2.0 preview)

**Windows installer:** download the versioned x64 setup executable from [Releases](https://github.com/TinkerBlazed/gamerelay-manager/releases), install for your current Windows user, then open GameRelay Manager from Start. The installer does not create a cloud VM or open ports. The steps below also work from the source ZIP. The WinGet catalog listing is pending acceptance; the package ID will be TinkerBlazed.GameRelayManager.

1. Download/extract the complete source ZIP into a local folder you own and double-click **Start GameRelay.cmd**. Approve installation of Python 3.13 if missing; the launcher installs pinned Oracle CLI/SDK dependencies into its own virtual environment.
2. The first-run wizard offers official OpenSSH and WireGuard installation if needed. Create your own Oracle account and sign into its home region in the official browser login.
3. Review the exact home-region E2 micro, Ubuntu 24.04, 50 GB balanced boot volume, dedicated network and public IP plan. The wizard checks visible tenancy-wide compute/storage headroom and stops on missing permission, unavailable capacity or cost uncertainty. This is designed around Always Free allowances, **not a promise of zero charges**, and never substitutes a paid shape.
4. Approve **Set up my relay**. The wizard creates dedicated cloud networking and the VM, generates local keys, runs the bundled relay bootstrap in cloud-init, reads host/public WireGuard keys through the authenticated OCI console, installs a restricted WireGuard tunnel and verifies pinned SSH plus a recent handshake. Local Windows permission prompts remain interactive.
5. Optionally register your own DuckDNS hostname and enter its token once. Open the manager and explicitly enable a game profile when ready. No public game ports open during setup.

On interruption, reopen the wizard and reconnect to the same Oracle account to resume. You can explicitly clean up a verified unfinished setup; never retry an uncertain create with a new identity. The existing manual guide is available via **Use existing relay / manual setup**. See [SETUP.md](SETUP.md) or the included **SETUP.html**.

No AI account, hosted GameRelay service or subscription is required. The wizard has synthetic tests and a local UI smoke test, but independent real-account VM creation, tunnel installation, cleanup and multiplayer still need a pilot. It does not touch your existing configured relay.

## Supported in this preview

- Ten generic editable game presets, including Minecraft Java/Bedrock; arbitrary explicitly selected non-admin TCP/UDP ports and grouped mappings.
- Enable while the game is offline; separate **Enabled / Waiting for server** status.
- Temporary OCI browser session, exact managed security-list ingress, pinned SSH, Windows admin confirmation and scoped firewall rules, Linux DNAT/SNAT over WireGuard.
- A dedicated Ubuntu 24.04 VM (public IPv4, own subnet/security list) with one Windows peer and no shared workloads.
- Local settings and profiles under your Windows user profile. Optional one-time DuckDNS update uses your token over HTTPS without storing it.
- No app relay servers, no telemetry, no public admin panels, owner-approved, journaled first-run cloud provisioning (no unattended creation), no automatic login or port exposure on startup.

**Important:** Public forwarding exposes the selected game port to the Internet. Only enable a server you intend to expose; use game authentication/allowlists where supported. Because the VM source-NATs traffic, the game sees the relay tunnel IP rather than each original player's IP. Disable forwarding when finished; closing the UI does not close ports. VM restarts lose temporary Linux game rules; refresh and clean up remaining OCI entries before reopening. Do not use a shared security list/subnet.

## Development

Python 3.13, Tkinter, official OCI CLI/SDK. Run the launcher or install dependencies in your own venv, then run `python relay_manager.py`. Use `python relay_manager.py --setup` (or **Configure GameRelay.cmd**) to reconfigure after disabling all active profiles. The local settings folder is not in the repository. Never copy SSH private keys, WireGuard configurations, OCI tokens, real infrastructure settings, or DuckDNS tokens into issues/releases.

Run `python -m unittest -v test_relay test_catalog test_ui test_settings test_setup_wizard`. Tests simulate cloud and firewall writes; they do **not** contact a live account. Automated checks cover existing mapping logic, the first-run wizard, SDK model requests, simulated lost responses, exact ownership cleanup, cost guards, DPAPI and UI rendering. No live cloud mutation or game mapping was used in the wizard tests. Independent-machine/cloud-account onboarding and actual multiplayer remain release gates. See [ROADMAP.md](ROADMAP.md).

Packaging: see [installer and WinGet workflow](packaging/README.md). Installer is unsigned; verify the published SHA-256, and do not bypass unexpected security warnings. Uninstall does not tear down live cloud resources or delete personal settings; disable forwarding and retire the relay first.

Independent project; not affiliated with Oracle, WireGuard, DuckDNS, or any game vendor.
