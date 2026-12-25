"""GameRelay Manager v0.1. Windows-style UI, reuses the verified relay backend."""
import ctypes
from ctypes import wintypes
import queue, socket, threading, time, tkinter as tk
from tkinter import ttk, messagebox
import winreg
import relay_core as c
import relay_catalog as cat

class HIGHCONTRAST(ctypes.Structure):
    _fields_=[("cbSize",wintypes.UINT),("dwFlags",wintypes.DWORD),("lpszDefaultScheme",wintypes.LPWSTR)]

def system_theme():
    try:
        hc=HIGHCONTRAST();hc.cbSize=ctypes.sizeof(hc)
        if ctypes.windll.user32.SystemParametersInfoW(0x42,hc.cbSize,ctypes.byref(hc),0) and hc.dwFlags&1:
            return "contrast"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return "dark" if winreg.QueryValueEx(key,"AppsUseLightTheme")[0]==0 else "light"
    except Exception:return "light"

def syscolor(i):
    n=ctypes.windll.user32.GetSysColor(i)
    return f"#{n&255:02x}{(n>>8)&255:02x}{(n>>16)&255:02x}"

def palette(theme):
    if theme=="contrast":
        bg=syscolor(15);surface=syscolor(5);text=syscolor(8);accent=syscolor(13);accent_text=syscolor(14)
        return dict(bg=bg,surface=surface,subtle=bg,text=text,muted=text,border=text,accent=accent,accent_text=accent_text,hover=bg,selected=accent,selected_text=accent_text,good=text,warn=text,bad=text,disabled=syscolor(17),track=bg)
    if theme=="dark":
        return dict(bg="#202020",surface="#292929",subtle="#303030",text="#F4F4F4",muted="#B8B8B8",border="#424242",accent="#60CDFF",accent_text="#102832",hover="#383838",selected="#16465B",selected_text="#F4F4F4",good="#76D9A1",warn="#FFD479",bad="#FF9C99",disabled="#929292",track="#3B3B3B")
    return dict(bg="#F3F3F3",surface="#FFFFFF",subtle="#F8F8F8",text="#202020",muted="#585858",border="#D9D9D9",accent="#0067C0",accent_text="#FFFFFF",hover="#EBEBEB",selected="#DCEEF8",selected_text="#12324A",good="#116A3A",warn="#8A5500",bad="#A4262C",disabled="#777777",track="#DADADA")

def mapping_status(profile, remote, cloud):
    if isinstance(profile,cat.Game):return cat.state(profile,remote,cloud)
    vm=None if remote is None else next((x["status"] for x in remote if (x["protocol"],x["public"],x["local"])==(profile.protocol,profile.public,profile.local)),"off")
    cloud_state=None if cloud is None else profile.tag in cloud
    if vm=="active" and cloud_state is True:return "Enabled","good"
    if vm=="off" and cloud_state is False:return "Disabled","neutral"
    if vm=="off" and cloud_state is None:return "Off / OCI unknown","warn"
    if vm=="off" and cloud_state:return "Off / OCI rule remains","warn"
    if vm is None:return "Unknown / refresh","warn"
    return ("Partial" if vm=="partial" else "VM active")+" / "+("OCI unknown" if cloud_state is None else "OCI open" if cloud_state else "OCI closed"),"warn"

def dns_verified():
    try:
        results={x[4][0] for x in socket.getaddrinfo(c.JOIN_HOST,None,socket.AF_INET,socket.SOCK_STREAM)}
        return results=={c.PUBLIC_IP}
    except OSError:return False

