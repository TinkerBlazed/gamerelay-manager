"""Machine-local settings. Never package this file's runtime data or credential files."""
from __future__ import annotations
import ipaddress, json, os, re, threading, queue, urllib.request, urllib.parse
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

ROOT=Path(__file__).resolve().parent
DATA=Path(os.environ.get("LOCALAPPDATA",str(Path.home()/".local/share")))/"GameRelayManager"
FILE=DATA/"settings.json"

def validate(values):
    def field(name):
        value=values.get(name)
        if not isinstance(value,str) or not value.strip():raise ValueError("Missing "+name.replace("_"," "))
        return value.strip()
    ip=ipaddress.IPv4Address(field("public_ip"))
    if not ip.is_global or ip.is_multicast:
        raise ValueError("Use the VM's public IPv4 address.")
    host=values.get("join_host","").strip().lower() or str(ip)
    if host!=str(ip) and not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.duckdns\.org",host):
        raise ValueError("Enter your own DuckDNS hostname, or leave blank to use the VM IP.")
    region=field("region")
    if not re.fullmatch(r"[a-z][a-z0-9-]{3,40}-[0-9]+",region):raise ValueError("Enter the OCI region identifier.")
    sl=field("security_list")
    if not re.fullmatch(r"ocid1\.securitylist\.oc1\.[a-z0-9-]+\.[a-z0-9]+",sl):raise ValueError("Enter your dedicated security list OCID.")
    name=field("security_name")
    if len(name)>128 or any(ord(x)<32 for x in name):raise ValueError("Invalid security list name.")
    paths={}
    for key in ("ssh_key","known_hosts"):
        path=Path(field(key)).expanduser()
        if not path.is_absolute() or not path.is_file(): raise ValueError("Choose your existing "+key.replace("_"," ")+" file.")
        if any(c in str(path) for c in ('"','\n','\r')):raise ValueError("Invalid file path.")
        paths[key]=str(path.resolve())
    result=dict(public_ip=str(ip),join_host=host,region=region,security_list=sl,security_name=name,**paths)
    tenancy=values.get("tenancy","")
    if tenancy:
        if not isinstance(tenancy,str) or not re.fullmatch(r"ocid1\.tenancy\.oc1\.\.[a-z0-9]+",tenancy):raise ValueError("Invalid Oracle tenancy identity.")
        result["tenancy"]=tenancy
    return result

def load():
    return validate(json.loads(FILE.read_text(encoding="utf-8")))

def save(cfg):
    cfg=validate(cfg)
    DATA.mkdir(parents=True,exist_ok=True)
    tmp=FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg,indent=2)+"\n",encoding="utf-8")
    os.replace(tmp,FILE)

def duckdns_update(host,ip,token):
    # The documented DuckDNS HTTPS request uses a token in its query string.
    # Never log requests, exception URLs, or tokens. No token is saved.
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.duckdns\.org",host):raise ValueError("Enter a valid DuckDNS domain.")
    ip=str(ipaddress.IPv4Address(ip))
    if not token or len(token)>200:raise ValueError("Enter the DuckDNS account token.")
    q=urllib.parse.urlencode(dict(domains=host.split(".")[0],token=token,ip=ip))
    try:
        # Reject redirects rather than sending a credential-bearing request elsewhere.
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*args,**kwargs):return None
        opener=urllib.request.build_opener(NoRedirect)
        with opener.open("https://www.duckdns.org/update?"+q,timeout=15) as response:
            return response.read(100).decode("ascii").strip()=="OK"
    except Exception:
        return False

def acquire_lock():
    """Hold one per-user manager instance, so settings cannot change under a live UI."""
    import msvcrt
    DATA.mkdir(parents=True,exist_ok=True)
    handle=open(DATA/"manager.lock","a+b")
    try:
        if handle.tell()==0:handle.write(b"0");handle.flush()
        handle.seek(0)
        msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        return handle
    except OSError:
        handle.close()
        raise RuntimeError("GameRelay Manager is already open. Close it before reconfiguration.")

def can_reconfigure(existing):
    # Ensure old forwarding can be managed before letting settings change.
    import relay_core as c
    c.configure(existing)
    if c.ssh("list"):raise RuntimeError("Disable all existing VM mappings before reconfiguring.")
    client=c.cloud_client()
    if any((r.description or "").startswith("grmgr:") for r in c.cloud_rules(client).data.ingress_security_rules):
        raise RuntimeError("Remove remaining GameRelay cloud rules before reconfiguring.")

