import unittest, tempfile
from pathlib import Path
from unittest.mock import patch
import relay_catalog as cat
import relay_core as c
from relay_manager import App, mapping_status
class LayoutTests(unittest.TestCase):
    def test_states(self):
        p=c.DEFAULTS[0]
        self.assertEqual(mapping_status(p,[],set()),("Disabled","neutral"))
        self.assertEqual(mapping_status(p,[],None),("Off / OCI unknown","warn"))
        self.assertEqual(mapping_status(p,[{"protocol":"tcp","public":25565,"local":25565,"status":"active"}],{p.tag}),("Enabled","good"))
    def test_dark_light_and_compact(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        patcher=patch.object(cat,"FILE",Path(td.name)/"profiles.json");patcher.start();self.addCleanup(patcher.stop)
        app=App(refresh_on_start=False, theme_override="dark")
        app.attributes("-alpha",0.0)
        self.assertEqual(len(app.tabs.tabs()),1)
        self.assertEqual(app.tabs.tab(app.tabs.tabs()[0],"text"),"Game forwarding")
        try:
            app.apply_state((True,True,[],set(),"",""))
            for mode in ("dark","light","contrast"):
                app.theme(mode)
                for size in ("1040x730","760x700"):
                    app.geometry(size)
                    for _ in range(5):app.update();app.layout();app.update_idletasks()
                    print(mode,size,"actual",app.winfo_width(),app.winfo_height(),"layout",app.layout_mode)
                    for widget in (app.new_button,app.tree,app.endpoint,app.primary_button,app.check_button,app.notice,app.refresh_button,app.copy_button):
                        left=widget.winfo_rootx()-app.winfo_rootx();top=widget.winfo_rooty()-app.winfo_rooty()
                        self.assertGreaterEqual(left,0,repr(widget))
                        self.assertGreaterEqual(top,0,repr(widget))
                        self.assertLessEqual(left+widget.winfo_width(),app.winfo_width()+1,repr(widget))
                        self.assertLessEqual(top+widget.winfo_height(),app.winfo_height()+1,repr(widget))
                        parent=widget.master; self.assertLessEqual(widget.winfo_rooty()+widget.winfo_height(),parent.winfo_rooty()+parent.winfo_height()+1,repr(widget))
                        self.assertLessEqual(widget.winfo_rootx()+widget.winfo_width(),parent.winfo_rootx()+parent.winfo_width()+1,repr(widget))
                    self.assertEqual(app.primary_button.cget("text"),"Enable forwarding")
                    self.assertEqual(str(app.primary_button.cget("state")),"normal")
            p=app.selected().members[0]
            app.apply_state((True,True,[{"protocol":p.protocol,"public":p.public,"local":p.local,"status":"active"}],{p.tag},"",""))
            self.assertEqual(app.primary_button.cget("text"),"Disable forwarding")
            self.assertEqual(str(app.edit_button.cget("state")),"disabled")
            remote=[{"protocol":p.protocol,"public":p.public,"local":p.local,"status":"active"}]
            app.apply_state((True,True,remote,{p.tag},"","",{p.tag:False}))
            self.assertEqual(app.detail_status.cget("text"),"Enabled / Waiting for server")
            self.assertEqual(app.primary_button.cget("text"),"Disable forwarding")
            app.apply_state((True,True,remote,{p.tag},"","",{p.tag:True}))
            self.assertEqual(app.detail_status.cget("text"),"Enabled")
            app.apply_state((True,False,[],set(),"",""))
            self.assertEqual(str(app.primary_button.cget("state")),"disabled")
            self.assertEqual(str(app.copy_button.cget("state")),"disabled")
        finally:app.destroy()
if __name__=="__main__":unittest.main(verbosity=2)

