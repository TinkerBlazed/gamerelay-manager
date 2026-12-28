"""Windows-only local setup operations. Secrets stay in restricted local files."""
from __future__ import annotations
import ctypes, ctypes.wintypes as w, csv, json, os, re, subprocess, time, urllib.request
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization as ser
import relay_core as core
from relay_provision import SetupError, KEY_RE, ipv4

ROOT=Path(__file__).resolve().parent
PROGRAM=Path(os.environ.get("ProgramFiles",r"C:\Program Files"))
SYSTEM=Path(os.environ.get("SystemRoot",r"C:\Windows"))/"System32"
WG=PROGRAM/"WireGuard"/"wg.exe"
WG_UI=WG.with_name("wireguard.exe")
SSH=SYSTEM/"OpenSSH"/"ssh.exe"
PW=SYSTEM/"WindowsPowerShell"/"v1.0"/"powershell.exe"

def command(args,timeout=30,input=None):
    try:
        argv=[str(x) for x in args]
        env=os.environ.copy()
        if Path(argv[0]).name.lower()=="powershell.exe":
            # A caller running PowerShell 7 may have inherited its module path.
            env.pop("PSModulePath",None)
            if "-Command" in argv:
                idx=argv.index("-Command")+1;argv[idx]="$ErrorActionPreference='Stop'; "+argv[idx]
        p=subprocess.run(argv,input=input,capture_output=True,timeout=timeout,creationflags=core.CREATE_NO_WINDOW,env=env)
    except (OSError,subprocess.TimeoutExpired):raise SetupError("A required local command was unavailable or timed out.") from None
    if p.returncode:raise SetupError("A local command failed. Review Windows requirements or UAC, then resume.")
    return p.stdout

def private_dir(path):
    path=Path(path);path.mkdir(parents=True,exist_ok=True)
    if path.is_symlink() or path.resolve()!=path.absolute():raise SetupError("Setup directory must be a normal local directory.")
    sid=list(csv.reader(command([SYSTEM/"whoami.exe","/user","/fo","csv","/nh"]).decode("utf-8",errors="replace").splitlines()))[0][-1]
    if not re.fullmatch(r"S-1-[0-9-]+",sid):raise SetupError("Could not verify the Windows account SID.")
    command([SYSTEM/"icacls.exe",path,"/inheritance:r","/grant:r",f"*{sid}:(OI)(CI)F","*S-1-5-18:(OI)(CI)F","*S-1-5-32-544:(OI)(CI)F"])
    acl=command([PW,"-NoProfile","-NonInteractive","-Command",f"([System.IO.Directory]::GetAccessControl({psquote(path)})).Access | ForEach-Object {{$_.IdentityReference.Translate([System.Security.Principal.SecurityIdentifier]).Value}}"])
    if set(acl.decode("utf-8-sig",errors="replace").splitlines())- {sid,"S-1-5-18","S-1-5-32-544"}:
        raise SetupError("Unexpected access entries on setup key directory.")
    return path

class Blob(ctypes.Structure):
    _fields_=[("size",w.DWORD),("data",ctypes.POINTER(ctypes.c_ubyte))]

def protected(data,description="GameRelay",machine=False,decrypt=False):
    """DPAPI protects the user's key and the service config at rest; no secret on command line."""
    crypt=ctypes.WinDLL("crypt32",use_last_error=True)
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    kernel.LocalFree.argtypes=[w.HLOCAL];kernel.LocalFree.restype=w.HLOCAL
    buf=(ctypes.c_ubyte*len(data)).from_buffer_copy(data)
    source=Blob(len(data),buf);target=Blob()
    flags=1 | (4 if machine else 0)
    if decrypt:
        desc=w.LPWSTR()
        crypt.CryptUnprotectData.argtypes=[ctypes.POINTER(Blob),ctypes.POINTER(w.LPWSTR),ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,w.DWORD,ctypes.POINTER(Blob)]
        ok=crypt.CryptUnprotectData(ctypes.byref(source),ctypes.byref(desc),None,None,None,1,ctypes.byref(target))
        if desc:kernel.LocalFree(ctypes.cast(desc,w.HLOCAL))
    else:
        crypt.CryptProtectData.argtypes=[ctypes.POINTER(Blob),w.LPCWSTR,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,w.DWORD,ctypes.POINTER(Blob)]
        ok=crypt.CryptProtectData(ctypes.byref(source),description,None,None,None,flags,ctypes.byref(target))
    if not ok:raise SetupError("Windows DPAPI could not protect or unlock the setup key.")
    try:return ctypes.string_at(target.data,target.size)
    finally:kernel.LocalFree(ctypes.cast(target.data,w.HLOCAL))