def load_or_setup(force=False,manual=False):
    existing={}
    if FILE.exists():
        try:
            existing=load()
            if not force:return existing
            can_reconfigure(existing)
        except Exception:
            # Do not lose the original target if it cannot be verified.
            messagebox.showerror("GameRelay setup","Existing settings could not be safely changed. Reconnect the original relay and disable all profiles first. See SETUP.html for recovery.")
            return None
    if not FILE.exists() and not manual:
        from relay_wizard import run, MANUAL
        result=run()
        if result is not MANUAL:return result
    root=tk.Tk();root.title("GameRelay Manager - first-run setup");root.geometry("750x715");root.minsize(710,680)
    style=ttk.Style(root)
    if "vista" in style.theme_names():style.theme_use("vista")
    frame=ttk.Frame(root,padding=20);frame.pack(fill="both",expand=True);frame.columnconfigure(1,weight=1)
    ttk.Label(frame,text="Connect your own game relay",font=("Segoe UI Semibold",20)).grid(row=0,column=0,columnspan=3,sticky="w")
    ttk.Label(frame,text="1. Create a dedicated Ubuntu VM.  2. Pair WireGuard.  3. Set a join address.\n4. Enter your VM and SSH details here.  5. Connect Oracle in the manager.",wraplength=680).grid(row=1,column=0,columnspan=3,sticky="w",pady=(8,8))
    ttk.Button(frame,text="Open step-by-step setup guide",command=lambda:os.startfile(str(ROOT/"SETUP.html"))).grid(row=2,column=0,columnspan=3,sticky="w",pady=(0,14))
    defaults={"known_hosts":str(Path.home()/".ssh"/"known_hosts")}
    specs=[("public_ip","Oracle public IPv4"),("join_host","DuckDNS hostname (optional)"),("region","OCI region identifier"),("security_list","Dedicated security list OCID"),("security_name","Security list display name"),("ssh_key","SSH private key file (path only)"),("known_hosts","Verified known_hosts file")]
    inputs={}
    for row,(key,label) in enumerate(specs,3):
        ttk.Label(frame,text=label).grid(row=row,column=0,sticky="w",pady=7,padx=(0,10))
        v=tk.StringVar(value=existing.get(key,defaults.get(key,"")));inputs[key]=v
        ttk.Entry(frame,textvariable=v,width=42).grid(row=row,column=1,sticky="ew",pady=5)
        if key in ("ssh_key","known_hosts"):
            def select(v=v):
                value=filedialog.askopenfilename(parent=root)
                if value:v.set(value)
            ttk.Button(frame,text="Browse",command=select).grid(row=row,column=2,padx=(8,0))
    feedback=ttk.Label(frame,text="The application does not use anyone else's cloud account or domains.",wraplength=675)
    feedback.grid(row=11,column=0,columnspan=3,sticky="ew",pady=(10,8))
    q=queue.Queue()
    def poll():
        try:
            result=q.get_nowait()
            messagebox.showinfo("DuckDNS",result,parent=root)
            dns_button.configure(state="normal")
        except queue.Empty:pass
        root.after(100,poll)
    def dns():
        host=inputs["join_host"].get().strip().lower(); ip=inputs["public_ip"].get().strip()
        if not host or not ip:messagebox.showwarning("DuckDNS","Enter your domain and the Oracle VM IP first.",parent=root);return
        token=simpledialog.askstring("DuckDNS","Enter your own DuckDNS token. It is used once over HTTPS and not saved.",show="*",parent=root)
        if not token:return
        if not messagebox.askyesno("Update domain","Point "+host+" to "+ip+"? This updates your DuckDNS record.",parent=root):return
        dns_button.configure(state="disabled")
        def worker():
            try: ok=duckdns_update(host,ip,token)
            except ValueError: ok=False
            q.put("Record update accepted. DNS propagation may take time." if ok else "Update not verified. Check your domain and token on DuckDNS.")
        threading.Thread(target=worker,daemon=True).start()
    dns_button=ttk.Button(frame,text="Update my DuckDNS record",command=dns)
    dns_button.grid(row=10,column=1,sticky="w",pady=(8,0))
    accepted=tk.BooleanVar(value=False)
    ttk.Checkbutton(frame,text="This security list belongs to my dedicated relay VM/subnet.",variable=accepted).grid(row=12,column=0,columnspan=3,sticky="w",pady=(4,10))
    result=[]
    def finish():
        try:
            if not accepted.get():raise ValueError("Confirm this security list is dedicated to the relay.")
            cfg=validate({k:v.get() for k,v in inputs.items()})
            save(cfg)
            result.append(cfg);root.destroy()
        except (ValueError,OSError) as e:feedback.configure(text=str(e))
    ttk.Button(frame,text="Save and open manager",command=finish).grid(row=13,column=1,sticky="e")
    ttk.Button(frame,text="Cancel",command=root.destroy).grid(row=13,column=2,sticky="e",padx=(10,0))
    root.after(100,poll);root.mainloop()
    return result[0] if result else None
