"""First-run OCI provisioning. No AI, no existing-resource adoption, no game ports.

All cloud mutations require a reviewed, journaled plan. Billing is never promised:
only the documented home-region E2 micro/50 GB configuration is offered.
"""
from __future__ import annotations
import base64, ipaddress, json, os, re, subprocess, time, uuid, struct
from pathlib import Path
from dataclasses import dataclass, asdict
import oci
import relay_core as core

SHAPE = "VM.Standard.E2.1.Micro"
BOOT_GB = 50
CIDR = "10.66.0.0/24"
TAG = "GameRelaySetup"
ROOT = Path(__file__).resolve().parent
M = oci.core.models
NO_RETRY = oci.retry.NoneRetryStrategy()
KEY_RE = re.compile(r"[A-Za-z0-9+/]{43}=")
REGION_RE = re.compile(r"[a-z][a-z0-9-]{3,40}-[0-9]+")

class SetupError(RuntimeError): pass

def ipv4(value):
    ip=ipaddress.IPv4Address(value)
    if not ip.is_global or ip.is_multicast: raise SetupError("Use the public IPv4 of your current Internet connection.")
    return str(ip)

def rows(method, *args, **kw):
    return oci.pagination.list_call_get_all_results(method,*args,**kw).data

def active(item): return getattr(item,"lifecycle_state","") not in ("TERMINATED","DELETED")

def fail_safe(exc):
    if isinstance(exc,SetupError): return str(exc)
    if isinstance(exc,oci.exceptions.ServiceError):
        return f"Oracle returned {exc.status} ({exc.code}). Review capacity, permissions or the saved setup; no paid fallback."
    return "Setup did not complete. Progress is retained; review the setup journal and reconnect before retrying."

@dataclass(frozen=True)
class Plan:
    tenancy: str
    region: str
    availability_domain: str
    image_id: str
    image_name: str
    source_ip: str
    micro_count: int
    storage_gb: int
    shape: str = SHAPE
    boot_gb: int = BOOT_GB
    def __post_init__(self):
        if self.shape!=SHAPE or self.boot_gb!=BOOT_GB or not REGION_RE.fullmatch(self.region):
            raise SetupError("Only the reviewed E2 micro / 50 GB home-region plan is supported.")
        if ipv4(self.source_ip)!=self.source_ip or not self.tenancy.startswith("ocid1.tenancy.") or not self.image_id.startswith("ocid1.image."):
            raise SetupError("Invalid provisioning plan.")
        if not (0<=self.micro_count<2 and 0<=self.storage_gb<=150):
            raise SetupError("Insufficient free-eligible compute/storage headroom.")
    def review(self):
        return (f"Account: {self.tenancy[-12:]}  |  Home region: {self.region}\n"
                f"{self.availability_domain}\n{self.image_name}\n"
                f"1 x {SHAPE}; 50 GB balanced boot volume; 1 ephemeral IPv4.\n"
                f"Existing E2 micro instances: {self.micro_count}/2; home-region volume allocation: {self.storage_gb}/200 GB.\n"
                f"Dedicated VCN/subnet/route/security list. SSH and WireGuard only from {self.source_ip}/32. No game ports.\n"
                "Designed for Always Free allowances. Oracle billing/traffic/capacity are account-dependent; no paid alternatives will be created.")

class Journal:
    def __init__(self,path):
        self.path=Path(path)
        self.data=json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else None
        if self.data and (self.data.get("version")!=1 or not re.fullmatch(r"[0-9a-f]{32}",self.data.get("id",""))):
            raise SetupError("Unsupported setup journal; do not overwrite it.")
    def write(self):
        tmp=self.path.with_suffix(".tmp")
        self.path.parent.mkdir(parents=True,exist_ok=True)
        tmp.write_text(json.dumps(self.data,indent=2)+"\n",encoding="utf-8")
        os.replace(tmp,self.path)
    def start(self,plan):
        if self.data: raise SetupError("A setup already exists; resume or clean it up first.")
        self.data={"version":1,"id":uuid.uuid4().hex,"plan":asdict(plan),"resources":{},"pending":{},"state":"approved"}
        self.write()
    @property
    def plan(self): return Plan(**self.data["plan"])
    @property
    def id(self): return self.data["id"]
    def set(self,key,value):
        self.data[key]=value;self.write()
    def put(self,kind,value):
        self.data["resources"][kind]=value;self.data["pending"].pop(kind,None);self.write()

