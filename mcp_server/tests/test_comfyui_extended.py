import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import comfyui_client as c
import creative_services as creative

class FakeResponse:
    def __init__(self, data): self.data=data
    def __enter__(self): return self
    def __exit__(self,*a): pass
    def read(self,n=-1): return self.data[:n]

class ComfyExtendedTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        (self.root/'workflows').mkdir()
        self.wf={'1':{'class_type':'KSampler','inputs':{'seed':12,'steps':20,'model':['2',0]}},
                 '2':{'class_type':'CheckpointLoaderSimple','inputs':{'ckpt_name':'base.safetensors'}}}
        (self.root/'workflows'/'test.json').write_text(json.dumps(self.wf))
    def tearDown(self): self.tmp.cleanup()

    def test_schema_extraction(self):
        result=c.extract_workflow_schema(self.root,'test.json')
        self.assertEqual(result['node_count'],2)
        self.assertIn('1.seed',result['parameter_paths'])
        self.assertNotIn('1.model',result['parameter_paths'])

    def test_batch_overrides_and_seed_increment(self):
        sent=[]
        def fake(base,path,payload=None,timeout=10):
            sent.append(payload['prompt']); return {'prompt_id':f'p{len(sent)}','number':len(sent)}
        with patch.object(c,'_request',side_effect=fake):
            result=c.submit_batch(self.root,'test.json',3,{'1.steps':30},'1.seed',100)
        self.assertEqual(result['submitted'],3)
        self.assertEqual([x['1']['inputs']['seed'] for x in sent],[100,101,102])
        self.assertEqual([x['1']['inputs']['steps'] for x in sent],[30,30,30])
        self.assertEqual(self.wf['1']['inputs']['seed'],12)

    def test_batch_limits_and_rejects_unknown_input(self):
        with self.assertRaises(ValueError): c.submit_batch(self.root,'test.json',33)
        with self.assertRaises(ValueError): c.submit_batch(self.root,'test.json',1,{'1.nope':3})

    def test_dependency_detection(self):
        catalog={'KSampler':{'input':{'required':{}}},'CheckpointLoaderSimple':{'input':{'required':{'ckpt_name':[['other.safetensors']]}}}}
        with patch.object(c,'object_info',return_value=catalog):
            result=c.check_workflow_dependencies(self.root,'test.json')
        self.assertFalse(result['ready'])
        self.assertEqual(result['model_or_option_mismatches'][0]['requested'],'base.safetensors')

    def test_setup_guidance_is_non_executing(self):
        result=c.setup_guidance()
        self.assertTrue(result['installation_not_started'])

    def test_hardware_check_returns_host_context(self):
        result=c.hardware_check()
        self.assertIn('host_platform',result)
        self.assertTrue(any('MCP server' in x for x in result['notes']))

    def test_stage_outputs_to_creative_review_not_direct_import(self):
        provider=creative.register_provider(self.root,'test_provider','Test',['image.generate'])['provider']
        job=creative.create_job(self.root,'test_provider','image.generate','A test image')['job']
        creative.submit_job(self.root,job['job_id'])
        history={'pid':{'outputs':{'9':{'images':[{'filename':'result.png','subfolder':'','type':'output'}]}}}}
        with patch.object(c,'history',return_value=history), patch('urllib.request.urlopen',return_value=FakeResponse(b'PNGDATA')):
            result=c.stage_outputs(self.root,'pid',job['job_id'])
        self.assertTrue(result['gm_approval_required'])
        self.assertFalse(result['assets_imported'])
        self.assertEqual(result['creative_job']['status'],'awaiting_review')
        self.assertTrue((self.root/'generated_resources/creative_services/incoming'/result['staged_files'][0]).exists())

if __name__=='__main__': unittest.main()
