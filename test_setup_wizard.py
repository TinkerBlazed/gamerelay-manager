import base64, json, tempfile, time, unittest, tkinter as tk
from pathlib import Path
from types import SimpleNamespace as O
from unittest.mock import MagicMock, patch
import oci
import relay_provision as p
import relay_setup_windows as win
import relay_wizard as ui
import relay_settings as settings

TENANCY="ocid1.tenancy.oc1..synthetic"
IMAGE="ocid1.image.oc1.phx.synthetic"
REGION="us-phoenix-1"
WG=base64.b64encode(b"w"*32).decode()
HOST=base64.b64encode(b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20"+b"h"*32).decode()
def plan():return p.Plan(TENANCY,REGION,"test:PHX-AD-1",IMAGE,"Canonical-Ubuntu-24.04-2026.01.01-0","8.8.8.8",0,0)
def fixture(kind,id,details):
    attrs={k:getattr(details,k,None) for k in details.swagger_types}
    attrs.update(id=id,lifecycle_state="RUNNING" if kind=="instance" else "AVAILABLE")
    if kind=="vcn":attrs["cidr_blocks"]=[p.CIDR]
    if kind=="instance":attrs["image_id"]=IMAGE
    return O(**attrs)
class FakeOracle(p.Oracle):
    def __init__(self):
        self.region=REGION;self.tenancy=TENANCY;self.net=O();self.compute=O();self.block=O();self.identity=O()
        self.resources={};self.creates=[];self.deletes=[];self.lose=None;self.counts=(0,0)
        self.block.list_boot_volumes=lambda **kw:O(data=[])
        specs=[("vcn",self.net,"create_vcn","get_vcn","list_vcns","delete_vcn"),("gateway",self.net,"create_internet_gateway","get_internet_gateway","list_internet_gateways","delete_internet_gateway"),("route",self.net,"create_route_table","get_route_table","list_route_tables","delete_route_table"),("security",self.net,"create_security_list","get_security_list","list_security_lists","delete_security_list"),("subnet",self.net,"create_subnet","get_subnet","list_subnets","delete_subnet"),("instance",self.compute,"launch_instance","get_instance","list_instances","terminate_instance")]
        for kind,c,create,get,listing,delete in specs:
            def make(details,opc_retry_token,kind=kind):
                self.creates.append((kind,opc_retry_token,details))
                obj=fixture(kind,kind+"-id",details);self.resources[kind]=obj
                if self.lose==kind:self.lose=None;raise TimeoutError("simulated lost create receipt")
                return O(data=obj)
            def fetch(rid,kind=kind):return O(data=self.resources[kind])
            def allrows(*args,kind=kind,**kw):return O(data=[self.resources[kind]] if kind in self.resources else [])
            def remove(rid,kind=kind,**kw):self.deletes.append((kind,rid));self.resources[kind].lifecycle_state="TERMINATED";return O(data=None)
            setattr(c,create,make);setattr(c,get,fetch);setattr(c,listing,allrows);setattr(c,delete,remove)
    def home(self):pass
    def usage(self,own_instance=None):return self.counts
    def boot_attachment(self,j):return O(id="boot-id",compartment_id=TENANCY,size_in_gbs=50,vpus_per_gb=10)
    def public_ip(self,j):return "8.8.4.4"
    def console_keys(self,j,timeout=480):return HOST,WG

class SetupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name);self.j=p.Journal(self.path/"setup.json");self.j.start(plan())
        self.api=FakeOracle()
        self.patch=patch.object(p,"rows",side_effect=lambda fn,*a,**kw:fn(*a,**kw).data);self.patch.start();self.addCleanup(self.patch.stop)
    def test_model_details_and_full_provision(self):
        ip,host,server=self.api.provision(self.j,"ssh-ed25519 "+HOST,WG,lambda _:None)
        self.assertEqual((ip,host,server),("8.8.4.4",HOST,WG))
        self.assertEqual([x[0] for x in self.api.creates],["vcn","gateway","route","security","subnet","instance"])
        spec=self.api.creates[-1][2];self.assertEqual(spec.shape,p.SHAPE);self.assertEqual(spec.source_details.boot_volume_size_in_gbs,50)
        self.assertTrue(spec.create_vnic_details.assign_public_ip)
        rules=self.api.creates[3][2].ingress_security_rules
        self.assertEqual([(r.protocol,r.source) for r in rules],[("6","8.8.8.8/32"),("17","8.8.8.8/32")])
        journal=p.Journal(self.j.path);self.api.provision(journal,"ssh-ed25519 "+HOST,WG,lambda _:None)
        self.assertEqual(len(self.api.creates),6)
        self.assertNotIn("PrivateKey",journal.path.read_text())
    def test_lost_create_receipt_reconcile(self):
        self.api.lose="gateway"
        with self.assertRaises(TimeoutError):self.api.provision(self.j,"ssh-ed25519 "+HOST,WG,lambda _:None)
        self.assertIn("gateway",p.Journal(self.j.path).data["pending"])
        j=p.Journal(self.j.path);self.api.provision(j,"ssh-ed25519 "+HOST,WG,lambda _:None)
        self.assertEqual(len(self.api.creates),6)
        self.assertEqual(j.data["pending"],{})
    def test_expired_uncertain_token_stops(self):
        self.j.data["pending"]["vcn"]={"token":"x","at":0};self.j.write()
        with self.assertRaisesRegex(p.SetupError,"expired"):self.api.ensure("vcn",self.j)
        self.assertFalse(self.api.creates)
    def test_cost_recheck_before_vm(self):
        self.api.counts=(2,150)
        with self.assertRaisesRegex(p.SetupError,"allowance changed"):self.api.provision(self.j,"ssh-ed25519 "+HOST,WG,lambda _:None)
        self.assertNotIn("instance",[x[0] for x in self.api.creates])
        self.assertEqual(len(self.api.creates),5)
    def test_wrong_account_blocks_writes(self):
        self.api.tenancy="ocid1.tenancy.oc1..other"
        with self.assertRaisesRegex(p.SetupError,"Different Oracle account"):self.api.ensure("vcn",self.j)
        self.assertFalse(self.api.creates)
    def test_network_drift_blocks_resume(self):
        self.api.provision(self.j,"ssh-ed25519 "+HOST,WG,lambda _:None)
        self.api.resources["security"].ingress_security_rules[0].source="0.0.0.0/0"
        with self.assertRaisesRegex(p.SetupError,"Ingress rules differ"):self.api.provision(self.j,"ssh-ed25519 "+HOST,WG,lambda _:None)
        self.assertEqual(len(self.api.creates),6)
    def test_cleanup_owned_only(self):
        self.api.provision(self.j,"ssh-ed25519 "+HOST,WG,lambda _:None)
        self.api.cleanup(self.j,lambda _:None)
        self.assertEqual([x[0] for x in self.api.deletes],["instance","subnet","security","route","gateway","vcn"])
        self.assertEqual(self.j.data["resources"],{});self.assertEqual(self.j.data["state"],"cleaned")
    def test_cleanup_refuses_unowned_resource(self):
        self.api.provision(self.j,"ssh-ed25519 "+HOST,WG,lambda _:None)
        self.api.resources["instance"].freeform_tags={}
        with self.assertRaisesRegex(p.SetupError,"Ownership changed"):self.api.cleanup(self.j,lambda _:None)
        self.assertEqual(self.api.deletes,[])
    def test_console_exact_marker_and_conflict(self):
        marker=f"GAMERELAY_BOOTSTRAP_READY {self.j.id} {HOST} {WG}"
        self.assertEqual(p.parse_console(marker,self.j.id),(HOST,WG))
        self.assertIsNone(p.parse_console(marker.replace(self.j.id,"0"*32),self.j.id))
        self.assertIsNone(p.parse_console(marker.replace(HOST,"invented"),self.j.id))
        with self.assertRaisesRegex(p.SetupError,"Conflicting"):p.parse_console(marker+"\n"+marker.replace(WG,base64.b64encode(b"x"*32).decode()),self.j.id)
    def test_cloud_init_no_private_keys_or_external_template(self):
        raw=base64.b64decode(p.cloud_init(self.j.id,WG)).decode()
        self.assertIn("GAMERELAY_BOOTSTRAP_READY",raw);self.assertIn(WG,raw)
        self.assertNotIn("PRIVATE KEY",raw);self.assertLess(len(p.cloud_init(self.j.id,WG)),32000)
        with self.assertRaises(p.SetupError):p.cloud_init(self.j.id,"injected; command")
        (self.path/"bootstrap.sh").write_text(raw,encoding="utf-8")
    def test_plan_rejects_shape_storage_and_nonpublic_ip(self):
        from dataclasses import replace
        for kw in (dict(shape="VM.Standard3.Flex"),dict(storage_gb=151),dict(micro_count=2),dict(source_ip="127.0.0.1"),dict(boot_gb=200)):
            with self.subTest(kw=kw),self.assertRaises((p.SetupError,ValueError)):replace(plan(),**kw)
    def test_plan_home_image_allowance_discovery(self):
        o=self.api;o.identity.list_region_subscriptions=lambda _:O(data=[O(region_name=REGION,is_home_region=True)])
        o.identity.list_availability_domains=lambda _:O(data=[O(name="test:PHX-AD-1")])
        o.compute.list_images=lambda *a,**kw:O(data=[O(lifecycle_state="AVAILABLE",compartment_id=None,display_name=plan().image_name,id=IMAGE)])
        o.compute.list_shapes=lambda *a,**kw:O(data=[O(shape=p.SHAPE)])
        result=o.plan("8.8.8.8");self.assertEqual(result,plan())
        o.counts=(0,151)
        with self.assertRaisesRegex(p.SetupError,"allowance"):o.plan("8.8.8.8")
    def test_boot_volume_guard(self):
        self.api.boot_attachment=lambda j:O(id="boot-id",compartment_id=TENANCY,size_in_gbs=100,vpus_per_gb=10)
        with self.assertRaisesRegex(p.SetupError,"Boot volume size"):self.api.provision(self.j,"ssh-ed25519 "+HOST,WG,lambda _:None)
        self.assertNotIn("host_key",self.j.data)
    def test_cost_inventory_keyword_parameters_and_all_compartments(self):
        api=p.Oracle.__new__(p.Oracle);api.tenancy=TENANCY
        api.identity=O(list_compartments=lambda *a,**kw:O(data=[O(id="child",lifecycle_state="ACTIVE")]),list_availability_domains=lambda *_:O(data=[O(name="AD1")]))
        api.compute=O(list_instances=lambda comp:O(data=[O(id="micro",shape=p.SHAPE,lifecycle_state="RUNNING")] if comp=="child" else []))
        api.block=O(list_volumes=lambda **kw:O(data=[O(size_in_gbs=50,lifecycle_state="AVAILABLE")]),list_boot_volumes=lambda **kw:O(data=[O(size_in_gbs=25,lifecycle_state="AVAILABLE")]))
        self.assertEqual(api.usage(),(1,150))
    def test_actual_local_private_directory_fixture(self):
        folder=win.private_dir(self.path/"acl")
        self.assertTrue(folder.is_dir())
    def test_real_dpapi_fixture_only(self):
        sample=b"synthetic test bytes"
        for machine in (False,True):
            encrypted=win.protected(sample,description="gamerelay",machine=machine)
            self.assertNotIn(sample,encrypted)
            self.assertEqual(win.protected(encrypted,decrypt=True),sample)
    def test_no_adoption_of_existing_service(self):
        with patch.object(win,"requirements",return_value={"ssh":True,"wg":True}),patch.object(win,"tunnel_service",return_value={"PathName":"unrelated"}):
            with self.assertRaisesRegex(p.SetupError,"already exists"):win.preflight()
    def test_owned_service_exact_path(self):
        path=self.path/"gamerelay.conf.dpapi"
        self.assertTrue(win.owns_service({"PathName":f'"{win.WG_UI}" /tunnelservice "{path}"'},path))
        self.assertFalse(win.owns_service({"PathName":f'"{win.WG_UI}" /tunnelservice "{path}.other"'},path))
    def test_wizard_renders_pages_without_cloud_or_host_mutation(self):
        local=MagicMock();local.requirements.return_value={"OpenSSH":True,"WireGuard":True}
        oracle=MagicMock()
        w=ui.Wizard(data=self.path/"ui",oracle_factory=oracle,local=local);w.attributes("-alpha",0.0)
        try:
            w.update();self.assertEqual(w.stage,0);oracle.assert_not_called()
            w.page(1);w.update();w.plan=plan();w.page(2);w.update();w.page(3);w.update();w.page(4);w.update()
            self.assertFalse(w.journal.path.exists());oracle.assert_not_called()
        finally:w.destroy()

if __name__=="__main__":unittest.main()
