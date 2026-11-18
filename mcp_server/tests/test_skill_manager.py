import json, tempfile, unittest, zipfile
from pathlib import Path
import skill_manager

class SkillManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        bundled = self.root / 'skills' / 'bundled' / 'demo'; bundled.mkdir(parents=True)
        (bundled/'skill.json').write_text(json.dumps({'skill_id':'demo','entrypoint':'SKILL.md','version':'1.0'}))
        (bundled/'SKILL.md').write_text('# Demo')
    def tearDown(self): self.tmp.cleanup()
    def test_list_and_enable(self):
        self.assertEqual(skill_manager.list_skills(self.root)['count'], 1)
        self.assertTrue(skill_manager.set_skill_enabled(self.root,'demo',True)['enabled'])
        self.assertTrue(skill_manager.get_skill(self.root,'demo')['enabled'])
    def test_invalid_id(self):
        with self.assertRaises(ValueError): skill_manager.get_skill(self.root,'../bad')
    def test_external_archive_requires_approval(self):
        z = self.root/'x.gmskill'
        with zipfile.ZipFile(z,'w') as f:
            f.writestr('demo/skill.json',json.dumps({'skill_id':'demo2','entrypoint':'SKILL.md'}))
            f.writestr('demo/SKILL.md','# external')
        with self.assertRaises(PermissionError): skill_manager.install_skill_archive(self.root,str(z))
        result = skill_manager.install_skill_archive(self.root,str(z),True)
        self.assertFalse(result['enabled']); self.assertFalse(result['scripts_executed'])
    def test_archive_traversal_rejected(self):
        z = self.root/'bad.zip'
        with zipfile.ZipFile(z,'w') as f: f.writestr('demo/../evil.txt','x')
        with self.assertRaises(ValueError): skill_manager.install_skill_archive(self.root,str(z),True)

if __name__ == '__main__': unittest.main()

class HermesCatalogTests(unittest.TestCase):
    def setUp(self): self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
    def tearDown(self): self.tmp.cleanup()
    def test_catalog_and_bundles(self):
        c=skill_manager.hermes_catalog(); ids={x['skill_id'] for x in c['skills']}
        self.assertEqual(c['count'],52); self.assertIn('hermes-comfyui',ids); self.assertIn('hermes-llama-cpp',ids)
        self.assertGreaterEqual(len(c['recommended_bundles']),4)
    def test_bundle_import_requires_approval(self):
        from unittest.mock import patch
        with self.assertRaises(PermissionError): skill_manager.import_hermes_bundle(self.root,'game-art-studio',False)
        with patch.object(skill_manager,'import_hermes_skill',side_effect=lambda root,sid,approve,token:{'skill_id':sid,'installed':True,'enabled':False}):
            result=skill_manager.import_hermes_bundle(self.root,'game-art-studio',True)
        self.assertEqual(result['installed_count'],7); self.assertTrue(result['all_skills_disabled'])
    def test_license_and_content_review_gate_enablement(self):
        p=self.root/'skills'/'installed'/'hermes-demo'; p.mkdir(parents=True)
        (p/'skill.json').write_text(json.dumps({'skill_id':'hermes-demo','entrypoint':'SKILL.md','source':'hermes-agent','license_status':'review_required','content_review_status':'review_required'}))
        (p/'SKILL.md').write_text('# Adapter')
        with self.assertRaises(PermissionError): skill_manager.set_skill_enabled(self.root,'hermes-demo',True)
        skill_manager.review_skill_license(self.root,'hermes-demo','MIT',True)
        with self.assertRaises(PermissionError): skill_manager.set_skill_enabled(self.root,'hermes-demo',True)
        skill_manager.review_skill_content(self.root,'hermes-demo',True)
        self.assertTrue(skill_manager.set_skill_enabled(self.root,'hermes-demo',True)['enabled'])
    def test_unlisted_skill_cannot_be_previewed(self):
        with self.assertRaises(ValueError): skill_manager.hermes_preview('hermes-not-listed')
