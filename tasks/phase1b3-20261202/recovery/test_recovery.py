"""Fault-injection tests for operator control flow. All privileged operations are stubs."""
import contextlib, importlib.util, io, json, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
path=Path(__file__).with_name('verify_and_retire.py')
spec=importlib.util.spec_from_file_location('recovery_driver',path)
driver=importlib.util.module_from_spec(spec);spec.loader.exec_module(driver)
def cp(rc=0,out=''):
    return subprocess.CompletedProcess([],rc,out,'')
class Recovery(unittest.TestCase):
    def simulate(self,active=True,fault='',auth=True):
        state={'active':active,'retired':not active,'attempts':0}
        def fake_root(*args):
            if 'disable-history' in args:
                state['attempts']+=1
                if fault=='disable':return cp(1)
                state.update(active=False,retired=True)
            if '-ll' in args:return cp(1,f'User {driver.S} is not allowed to run sudo on nexus-services.')
            if args[0]=='/usr/bin/stat':return cp(0,'0:0:700:directory')
            return cp()
        def matches(p,*args):
            if p==driver.ADMIN:return fault!='helper'
            if p==driver.RULE:return state['active'] and fault!='rule'
            return state['retired']
        def absent(p):
            if p==driver.RULE:return not state['active']
            if p==driver.OLD:return not state['retired']
            return True
        def diagnose():
            if fault=='probe':raise ValueError('probe')
        with tempfile.TemporaryDirectory() as d, contextlib.ExitStack() as stk:
            for attr,val in dict(HERE=Path(d),root=fake_root,matches=matches,known_absent=absent,policy_recording=lambda:None,terminal_recording=lambda:None,diagnose=diagnose,acl=lambda *a:cp(1),call=lambda *a:cp(1)).items():
                stk.enter_context(patch.object(driver,attr,val))
            stk.enter_context(patch.object(driver.subprocess,'run',return_value=cp(0 if auth else 1)))
            stk.enter_context(patch.object(driver.signal,'signal'))
            stk.enter_context(patch.object(sys,'argv',['driver','--verify-and-retire']))
            with contextlib.redirect_stdout(io.StringIO()): rc=driver.main()
            return rc,state
    def test_active_rule_retired_once(self): self.assertEqual(self.simulate(),(0,{'active':False,'retired':True,'attempts':1}))
    def test_probe_failure_still_retires(self):
        rc,s=self.simulate(fault='probe');self.assertEqual((rc,s['attempts'],s['active']),(1,1,False))
    def test_ambiguous_retirement_never_retried(self):
        rc,s=self.simulate(fault='disable');self.assertEqual((rc,s['attempts'],s['active']),(1,1,True))
    def test_already_retired(self): self.assertEqual(self.simulate(active=False)[1]['attempts'],0)
    def test_drifted_rule_preserved(self): self.assertEqual(self.simulate(fault='rule')[1]['attempts'],0)
    def test_untrusted_helper_never_used(self): self.assertEqual(self.simulate(fault='helper')[1]['attempts'],0)
    def test_no_privilege(self): self.assertEqual(self.simulate(auth=False)[1]['attempts'],0)
if __name__=='__main__': unittest.main()
