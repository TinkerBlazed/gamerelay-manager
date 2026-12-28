# Roadmap

## 0.1: private developer preview
- [x] Generic configuration separate from developer deployment, first-run editor, own account DMZ-free game tunnel.
- [x] Dedicated-VM bootstrap, step-by-step setup, optional DuckDNS update.
- [x] Single/group profiles and server-offline relay enablement.
- [x] Extracted source package: fresh venv installation, dependency consistency, 23 regression checks and first-run launcher/cancel.
- [ ] Clean Windows installation on a separate test device.
- [ ] Independent OCI account/VM provisioning and end-to-end actual multiplayer connection, including recovery after restart.
- [ ] Verify cross-machine teardown and documentation with a first-time user.

## 0.2: first-run setup wizard
- [x] Python launcher and optional official prerequisite installation; guided home-region browser auth and cost review.
- [x] Tagged OCI provisioning with journaled IDs/retry tokens, fixed free-eligible shape/boot size, ownership and topology checks.
- [x] Automated cloud-init bootstrap, authenticated console key receipt, pinned SSH, DPAPI-protected Windows tunnel, recent handshake check and optional DuckDNS.
- [x] Resume/explicit cleanup of unfinished owned resources, with safe stop on uncertainty; manual setup retained.
- [x] 42 checks (23 prior, 19 new), synthetic OCI, local secure-storage, recovery and UI tests.
- [ ] Independent OCI account pilot: real provisioning, Windows service/UAC install, console receipt, TCP/UDP multiplayer, cleanup and cost verification.
- [x] Per-user Windows x64 installer with Start-menu shortcuts and no cloud writes at install time.
- [ ] WinGet community catalog acceptance; signed installer; additional Windows machines and network/region/capacity scenarios.

## Later
- Evaluate NSG-based design, multiple relay instances, optional allowlisted players and access expiry. No management panels or generalized LAN forwarding.
