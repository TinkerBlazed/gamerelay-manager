# Set up your own GameRelay

This preview targets a fresh, dedicated Ubuntu 24.04 Oracle VM and one Windows PC. Do not use an existing shared VM, security list, router, or corporate network. No public game ports open until you explicitly enable them.

## Recommended: guided first-run setup

Open **Start GameRelay.cmd** from the extracted folder. If Python is missing, the launcher offers its official WinGet package. The wizard offers official Windows OpenSSH Client and WireGuard installation. You only need an Oracle account in its home region and, optionally, a DuckDNS account. Complete any account verification and UAC prompts yourself.

- **Connect:** select your Oracle home region, complete the official browser login, and review the detected public IPv4. Keep your current network/VPN consistent during setup.
- **Review:** the wizard uses only VM.Standard.E2.1.Micro with an official Ubuntu 24.04 image, one 50 GB balanced boot volume, one ephemeral IPv4 and a dedicated VCN/subnet. It checks visible home-region allocations and requires your approval. Oracle's [Always Free terms](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) explain allowances and conditions. Charges or capacity cannot be guaranteed; inspect your account before approving and do not continue if you cannot accept the plan. It will not substitute a paid shape.
- **Create:** the wizard makes the isolated network and VM, generates local SSH/WireGuard keys, installs the Linux relay automatically through OCI cloud-init, obtains public keys from an authenticated instance console history and pins SSH. It configures the Windows tunnel with a DPAPI-protected file and verifies a recent handshake; no game ports open.
- **Finish:** optionally use your DuckDNS account to register a hostname and update it once. Open the manager; manually enable only the games you intend to expose.
- **Resume:** if interrupted, reconnect to the original Oracle account/home region and choose Resume saved setup. Do not delete the local journal or keys; it retains the exact IDs and retry tokens. A changed public IP, account, resource ownership or expired uncertain creation pauses safely. If free capacity is unavailable, stop; the wizard does not create a paid alternative.
- **Cleanup:** for an unfinished setup, explicitly approve cleanup of its own tunnel, VM, boot volume and tagged dedicated network. It checks exact ownership and refuses uncertain outcomes. Local journal/key history remains restricted on your machine. If a step cannot be reconciled, use the Oracle console to verify resources; don't create a second relay blindly. For a finished setup, use the normal disable/retire workflow below.

The wizard is a developer preview. The real-account cloud and client pilot is not yet complete; do not assume it has been end-to-end proven. Manual setup remains available when no setup is pending.

## Manual setup reference

## 1. Prepare Windows

Install Python 3.13 with launcher from https://www.python.org/downloads/ and WireGuard from https://www.wireguard.com/install/. Windows Settings > Optional Features > OpenSSH Client must be installed (check `ssh -V`). From PowerShell create a dedicated SSH key; choose a passphrase if desired. If using a passphrase, load it in your local SSH agent for non-interactive operation.

```powershell
ssh-keygen -t ed25519 -f "$env:USERPROFILE\.ssh\gamerelay"
```

Only the **.pub** file goes into Oracle. Never upload the private key. The setup form asks for its local path, not contents.

## 2. Create your Oracle relay VM

Open https://cloud.oracle.com/ and sign in to **your own account**. Follow Oracle's [first Linux instance guide](https://docs.oracle.com/en-us/iaas/Content/Compute/tutorials/first-linux-instance/overview.htm). Review your plan, region, capacity, shape, boot volume, public IPv4 and all charges before creating anything. Always Free eligibility is account/shape/region-dependent; availability is not guaranteed. If you do not accept the displayed costs, stop.

Use a fresh Ubuntu **24.04** image, with a dedicated VCN/public subnet, internet gateway and default IPv4 route. Assign a public IPv4 (prefer reserved only if its cost is acceptable). Paste the SSH **public** key. In the subnet's security list, keep only necessary inbound rules; restrict TCP 22 to your own current public external IP /32. Allow UDP 51820 from your own public IP /32 (or a deliberately chosen appropriate source CIDR; never open SSH to everyone). Stateful rules, destination port only. Leave normal outbound traffic allowed for package downloads. Do not add game or management ports. Do not share the subnet/security list with other instances. Confirm OCI rules and any NSGs do not block necessary traffic. Record the instance public IPv4, region identifier, unique security list OCID and its display name.

