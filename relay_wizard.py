"""Guided first-run experience, with manual setup retained for advanced users."""
from __future__ import annotations
import os, queue, threading, tkinter as tk
from tkinter import ttk, messagebox, simpledialog
from pathlib import Path
import relay_settings as settings
import relay_provision as provision
import relay_setup_windows as win
import relay_core as core

MANUAL=object()

class Wizard(tk.Tk):
    def __init__(self,*,data=None,oracle_factory=provision.Oracle,local=win):
        super().__init__()
        self.title("GameRelay Manager | Set up your relay")
        self.geometry("850x660");self.minsize(780,600)
        try:self.iconbitmap(str(settings.ROOT/"relay-manager.ico"))
        except tk.TclError:pass
        self.data=Path(data) if data else settings.DATA
        self.journal=provision.Journal(self.data/"first-run"/"setup.json")
        self.oracle_factory=oracle_factory;self.local=local;self.plan=None;self.cfg=None
        self.busy=False;self.result=None;self.messages=queue.Queue();self.buttons=[]
        self.protocol("WM_DELETE_WINDOW",self.cancel)
        from relay_manager import App, system_theme
        App.theme(self,system_theme())
        self.after_idle(lambda:App.titlebar(self))
        style=ttk.Style(self)
        style.configure("Title.TLabel",font=("Segoe UI Semibold",22))
        style.configure("Step.TLabel",font=("Segoe UI Semibold",13))
        shell=ttk.Frame(self,padding=22);shell.pack(fill="both",expand=True)
        ttk.Label(shell,text="Set up your own game relay",style="Title.TLabel").pack(anchor="w")
        ttk.Label(shell,text="No AI, no shared relay service, and no router port forwarding.",wraplength=760).pack(anchor="w",pady=(4,15))
        body=ttk.Frame(shell);body.pack(fill="both",expand=True)
        self.nav=ttk.Frame(body,padding=(0,0,20,0));self.nav.pack(side="left",fill="y")
        self.steps=[]
        for i,caption in enumerate(("Prepare Windows","Connect Oracle","Review cloud plan","Create & connect","Optional domain")):
            l=ttk.Label(self.nav,text=f"{i+1}   {caption}",style="Step.TLabel",padding=(3,10));l.pack(anchor="w")
            self.steps.append(l)
        ttk.Separator(body,orient="vertical").pack(side="left",fill="y",padx=(0,16))
        content=ttk.Frame(body);content.pack(side="left",fill="both",expand=True)
        scroll=ttk.Scrollbar(content,orient="vertical");scroll.pack(side="right",fill="y")
        self.canvas=tk.Canvas(content,highlightthickness=0,yscrollcommand=scroll.set,background=style.lookup("TFrame","background") or "#F3F3F3")
        self.canvas.pack(side="left",fill="both",expand=True);scroll.configure(command=self.canvas.yview)
        self.panel=ttk.Frame(self.canvas)
        panel_id=self.canvas.create_window((0,0),window=self.panel,anchor="nw")
        self.panel.bind("<Configure>",lambda e:self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>",lambda e:self.canvas.itemconfigure(panel_id,width=e.width))
        def scrollwheel(event):
            if event.widget is self.canvas or str(event.widget).startswith(str(self.panel)):
                self.canvas.yview_scroll(-int(event.delta/120),"units")
        self.bind_all("<MouseWheel>",scrollwheel,add="+")
        self.log=tk.Text(shell,height=5,wrap="word",state="disabled",font=("Segoe UI",9),background=self.pal["surface"],foreground=self.pal["text"],highlightbackground=self.pal["border"],insertbackground=self.pal["text"]);self.log.pack(fill="x",pady=(12,5))
        self.progress=ttk.Progressbar(shell,mode="indeterminate");self.progress.pack(fill="x")
        self.footer=ttk.Frame(shell);self.footer.pack(fill="x",pady=(10,0))
        ttk.Button(self.footer,text="Setup guide",command=lambda:os.startfile(str(settings.ROOT/"SETUP.html"))).pack(side="left")
        self.close_button=ttk.Button(self.footer,text="Close / resume later",command=self.cancel);self.close_button.pack(side="right")
        self.region=tk.StringVar(value=self.journal.plan.region if self.journal.data else "")
        self.ip=tk.StringVar(value=self.journal.plan.source_ip if self.journal.data else "")
        self.accept=tk.BooleanVar(value=False);self.host=tk.StringVar()
        self.after(100,self.poll)
        if self.journal.data and self.journal.data.get("state")=="cleaned":
            self.page(0)
        elif self.journal.data:
            self.page(1);self.note("An interrupted setup was found. Reconnect to the original Oracle account, then resume or clean up the owned resources.")
        else:self.page(0)
    def note(self,text):
        self.log.configure(state="normal");self.log.insert("end",str(text)+"\n");self.log.see("end");self.log.configure(state="disabled")
    def label(self,text,**kwargs):
        ttk.Label(self.panel,text=text,wraplength=540,justify="left",**kwargs).pack(anchor="w",fill="x",pady=(3,6))
    def button(self,text,fn,**kw):
        b=ttk.Button(self.panel,text=text,command=fn,**kw);b.pack(anchor="w",pady=5);self.buttons.append(b);return b
    def page(self,i):
        for child in self.panel.winfo_children():child.destroy()
        self.buttons=[];self.stage=i;self.canvas.yview_moveto(0)
        for idx,label in enumerate(self.steps):label.configure(foreground=self.pal["accent"] if idx==i else self.pal["muted"])
        title=("Prepare Windows","Sign in to Oracle Cloud","Review the deployment","Create your relay","Ready to host")[i]
        self.label(title,style="Step.TLabel")
        if i==0:
            for name,ready in self.local.requirements().items():self.label(f"{name}: {'Ready' if ready else 'Missing'}")
            self.label("Install only missing official prerequisites. Windows may ask for administrator permission. Existing tools are not replaced.")
            if not all(self.local.requirements().values()):self.button("Install missing prerequisites",self.install)
            self.button("Recheck prerequisites",lambda:self.page(0))
            self.button("Continue",self.continue_windows)
            self.button("Use existing relay / manual setup",self.manual)
            if self.journal.data and self.journal.data.get("state")=="cleaned":self.button("Start fresh setup (keep prior journal)",self.fresh)
        elif i==1:
            self.label("Create an Oracle account if you do not have one. Sign in with Oracle's official temporary session; use your account's home region.")
            self.label("Home region (for example us-phoenix-1)")
            ttk.Entry(self.panel,textvariable=self.region,width=34,state="readonly" if self.journal.data else "normal").pack(anchor="w",pady=4)
            self.button("Open Oracle Cloud",lambda:__import__("webbrowser").open("https://cloud.oracle.com/"))
            self.button("Connect Oracle account",self.login)
            if self.journal.data:
                self.button("Resume saved setup",self.resume)
                self.button("Clean up unfinished setup",self.cleanup)
                self.label("The journal keeps your original account, network and resource IDs. No replacement resources or paid fallback.")
            else:
                self.label("Your current public IPv4 (auto-detected if left blank)")
                ttk.Entry(self.panel,textvariable=self.ip,width=34).pack(anchor="w",pady=4)
                self.button("Detect public IPv4",lambda:self.work("Checking public IPv4",self.local.current_ip,lambda v:self.ip.set(v)))
                self.button("Review relay plan",self.review,style="Accent.TButton")
                self.button("Back",lambda:self.page(0))
        elif i==2:
            self.label(self.plan.review())
            check=ttk.Checkbutton(self.panel,text="I reviewed Oracle costs and approve these exact resources.",variable=self.accept)
            check.pack(anchor="w",pady=8);self.buttons.append(check)
            self.button("Set up my relay",self.create,style="Accent.TButton")
            self.button("Back",lambda:self.page(1))
        elif i==3:
            self.label("Creating a dedicated VM and connecting your Windows tunnel. Wait for the current operation; progress is saved at each verified step.")
            self.label("No game ports open during setup. If a step fails, reconnect and resume from the existing resources. Keep the same network during setup.")
            self.button("Resume setup",self.resume)
            self.button("Clean up unfinished setup",self.cleanup)
            self.button("Reconnect Oracle",lambda:self.page(1))
        else:
            self.label("The pinned SSH connection and WireGuard tunnel are verified. Your relay is ready; game profiles remain disabled.")
            self.label("Optional: create your own DuckDNS subdomain, enter it here and point it at this VM. Otherwise use the public IP.")
            ttk.Entry(self.panel,textvariable=self.host,width=38).pack(anchor="w",pady=4)
            self.button("Open DuckDNS",lambda:__import__("webbrowser").open("https://www.duckdns.org/"))
            self.button("Update my DuckDNS record",self.dns)
            self.button("Open GameRelay Manager",self.finish,style="Accent.TButton")
    def set_busy(self,on):
        self.busy=on
        for b in self.buttons:b.configure(state="disabled" if on else "normal")
        if on:self.progress.start(12)
        else:self.progress.stop()
    def work(self,title,fn,success):
        if self.busy:return
        self.note(title);self.set_busy(True)
        def runner():
            try:self.messages.put(("success",fn(),success))
            except Exception as e:self.messages.put(("error",provision.fail_safe(e),None))
        threading.Thread(target=runner,daemon=True).start()
    def report(self,text):self.messages.put(("progress",text,None))
    def poll(self):
        while True:
            try:kind,val,callback=self.messages.get_nowait()
            except queue.Empty:break
            if kind=="progress":self.note(val);continue
            self.set_busy(False)
            if kind=="error":self.note(val);messagebox.showwarning("Setup paused",val,parent=self)
            else:
                try:callback(val)
                except Exception as e:self.note(provision.fail_safe(e));messagebox.showwarning("Setup paused",provision.fail_safe(e),parent=self)
        self.after(100,self.poll)
    def install(self):
        if messagebox.askyesno("Install prerequisites","Install the missing official Windows OpenSSH Client / WireGuard package? Windows or WinGet may request confirmation.",parent=self):
            self.work("Preparing Windows",lambda:self.local.install_requirements(self.report),lambda _:self.page(0))
    def continue_windows(self):
        if self.journal.data and self.journal.data.get("state")=="cleaned":self.fresh();return
        try:self.local.preflight()
        except Exception as e:messagebox.showwarning("Windows setup",provision.fail_safe(e),parent=self);return
        self.page(1)
    def login(self):
        region=self.region.get().strip().lower()
        if not provision.REGION_RE.fullmatch(region):messagebox.showwarning("Home region","Enter the home region from your Oracle account.",parent=self);return
        def run():
            proc=core.login(region=region,auto_browser=True);proc.wait()
            if proc.returncode:raise provision.SetupError("Oracle sign-in did not complete.")
            oracle=self.oracle_factory()
            if self.journal.data:oracle.check_plan(self.journal.plan)
        self.work("Complete the official Oracle sign-in in your browser.",run,lambda _:self.note("Home-region Oracle session verified."))
    def review(self):
        ip=self.ip.get().strip()
        def run():
            self.local.preflight()
            oracle=self.oracle_factory()
            return oracle.plan(ip or self.local.current_ip())
        def show(plan):
            self.ip.set(plan.source_ip);self.plan=plan;self.accept.set(False);self.page(2)
        self.work("Checking home-region image, shape, account resources and storage headroom",run,show)
    def create(self):
        if not self.accept.get():messagebox.showwarning("Review required","Review the exact resources and costs first.",parent=self);return
        if not self.plan:return
        try:
            self.local.private_dir(self.journal.path.parent)
            self.journal.start(self.plan)
        except Exception as e:messagebox.showwarning("Setup",provision.fail_safe(e),parent=self);return
        self.page(3);self.resume(already_reviewed=True)
    def resume(self,already_reviewed=False):
        if self.busy or not self.journal.data:return
        if self.journal.data.get("state") in ("finished","cleaned","cleaning"):self.note("This setup was finished, cleaned, or is being cleaned. Use the cleanup control if needed.");return
        if not already_reviewed and not messagebox.askyesno("Resume same relay",self.journal.plan.review()+"\n\nResume this exact setup?",parent=self):return
        self.page(3)
        def run():
            j=self.journal;path=j.path.parent/j.id
            self.local.preflight(path/"gamerelay.conf.dpapi")
            oracle=self.oracle_factory();oracle.check_plan(j.plan)
            # If the public IP changed, never widen management access automatically.
            if self.local.current_ip()!=j.plan.source_ip:raise provision.SetupError("Your public IPv4 changed. Reconnect using the originally reviewed network before resuming.")
            _,sshpub,priv,wgpub=self.local.keys(path)
            if j.data.get("ssh_public") not in (None,sshpub) or j.data.get("wg_public") not in (None,wgpub):
                raise provision.SetupError("Previously used local key changed; do not replace the relay keys.")
            j.set("ssh_public",sshpub);j.set("wg_public",wgpub)
            ip,host,server=oracle.provision(j,sshpub,wgpub,self.report)
            cfg=self.local.configure_tunnel(path,j,ip,host,server,priv,self.report)
            j.set("state","verified")
            return settings.validate(cfg)
        def verified(cfg):
            self.cfg=cfg;self.host.set("");self.page(4);self.note("Verified relay, pinned SSH and tunnel. Public game ports remain closed.")
        self.work("Resuming the reviewed setup. This may take several minutes.",run,verified)
    def cleanup(self):
        if self.busy or not self.journal.data:return
        if self.journal.data.get("state") in ("finished","cleaned"):return
        if not messagebox.askyesno("Remove unfinished relay","Remove only the VM and network resources recorded for this unfinished setup, including its boot volume? This cannot be undone. Existing unrelated resources are not touched.",parent=self):return
        def run():
            oracle=self.oracle_factory();oracle.check_plan(self.journal.plan)
            self.journal.set("state","cleaning")
            self.local.cleanup_tunnel(self.journal,self.journal.path.parent/self.journal.id)
            oracle.cleanup(self.journal,self.report)
        def done(_):
            self.note("Owned partial resources removed and verified. Journal retained. Close this wizard.")
            self.page(0)
        self.work("Cleaning up the unfinished setup",run,done)
    def dns(self):
        if not self.cfg:return
        host=self.host.get().strip().lower()
        if not host:messagebox.showwarning("DuckDNS","Enter your own DuckDNS hostname.",parent=self);return
        token=simpledialog.askstring("DuckDNS","Enter your token (used once, not saved).",show="*",parent=self)
        if not token:return
        ip=self.cfg["public_ip"]
        if not messagebox.askyesno("Update DNS",f"Point {host} to your relay IP {ip}?",parent=self):return
        def run():
            if not settings.duckdns_update(host,ip,token):raise provision.SetupError("DuckDNS did not confirm the update.")
            return host
        def done(value):self.cfg["join_host"]=value;self.note("DuckDNS accepted the update. DNS propagation may take time.")
        self.work("Updating your own DuckDNS record",run,done)
    def finish(self):
        try:
            if not self.cfg:raise provision.SetupError("Verify relay first.")
            settings.save(self.cfg)
            self.journal.set("state","finished")
            self.result=self.cfg;self.destroy()
        except Exception as e:messagebox.showwarning("Setup",provision.fail_safe(e),parent=self)
    def fresh(self):
        if not self.journal.data or self.journal.data.get("state")!="cleaned":return
        archive=self.journal.path.with_name("setup-"+self.journal.id+".json")
        if archive.exists():messagebox.showwarning("Setup","History already exists; stop rather than overwrite it.",parent=self);return
        self.journal.path.rename(archive)
        self.journal=provision.Journal(self.journal.path);self.region.set("");self.ip.set("");self.page(0)
    def manual(self):
        if self.busy or self.journal.data:return
        self.result=MANUAL;self.destroy()
    def cancel(self):
        if self.busy:messagebox.showinfo("Setup running","Wait for the current operation to finish so its result can be saved.",parent=self);return
        self.destroy()

def run():
    wizard=Wizard()
    wizard.mainloop()
    return wizard.result
