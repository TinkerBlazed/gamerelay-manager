"""Saved game groups; never publish on save."""
from dataclasses import dataclass
import hashlib, json, os, re, socket
from pathlib import Path
import relay_core as c

FILE=c.DATA/"game_profiles.json"

@dataclass(frozen=True)
class Game:
    name:str
    members:tuple
    note:str=""
    source:str=""
    def __post_init__(self):
        if not self.name.strip() or len(self.name)>55:raise ValueError("Enter a name (1–55 characters).")
        if not 1<=len(self.members)<=8:raise ValueError("Provide 1–8 game port mappings.")
        if len({(p.protocol,p.public) for p in self.members})!=len(self.members):raise ValueError("Duplicate public port within profile.")
    @property
    def tag(self):
        return "game-"+hashlib.sha256("|".join(p.tag for p in self.members).encode()).hexdigest()[:16]
    @property
    def address(self):return self.members[0].address
    @property
    def port_summary(self):
        if len(self.members)==1:return f"{self.members[0].protocol.upper()} {self.members[0].public}"
        if len({p.public for p in self.members})==1:return f"TCP/UDP {self.members[0].public}"
        return f"{len(self.members)} ports"
    @property
    def mapping_summary(self):
        return "\n".join(f"{p.protocol.upper()} {p.public} → {c.TUNNEL_PC}:{p.local}" for p in self.members)
    def as_json(self):
        return {"name":self.name,"ports":[{"protocol":p.protocol,"public":p.public,"local":p.local} for p in self.members],"note":self.note,"source":self.source}

def game(name,ports,note="",source=""):
    return Game(name,tuple(c.Profile(name,proto,pub,local) for proto,pub,local in ports),note,source)

PRESETS=[
 game("Minecraft Java",[("tcp",25565,25565)],"Default Java dedicated server port.","https://www.minecraft.net/en-us/download/server"),
 game("Minecraft Bedrock",[("udp",19132,19132)],"Default IPv4 Bedrock server port.","https://www.minecraft.net/en-us/download/server/bedrock"),
 game("BeamMP",[("tcp",30814,30814),("udp",30814,30814)],"BeamMP server requires both protocols.","https://docs.beammp.com/FAQ/server-faq/"),
 game("Terraria",[("tcp",7777,7777)],"Dedicated server default; confirm configured port.","https://forums.terraria.org/index.php?threads%2Fhow-to-host-a-terraria-server.103%2F="),
 game("FiveM (GTA V)",[("tcp",30120,30120),("udp",30120,30120)],"Requires a configured FXServer, not ordinary GTA Online.","https://docs.fivem.net/docs/server-manual/setting-up-a-server-vanilla/"),
 game("Palworld",[("udp",8211,8211)],"Dedicated server gameplay. Admin/RCON excluded.","https://docs.palworldgame.com/settings-and-operation/arguments/"),
 game("Rust",[("udp",28015,28015),("udp",28017,28017)],"Game and query; assumes RCON 28016. RCON and Rust+ excluded.","https://wiki.facepunch.com/rust/Creating-a-server"),
 game("Project Zomboid",[("udp",16261,16261),("udp",16262,16262)],"Game and direct connection ports (verify server build).","https://theindiestone.com/forums/topic/103383-dedicated-server-wont-start-or-friends-cant-join-a-checklist-of-the-usual-causes/"),
 game("Unturned",[("udp",27015,27015),("udp",27016,27016)],"Query and game traffic; server code/Fake IP may not need relay.","https://docs.smartlydressedgames.com/en/latest/servers/port-forwarding.html"),
 game("Space Engineers",[("udp",27019,27019)],"Set server listen port to 27019 (default 27016 overlaps Unturned).","https://www.spaceengineersgame.com/dedicated-servers/"),
]
def validate_games(games):
    used={}
    for g in games:
        for p in g.members:
            k=(p.protocol,p.public)
            if k in used:raise ValueError(f"{p.protocol.upper()} {p.public} overlaps {used[k]}. Use a distinct port.")
            used[k]=g.name

def load_games():
    if FILE.exists():
        rows=json.loads(FILE.read_text(encoding="utf-8"))
        return [game(x["name"],[(p["protocol"],p["public"],p["local"]) for p in x["ports"]],x.get("note",""),x.get("source","")) for x in rows]
    # New installation starts with generic profiles, all disabled.
    current=list(PRESETS)
    save_games(current)
    return current

