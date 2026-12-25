# Roadmap

## 0.1: private developer preview
- [x] Generic configuration separate from developer deployment, first-run editor, own account DMZ-free game tunnel.
- [x] Dedicated-VM bootstrap, step-by-step setup, optional DuckDNS update.
- [x] Single/group profiles and server-offline relay enablement.
- [x] Extracted source package: fresh venv installation, dependency consistency, 23 regression checks and first-run launcher/cancel.
- [ ] Clean Windows installation on a separate test device.
- [ ] Independent OCI account/VM provisioning and end-to-end actual multiplayer connection, including recovery after restart.
- [ ] Verify cross-machine teardown and documentation with a first-time user.

## 0.2: onboarding polish
- Guided progress/checkpoints, better connectivity diagnostics, downloadable signed installer or portable package, explicit account/region identity and dedicated subnet verification.
- Cost visibility and backup/rollback flows; no automatic paid resource creation.
- Automated test evidence for independent VM bootstrap and real TCP/UDP games.

## Later
- Evaluate NSG-based design, multiple relay instances, optional allowlisted players and access expiry. No management panels or generalized LAN forwarding.
