"""Home Lab Relay Manager: local profile and OCI/SSH control, no credentials in profiles."""
from __future__ import annotations
import ctypes, json, os, re, socket, subprocess, tempfile, time, sys
from dataclasses import dataclass, asdict
from pathlib import Path
import oci

ROOT = Path(__file__).resolve().parent
HOME = Path.home()
DATA = Path(os.environ.get("LOCALAPPDATA",str(HOME / ".local" / "share"))) / "GameRelayManager"
TUNNEL_PC = "10.77.88.2"
TUNNEL_VM = "10.77.88.1"
PUBLIC_IP = JOIN_HOST = SECURITY_LIST = SECURITY_NAME = REGION = TENANCY = ""
CONFIG = DATA / "oracle-session" / "config"
PROFILE = "GAMERELAY"
OCI_CLI = Path(sys.executable)
SSH = []

def configure(settings):
    global PUBLIC_IP,JOIN_HOST,SECURITY_LIST,SECURITY_NAME,REGION,TENANCY,SSH
    from relay_settings import validate
    cfg=validate(settings)
    PUBLIC_IP=cfg["public_ip"]
    JOIN_HOST=cfg["join_host"]
    SECURITY_LIST=cfg["security_list"]
    SECURITY_NAME=cfg["security_name"]
    REGION=cfg["region"]
    TENANCY=cfg.get("tenancy","")
    SSH=["ssh.exe","-i",cfg["ssh_key"],"-o","IdentitiesOnly=yes","-o","BatchMode=yes","-o",'UserKnownHostsFile="'+cfg["known_hosts"]+'"',"-o","StrictHostKeyChecking=yes","-o","ConnectTimeout=8","ubuntu@"+PUBLIC_IP]

BLOCKED = {2049,2375,2376,3306,3389,5432,5678,5900,5985,5986,6379,6443,8443,9200,27017,51820}
CREATE_NO_WINDOW = getattr(subprocess,"CREATE_NO_WINDOW",0)

@dataclass(frozen=True)
class Profile:
    name: str
    protocol: str
    public: int
    local: int
    def __post_init__(self):
        if not isinstance(self.name,str) or not self.name.strip() or len(self.name)>55:
            raise ValueError("Enter a profile name (1–55 characters).")
        if self.protocol not in ("tcp","udp"):
            raise ValueError("Choose TCP or UDP.")
        if any(type(p) is not int or not 1024 <= p <= 65535 or p in BLOCKED for p in (self.public,self.local)):
            raise ValueError("Use non-admin ports between 1024 and 65535; VPN and common admin ports are reserved.")
    @property
    def tag(self): return f"grmgr:{self.protocol}:{self.public}:{self.local}"
    @property
    def address(self): return f"{JOIN_HOST}:{self.public}"
    @property
    def firewall_name(self): return f"GameRelay-{self.protocol}-{self.public}-{self.local}"

DEFAULTS = [Profile("Minecraft Java","tcp",25565,25565),Profile("Minecraft Bedrock","udp",19132,19132)]

def load_profiles():
    p=DATA/"profiles.json"
    if not p.exists(): return list(DEFAULTS)
    return [Profile(**x) for x in json.loads(p.read_text(encoding="utf-8"))]
def save_profiles(profiles):
    tags=[p.tag for p in profiles]
    if len(set(tags))!=len(tags): raise ValueError("A profile with that exact mapping already exists.")
    DATA.mkdir(parents=True,exist_ok=True)
    tmp=DATA/"profiles.json.tmp"
    tmp.write_text(json.dumps([asdict(p) for p in profiles],indent=2),encoding="utf-8")
    os.replace(tmp,DATA/"profiles.json")

def run(args,timeout=25):
    p=subprocess.run(args,capture_output=True,text=True,timeout=timeout,creationflags=CREATE_NO_WINDOW)
    if p.returncode!=0:
        raise RuntimeError((p.stderr or p.stdout or f"Exit {p.returncode}").strip()[:400])
    return p.stdout.strip()

def ssh(action, p=None):
    if action not in ("list","status","enable","disable"): raise ValueError("Invalid action")
    args=["sudo","/usr/local/sbin/gamerelay-manager",action]
    if p:
        args += [p.protocol,str(p.public),str(p.local)]
    return json.loads(run(SSH+args,timeout=40))