- [OCI security list docs](https://docs.oracle.com/en-us/iaas/Content/Security/Reference/configuration_tasks.htm)
- [OCI cost/free tier](https://www.oracle.com/cloud/free/)

## 3. Establish trust and pair WireGuard

From the Oracle instance console recovery/serial connection or another trusted console channel, obtain the SSH host-key fingerprint (e.g. `sudo ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`). Connect on your Windows machine using SSH, compare the fingerprint before accepting the host key, and verify you are on the intended Ubuntu VM:

```powershell
ssh -i "$env:USERPROFILE\.ssh\gamerelay" ubuntu@YOUR_VM_PUBLIC_IP
```

Do not disable host key checks. This creates a standard known_hosts record. Use that file in Setup.

In the Windows WireGuard UI select Add Tunnel > Add empty tunnel. Name it exactly **gamerelay**. It generates a private key and displays a public key. Copy only your Windows **public key**. Leave the editor open until the relay's public key is available. If the editor is closed, keep the same private key when editing the resulting tunnel. On Windows, the official client stores tunnel configurations protected; never share screenshots or exports containing private keys.

Copy the two bundled deployment files to the new VM from the extracted folder using the verified SSH key (replace YOUR_VM_PUBLIC_IP):

```powershell
scp -i "$env:USERPROFILE\.ssh\gamerelay" install-relay.sh relay_server.py ubuntu@YOUR_VM_PUBLIC_IP:~/
ssh -i "$env:USERPROFILE\.ssh\gamerelay" ubuntu@YOUR_VM_PUBLIC_IP
```

Then on Ubuntu run:

```bash
sudo bash ./install-relay.sh
```

Enter the Windows WireGuard public key and type INSTALL only after you confirm this is a new dedicated VM. The script installs Ubuntu-signed WireGuard and iptables packages, creates server-only private keys, detects your private cloud NIC, installs the scoped relay helper, closes unrelated forwarding and starts WireGuard. It prints the server **public key** only. Private keys never leave their own system. If anything fails, read the troubleshooting section; do not rerun blindly.

Back in WireGuard, retain the already generated PrivateKey and add the following fields, replacing SERVER_PUBLIC_KEY and YOUR_VM_PUBLIC_IP:

```ini
[Interface]
PrivateKey = KEEP_THE_EXISTING_GENERATED_KEY
Address = 10.77.88.2/30

[Peer]
PublicKey = SERVER_PUBLIC_KEY
Endpoint = YOUR_VM_PUBLIC_IP:51820
AllowedIPs = 10.77.88.1/32
PersistentKeepalive = 25
```

Save and Activate. This sends only relay tunnel traffic over WireGuard, not normal Internet or LAN traffic. Check latest handshake in WireGuard and `ping 10.77.88.1`. Do not change your router. [WireGuard quickstart](https://www.wireguard.com/quickstart/).

## 4. Optional DuckDNS

Sign in to https://www.duckdns.org/ and register your own available subdomain. In the GameRelay setup form enter the full hostname and the Oracle VM's public IPv4, then click Update my DuckDNS record (it asks for your DuckDNS token once and does not save it). Alternatively, set your VM's public IPv4 directly on DuckDNS. Verify the address resolves correctly; the DNS card checks this. DNS is optional: leave the hostname blank and join by your VM's IP. If your VM address changes, disable ports first and update your WireGuard endpoint, settings, verified SSH host trust, and DNS record. Do not use your home public IP as the DNS target. [DuckDNS API](https://www.duckdns.org/spec.jsp).

## 5. Connect and host

Start GameRelay using the launcher and fill in your values from Step 2 and verified SSH paths. Only confirm the security list checkbox if it is dedicated to this VM/subnet. Nothing is opened on Save. Click Connect Oracle, follow the official OCI CLI browser login URL and select the correct tenancy. Your account must have permission to read/update the dedicated security list; if not, ask the account owner rather than broadening permissions. Credentials are handled by OCI in your Windows user profile. The short-lived session may expire; reconnect to manage cloud rules. Refresh: WireGuard, OCI and DNS must all be verified to enable forwarding. Always check you are in the correct region/tenancy.

Choose a game profile or edit its exact public and local ports. Enable forwarding, read the public-port confirmation and approve the Windows UAC dialog. The manager updates only the dedicated security list, its tagged Linux game rules and exact Windows tunnel-only firewall rule. It does not alter your router. The game need not be running yet; the Waiting for server label describes that state. Start the game and click Check game server. Actual client connection is the real test, especially UDP. For Minecraft Java Open to LAN, choose or use the local port reported by the game; the public port may remain 25565. Friends join using the displayed address. Do not publish ports for untrusted or unauthenticated services.

## 6. Stop, troubleshoot and remove

Disable each profile when finished; closing the window is not equivalent. Verify the disabled status. If OCI login expires, the manager still attempts to close VM forwarding first; reconnect to remove any residual OCI rules. If VM reboots, temporary forwarding rules disappear; refresh, disable/reconcile any partial profile before enabling. Do not simply re-run an uncertain action. Check the OCI security list in the console for GameRelay-tagged `grmgr:` rules if recovery is required, and never delete unrelated rules. If a server is not detected, check that it binds to the tunnel address or all IPv4 addresses, and that the local port matches. If the DNS check fails, check the VM IP and DuckDNS A record. If the tunnel is not connected, check the exact WireGuard endpoint, matching public keys, UDP 51820 and your source IP. For failed installer steps, check `sudo systemctl status wg-quick@gamerelay` and `sudo journalctl -u wg-quick@gamerelay`. Do not post secrets from config/logs.

To retire the project, disable profiles first; verify no tagged OCI rules remain, deactivate/remove your gamerelay tunnel in Windows, and delete the dedicated VM/network resources in your own OCI console only after verifying there are no other workloads. Oracle may continue to bill resources left allocated. Delete the DuckDNS subdomain only if you no longer need it. Local app config is under %LOCALAPPDATA%\GameRelayManager; remove it only after completing cleanup. Never delete your personal SSH key or unrelated cloud resources.

The guided wizard automates initial infrastructure creation after owner approval; the manual reference is for advanced or recovery use. No AI required.
