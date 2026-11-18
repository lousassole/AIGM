import tempfile, unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_registry as m
CAPS=["reasoning","agent_dialogue","image.generate"]
class ModelRegistryTests(unittest.TestCase):
    def test_register_and_route(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); out=m.register_endpoint(root,"local","Local server","local_openai_compatible","http://127.0.0.1:11434/v1",["my-model"],CAPS)
            self.assertFalse(out["credential_values_stored"]); self.assertFalse(m.resolve_route(root,"reasoning")["configured"])
            m.set_route(root,"reasoning","local","my-model"); self.assertEqual(m.resolve_route(root,"reasoning")["model_id"],"my-model")
    def test_local_endpoint_must_be_loopback(self):
        with tempfile.TemporaryDirectory() as td, self.assertRaises(ValueError):
            m.register_endpoint(Path(td),"local","Local","local_openai_compatible","https://host.example/v1",["m"],["reasoning"])
    def test_route_requires_supported_model_and_capability(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); m.register_endpoint(root,"ep","Endpoint","hosted_openai_compatible","https://api.example/v1",["m"],["reasoning"])
            with self.assertRaises(ValueError): m.set_route(root,"image.generate","ep","m")
            with self.assertRaises(ValueError): m.set_route(root,"reasoning","ep","other")
    def test_setup_plan_requires_pinned_checksum_and_consent(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td); args=dict(plan_id="recommended-local",display_name="Recommended local model",model_repository="org/model",revision="main",license_name="Model license",license_url="https://example.org/license",download_url="https://example.org/model.gguf",sha256="a"*64,size_bytes=1000)
            out=m.create_local_setup_plan(root,**args); self.assertFalse(out["download_started"])
            with self.assertRaises(ValueError): m.review_local_setup_plan(root,"recommended-local",False,True)
            approved=m.review_local_setup_plan(root,"recommended-local",True,True)
            self.assertFalse(approved["download_started"]); self.assertFalse(approved["installer_implemented"])
    def test_reject_unpinned_download(self):
        with tempfile.TemporaryDirectory() as td:
            args=dict(plan_id="p",display_name="x",model_repository="org/model",revision="v1",license_name="L",license_url="https://example.org/l",download_url="https://example.org/m",sha256="bad",size_bytes=100)
            with self.assertRaises(ValueError): m.create_local_setup_plan(Path(td),**args)
if __name__ == '__main__': unittest.main()