def cloud_client():
    if not CONFIG.exists(): raise RuntimeError("Oracle sign-in required. Connect Oracle first.")
    cfg=oci.config.from_file(str(CONFIG),PROFILE)
    if cfg.get("region")!=REGION: raise RuntimeError("Wrong Oracle region.")
    if TENANCY and cfg.get("tenancy")!=TENANCY: raise RuntimeError("Wrong Oracle tenancy.")
    token_file=cfg.get("security_token_file")
    if not token_file: raise RuntimeError("Expected a short-lived OCI session token.")
    token=Path(token_file).read_text().strip()
    key=oci.signer.load_private_key_from_file(cfg["key_file"])
    signer=oci.auth.signers.SecurityTokenSigner(token,key)
    return oci.core.VirtualNetworkClient(cfg,signer=signer,timeout=(8,20),retry_strategy=oci.retry.NoneRetryStrategy())

def cloud_rules(client):
    r=client.get_security_list(SECURITY_LIST)
    if r.data.display_name!=SECURITY_NAME: raise RuntimeError("Unexpected security list; no changes made.")
    if not r.headers.get("etag"): raise RuntimeError("Missing OCI concurrency guard.")
    return r

def expected(rule,p):
    opts=rule.tcp_options if p.protocol=="tcp" else rule.udp_options
    dr=opts.destination_port_range if opts else None
    return rule.description==p.tag and rule.protocol==("6" if p.protocol=="tcp" else "17") and rule.source=="0.0.0.0/0" and rule.source_type=="CIDR_BLOCK" and rule.is_stateless is False and dr and dr.min==p.public and dr.max==p.public and opts.source_port_range is None

def cloud_has(client,p):
    rows=[r for r in cloud_rules(client).data.ingress_security_rules if r.description==p.tag]
    if rows and (len(rows)!=1 or not expected(rows[0],p)): raise RuntimeError("Unexpected manager rule; review Oracle security list.")
    return bool(rows)

def cloud_change(client,p,enable):
    r=cloud_rules(client); rules=list(r.data.ingress_security_rules)
    matched=[x for x in rules if x.description==p.tag]
    if matched and (len(matched)!=1 or not expected(matched[0],p)): raise RuntimeError("Unknown manager rule; review before editing.")
    if enable==bool(matched): return False
    if enable:
        rng=oci.core.models.PortRange(min=p.public,max=p.public)
        kwargs={"description":p.tag,"protocol":"6" if p.protocol=="tcp" else "17","source":"0.0.0.0/0","source_type":"CIDR_BLOCK","is_stateless":False}
        if p.protocol=="tcp": kwargs["tcp_options"]=oci.core.models.TcpOptions(destination_port_range=rng)
        else: kwargs["udp_options"]=oci.core.models.UdpOptions(destination_port_range=rng)
        rules.append(oci.core.models.IngressSecurityRule(**kwargs))
    else:
        rules=[x for x in rules if x.description!=p.tag]
    client.update_security_list(SECURITY_LIST,oci.core.models.UpdateSecurityListDetails(ingress_security_rules=rules),if_match=r.headers["etag"])
    if cloud_has(client,p)!=enable: raise RuntimeError("Oracle rule update not yet verified; refresh before retry.")
    return True

def listening(p):
    # Java may bind a dual-stack IPv6 wildcard. Only accept it for TCP
    # if an IPv4 connection to our actual tunnel endpoint succeeds.
    addrs=f"'0.0.0.0','{TUNNEL_PC}'"+(",'::'" if p.protocol=="tcp" else "")
    cmd=f"$ErrorActionPreference='Stop'; "+("Get-NetTCPConnection -State Listen" if p.protocol=="tcp" else "Get-NetUDPEndpoint")+f" | Where-Object {{$_.LocalPort -eq {p.local} -and $_.LocalAddress -in @({addrs})}} | Select-Object -ExpandProperty LocalAddress; exit 0"
    bound=set(run(["powershell.exe","-NoProfile","-NonInteractive","-Command",cmd],timeout=15).splitlines())
    if bound.intersection(("0.0.0.0",TUNNEL_PC)):return True
    if p.protocol=="tcp" and "::" in bound:
        try:
            with socket.create_connection((TUNNEL_PC,p.local),timeout=2):pass
            return True
        except OSError:return False
    return False