class Oracle:
    def __init__(self,config_file=core.CONFIG):
        cfg=oci.config.from_file(str(config_file),core.PROFILE)
        token_path=cfg.get("security_token_file")
        if not token_path:raise SetupError("Use the official temporary Oracle browser session.")
        token=Path(token_path).read_text().strip()
        signer=oci.auth.signers.SecurityTokenSigner(token,oci.signer.load_private_key_from_file(cfg["key_file"]))
        self.region=cfg["region"];self.tenancy=cfg["tenancy"]
        kw=dict(signer=signer,timeout=(8,30),retry_strategy=NO_RETRY)
        self.identity=oci.identity.IdentityClient(cfg,**kw)
        self.net=oci.core.VirtualNetworkClient(cfg,**kw)
        self.compute=oci.core.ComputeClient(cfg,**kw)
        self.block=oci.core.BlockstorageClient(cfg,**kw)
        self.home()
    def home(self):
        subscriptions=rows(self.identity.list_region_subscriptions,self.tenancy)
        homes=[r.region_name for r in subscriptions if r.is_home_region]
        if homes!=[self.region]:raise SetupError("Sign in to your tenancy's home region; Always Free compute is home-region only.")
    def domains(self):return rows(self.identity.list_availability_domains,self.tenancy)
    def usage(self, own_instance=None):
        # Refuse incomplete visibility. ANY is deliberate: enumerate all active compartments
        # then require each resource list; a permission failure blocks provisioning.
        compartments=[self.tenancy]+[x.id for x in rows(self.identity.list_compartments,self.tenancy,compartment_id_in_subtree=True,access_level="ANY") if x.lifecycle_state=="ACTIVE"]
        micro=0;storage=0
        domains=self.domains()
        for comp in compartments:
            for instance in rows(self.compute.list_instances,comp):
                if active(instance) and instance.shape==SHAPE and instance.id!=own_instance:micro+=1
            for vol in rows(self.block.list_volumes,compartment_id=comp):
                if active(vol):
                    if not vol.size_in_gbs:raise SetupError("Could not verify volume usage.")
                    storage+=int(vol.size_in_gbs)
            for ad in domains:
                for vol in rows(self.block.list_boot_volumes,availability_domain=ad.name,compartment_id=comp):
                    if active(vol):
                        if not vol.size_in_gbs:raise SetupError("Could not verify boot volume usage.")
                        storage+=int(vol.size_in_gbs)
        return micro,storage
    def plan(self,source):
        self.home()
        micro,storage=self.usage()
        if micro>=2 or storage>150:raise SetupError("No verified allowance for one additional micro and 50 GB boot volume.")
        images=rows(self.compute.list_images,self.tenancy,operating_system="Canonical Ubuntu",operating_system_version="24.04",shape=SHAPE,sort_by="TIMECREATED",sort_order="DESC")
        images=[x for x in images if x.lifecycle_state=="AVAILABLE" and not x.compartment_id and re.fullmatch(r"Canonical-Ubuntu-24\.04(?:-Minimal)?-[0-9.\-]+",x.display_name or "")]
        if not images:raise SetupError("No verified Oracle-published Ubuntu 24.04 x64 image for the fixed micro shape.")
        domains=[d.name for d in self.domains() if any(s.shape==SHAPE for s in rows(self.compute.list_shapes,self.tenancy,availability_domain=d.name,image_id=images[0].id))]
        if not domains:raise SetupError("E2 micro is not offered in the home region; no paid fallback.")
        return Plan(self.tenancy,self.region,domains[0],images[0].id,images[0].display_name,ipv4(source),micro,storage)

    def check_plan(self,plan):
        self.home()
        if (plan.tenancy,plan.region)!=(self.tenancy,self.region):raise SetupError("Different Oracle account/region; reconnect to the original.")
    def spec(self,kind,j,ssh_pub=None,wg_pub=None):
        p=j.plan; ids=j.data["resources"]; name=f"GameRelay-{j.id[:10]}-{kind}"
        common=dict(compartment_id=p.tenancy,display_name=name,freeform_tags={TAG:j.id})
        n=self.net
        if kind=="vcn":return n.create_vcn,n.get_vcn,n.list_vcns,{},M.CreateVcnDetails(**common,cidr_block=CIDR)
        if kind=="gateway":return n.create_internet_gateway,n.get_internet_gateway,n.list_internet_gateways,{"vcn_id":ids["vcn"]},M.CreateInternetGatewayDetails(**common,vcn_id=ids["vcn"],is_enabled=True)
        if kind=="route":return n.create_route_table,n.get_route_table,n.list_route_tables,{"vcn_id":ids["vcn"]},M.CreateRouteTableDetails(**common,vcn_id=ids["vcn"],route_rules=[M.RouteRule(destination="0.0.0.0/0",destination_type="CIDR_BLOCK",network_entity_id=ids["gateway"])])
        if kind=="security":
            rng=lambda port:M.PortRange(min=port,max=port)
            rules=[M.IngressSecurityRule(protocol="6",source=p.source_ip+"/32",source_type="CIDR_BLOCK",is_stateless=False,tcp_options=M.TcpOptions(destination_port_range=rng(22)),description="GameRelay SSH setup"),
                   M.IngressSecurityRule(protocol="17",source=p.source_ip+"/32",source_type="CIDR_BLOCK",is_stateless=False,udp_options=M.UdpOptions(destination_port_range=rng(51820)),description="GameRelay WireGuard")]
            return n.create_security_list,n.get_security_list,n.list_security_lists,{"vcn_id":ids["vcn"]},M.CreateSecurityListDetails(**common,vcn_id=ids["vcn"],ingress_security_rules=rules,egress_security_rules=[M.EgressSecurityRule(protocol="all",destination="0.0.0.0/0",destination_type="CIDR_BLOCK",is_stateless=False)])
        if kind=="subnet":return n.create_subnet,n.get_subnet,n.list_subnets,{"vcn_id":ids["vcn"]},M.CreateSubnetDetails(**common,vcn_id=ids["vcn"],cidr_block=CIDR,route_table_id=ids["route"],security_list_ids=[ids["security"]],prohibit_public_ip_on_vnic=False)
        if kind=="instance":
            return self.compute.launch_instance,self.compute.get_instance,self.compute.list_instances,{},M.LaunchInstanceDetails(**common,availability_domain=p.availability_domain,shape=SHAPE,
                create_vnic_details=M.CreateVnicDetails(subnet_id=ids["subnet"],assign_public_ip=True,assign_private_dns_record=False),
                source_details=M.InstanceSourceViaImageDetails(image_id=p.image_id,boot_volume_size_in_gbs=BOOT_GB,boot_volume_vpus_per_gb=10),
                metadata={"ssh_authorized_keys":ssh_pub or "","user_data":cloud_init(j.id,wg_pub) if wg_pub else ""})
        raise SetupError("Unknown setup resource.")
    def owned(self,obj,j,kind):
        if getattr(obj,"freeform_tags",{}).get(TAG)!=j.id or obj.compartment_id!=j.plan.tenancy or obj.display_name!=f"GameRelay-{j.id[:10]}-{kind}":
            raise SetupError(f"Ownership changed for {kind}; no changes made.")
        if kind not in ("vcn","instance") and obj.vcn_id!=j.data["resources"]["vcn"]:raise SetupError("Unexpected network association.")
        if kind=="instance" and (obj.shape!=SHAPE or obj.availability_domain!=j.plan.availability_domain or obj.image_id!=j.plan.image_id):raise SetupError("Unexpected VM shape or availability domain.")
        return obj
    def wait(self,getter,resource_id,desired,timeout=300):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            result=getter(resource_id).data
            if result.lifecycle_state==desired:return result
            if result.lifecycle_state in ("FAULTY","FAILED","TERMINATED","DELETED","TERMINATING") and desired not in ("TERMINATED","DELETED"):
                raise SetupError("Cloud resource entered a failed or removed state.")
            time.sleep(3)
        raise SetupError("Timed out waiting for Oracle. Resume after checking the saved resource.")
    def ensure(self,kind,j,ssh_pub=None,wg_pub=None):
        self.check_plan(j.plan)
        create,get,listing,filters,details=self.spec(kind,j,ssh_pub,wg_pub)
        saved=j.data["resources"].get(kind)
        if not saved:
            matches=[o for o in rows(listing,j.plan.tenancy,**filters) if active(o) and getattr(o,"freeform_tags",{}).get(TAG)==j.id and o.display_name==details.display_name]
            if len(matches)>1:raise SetupError(f"Multiple matching {kind} resources; review before proceeding.")
            if matches:
                saved=self.owned(matches[0],j,kind).id;j.put(kind,saved)
            else:
                if kind=="instance":
                    micro,storage=self.usage()
                    if micro>=2 or storage>150:raise SetupError("The free-eligible allowance changed. No instance created.")
                pending=j.data["pending"].get(kind)
                if pending:
                    # Retry only the same idempotency key inside Oracle's 24-hour window.
                    if time.time()-pending["at"]>23*3600:raise SetupError("Previous creation outcome is unresolved and retry token expired. Inspect Oracle before resuming.")
                else:
                    pending={"token":uuid.uuid4().hex,"at":time.time()};j.data["pending"][kind]=pending;j.write()
                try:
                    response=create(details,opc_retry_token=pending["token"])
                except oci.exceptions.ServiceError as exc:
                    # Definitive validation/authorization failures cannot have created the resource.
                    # Keep pending for timeout, 5xx, conflict or uncertain statuses.
                    if exc.status in (400,401,403,404,422):
                        j.data["pending"].pop(kind,None);j.write()
                    raise
                saved=self.owned(response.data,j,kind).id
                j.put(kind,saved)
        result=self.owned(self.wait(get,saved,"RUNNING" if kind=="instance" else "AVAILABLE"),j,kind)
        self.verify_spec(result,details,kind)
        return result
    @staticmethod
    def verify_spec(obj,details,kind):
        if kind=="vcn" and (obj.cidr_blocks or [obj.cidr_block])!=[details.cidr_block]:raise SetupError("VCN CIDR differs from the reviewed plan.")
        if kind=="gateway" and not obj.is_enabled:raise SetupError("Internet gateway not enabled.")
        if kind=="route":
            if len(obj.route_rules)!=1 or obj.route_rules[0].destination!="0.0.0.0/0" or obj.route_rules[0].network_entity_id!=details.route_rules[0].network_entity_id:raise SetupError("Route table differs from the reviewed plan.")
        if kind=="security":
            def signature(r):
                opt=r.tcp_options if r.protocol=="6" else r.udp_options if r.protocol=="17" else None
                ports=opt.destination_port_range if opt else None
                return (r.protocol,r.source,r.source_type,r.is_stateless,ports.min if ports else None,ports.max if ports else None,bool(opt and opt.source_port_range))
            if sorted(map(signature,obj.ingress_security_rules))!=sorted(map(signature,details.ingress_security_rules)):
                raise SetupError("Ingress rules differ from the reviewed SSH/WireGuard-only plan.")
            if len(obj.egress_security_rules)!=1 or obj.egress_security_rules[0].protocol!="all" or obj.egress_security_rules[0].destination!="0.0.0.0/0":raise SetupError("Unexpected egress rules.")
        if kind=="subnet" and (obj.cidr_block!=details.cidr_block or obj.route_table_id!=details.route_table_id or obj.security_list_ids!=details.security_list_ids or obj.prohibit_public_ip_on_vnic):
            raise SetupError("Subnet differs from the reviewed private setup.")
        if kind=="instance" and obj.image_id!=details.source_details.image_id:raise SetupError("Unexpected VM image.")
    def boot_attachment(self,j):
        attachments=rows(self.compute.list_boot_volume_attachments,j.plan.availability_domain,j.plan.tenancy,instance_id=j.data["resources"]["instance"])
        attached=[x for x in attachments if x.lifecycle_state=="ATTACHED"]
        if len(attached)!=1:raise SetupError("Expected one boot volume attached to the dedicated relay.")
        volume=self.block.get_boot_volume(attached[0].boot_volume_id).data
        return volume
    def verify_boot(self,j):
        volume=self.boot_attachment(j)
        if volume.compartment_id!=j.plan.tenancy or volume.size_in_gbs!=BOOT_GB or volume.vpus_per_gb!=10:
            raise SetupError("Boot volume size/performance differs from the reviewed 50 GB plan.")
        j.set("boot_volume_id",volume.id)
    def public_ip(self,j):
        instance=j.data["resources"]["instance"]
        attachments=rows(self.compute.list_vnic_attachments,j.plan.tenancy,instance_id=instance)
        vnics=[self.net.get_vnic(x.vnic_id).data for x in attachments if x.lifecycle_state=="ATTACHED"]
        primary=[x for x in vnics if x.is_primary and x.subnet_id==j.data["resources"]["subnet"]]
        if len(vnics)!=1 or len(primary)!=1 or primary[0].nsg_ids:raise SetupError("Expected one primary VNIC in the dedicated subnet.")
        return ipv4(primary[0].public_ip)
    def console_keys(self,j,timeout=480):
        instance=j.data["resources"]["instance"];end=time.monotonic()+timeout
        while time.monotonic()<end:
            h=self.compute.capture_console_history(M.CaptureConsoleHistoryDetails(instance_id=instance,display_name=f"GameRelay-{j.id[:10]}-bootstrap")).data
            try:
                self.wait(self.compute.get_console_history,h.id,"SUCCEEDED",90)
                resp=self.compute.get_console_history_content(h.id);raw=resp.data if isinstance(resp.data,bytes) else resp.data.content
                result=parse_console(raw.decode("utf-8",errors="replace"),j.id)
                if result:return result
            finally:
                # Delete only this capture that the wizard just created, never instance resources.
                try:self.compute.delete_console_history(h.id)
                except oci.exceptions.ServiceError:pass
            time.sleep(15)
        raise SetupError("VM bootstrap key receipt not found yet. Resume; inspect VM console if it persists. SSH trust was not bypassed.")
    def provision(self,j,ssh_pub,wg_pub,report):
        self.check_plan(j.plan)
        for kind,label in [("vcn","Dedicated network"),("gateway","Internet gateway"),("route","Route table"),("security","Restricted security list"),("subnet","Public subnet"),("instance","Ubuntu relay VM")]:
            report("Preparing "+label)
            self.ensure(kind,j,ssh_pub,wg_pub)
            report(label+" verified")
        instance=self.compute.get_instance(j.data["resources"]["instance"]).data
        if instance.source_details and getattr(instance.source_details,"boot_volume_size_in_gbs",None) not in (None,BOOT_GB):
            raise SetupError("VM boot volume size differs; inspect Oracle before proceeding.")
        self.verify_boot(j)
        ip=self.public_ip(j);j.set("public_ip",ip)
        if not j.data.get("host_key") or not j.data.get("server_key"):
            report("Waiting for the authenticated VM console bootstrap receipt")
            host,server=self.console_keys(j)
            j.set("host_key",host);j.set("server_key",server)
        return ip,j.data["host_key"],j.data["server_key"]
    def cleanup(self,j,report):
        self.check_plan(j.plan)
        if j.data.get("state")=="finished":raise SetupError("Finished relay must be retired through the documented live-relay workflow.")
        # Reconcile pending handles; never retry their create or delete unknown resources.
        for kind in list(j.data["pending"]):
            if kind=="vcn" or "vcn" in j.data["resources"]:
                _,_,listing,filters,details=self.spec(kind,j)
                matches=[o for o in rows(listing,j.plan.tenancy,**filters) if active(o) and getattr(o,"freeform_tags",{}).get(TAG)==j.id and o.display_name==details.display_name]
                if len(matches)>1:raise SetupError("Ambiguous pending resource; inspect Oracle.")
                if matches:j.put(kind,self.owned(matches[0],j,kind).id)
                else:raise SetupError("An earlier create may still be pending. Inspect Oracle; no cleanup attempted.")
        for kind,client,method in [("instance",self.compute,"terminate_instance"),("subnet",self.net,"delete_subnet"),("security",self.net,"delete_security_list"),("route",self.net,"delete_route_table"),("gateway",self.net,"delete_internet_gateway"),("vcn",self.net,"delete_vcn")]:
            rid=j.data["resources"].get(kind)
            if not rid:continue
            _,get,_,_,_=self.spec(kind,j)
            try:obj=self.owned(get(rid).data,j,kind)
            except oci.exceptions.ServiceError as exc:
                if exc.status!=404:raise
                # OCI's 404 can also mean no permission: don't assume deletion.
                raise SetupError(f"Cannot read {kind}; manually verify removal/permission before continuing.")
            if kind=="instance":
                if obj.lifecycle_state!="TERMINATED":
                    if obj.lifecycle_state!="TERMINATING":
                        # Bind deletion verification to the volume actually attached to the owned instance.
                        if not j.data.get("boot_volume_id"):
                            volume=self.boot_attachment(j);j.set("boot_volume_id",volume.id)
                        client.terminate_instance(rid,preserve_boot_volume=False)
                    self.wait(get,rid,"TERMINATED",480)
                volume_id=j.data.get("boot_volume_id")
                if not volume_id:raise SetupError("Boot volume cleanup cannot be verified; inspect Oracle before deleting the network.")
                end=time.monotonic()+240
                while time.monotonic()<end:
                    if not any(v.id==volume_id and active(v) for v in rows(self.block.list_boot_volumes,availability_domain=j.plan.availability_domain,compartment_id=j.plan.tenancy)):break
                    time.sleep(3)
                else:raise SetupError("Boot volume still exists. Inspect Oracle before continuing cleanup.")
            else:
                if obj.lifecycle_state not in ("TERMINATED","TERMINATING","DELETED"):getattr(client,method)(rid)
                # Read listing, not a potentially ambiguous 404.
                _,_,listing,filters,_=self.spec(kind,j);end=time.monotonic()+180
                while time.monotonic()<end:
                    if not any(x.id==rid and active(x) for x in rows(listing,j.plan.tenancy,**filters)):break
                    time.sleep(3)
                else:raise SetupError(f"Removal of {kind} not yet verified.")
            j.data["resources"].pop(kind);j.write();report(kind+" removed")
        j.set("state","cleaned")

