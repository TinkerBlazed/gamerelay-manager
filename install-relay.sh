#!/usr/bin/env bash
# Fresh Ubuntu 24.04 relay only. Deliberately not an installer for existing shared servers.
set -euo pipefail
umask 077
if [[ $(id -u) != 0 ]]; then echo "Run with sudo on your disposable/dedicated Ubuntu relay VM."; exit 1; fi
cd -- "$(dirname -- "$0")"
test -f relay_server.py
. /etc/os-release
if [[ "${ID:-}" != ubuntu || "${VERSION_ID:-}" != 24.04 ]]; then echo "Ubuntu 24.04 is the supported preview target."; exit 1; fi
if [[ -e /etc/wireguard/gamerelay.conf || -e /etc/gamerelay || -e /usr/local/sbin/gamerelay-manager ]]; then echo "GameRelay already installed; see the setup guide."; exit 1; fi
if [[ $(cat /proc/sys/net/ipv4/ip_forward) != 0 ]]; then echo "IP forwarding is already on; use a fresh dedicated VM."; exit 1; fi
read -rp "Windows WireGuard PUBLIC key (not private key): " client
if [[ ! "$client" =~ ^[A-Za-z0-9+/]{43}=$ ]]; then echo "Invalid WireGuard public key."; exit 1; fi
read -rp "Dedicated VM only: install WireGuard and relay, set forwarding policy DROP? Type INSTALL: " consent
[[ "$consent" == INSTALL ]] || exit 1
apt-get update
DEBIAN_FRONTEND=noninteractive apt-get install -y wireguard iptables python3
# Refuse another forwarding chain rather than weaken its security assumptions.
if iptables -w -S FORWARD | grep -E '^-A FORWARD ' | grep -Ev -- ' -j (DROP|REJECT)( |$)' | grep -q .; then
 echo "Existing non-deny forwarding rules found; use a fresh dedicated VM."; exit 1
fi
readarray -t route < <(ip -4 -j route get 1.1.1.1 | python3 -c 'import sys,json,ipaddress,re; r=json.load(sys.stdin)[0]; d=r["dev"]; assert re.fullmatch(r"[A-Za-z0-9_.-]{1,15}",d) and d not in ("lo","gamerelay"); print(d); print(ipaddress.IPv4Address(r["prefsrc"]))')
[[ "${#route[@]}" == 2 ]] || { echo "Could not determine primary IPv4 interface."; exit 1; }
wan="${route[0]}"; vm="${route[1]}"
install -d -m 700 /etc/gamerelay /etc/wireguard
python3 - "$wan" "$vm" <<'PY'
import json,sys
with open("/etc/gamerelay/relay.json","w") as f: json.dump({"wan":sys.argv[1],"private_ip":sys.argv[2]},f)
PY
wg genkey > /etc/gamerelay/server.key
wg pubkey < /etc/gamerelay/server.key > /etc/gamerelay/server.pub
{
 echo '[Interface]'
 echo 'Address = 10.77.88.1/30'
 echo 'ListenPort = 51820'
 echo 'PostUp = iptables -w -P FORWARD DROP'
 printf 'PrivateKey = '; cat /etc/gamerelay/server.key
 echo "PostUp = iptables -w -I INPUT -i $wan -d $vm -p udp --dport 51820 -j ACCEPT"
 echo "PostUp = iptables -w -I INPUT -i gamerelay -s 10.77.88.2 -d 10.77.88.1 -p icmp --icmp-type echo-request -j ACCEPT"
 echo "PostDown = iptables -w -D INPUT -i gamerelay -s 10.77.88.2 -d 10.77.88.1 -p icmp --icmp-type echo-request -j ACCEPT"
 echo "PostDown = iptables -w -D INPUT -i $wan -d $vm -p udp --dport 51820 -j ACCEPT"
 echo
 echo '[Peer]'
 echo "PublicKey = $client"
 echo 'AllowedIPs = 10.77.88.2/32'
} > /etc/wireguard/gamerelay.conf
install -o root -g root -m 755 relay_server.py /usr/local/sbin/gamerelay-manager
# This VM is dedicated, and no existing forwarding is enabled.
iptables -w -P FORWARD DROP
systemctl enable --now wg-quick@gamerelay
printf '\nServer PUBLIC key: '; cat /etc/gamerelay/server.pub
echo "Private interface: $wan ($vm). Game ports remain closed."
echo "Import the server public key in your Windows WireGuard tunnel using SETUP.html."
