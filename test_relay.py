import unittest
from unittest.mock import patch, Mock
from types import SimpleNamespace
import relay_core as c
import sys, types
if sys.platform == 'win32': sys.modules['fcntl'] = types.ModuleType('fcntl')
import relay_server as server

class Tests(unittest.TestCase):
    def test_ports(self):
        for proto,pub,local in [('tcp',22,25565),('udp',19132,5678),('tcp',51820,25565),('tcp',65536,25565),('x',25565,25565)]:
            with self.assertRaises(ValueError):c.Profile('bad',proto,pub,local)
            with self.assertRaises(ValueError):server.validate(proto,pub,local)
    def test_exact_rules(self):
        for p in c.DEFAULTS:
            r=server.rules(p.protocol,p.public,p.local)
            self.assertEqual(4,len(r))
            for _,_,args in r:self.assertIn(p.tag,args)
            self.assertIn('10.77.88.2:'+str(p.local),r[-1][2])
            self.assertIn('10.77.88.1',r[2][2])
    def test_cloud_preserve_then_remove(self):
        from oci.core.models import IngressSecurityRule
        keep=IngressSecurityRule(protocol='6',source='192.0.2.55/32',source_type='CIDR_BLOCK',is_stateless=False,description='Home only - SSH')
        rs=[keep]
        client=Mock()
        client.get_security_list.side_effect=lambda _:SimpleNamespace(data=SimpleNamespace(display_name=c.SECURITY_NAME,ingress_security_rules=list(rs)),headers={'etag':'test-etag'})
        def update(_id,details,**kw):
            self.assertEqual(kw['if_match'],'test-etag'); self.assertIsNone(details.egress_security_rules)
            rs[:]=details.ingress_security_rules
        client.update_security_list.side_effect=update
        for p in c.DEFAULTS:
            self.assertTrue(c.cloud_change(client,p,True))
            self.assertTrue(c.cloud_has(client,p))
            self.assertFalse(c.cloud_change(client,p,True))
            self.assertIs(rs[0],keep)
            self.assertTrue(c.cloud_change(client,p,False))
            self.assertEqual(rs,[keep])
    def test_dual_stack_tcp_listener(self):
        p=c.DEFAULTS[0]
        with patch.object(c,'run',return_value='::'),patch.object(c.socket,'create_connection') as connect:
            self.assertTrue(c.listening(p))
            connect.assert_called_once_with((c.TUNNEL_PC,p.local),timeout=2)
            connect.side_effect=OSError('IPv6 only')
            self.assertFalse(c.listening(p))
        with patch.object(c,'run',return_value='0.0.0.0'),patch.object(c.socket,'create_connection') as connect:
            self.assertTrue(c.listening(p))
            connect.assert_not_called()
    def test_enable_without_listener(self):
        p=c.DEFAULTS[0]
        with patch.object(c,'tunnel_connected',return_value=True),patch.object(c,'listening',return_value=False),patch.object(c,'ssh',side_effect=[{'status':'off'},[],{'status':'active'}]) as ssh,patch.object(c,'cloud_client',return_value=Mock()),patch.object(c,'cloud_rules'),patch.object(c,'cloud_has',side_effect=[False,True]),patch.object(c,'cloud_change') as change,patch.object(c,'firewall') as fw,patch.object(c.socket,'create_connection') as connect:
            self.assertIn('waiting for server',c.enable_profile(p))
            fw.assert_called_once_with(p,True)
            self.assertTrue(change.call_args.args[2])
            ssh.assert_called_with('enable',p)
            connect.assert_not_called()
    def test_offline_tunnel_still_blocks(self):
        with patch.object(c,'tunnel_connected',return_value=False),patch.object(c,'cloud_client') as cloud:
            with self.assertRaisesRegex(RuntimeError,'WireGuard'):c.enable_profile(c.DEFAULTS[0])
            cloud.assert_not_called()
    def test_enable_rolls_back(self):
        p=c.DEFAULTS[0]; events=[]
        def ssh(action,p=None):
            events.append("vm:"+action)
            if action=='list':return []
            if action=='enable':raise RuntimeError('fixture failure')
            return {'status':'off'}
        with patch.object(c,'tunnel_connected',return_value=True),patch.object(c,'listening',return_value=True),patch.object(c,'ssh',side_effect=ssh),patch.object(c,'cloud_client',return_value=Mock()),patch.object(c,'cloud_rules'),patch.object(c,'cloud_has',return_value=False),patch.object(c,'cloud_change',side_effect=lambda client,p,enable:events.append('cloud:'+str(enable))),patch.object(c,'firewall',side_effect=lambda p,enable:events.append('windows:'+str(enable))):
            with self.assertRaisesRegex(RuntimeError,'rolled back'):c.enable_profile(p)
        self.assertEqual(events,['vm:status','vm:list','windows:True','cloud:True','vm:enable','vm:disable','cloud:False','windows:False'])
    def test_disable_cloud_expired(self):
        p=c.DEFAULTS[0]
        with patch.object(c,'ssh',return_value={'status':'off'}) as s,patch.object(c,'cloud_client',side_effect=RuntimeError('login needed')),patch.object(c,'firewall') as f:
            self.assertIn('Oracle rule cleanup',c.disable_profile(p))
            s.assert_called_once_with('disable',p);f.assert_called_once_with(p,False)
if __name__=="__main__":unittest.main(verbosity=2)