class App(tk.Tk):
    def __init__(self, *, refresh_on_start=True, theme_override=None):
        super().__init__()
        self.title("GameRelay Manager")
        try:self.iconbitmap(str(c.ROOT/'relay-manager.ico'))
        except tk.TclError:pass
        self.geometry("1040x730");self.minsize(760,700)
        self.profiles=cat.load_games()
        self.busy=False;self.answers=queue.Queue();self.remote=None;self.cloud=None;self.tunnel=None;self.dns=None;self.listener_state={}
        self.mode=theme_override or system_theme();self.theme_override=theme_override
        self.pal={};self.theme(self.mode)
        self.protocol("WM_DELETE_WINDOW",self.close)
        self.body=ttk.Frame(self,padding=(22,18,22,16));self.body.pack(fill="both",expand=True)
        self.body.columnconfigure(0,weight=1);self.body.rowconfigure(2,weight=1)
        self.build_header()
        self.build_summary()
        self.build_content()
        self.build_footer()
        self.controls=[self.login_button,self.refresh_button,self.new_button,self.edit_button,self.remove_button,self.primary_button,self.check_button,self.copy_button]
        self.build_rows()
        self.bind("<Configure>",self.resize)
        self.bind("<F5>",lambda _:self.refresh())
        self.after_idle(self.titlebar)
        self.after_idle(self.layout)
        self.after(100,self.tick)
        self.after(1800,self.watch_theme)
        if refresh_on_start:self.after(20,self.refresh)
    def theme(self,mode):
        self.mode=mode;self.pal=p=palette(mode)
        self.configure(bg=p["bg"]);self.option_add("*Font",("Segoe UI",10))
        s=ttk.Style(self);s.theme_use("clam")
        s.configure(".",font=("Segoe UI",10),background=p["bg"],foreground=p["text"],bordercolor=p["border"],lightcolor=p["border"],darkcolor=p["border"],fieldbackground=p["surface"],troughcolor=p["track"])
        for name,bg in [("TFrame",p["bg"]),("Surface.TFrame",p["surface"]),("Subtle.TFrame",p["subtle"])]:
            s.configure(name,background=bg)
        for name,bg,fg,font in [
            ("TLabel",p["bg"],p["text"],("Segoe UI",10)),
            ("Title.TLabel",p["bg"],p["text"],("Segoe UI Semibold",23)),
            ("Subtitle.TLabel",p["bg"],p["muted"],("Segoe UI",10)),
            ("Section.TLabel",p["surface"],p["text"],("Segoe UI Semibold",14)),
            ("Surface.TLabel",p["surface"],p["text"],("Segoe UI",10)),
            ("SurfaceMuted.TLabel",p["surface"],p["muted"],("Segoe UI",9)),
            ("Metric.TLabel",p["surface"],p["text"],("Segoe UI Semibold",12)),
            ("Endpoint.TLabel",p["surface"],p["text"],("Segoe UI Semibold",13)),
            ("Good.TLabel",p["surface"],p["good"],("Segoe UI Semibold",10)),
            ("Warn.TLabel",p["surface"],p["warn"],("Segoe UI Semibold",10)),
            ("Bad.TLabel",p["surface"],p["bad"],("Segoe UI Semibold",10)),
            ("Neutral.TLabel",p["surface"],p["muted"],("Segoe UI Semibold",10)),
            ("Footer.TLabel",p["bg"],p["muted"],("Segoe UI",9)),
            ("FooterWarn.TLabel",p["bg"],p["warn"],("Segoe UI",9)),
        ]:s.configure(name,background=bg,foreground=fg,font=font)
        s.configure("Card.TFrame",background=p["surface"],borderwidth=0,relief="flat")
        for name,bg,fg,border in [("TButton",p["surface"],p["text"],p["border"]),("Accent.TButton",p["accent"],p["accent_text"],p["accent"]),("Outline.TButton",p["surface"],p["text"],p["border"]),("Danger.TButton",p["surface"],p["bad"],p["border"])]:
            s.configure(name,background=bg,foreground=fg,bordercolor=border,padding=(12,8),relief="flat",focusthickness=2,focuscolor=p["accent"],borderwidth=1)
            s.map(name,background=[("disabled",p["subtle"]),("pressed",p["hover"]),("active",p["accent"] if name=="Accent.TButton" else p["hover"])],foreground=[("disabled",p["disabled"]),("pressed",p["text"])],bordercolor=[("focus",p["accent"])])
        s.configure("Treeview",font=("Segoe UI",10),rowheight=40,background=p["surface"],fieldbackground=p["surface"],foreground=p["text"],borderwidth=0,relief="flat")
        s.configure("Treeview.Heading",font=("Segoe UI Semibold",9),padding=(8,8),background=p["subtle"],foreground=p["muted"],relief="flat",borderwidth=0)
        s.map("Treeview",background=[("selected",p["selected"])],foreground=[("selected",p["selected_text"])])
        s.configure("TNotebook",background=p["bg"],borderwidth=0)
        s.configure("TNotebook.Tab",background=p["subtle"],foreground=p["muted"],padding=(14,8),borderwidth=0)
        s.map("TNotebook.Tab",background=[("selected",p["surface"])],foreground=[("selected",p["text"])])
        s.configure("TEntry",padding=7,fieldbackground=p["surface"],foreground=p["text"],insertcolor=p["text"])
        s.configure("TCombobox",padding=7,fieldbackground=p["surface"],foreground=p["text"])
        s.map("TCombobox",fieldbackground=[("readonly",p["surface"])],selectbackground=[("readonly",p["selected"])],selectforeground=[("readonly",p["selected_text"])])
        s.configure("Horizontal.TProgressbar",background=p["accent"],troughcolor=p["track"],borderwidth=0)
        s.configure('Vertical.TScrollbar',background=p['subtle'],troughcolor=p['surface'],arrowcolor=p['muted'],bordercolor=p['surface'],lightcolor=p['subtle'],darkcolor=p['subtle'],borderwidth=0)
        if hasattr(self,"tree"):
            self.tree.tag_configure("good",foreground=p["good"]);self.tree.tag_configure("warn",foreground=p["warn"])
    def titlebar(self,window=None):
        try:
            ctypes.windll.user32.GetAncestor.restype=wintypes.HWND
            hwnd=ctypes.windll.user32.GetAncestor((window or self).winfo_id(),2)
            dark=ctypes.c_int(int(self.mode=="dark"))
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd,20,ctypes.byref(dark),ctypes.sizeof(dark))
        except Exception:pass
    def watch_theme(self):
        mode=self.theme_override or system_theme()
        if mode!=self.mode:self.theme(mode);self.titlebar()
        self.after(1800,self.watch_theme)
    def build_header(self):
        header=ttk.Frame(self.body);header.grid(row=0,column=0,sticky="ew",pady=(0,8));header.columnconfigure(0,weight=1)
        ttk.Label(header,text="GameRelay Manager",style="Title.TLabel",font=("Segoe UI Semibold",23)).grid(row=0,column=0,sticky="w")
        ttk.Label(header,text="Manage game-server forwarding through Oracle Cloud",style="Subtitle.TLabel").grid(row=1,column=0,sticky="w",pady=(3,0))
        right=ttk.Frame(header);right.grid(row=0,column=1,rowspan=2,sticky="e")
        self.setup_button=ttk.Button(right,text="Setup guide",command=self.open_guide);self.setup_button.pack(side="left",padx=(0,8))
        self.login_button=ttk.Button(right,text="Connect Oracle",command=self.login);self.login_button.pack(side="left",padx=(0,8))
        self.refresh_button=ttk.Button(right,text="Refresh",command=self.refresh);self.refresh_button.pack(side="left")
    def open_guide(self):
        import os
        os.startfile(str(c.ROOT/"SETUP.html"))
    def build_summary(self):
        summary=ttk.Frame(self.body);summary.grid(row=1,column=0,sticky="ew",pady=(0,8))
        for i in range(3):summary.columnconfigure(i,weight=1,uniform="summary")
        self.metrics=[]
        for i,(title,initial,sub) in enumerate([("WireGuard","Checking","Encrypted home tunnel"),("Oracle Cloud","Checking","API session and relay"),("Public DNS","Checking",c.JOIN_HOST)]):
            card=ttk.Frame(summary,style="Card.TFrame",padding=(14,12));card.grid(row=0,column=i,sticky="nsew",padx=(0,8) if i<2 else 0)
            ttk.Label(card,text=title,style="SurfaceMuted.TLabel").pack(anchor="w")
            value=ttk.Label(card,text=initial,style="Metric.TLabel");value.pack(anchor="w",pady=(5,3))
            helper=ttk.Label(card,text=sub,style="SurfaceMuted.TLabel",wraplength=220);helper.pack(anchor="w")
            self.metrics.append((value,helper))
    def build_content(self):
        self.tabs=ttk.Notebook(self.body)
        self.tabs.grid(row=2,column=0,sticky="nsew")
        self.content=ttk.Frame(self.tabs)
        self.tabs.add(self.content,text="Game forwarding")
        self.left=ttk.Frame(self.content,style="Card.TFrame",padding=14);self.left.columnconfigure(0,weight=1);self.left.rowconfigure(2,weight=1);self.left.grid_propagate(False)
        top=ttk.Frame(self.left,style="Surface.TFrame");top.grid(row=0,column=0,columnspan=2,sticky="ew")
        ttk.Label(top,text="Game profiles",style="Section.TLabel",font=("Segoe UI Semibold",14)).pack(side="left")
        self.new_button=ttk.Button(top,text="+ New",command=self.new_profile);self.new_button.pack(side="right")
        self.count=ttk.Label(self.left,text="Select a game to manage its port.",style="SurfaceMuted.TLabel");self.count.grid(row=1,column=0,columnspan=2,sticky="w",pady=(6,12))
        columns=("port","status")
        self.tree=ttk.Treeview(self.left,columns=columns,show="tree headings",selectmode="browse",height=4,takefocus=True)
        self.tree.heading("#0",text="Profile",anchor="w");self.tree.column("#0",width=185,minwidth=100,stretch=False)
        self.tree.heading("port",text="Public port",anchor="w");self.tree.column("port",width=112,minwidth=80,stretch=False)
        self.tree.heading("status",text="Forwarding",anchor="w");self.tree.column("status",width=148,minwidth=100,stretch=False)
        self.tree.grid(row=2,column=0,sticky="nsew")
        scroll=ttk.Scrollbar(self.left,orient="vertical",command=self.tree.yview);scroll.grid(row=2,column=1,sticky="ns")
        def on_scroll(first,last):
            scroll.set(first,last)
            if float(first)==0 and float(last)==1:scroll.grid_remove()
            else:scroll.grid()
        self.tree.configure(yscrollcommand=on_scroll)
        self.tree.bind("<<TreeviewSelect>>",lambda _:self.selection())
        self.tree.bind('<Configure>',lambda e:self.fit_columns(e.width))
        self.tree.tag_configure("good",foreground=self.pal["good"]);self.tree.tag_configure("warn",foreground=self.pal["warn"])
        bottom=ttk.Frame(self.left,style="Surface.TFrame");bottom.grid(row=3,column=0,columnspan=2,sticky="ew",pady=(10,0))
        self.edit_button=ttk.Button(bottom,text="Edit",command=self.edit);self.edit_button.pack(side="left",padx=(0,8))
        self.remove_button=ttk.Button(bottom,text="Remove",command=self.remove);self.remove_button.pack(side="left")
        self.detail_card=ttk.Frame(self.content,style="Card.TFrame",padding=14);self.detail_card.columnconfigure(0,weight=1);self.detail_card.grid_propagate(False)
        self.detail_title=ttk.Label(self.detail_card,text="Select a profile",style="Section.TLabel",font=("Segoe UI Semibold",15));self.detail_title.grid(row=0,column=0,sticky="w")
        self.detail_status=ttk.Label(self.detail_card,text="Not selected",style="Neutral.TLabel");self.detail_status.grid(row=1,column=0,sticky="w",pady=(4,10))
        self.join_caption=ttk.Label(self.detail_card,text="JOIN ADDRESS",style="SurfaceMuted.TLabel");self.join_caption.grid(row=2,column=0,sticky="w")
        self.endpoint=ttk.Label(self.detail_card,text="—",style="Endpoint.TLabel",font=("Segoe UI Semibold",12),wraplength=350);self.endpoint.grid(row=3,column=0,sticky="ew",pady=(4,6))
        self.copy_button=ttk.Button(self.detail_card,text="Copy join address",command=self.copy);self.copy_button.grid(row=4,column=0,sticky="w",pady=(0,8))
        self.divider=ttk.Separator(self.detail_card);self.divider.grid(row=5,column=0,sticky="ew",pady=(0,8))
        self.mapping_caption=ttk.Label(self.detail_card,text="PORT MAPPING",style="SurfaceMuted.TLabel");self.mapping_caption.grid(row=6,column=0,sticky="w")
        self.mapping=ttk.Label(self.detail_card,text="—",style="Surface.TLabel",wraplength=350);self.mapping.grid(row=7,column=0,sticky="ew",pady=(4,6))
        self.hint=ttk.Label(self.detail_card,text="Enable before or after starting your game.",style="SurfaceMuted.TLabel",wraplength=350);self.hint.grid(row=8,column=0,sticky="ew",pady=(0,8))
        self.primary_button=ttk.Button(self.detail_card,text="Enable forwarding",style="Accent.TButton",command=self.primary);self.primary_button.grid(row=9,column=0,sticky="ew",pady=(0,8))
        self.check_button=ttk.Button(self.detail_card,text="Check game server",command=self.check);self.check_button.grid(row=10,column=0,sticky="ew")
        self.layout_mode=None
    def build_footer(self):
        footer=ttk.Frame(self.body);footer.grid(row=3,column=0,sticky="ew",pady=(12,0));footer.columnconfigure(0,weight=1)
        self.notice=ttk.Label(footer,text="Checking relay state…",style="Footer.TLabel",wraplength=900,justify="left");self.notice.grid(row=0,column=0,sticky="ew")
        self.last=ttk.Label(footer,text="v0.1",style="Footer.TLabel");self.last.grid(row=0,column=1,sticky="e",padx=(12,0))
        self.progress=ttk.Progressbar(footer,mode="indeterminate",length=160)
    def resize(self,event):
        if event.widget is self:self.after_idle(self.layout)
    def layout(self):
        w=self.winfo_width()
        mode="wide" if w>=900 else "compact"
        if mode!=self.layout_mode:
            self.layout_mode=mode
            self.content.columnconfigure(0,weight=3,minsize=330)
            self.content.columnconfigure(1,weight=2,minsize=300)
            self.content.rowconfigure(0,weight=1)
            self.left.grid(row=0,column=0,sticky="nsew",padx=(0,10))
            self.detail_card.grid(row=0,column=1,sticky="nsew")
            self.tree.configure(height=5 if mode=="wide" else 3)
        # Explicit sizing prevents Tk's stretched columns from retaining old widths after resize.
        if self.tree.winfo_width()>1:self.fit_columns(self.tree.winfo_width())
        avail=max(225,self.detail_card.winfo_width()-30)
        for widget in (self.endpoint,self.mapping,self.hint):widget.configure(wraplength=avail)
        self.notice.configure(wraplength=max(300,w-160))
    def fit_columns(self,width):
        available=max(280,width-4)
        port=92 if available < 390 else 112
        status=max(104,min(148,int(available*0.30)))
        name=max(100,available-port-status)
        for column,value in (("#0",name),("port",port),("status",status)):
            if self.tree.column(column,"width")!=value:self.tree.column(column,width=value)
    def selected(self):
        sel=self.tree.selection()
        return next((p for p in self.profiles if p.tag==sel[0]),None) if sel else None
    def outcome(self,p):return mapping_status(p,self.remote,self.cloud)[0]
    def build_rows(self,select_tag=None):
        old=self.tree.selection()
        for x in self.tree.get_children():self.tree.delete(x)
        for p in self.profiles:
            state,kind=mapping_status(p,self.remote,self.cloud)
            self.tree.insert("","end",iid=p.tag,text=p.name,values=(p.port_summary,state),tags=(kind,))
        chosen=select_tag or (old[0] if old else None)
        if chosen and self.tree.exists(chosen):self.tree.selection_set(chosen)
        elif self.profiles:self.tree.selection_set(self.profiles[0].tag)
        active=sum(self.outcome(p)=="Enabled" for p in self.profiles)
        self.count.configure(text=f"{len(self.profiles)} profiles  ·  {active} enabled" if self.remote is not None and self.cloud is not None else f"{len(self.profiles)} profiles  ·  Status not fully verified")
        self.selection()
    def selection(self):
        p=self.selected()
        if p:
            state,kind=mapping_status(p,self.remote,self.cloud)
            self.detail_title.configure(text=p.name)
            self.detail_status.configure(text=state,style={"good":"Good.TLabel","warn":"Warn.TLabel","neutral":"Neutral.TLabel"}[kind])
            self.endpoint.configure(text=p.address)
            self.mapping.configure(text=p.mapping_summary)
            if state=="Enabled":
                checks=[self.listener_state.get(m.tag) for m in p.members]
                if False in checks:
                    self.detail_status.configure(text="Enabled / Waiting for server",style="Warn.TLabel")
                    self.hint.configure(text="Ports open. Start the game on the matching local port; refresh or check again.")
                elif all(x is True for x in checks):
                    self.hint.configure(text="Local listeners detected. Test with the game client; disable when finished.")
                else:
                    self.hint.configure(text="Ports open. Game listener not verified. Use Check game server.")
            elif state=="Disabled":self.hint.configure(text=(p.note+" " if p.note else "")+" Enable before or after starting the game.")
            else:self.hint.configure(text="Refresh to verify all layers; close forwarding if its state is uncertain.")
        else:
            self.detail_title.configure(text="Select a profile");self.detail_status.configure(text="No profile selected",style="Neutral.TLabel")
            self.endpoint.configure(text="—");self.mapping.configure(text="—");self.hint.configure(text="Create a profile to start.")
        self.buttons()
    def buttons(self):
        if not hasattr(self,"controls"):return
        p=self.selected()
        for w in self.controls:w.configure(state="disabled" if self.busy else "normal")
        if self.busy:return
        if not p:
            for w in (self.primary_button,self.check_button,self.copy_button,self.edit_button,self.remove_button):w.configure(state="disabled")
            return
        state=self.outcome(p)
        if state=="Disabled":
            self.primary_button.configure(text="Enable forwarding",style="Accent.TButton",state="normal" if self.tunnel and self.dns and self.remote is not None and self.cloud is not None else "disabled")
        else:
            self.primary_button.configure(text="Disable forwarding",style="Danger.TButton",state="normal")
        self.edit_button.configure(state="normal" if state=="Disabled" else "disabled")
        self.remove_button.configure(state="normal" if state=="Disabled" else "disabled")
        self.copy_button.configure(state="normal" if self.dns else "disabled")
    def primary(self):
        p=self.selected()
        if p:
            if self.outcome(p)=="Disabled":self.enable()
            else:self.disable()
    def say(self,text,warn=False):
        self.notice.configure(text=text,style="FooterWarn.TLabel" if warn else "Footer.TLabel")
    def work(self,label,fn,done):
        if self.busy:return
        self.busy=True;self.say(label);self.progress.grid(row=1,column=0,sticky="w",pady=(6,0));self.progress.start(12);self.buttons()
        def worker():
            try:self.answers.put((done,fn(),None))
            except Exception as e:self.answers.put((done,None,str(e)))
        threading.Thread(target=worker,daemon=True).start()
    def tick(self):
        try:
            done,result,err=self.answers.get_nowait()
            self.busy=False;self.progress.stop();self.progress.grid_remove()
            if err:self.say("Attention: "+err,True)
            else:done(result)
            self.buttons()
        except queue.Empty:pass
        self.after(100,self.tick)
    @staticmethod
    def read_state():
        tun=c.tunnel_connected();dns=dns_verified()
        try:remote=c.ssh("list");rerr=""
        except Exception as e:remote=None;rerr=str(e)
        try:
            client=c.cloud_client();rules=c.cloud_rules(client).data.ingress_security_rules
            cloud=set()
            for r in rules:
                desc=r.description or ""
                if desc.startswith("grmgr:"):
                    _,proto,public,local=desc.split(":")
                    p=c.Profile("Rule",proto,int(public),int(local))
                    if not c.expected(r,p) or desc in cloud:raise RuntimeError("Unexpected or duplicate Oracle manager rule. Review before changing.")
                    cloud.add(desc)
            cerr=""
        except Exception as e:cloud=None;cerr=str(e)
        listeners={}
        if remote is not None and cloud is not None:
            for row in remote:
                if row["status"]!="active":continue
                try:
                    p=c.Profile("Rule",row["protocol"],row["public"],row["local"])
                    if p.tag in cloud:listeners[p.tag]=c.listening(p)
                except Exception:continue
        return tun,dns,remote,cloud,rerr,cerr,listeners
    def apply_state(self,r):
        self.tunnel,self.dns,self.remote,self.cloud,rerr,cerr=r[:6]
        self.listener_state=r[6] if len(r)>6 else {}
        values=[("Connected" if self.tunnel else "Disconnected",self.tunnel,"Encrypted home tunnel"),("Connected" if self.cloud is not None else "Sign-in needed",self.cloud is not None,"API session verified" if self.cloud is not None else "Connect Oracle to manage ports"),("Verified" if self.dns else "Check DNS",self.dns,c.JOIN_HOST)]
        for (label,helper),(v,ok,sub) in zip(self.metrics,values):
            label.configure(text=v,style="Good.TLabel" if ok else "Warn.TLabel",font=("Segoe UI Semibold",12));helper.configure(text=sub)
        self.build_rows()
        ready=self.tunnel and self.dns and self.cloud is not None and self.remote is not None
        if ready:self.say("Relay ready. Choose a game profile. No router port changes are required.")
        else:self.say(" ".join(x for x in (rerr,cerr,"DNS address not verified." if not self.dns else "", "WireGuard disconnected." if not self.tunnel else "") if x)[:500],True)
        self.last.configure(text="Updated "+time.strftime("%I:%M %p").lstrip("0")+" · v0.1")
    def refresh(self):self.work("Checking WireGuard, DNS, Oracle and live forwarding…",self.read_state,self.apply_state)
    def login(self):
        if not messagebox.askokcancel("Connect Oracle","Oracle's official CLI prints a sign-in URL. Open it in your preferred browser. The temporary session is stored locally in a restricted folder. Signing in does not open any game port.",parent=self):return
        def connect():
            p=c.login();p.wait()
            if p.returncode!=0:raise RuntimeError("Oracle sign-in did not complete.")
            return self.read_state()
        self.work("Copy the Oracle sign-in URL from the console into your browser.",connect,self.apply_state)
    def new_profile(self):self.profile_dialog(None)
    def edit(self):
        p=self.selected()
        if p and self.outcome(p)=="Disabled":self.profile_dialog(p)
    def profile_dialog(self,original):
        d=tk.Toplevel(self);d.title("Edit game profile" if original else "New game profile");d.transient(self);d.grab_set();d.resizable(False,False);d.configure(bg=self.pal["bg"])
        f=ttk.Frame(d,padding=22);f.pack(fill="both",expand=True)
        ttk.Label(f,text="Edit profile" if original else "New profile",font=("Segoe UI Semibold",18)).grid(row=0,column=0,columnspan=2,sticky="w",pady=(0,4))
        ttk.Label(f,text="Save one or more game ports. Forwarding stays off.",style="Subtitle.TLabel").grid(row=1,column=0,columnspan=2,sticky="w",pady=(0,12))
        name=tk.StringVar(value=original.name if original else "")
        ttk.Label(f,text="Profile name").grid(row=2,column=0,sticky="w",pady=(0,5))
        entry=ttk.Entry(f,textvariable=name,width=34);entry.grid(row=3,column=0,columnspan=2,sticky="ew",pady=(0,10));entry.focus_set()
        ttk.Label(f,text="Protocol     Public port     Local port",style="Subtitle.TLabel").grid(row=4,column=0,columnspan=2,sticky="w")
        ports=tk.Text(f,height=6,width=42,background=self.pal["surface"],foreground=self.pal["text"],insertbackground=self.pal["text"],font=("Consolas",10),relief="solid",borderwidth=1)
        ports.grid(row=5,column=0,columnspan=2,sticky="ew",pady=(5,8))
        ports.insert("1.0","\n".join(f"{p.protocol.upper()} {p.public} {p.local}" for p in original.members) if original else "TCP 25565 25565")
        msg=ttk.Label(f,text="One mapping per line. For games needing both TCP and UDP, include both lines.",style="Subtitle.TLabel",wraplength=380);msg.grid(row=6,column=0,columnspan=2,sticky="w",pady=(6,12))
        def save():
            try:
                mappings=[]
                for line in ports.get("1.0","end").splitlines():
                    if not line.strip():continue
                    proto,pub,local=line.split();mappings.append((proto.lower(),int(pub),int(local)))
                p=cat.game(name.get().strip(),mappings,original.note if original else "",original.source if original else "")
                profiles=[p if x==original else x for x in self.profiles] if original else self.profiles+[p]
                cat.save_games(profiles);self.profiles=profiles;d.destroy();self.build_rows(p.tag);self.say("Profile saved. Forwarding is unchanged.")
            except Exception as e:msg.configure(text=str(e))
        b=ttk.Frame(f);b.grid(row=7,column=0,columnspan=2,sticky="e")
        ttk.Button(b,text="Cancel",command=d.destroy).pack(side="left",padx=(0,8))
        ttk.Button(b,text="Save profile",style="Accent.TButton",command=save).pack(side="left")
        d.bind("<Escape>",lambda _:d.destroy())
        try:d.iconbitmap(str(c.ROOT/"relay-manager.ico"))
        except tk.TclError:pass
        d.update_idletasks();self.titlebar(d)
        d.geometry(f"+{self.winfo_rootx()+max(0,(self.winfo_width()-d.winfo_reqwidth())//2)}+{self.winfo_rooty()+max(0,(self.winfo_height()-d.winfo_reqheight())//2)}")
    def remove(self):
        p=self.selected()
        if p and self.outcome(p)=="Disabled" and messagebox.askyesno("Remove profile",f"Remove {p.name} from your saved profiles? Network forwarding is unchanged.",parent=self):
            cat.save_games([x for x in self.profiles if x!=p]);self.profiles.remove(p);self.build_rows();self.say("Profile removed.")
    def enable(self):
        p=self.selected()
        if not p:return
        if not messagebox.askyesno("Publish game port",f"Publish {p.name} at {p.address}?\n\n{p.mapping_summary}\n\nOnly these exact ports are opened, even if the game is not running. Windows will ask for administrator permission. Use game authentication and an allowlist. Other players' IPs appear as the relay IP.",parent=self):return
        self.work("Enabling selected profile…",lambda:cat.enable_game(p),self.change_done)
    def disable(self):
        p=self.selected()
        if p:self.work("Closing selected game ports…",lambda:cat.disable_game(p),self.change_done)
    def change_done(self,msg):
        def applied(r):self.apply_state(r);self.say(msg,"Attention:" in msg or "failed" in msg.lower())
        self.work("Verifying live rules…",self.read_state,applied)
    def check(self):
        p=self.selected()
        if not p:return
        active=self.outcome(p)=="Enabled"
        def check():
            checks={m.tag:c.listening(m) for m in p.members}
            missing=[f"{m.protocol.upper()} {m.local}" for m in p.members if not checks[m.tag]]
            if missing:return (("Forwarding enabled; waiting for server: " if active else "Server not detected: ")+", ".join(missing),checks,True)
            if not active:return (f"All {len(p.members)} local listeners found. Enable the profile to test public access.",checks,False)
            for m in p.members:
                if m.protocol=="tcp":
                    try:
                        with socket.create_connection((c.JOIN_HOST,m.public),timeout=4):pass
                    except OSError:return (f"Local listener active, public TCP {m.public} failed.",checks,True)
            return ("Local listeners verified. Test the real game client, especially UDP.",checks,False)
        def checked(result):
            msg,checks,warn=result
            self.listener_state.update(checks);self.selection();self.say(msg,warn)
        self.work("Checking game server.",check,checked)
    def copy(self):
        p=self.selected()
        if p:self.clipboard_clear();self.clipboard_append(p.address);self.say("Join address copied. Enable forwarding before sharing it." if self.outcome(p)!="Enabled" else "Join address copied.")
    def close(self):
        if self.busy:messagebox.showinfo("Operation in progress","Wait for the current operation to finish.",parent=self);return
        self.destroy()

if __name__=="__main__":
    from relay_settings import load_or_setup,acquire_lock
    try:lock=acquire_lock()
    except RuntimeError as e:
        root=tk.Tk();root.withdraw();messagebox.showinfo("GameRelay Manager",str(e),parent=root);root.destroy()
    else:
        try:
            settings=load_or_setup(force="--setup" in __import__("sys").argv)
            if settings is not None:
                c.configure(settings)
                App().mainloop()
        finally:lock.close()