def requirements():
    return {"Windows OpenSSH Client":SSH.is_file(),"WireGuard":WG.is_file() and WG_UI.is_file()}

def install_requirements(report):
    if not SSH.is_file():
        report("Installing Windows OpenSSH Client; approve the Windows administrator prompt")
        elevate("Add-WindowsCapability -Online -Name OpenSSH.Client~~~~0.0.1.0 | Out-Null")
    if not (WG.is_file() and WG_UI.is_file()):
        report("Installing official WireGuard via WinGet")
        # Visible setup is intentional: the user chose this action and can decline prompts.
        proc=subprocess.Popen(["winget.exe","install","--id","WireGuard.WireGuard","--exact","--source","winget"],creationflags=subprocess.CREATE_NEW_CONSOLE)
        if proc.wait(timeout=300):raise SetupError("WireGuard installation did not complete.")
    if not all(requirements().values()):raise SetupError("A prerequisite remains missing. Install the official package or restart Windows and recheck.")

def elevate(code):
    # Controlled fixed scripts; quote every path and never send key bytes as arguments.
    encoded=__import__("base64").b64encode(("$ErrorActionPreference='Stop'; "+code).encode("utf-16-le")).decode()
    command([PW,"-NoProfile","-NonInteractive","-Command",
            f"$p=Start-Process -FilePath powershell.exe -ArgumentList '-NoProfile -NonInteractive -EncodedCommand {encoded}' -Verb RunAs -WindowStyle Hidden -Wait -PassThru; exit $p.ExitCode"],timeout=300)

def psquote(path):return "'"+str(path).replace("'","''")+"'"

def current_ip():
    try:
        with urllib.request.urlopen("https://api.ipify.org/",timeout=12) as result:
            return ipv4(result.read(64).decode("ascii").strip())
    except Exception:raise SetupError("Public IP lookup failed. Enter your current public IPv4 or temporarily connect through the intended network.") from None

def tunnel_service():
    out=command([PW,"-NoProfile","-NonInteractive","-Command",
      "$s=Get-CimInstance Win32_Service -Filter \"Name='WireGuardTunnel`$gamerelay'\"; if($s){$s | Select-Object PathName,State | ConvertTo-Json -Compress}"])
    return json.loads(out.decode("utf-8-sig")) if out.strip() else None

def owns_service(service,path):
    if not service:return False
    commandline=service.get("PathName","")
    return bool(re.fullmatch(r'"?'+re.escape(str(WG_UI))+r'"?\s+"?/tunnelservice"?\s+"?'+re.escape(str(path))+r'"?\s*',commandline,re.I))

def preflight(path=None):
    if not all(requirements().values()):raise SetupError("Install Windows OpenSSH Client and WireGuard first.")
    service=tunnel_service()
    if service and (path is None or not owns_service(service,path)):
        raise SetupError("A gamerelay tunnel already exists; existing tunnels will not be changed.")
    if not service:
        existing=command([PW,"-NoProfile","-NonInteractive","-Command",
            "$i=Get-NetIPAddress -AddressFamily IPv4 -ErrorAction Stop | Where-Object IPAddress -eq '10.77.88.2'; $r=Get-NetRoute -AddressFamily IPv4 -ErrorAction Stop | Where-Object DestinationPrefix -eq '10.77.88.1/32'; if($i -or $r){'conflict'}"])
        if existing.strip():raise SetupError("The private GameRelay tunnel address is already in use. Do not disrupt another VPN.")

