#!/usr/bin/env python3
"""Dedicated OCI relay. Only scoped, reversible rules; no persistent public opens."""
import argparse, fcntl, ipaddress, json, re, subprocess, sys
from pathlib import Path

WAN, WG, VM, HOME, PEER = "eth0", "gamerelay", "192.0.2.10", "10.77.88.2", "10.77.88.1"
PREFIX = "grmgr:"
BLOCKED = {2049, 2375, 2376, 3306, 3389, 5432, 5678, 5900, 5985, 5986, 6379,6443,8443,9200, 27017, 51820}
LOCK = "/run/lock/gamerelay-manager.lock"

def load_config():
    global WAN,VM
    cfg=json.loads(Path("/etc/gamerelay/relay.json").read_text())
    wan=cfg["wan"]; vm=str(ipaddress.IPv4Address(cfg["private_ip"]))
    if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,15}",wan) or wan in {"lo",WG}:
        raise ValueError("Invalid WAN interface")
    WAN,VM=wan,vm


def validate(proto, public, local):
    if proto not in {"tcp", "udp"} or any(type(p) is not int or not 1024 <= p <= 65535 or p in BLOCKED for p in (public,local)):
        raise ValueError("Only explicit non-admin game ports 1024?65535 are supported.")
    return proto, public, local

def tag(proto, public, local): return f"{PREFIX}{proto}:{public}:{local}"

def run(*args, check=True):
    return subprocess.run(args, text=True, capture_output=True, check=check, timeout=15)

def rules(proto, public, local):
    validate(proto, public, local)
    label = ["-m","comment","--comment",tag(proto,public,local)]
    conn = ["-m","conntrack","--ctorigdst",VM,"--ctorigdstport",str(public)]
    p = ["-p",proto]
    return [
      ("filter","FORWARD",["-i",WAN,"-o",WG,*p,"-d",HOME,"--dport",str(local),*conn,"--ctstate","DNAT",*label,"-j","ACCEPT"]),
      ("filter","FORWARD",["-i",WG,"-o",WAN,*p,"-s",HOME,"--sport",str(local),*conn,"--ctstate","ESTABLISHED",*label,"-j","ACCEPT"]),
      ("nat","POSTROUTING",["-o",WG,*p,"-d",HOME,"--dport",str(local),*conn,"--ctstate","DNAT",*label,"-j","SNAT","--to-source",PEER]),
      ("nat","PREROUTING",["-i",WAN,"-d",VM,*p,"--dport",str(public),*label,"-j","DNAT","--to-destination",f"{HOME}:{local}"]),
    ]

def exists(rule):
    table, chain, args=rule
    result=run("iptables","-w","5","-t",table,"-C",chain,*args,check=False)
    if result.returncode not in (0,1): raise RuntimeError("iptables check failed")
    return result.returncode==0

def change(rule, action):
    table,chain,args=rule
    run("iptables","-w","5","-t",table,action,chain,*args)

def status(proto,public,local):
    n=sum(exists(r) for r in rules(proto,public,local))
    enabled=Path("/proc/sys/net/ipv4/ip_forward").read_text().strip()=="1"
    return "active" if n==4 and enabled else "off" if n==0 else "partial"

def managed():
    output=run("iptables-save").stdout
    candidates=set(re.findall(r'grmgr:(tcp|udp):(\d{1,5}):(\d{1,5})(?=["\s])',output))
    return [{"protocol":p,"public":int(a),"local":int(b),"status":status(p,int(a),int(b))} for p,a,b in sorted(candidates)]

def enable(proto,public,local):
    validate(proto,public,local)
    run("ip","link","show",WG)
    if any(r["protocol"]==proto and r["public"]==public and r["local"]!=local for r in managed()):
        raise RuntimeError("Public port is already mapped to another local port.")
    # Dedicated VM has no other forwarding. Never replace unrelated rules.
    installed=[]
    try:
        for rule in rules(proto,public,local):
            if not exists(rule):
                change(rule,"-I"); installed.append(rule)
        run("sysctl","-w","net.ipv4.ip_forward=1")
        if status(proto,public,local)!="active": raise RuntimeError("Forwarding verification failed")
    except Exception:
        for rule in reversed(installed):
            if exists(rule): change(rule,"-D")
        if not managed(): run("sysctl","-w","net.ipv4.ip_forward=0")
        raise

def disable(proto,public,local):
    for rule in reversed(rules(proto,public,local)):
        while exists(rule): change(rule,"-D")
    if not managed(): run("sysctl","-w","net.ipv4.ip_forward=0")
    if status(proto,public,local)!="off": raise RuntimeError("Disable verification failed")

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("action",choices=["list","status","enable","disable"])
    ap.add_argument("protocol",nargs="?")
    ap.add_argument("public",nargs="?",type=int)
    ap.add_argument("local",nargs="?",type=int)
    args=ap.parse_args()
    with open(LOCK,"a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if args.action=="list": print(json.dumps(managed())); return
        p,a,b=validate(args.protocol,args.public,args.local)
        if args.action=="enable": enable(p,a,b)
        if args.action=="disable": disable(p,a,b)
        print(json.dumps({"protocol":p,"public":a,"local":b,"status":status(p,a,b)}))
if __name__=="__main__":
    try:
        load_config()
        main()
    except Exception as e:
        print(str(e),file=sys.stderr);sys.exit(1)