def valid_host_key(key):
    try:
        blob=base64.b64decode(key,validate=True)
        n=struct.unpack(">I",blob[:4])[0]
        return n==11 and blob[4:15]==b"ssh-ed25519" and blob[15:19]==b"\0\0\0 " and len(blob)==51
    except Exception:return False

def parse_console(text,setup_id):
    results=set()
    for line in text.splitlines():
        bits=line.strip().split()
        if len(bits)==4 and bits[0]=="GAMERELAY_BOOTSTRAP_READY" and bits[1]==setup_id and valid_host_key(bits[2]) and KEY_RE.fullmatch(bits[3]):
            results.add((bits[2],bits[3]))
    if len(results)>1:raise SetupError("Conflicting authenticated bootstrap receipts; stop and inspect VM console.")
    return next(iter(results)) if results else None

def cloud_init(setup_id,client):
    if not re.fullmatch(r"[0-9a-f]{32}",setup_id) or not client or not KEY_RE.fullmatch(client):raise SetupError("Invalid setup key or identifier.")
    script=(ROOT/"install-relay.sh").read_text(encoding="utf-8")
    server=(ROOT/"relay_server.py").read_text(encoding="utf-8")
    payload="#!/bin/bash\nset -euo pipefail\numask 077\ninstall -d -m 700 /root/gamerelay-bootstrap\ncd /root/gamerelay-bootstrap\n"
    for name,data in [("install-relay.sh",script),("relay_server.py",server)]:
        payload+=f"printf '%s' '{base64.b64encode(data.encode()).decode()}' | base64 -d > {name}\n"
    payload+=f"printf '%s\\nINSTALL\\n' '{client}' | bash ./install-relay.sh\n"
    payload+="systemctl is-active --quiet wg-quick@gamerelay\n"
    payload+="host=$(awk '{print $2}' /etc/ssh/ssh_host_ed25519_key.pub)\nserver=$(cat /etc/gamerelay/server.pub)\n"
    payload+=f"printf 'GAMERELAY_BOOTSTRAP_READY {setup_id} %s %s\\n' \"$host\" \"$server\" >/dev/console\n"
    encoded=base64.b64encode(payload.encode()).decode()
    if len(encoded)>32000:raise SetupError("Cloud-init bootstrap exceeds reviewed metadata size.")
    return encoded