def save_games(games):
    validate_games(games)
    FILE.parent.mkdir(parents=True,exist_ok=True)
    temp=FILE.with_suffix(".tmp")
    temp.write_text(json.dumps([g.as_json() for g in games],indent=2),encoding="utf-8")
    os.replace(temp,FILE)

def state(g,remote,cloud):
    results=[]
    for p in g.members:
        vm=None if remote is None else next((r["status"] for r in remote if (r["protocol"],r["public"],r["local"])==(p.protocol,p.public,p.local)),"off")
        cl=None if cloud is None else p.tag in cloud
        results.append((vm,cl))
    if all(vm=="active" and cl is True for vm,cl in results):return "Enabled","good"
    if all(vm=="off" and cl is False for vm,cl in results):return "Disabled","neutral"
    if all(vm=="off" for vm,cl in results):
        return ("Off / OCI unknown" if cloud is None else "Off / OCI rules remain"),"warn"
    if remote is None:return "Unknown / refresh","warn"
    n=sum(vm=="active" and cl is True for vm,cl in results)
    return f"Partial / {n} of {len(results)} verified","warn"

def missing_listeners(g):
    return [f"{p.protocol.upper()} {p.local}" for p in g.members if not c.listening(p)]

def firewall_group(g,enable):
    script=c.ROOT/"firewall-group.ps1"
    mapping=",".join(f"{p.protocol}:{p.public}:{p.local}" for p in g.members)
    args=f'-NoProfile -NonInteractive -File "{script}" -Action {"add" if enable else "remove"} -Mappings "{mapping}"'
    cmd=f"$p=Start-Process -FilePath powershell.exe -ArgumentList '{args.replace(chr(39),chr(39)*2)}' -Verb RunAs -WindowStyle Hidden -Wait -PassThru; exit $p.ExitCode"
    c.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",cmd],timeout=180)

def enable_game(g):
    if len(g.members)==1:return c.enable_profile(g.members[0])
    if not c.tunnel_connected():raise RuntimeError("WireGuard is disconnected.")
    remote=c.ssh("list")
    if any((r["protocol"],r["public"]) in {(p.protocol,p.public) for p in g.members} for r in remote):
        raise RuntimeError("One or more mappings already exist. Disable or refresh before enabling this game.")
    client=c.cloud_client();c.cloud_rules(client)
    if any(c.cloud_has(client,p) for p in g.members):raise RuntimeError("An Oracle rule remains. Disable this profile first.")
    try:
        firewall_group(g,True)
        for p in g.members:c.cloud_change(client,p,True)
        for p in g.members:
            if c.ssh("enable",p)["status"]!="active":raise RuntimeError("VM forwarding verification failed.")
        if not all(c.cloud_has(client,p) for p in g.members):raise RuntimeError("Oracle rules not verified.")
    except Exception as e:
        errors=[]
        for p in g.members:
            try:c.ssh("disable",p)
            except Exception as er:errors.append(str(er))
        for p in g.members:
            try:c.cloud_change(client,p,False)
            except Exception as er:errors.append(str(er))
        try:firewall_group(g,False)
        except Exception as er:errors.append(str(er))
        raise RuntimeError(str(e)+(" (rolled back)" if not errors else "; cleanup attention: "+"; ".join(errors)))
    try:
        missing=missing_listeners(g)
    except Exception:
        return "Forwarding enabled; game listeners could not be checked. Use Check game server."
    if missing:
        return "Forwarding enabled; waiting for server on "+", ".join(missing)+"."
    return f"Enabled all {len(g.members)} mappings. Use the actual game client to verify play."

def disable_game(g):
    if len(g.members)==1:return c.disable_profile(g.members[0])
    errors=[]
    for p in g.members:
        try:
            if c.ssh("disable",p)["status"]!="off":raise RuntimeError("VM mapping remains.")
        except Exception as e:errors.append("VM "+p.tag+": "+str(e))
    try:
        client=c.cloud_client()
        for p in g.members:
            try:c.cloud_change(client,p,False)
            except Exception as e:errors.append("OCI "+p.tag+": "+str(e))
    except Exception as e:errors.append("OCI cleanup: "+str(e))
    try:firewall_group(g,False)
    except Exception as e:errors.append("Windows cleanup: "+str(e))
    return "Attention: "+"; ".join(errors) if errors else f"Disabled all {len(g.members)} game mappings."