def keys(path):
    path=private_dir(path)
    ssh=path/"identity"
    if ssh.exists():
        private=ser.load_ssh_private_key(ssh.read_bytes(),password=None)
        if not isinstance(private,Ed25519PrivateKey):raise SetupError("Unexpected setup SSH key type.")
    else:
        private=Ed25519PrivateKey.generate()
        ssh.write_bytes(private.private_bytes(ser.Encoding.PEM,ser.PrivateFormat.OpenSSH,ser.NoEncryption()))
    pub=private.public_key().public_bytes(ser.Encoding.OpenSSH,ser.PublicFormat.OpenSSH).decode("ascii")
    secret=path/"wg-private.dpapi"
    if secret.exists():wg=protected(secret.read_bytes(),decrypt=True).decode("ascii").strip()
    else:
        wg=command([WG,"genkey"]).decode("ascii").strip()
        if not KEY_RE.fullmatch(wg):raise SetupError("Invalid generated WireGuard key.")
        secret.write_bytes(protected(wg.encode("ascii")))
    if not KEY_RE.fullmatch(wg):raise SetupError("Invalid saved WireGuard key.")
    wgpub=command([WG,"pubkey"],input=(wg+"\n").encode()).decode("ascii").strip()
    if not KEY_RE.fullmatch(wgpub):raise SetupError("Invalid WireGuard public key.")
    return ssh,pub,wg,wgpub

def configure_tunnel(path,j,ip,host,server,secret,report):
    path=private_dir(path)
    config=path/"gamerelay.conf.dpapi"
    preflight(config)
    known=path/"known_hosts"
    entry=f"{ip} ssh-ed25519 {host}\n"
    if known.exists() and known.read_text(encoding="ascii")!=entry:
        raise SetupError("Existing pinned host key differs. Inspect Oracle before replacing it.")
    known.write_text(entry,encoding="ascii")
    service=tunnel_service()
    desired=f"[Interface]\nPrivateKey = {secret}\nAddress = 10.77.88.2/30\n\n[Peer]\nPublicKey = {server}\nEndpoint = {ip}:51820\nAllowedIPs = 10.77.88.1/32\nPersistentKeepalive = 25\n"
    # If the install result is uncertain, compare the exact protected config and service
    # path before altering anything.
    if config.exists():
        if protected(config.read_bytes(),decrypt=True).decode()!=desired:raise SetupError("Existing tunnel configuration differs; do not overwrite it.")
    elif service:raise SetupError("Existing tunnel has no matching protected configuration.")
    if not service:
        if not config.exists():config.write_bytes(protected(desired.encode(),description="gamerelay",machine=True))
        j.set("local_tunnel_path",str(config))
        report("Installing restricted WireGuard tunnel; approve the Windows administrator prompt")
        elevate(f"& {psquote(WG_UI)} /installtunnelservice {psquote(config)}; if($LASTEXITCODE -ne 0){{exit $LASTEXITCODE}}")
    service=tunnel_service()
    if not owns_service(service,config):raise SetupError("WireGuard service installation could not be verified.")
    j.set("local_tunnel_path",str(config))
    if service.get("State")!="Running":
        elevate("Start-Service -Name 'WireGuardTunnel\x24gamerelay'")
    settings=dict(public_ip=ip,join_host=ip,region=j.plan.region,security_list=j.data["resources"]["security"],
                  security_name=f"GameRelay-{j.id[:10]}-security",ssh_key=str(path/"identity"),known_hosts=str(known),tenancy=j.plan.tenancy)
    report("Checking the authenticated SSH relay and private tunnel (no public game ports)")
    core.configure(settings)
    end=time.monotonic()+60
    while time.monotonic()<end:
        try:
            if core.tunnel_connected() and core.ssh("list")==[]:
                expected=j.data["wg_public"]
                handshakes=core.run(core.SSH+["sudo","wg","show","gamerelay","latest-handshakes"]).splitlines()
                if any(len(x.split())==2 and x.split()[0]==expected and x.split()[1].isdigit() and 0<=time.time()-int(x.split()[1])<180 for x in handshakes):
                    return settings
        except Exception:pass
        time.sleep(3)
    raise SetupError("Tunnel or pinned SSH check failed. No game ports opened; reconnect on the reviewed network and resume.")

def cleanup_tunnel(j,path):
    path=Path(path)/"gamerelay.conf.dpapi"
    service=tunnel_service()
    if not service:return
    if j.data.get("local_tunnel_path")!=str(path) or not owns_service(service,path):
        raise SetupError("Existing WireGuard tunnel is not owned by this setup; not removed.")
    elevate(f"& {psquote(WG_UI)} /uninstalltunnelservice gamerelay; if($LASTEXITCODE -ne 0){{exit $LASTEXITCODE}}")
    if tunnel_service():raise SetupError("Tunnel service removal not verified.")