def tunnel_connected():
    try: run(["ping.exe","-n","1","-w","1500",TUNNEL_VM],timeout=5); return True
    except Exception: return False

def firewall(p,enable):
    # The only code elevated is this exact scoped firewall helper. No stored password.
    script=ROOT/"firewall.ps1"
    args=f'-NoProfile -NonInteractive -File "{script}" -Action {"add" if enable else "remove"} -Protocol {p.protocol} -PublicPort {p.public} -LocalPort {p.local}'
    cmd=f"$p=Start-Process -FilePath powershell.exe -ArgumentList '{args.replace(chr(39),chr(39)*2)}' -Verb RunAs -WindowStyle Hidden -Wait -PassThru; exit $p.ExitCode"
    run(["powershell.exe","-NoProfile","-NonInteractive","-Command",cmd],timeout=120)

def enable_profile(p):
    if not tunnel_connected(): raise RuntimeError("WireGuard is disconnected.")
    r=ssh("status",p)
    if r["status"]!="off": raise RuntimeError("Mapping is active or partial. Refresh or disable before enabling.")
    if any(x["protocol"]==p.protocol and x["public"]==p.public for x in ssh("list")):
        raise RuntimeError("That public port is already assigned. Disable the existing mapping first.")
    client=cloud_client(); cloud_rules(client) # fails before applying any change
    old_cloud=cloud_has(client,p)
    try:
        firewall(p,True)
        # Cloud ingress first, but forwarding remains blocked until exact VM gate is applied.
        cloud_change(client,p,True)
        if ssh("enable",p)["status"]!="active": raise RuntimeError("Relay forwarding not verified.")
        if not cloud_has(client,p): raise RuntimeError("Oracle ingress not verified.")
    except Exception as e:
        problems=[]
        try: ssh("disable",p)
        except Exception as err: problems.append(f"VM rollback: {err}")
        if not old_cloud:
            try: cloud_change(client,p,False)
            except Exception as err: problems.append(f"Cloud rollback: {err}")
        try: firewall(p,False)
        except Exception as err: problems.append(f"Windows cleanup: {err}")
        raise RuntimeError(str(e)+("; "+ "; ".join(problems) if problems else " (rolled back)"))
    try:
        ready=listening(p)
    except Exception:
        return "Forwarding enabled; game listener could not be checked. Use Check game server."
    if not ready:
        return f"Forwarding enabled; waiting for server on {p.protocol.upper()} {p.local}. Start the game and check again."
    if p.protocol=="tcp":
        try:
            with socket.create_connection((JOIN_HOST,p.public),timeout=4): pass
            return "Enabled. TCP connection to public endpoint passed."
        except OSError:
            return "Forwarding enabled; TCP public test failed. Check server and firewall. Disable if not needed."
    return "Forwarding enabled; UDP requires a game-client test."

def disable_profile(p):
    # Close live forwarding first, even if OCI login expired. Never claim disabled on uncertainty.
    failures=[]
    try:
        if ssh("disable",p)["status"]!="off": raise RuntimeError("Forwarding still active.")
    except Exception as e: failures.append("VM not verified: "+str(e))
    try: cloud_change(cloud_client(),p,False)
    except Exception as e: failures.append("Oracle rule cleanup: "+str(e))
    try: firewall(p,False)
    except Exception as e: failures.append("Windows cleanup: "+str(e))
    if failures: return "Attention: "+"; ".join(failures)
    return "Disabled. VM forwarding, OCI ingress and Windows rule removed."

def login(region=None,auto_browser=False):
    if not OCI_CLI.exists(): raise RuntimeError("OCI CLI was not found.")
    # Credentials are handled by Oracle's standard browser login. No token copied to app logs.
    CONFIG.parent.mkdir(parents=True,exist_ok=True)
    command=[str(OCI_CLI.with_name("python.exe")),str(ROOT/"login_cli.py"),"session","authenticate","--region",region or REGION,"--profile-name",PROFILE,"--config-location",str(CONFIG),"--token-location",str(CONFIG.parent/"tokens"),"--session-expiration-in-minutes","60"]
    env=os.environ.copy()
    if auto_browser:env["GAMERELAY_OPEN_LOGIN_BROWSER"]="1"
    else:env.pop("GAMERELAY_OPEN_LOGIN_BROWSER",None)
    return subprocess.Popen(command,creationflags=subprocess.CREATE_NEW_CONSOLE,env=env)

