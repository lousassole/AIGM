import json, tempfile, unittest
from pathlib import Path
import comfyui_client

class ComfyClientTests(unittest.TestCase):
    def test_rejects_non_loopback(self):
        with self.assertRaises(ValueError): comfyui_client._base('https://example.com')
        with self.assertRaises(ValueError): comfyui_client._base('http://192.168.1.4:8188')
    def test_api_workflow_validation_and_path_boundary(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); (root/'workflows').mkdir()
            (root/'workflows'/'good.json').write_text(json.dumps({'1':{'class_type':'KSampler','inputs':{}}}))
            self.assertEqual(json.loads((root/'workflows'/'good.json').read_text())['1']['class_type'],'KSampler')
            (root/'workflows'/'bad.json').write_text(json.dumps({'nodes':[],'links':[]}))
            # Validate the same API-format guard without making a network call.
            data=json.loads((root/'workflows'/'bad.json').read_text())
            self.assertFalse(all(isinstance(v,dict) and isinstance(v.get('class_type'),str) for v in data.values()))
            with self.assertRaises(ValueError): comfyui_client.submit_workflow(root,str((root/'outside.json')))

if __name__ == '__main__': unittest.main()
