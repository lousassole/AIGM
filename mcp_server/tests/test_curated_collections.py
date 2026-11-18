import json
import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import curated_collections as cc

class CuratedCollectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        (self.root/'content/community_packages').mkdir(parents=True)
    def tearDown(self): self.tmp.cleanup()
    def package(self, pid, ver, deps=None, trust='approved', active=True):
        p=self.root/'content/community_packages'/pid/ver; p.mkdir(parents=True)
        (p/'gm_package.json').write_text(json.dumps({'package_id':pid,'version':ver,'title':pid,'dependencies':deps or []}))
        (p/'INSTALL_INFO.json').write_text(json.dumps({'trust_status':trust,'activated':active}))
    def collection(self, entries, ver='1.0.0'):
        return {'version':ver,'title':'Ashen Kingdom','author':'GM','packages':entries}
    def create(self, entries):
        return cc.create_collection(self.root,'ashen_kingdom',self.collection(entries))
    def test_semver_constraints(self):
        self.assertTrue(cc.satisfies('1.4.2','^1.2.0'))
        self.assertFalse(cc.satisfies('2.0.0','^1.2.0'))
        self.assertTrue(cc.satisfies('1.2.9','~1.2.0'))
        self.assertTrue(cc.satisfies('1.5.0','>=1.2.0,<2.0.0'))
    def test_collection_references_packages_and_resolves_transitive_dependencies(self):
        self.package('environment','1.2.0',[{'package_id':'shared_assets','version':'^2.0.0'}])
        self.package('shared_assets','2.1.0')
        self.create([{'package_id':'environment','version':'^1.0.0'}])
        r=cc.resolve_collection(self.root,'ashen_kingdom')
        self.assertTrue(r['resolved']); self.assertTrue(r['ready_for_gm_review'])
        self.assertEqual({x['package_id'] for x in r['packages']},{'environment','shared_assets'})
        self.assertTrue(r['plan_only']); self.assertFalse(r['activation_performed'])
    def test_missing_dependency_reported(self):
        self.package('creature','1.0.0',[{'package_id':'skeletons','version':'1.0.0'}])
        self.create([{'package_id':'creature'}])
        r=cc.resolve_collection(self.root,'ashen_kingdom')
        self.assertFalse(r['resolved']); self.assertEqual(r['missing'][0]['package_id'],'skeletons')
    def test_version_mismatch_reported(self):
        self.package('terrain','1.0.0')
        self.create([{'package_id':'terrain','version':'^2.0.0'}])
        self.assertEqual(cc.resolve_collection(self.root,'ashen_kingdom')['conflicts'][0]['package_id'],'terrain')
    def test_trust_and_activation_are_review_gates(self):
        self.package('quests','1.0.0',trust='untrusted',active=False)
        self.create([{'package_id':'quests'}])
        r=cc.resolve_collection(self.root,'ashen_kingdom')
        self.assertTrue(r['resolved']); self.assertFalse(r['ready_for_gm_review'])
        self.assertEqual(r['unapproved_or_inactive'][0]['trust_status'],'untrusted')
    def test_dependency_cycle_detected(self):
        self.package('a_pack','1.0.0',[{'package_id':'b_pack','version':'*'}])
        self.package('b_pack','1.0.0',[{'package_id':'a_pack','version':'*'}])
        self.create([{'package_id':'a_pack'}])
        r=cc.resolve_collection(self.root,'ashen_kingdom')
        self.assertTrue(r['cycles']); self.assertFalse(r['resolved'])
    def test_conflicting_transitive_constraints_detected(self):
        self.package('left_pack','1.0.0',[{'package_id':'shared_lib','version':'^1.0.0'}])
        self.package('right_pack','1.0.0',[{'package_id':'shared_lib','version':'^2.0.0'}])
        self.package('shared_lib','1.5.0')
        self.package('shared_lib','2.2.0')
        self.create([{'package_id':'left_pack'},{'package_id':'right_pack'}])
        r=cc.resolve_collection(self.root,'ashen_kingdom')
        self.assertTrue(r['conflicts'])
    def test_update_diff_requires_approval_and_does_not_apply(self):
        self.create([{'package_id':'old_pack','version':'1.0.0'},{'package_id':'core_pack'}])
        diff=cc.compare_collections(self.root,'ashen_kingdom',self.collection([{'package_id':'new_pack'},{'package_id':'core_pack','version':'^2.0.0'}], '1.1.0'))
        self.assertEqual(diff['added'][0]['package_id'],'new_pack')
        self.assertEqual(diff['removed'][0]['package_id'],'old_pack')
        self.assertTrue(diff['changed']); self.assertTrue(diff['approval_required']); self.assertFalse(diff['applied'])
    def test_invalid_duplicate_entries_rejected(self):
        r=self.create([{'package_id':'dup_pack'},{'package_id':'dup_pack'}])
        self.assertFalse(r['created'])

if __name__=='__main__': unittest.main()
