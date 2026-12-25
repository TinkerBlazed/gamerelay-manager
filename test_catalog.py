import unittest
from unittest.mock import patch, Mock
import relay_catalog as cat
import relay_core as c

class CatalogTests(unittest.TestCase):
    def test_presets_unique(self):
        cat.validate_games(cat.PRESETS)
        self.assertEqual(len(cat.PRESETS),10)
        self.assertEqual(len(next(p for p in cat.PRESETS if p.name=="BeamMP").members),2)
        self.assertFalse(any(p.local in (81,5678,28016) for g in cat.PRESETS for p in g.members))
    def test_duplicate_port(self):
        a=cat.game("A",[("tcp",38888,38888)])
        b=cat.game("B",[("tcp",38888,39999)])
        with self.assertRaises(ValueError):cat.validate_games([a,b])
    def test_group_state(self):
        g=next(x for x in cat.PRESETS if x.name=="BeamMP")
        first=g.members[0];second=g.members[1]
        remote=[{"protocol":first.protocol,"public":first.public,"local":first.local,"status":"active"}]
        self.assertEqual(cat.state(g,[],set())[0],"Disabled")
        self.assertIn("1 of 2",cat.state(g,remote,{first.tag})[0])
        self.assertEqual(cat.state(g,remote+[{"protocol":second.protocol,"public":second.public,"local":second.local,"status":"active"}],{p.tag for p in g.members})[0],"Enabled")
    def test_enable_group_without_all_listeners(self):
        g=next(x for x in cat.PRESETS if x.name=="BeamMP")
        with patch.object(c,"tunnel_connected",return_value=True),patch.object(c,"listening",side_effect=[True,False]),patch.object(cat,"firewall_group") as fw,patch.object(c,"cloud_client",return_value=Mock()),patch.object(c,"cloud_rules"),patch.object(c,"cloud_has",side_effect=[False,False,True,True]),patch.object(c,"cloud_change") as change,patch.object(c,"ssh",side_effect=[[],{"status":"active"},{"status":"active"}]):
            self.assertIn("waiting for server on UDP 30814",cat.enable_game(g))
            fw.assert_called_once_with(g,True)
            self.assertEqual(change.call_count,2)
    def test_group_rollback(self):
        g=next(x for x in cat.PRESETS if x.name=="BeamMP");events=[]
        def ssh(act,p=None):
            events.append(("ssh",act,p.protocol if p else ""))
            if act=="list":return []
            if act=="enable" and p.protocol=="udp":raise RuntimeError("fixture failure")
            return {"status":"active" if act=="enable" else "off"}
        with patch.object(c,"tunnel_connected",return_value=True),patch.object(c,"listening",return_value=True),patch.object(c,"ssh",side_effect=ssh),patch.object(c,"cloud_client",return_value=Mock()),patch.object(c,"cloud_rules"),patch.object(c,"cloud_has",return_value=False),patch.object(c,"cloud_change",side_effect=lambda cli,p,en:events.append(("cloud",en,p.protocol))),patch.object(cat,"firewall_group",side_effect=lambda g,en:events.append(("firewall",en))):
            with self.assertRaisesRegex(RuntimeError,"rolled back"):cat.enable_game(g)
        for proto in ("tcp","udp"):
            self.assertIn(("ssh","disable",proto),events)
            self.assertIn(("cloud",False,proto),events)
        self.assertEqual(events.count(("firewall",True)),1)
        self.assertEqual(events.count(("firewall",False)),1)
    def test_panel_ports_stay_reserved(self):
        for port in (81,443,5678,8443):
            with self.assertRaises(ValueError):c.Profile("Blocked","tcp",port,port)
if __name__=="__main__":unittest.main(verbosity=2)

