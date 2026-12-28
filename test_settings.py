import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import relay_settings as cfg
import relay_core as c

class SetupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p=Path(self.tmp.name);self.key=p/"identity";self.hosts=p/"known_hosts"
        self.key.touch();self.hosts.touch()
        self.values=dict(public_ip="8.8.8.8",join_host="example.duckdns.org",region="us-ashburn-1",security_list="ocid1.securitylist.oc1.iad.example",security_name="Dedicated relay",ssh_key=str(self.key),known_hosts=str(self.hosts))
    def test_configured_targets_and_no_defaults(self):
        self.assertEqual(cfg.validate(self.values)["join_host"],"example.duckdns.org")
        old=(c.PUBLIC_IP,c.JOIN_HOST,c.SECURITY_LIST,c.SECURITY_NAME,c.REGION,c.SSH)
        try:
            c.configure(self.values)
            self.assertEqual(c.SSH[-1],"ubuntu@8.8.8.8")
            self.assertIn("StrictHostKeyChecking=yes",c.SSH)
            self.assertEqual(c.DEFAULTS[0].address,"example.duckdns.org:25565")
            self.assertEqual(c.SECURITY_LIST,self.values["security_list"])
        finally:c.PUBLIC_IP,c.JOIN_HOST,c.SECURITY_LIST,c.SECURITY_NAME,c.REGION,c.SSH=old
    def test_reject_bad_input(self):
        for key,value in [("public_ip","127.0.0.1"),("public_ip","-oProxyCommand=hello"),("join_host","site.example.com"),("region","--bad"),("security_list","ocid1.instance.oc1.iad.example"),("ssh_key","missing")]:
            with self.subTest(key=key,value=value):
                with self.assertRaises(ValueError):cfg.validate({**self.values,key:value})
    def test_roundtrip_outside_project(self):
        target=Path(self.tmp.name)/"runtime"/"settings.json"
        with patch.object(cfg,"FILE",target),patch.object(cfg,"DATA",target.parent):
            cfg.save({**self.values,"unexpected_secret":"discard me"})
            loaded=cfg.load()
            self.assertEqual(loaded,self.values)
            self.assertNotIn("unexpected_secret",target.read_text())
    def test_ip_only(self):
        self.assertEqual(cfg.validate({**self.values,"join_host":""})["join_host"],self.values["public_ip"])
    def test_first_run_form(self):
        import tkinter as tk
        from tkinter import ttk
        target=Path(self.tmp.name)/"runtime"/"settings.json"
        original=cfg.tk.Tk
        fields=["public_ip","join_host","region","security_list","security_name","ssh_key","known_hosts"]
        errors=[]
        def make_root():
            root=original()
            root.attributes("-alpha",0.0)
            def interact():
                try:
                    frame=root.winfo_children()[0]
                    entries=[w for w in frame.winfo_children() if isinstance(w,ttk.Entry)]
                    self.assertEqual(len(entries),7)
                    for w,key in zip(entries,fields):
                        w.delete(0,"end");w.insert(0,self.values[key])
                    next(w for w in frame.winfo_children() if isinstance(w,ttk.Checkbutton)).invoke()
                    next(w for w in frame.winfo_children() if isinstance(w,ttk.Button) and w.cget("text")=="Save and open manager").invoke()
                except Exception as err:
                    errors.append(err);root.destroy()
            root.after(30,interact)
            root.after(3000,root.destroy)
            return root
        with patch.object(cfg,"FILE",target),patch.object(cfg,"DATA",target.parent),patch.object(cfg.tk,"Tk",side_effect=make_root):
            result=cfg.load_or_setup(manual=True)
        self.assertFalse(errors,errors)
        self.assertEqual(result,self.values)
        self.assertTrue(target.exists())
    def test_reconfigure_refuses_existing_mapping(self):
        with patch.object(c,"configure"),patch.object(c,"ssh",return_value=[{"status":"active"}]),patch.object(c,"cloud_client") as cloud:
            with self.assertRaisesRegex(RuntimeError,"Disable all"):cfg.can_reconfigure(self.values)
            cloud.assert_not_called()
    def test_duckdns_token_never_returned(self):
        with patch.object(cfg.urllib.request,"build_opener",side_effect=OSError("untrusted or secret URL")):
            self.assertFalse(cfg.duckdns_update("example.duckdns.org","8.8.8.8","test-not-a-real-token"))

if __name__=="__main__":unittest.main()
