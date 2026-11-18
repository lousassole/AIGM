import argparse
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gm_setup as setup
import model_registry


def done(stdout="", code=0):
    return subprocess.CompletedProcess([], code, stdout, "")


def args(**kw):
    return argparse.Namespace(**{"model": "", "no_llm": False, "dev": False, "yes": False, **kw})


def report(**kw):
    base = {"platform": {"system": "Linux", "distro": "Garuda Linux", "wsl": False, "family": "arch garuda", "automated": True},
            "python": {"version": [3, 13, 0], "ok": True}, "venv": {"path": "/x/.venv", "exists": True, "packages_ok": True, "problem": ""},
            "godot": {"path": "/usr/bin/godot", "version": [4, 5], "ok": True}, "gpu": {"name": "NVIDIA GeForce RTX 4080", "vram_gb": 16.0},
            "servers": [], "ollama_installed": False,
            "routes": {r: "" for r in setup.LLM_ROUTES + ("voice.tts", "speech.transcribe", "embeddings")},
            "bridges": {"npc_agents": True, "director": True, "looks": True}, "comfyui": False, "project_ok": True}
    base.update(kw)
    return base


class SetupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.project = Path(self.tmp.name) / "godot_project"
        (self.project / "content").mkdir(parents=True)
        (self.project / "project.godot").write_text("")

    def tearDown(self):
        self.tmp.cleanup()

    def plan(self, rep, which=lambda name: None, run=lambda cmd, **kw: done(code=1), **kw):
        return setup.plan(rep, args(**kw), self.project, Path(self.tmp.name), which, run)

    def test_model_follows_gpu_memory(self):
        self.assertEqual(setup.pick_model(16.0)[0], "gpt-oss:20b")
        self.assertEqual(setup.pick_model(15.99)[0], "gpt-oss:20b")
        self.assertEqual(setup.pick_model(12.0)[0], "gemma4:12b")
        self.assertEqual(setup.pick_model(8.0)[0], "llama3.1:8b")
        self.assertEqual(setup.pick_model(0)[0], "llama3.1:8b")

    def test_probe_reads_the_machine_without_changing_it(self):
        def run(cmd, **kw):
            if cmd[0] == "nvidia-smi":
                return done("NVIDIA GeForce RTX 4080, 16376\n")
            if cmd[-1] == "--version":
                return done("4.5.stable.official.876b29033\n")
            return done(code=1)
        rep = setup.probe(self.project, {"GODOT": ""}, lambda n: f"/usr/bin/{n}" if n in ("godot", "nvidia-smi") else None, run,
                          lambda port: ["served-model"] if port == 8000 else None, Path(self.tmp.name))
        self.assertEqual(rep["gpu"], {"name": "NVIDIA GeForce RTX 4080", "vram_gb": 16.0})
        self.assertEqual((rep["godot"]["path"], rep["godot"]["ok"]), ("/usr/bin/godot", True))
        self.assertEqual([(s["name"], s["base_url"], s["models"]) for s in rep["servers"]], [("vllm", "http://127.0.0.1:8000/v1", ["served-model"])])
        self.assertFalse(rep["venv"]["exists"])
        self.assertFalse(setup.essentials_ok(rep))
        self.assertEqual(sorted(p.name for p in self.project.iterdir()), ["content", "project.godot"])
        old = setup.probe(self.project, {}, lambda n: "/usr/bin/godot" if n == "godot" else None, lambda cmd, **kw: done("4.3.stable\n"),
                          lambda port: None, Path(self.tmp.name))
        self.assertEqual((old["godot"]["version"], old["godot"]["ok"]), ([4, 3], False))

    def test_home_machine_gets_ollama_from_its_package_and_a_16gb_model(self):
        steps = self.plan(report(), which=lambda n: f"/usr/bin/{n}" if n in ("pacman", "systemctl") else None,
                          run=lambda cmd, **kw: done(code=0 if cmd[:2] == ["pacman", "-Si"] else 1))
        self.assertEqual([s["id"] for s in steps], ["ollama", "ollama-service", "model", "routes"])
        self.assertEqual(steps[0]["shows"], ["sudo pacman -S --needed ollama-cuda"])
        self.assertEqual(steps[2]["shows"], ["ollama pull gpt-oss:20b"])
        self.assertIn("agent_dialogue, world_director", steps[3]["title"])

    def test_other_distributions_use_the_official_installer_and_model_can_be_chosen(self):
        steps = self.plan(report(gpu={"name": "", "vram_gb": 0.0}), model="qwen3.5:9b")
        self.assertEqual([s["id"] for s in steps], ["ollama", "model", "routes"])
        self.assertIn("https://ollama.com/install.sh", steps[0]["shows"][0])
        self.assertEqual(steps[1]["shows"], ["ollama pull qwen3.5:9b"])

    def test_a_running_server_is_used_as_it_is(self):
        vllm = {"name": "vllm", "port": 8000, "base_url": "http://127.0.0.1:8000/v1", "models": ["work-model"]}
        steps = self.plan(report(servers=[vllm]))
        self.assertEqual([s["id"] for s in steps], ["routes"])
        self.assertIn("work-model on vllm", steps[0]["title"])
        steps[0]["run"]()
        reg = model_registry.list_endpoints(self.project)
        self.assertEqual(reg["endpoints"][0]["base_url"], "http://127.0.0.1:8000/v1")
        self.assertEqual({k: v["model_id"] for k, v in reg["routes"].items()}, {"agent_dialogue": "work-model", "world_director": "work-model"})

    def test_existing_routes_and_opt_outs_are_respected(self):
        routes = {**report()["routes"], "agent_dialogue": "mine", "world_director": "mine"}
        self.assertEqual(self.plan(report(routes=routes)), [])
        self.assertEqual(self.plan(report(), no_llm=True), [])
        half = self.plan(report(routes={**report()["routes"], "agent_dialogue": "mine"},
                                servers=[{"name": "ollama", "port": 11434, "base_url": "http://127.0.0.1:11434/v1", "models": ["m"]}]))
        self.assertIn("for: world_director", half[0]["title"])
        wsl = self.plan(report(platform={**report()["platform"], "wsl": True, "automated": False}))
        self.assertEqual([(s["id"], s.get("manual")) for s in wsl], [("llm-manual", True)])

    def test_venv_and_bridges_are_proposed_when_missing(self):
        steps = self.plan(report(venv={"path": "", "exists": False, "packages_ok": False, "problem": ""},
                                 bridges={"npc_agents": False, "director": False, "looks": False}), no_llm=True, dev=True)
        self.assertEqual([s["id"] for s in steps], ["venv", "bridges"])
        self.assertIn("requirements-dev.txt", steps[0]["shows"][1])
        steps[1]["run"]()
        self.assertTrue((self.project / "content" / "agent_bridge" / "inbox").is_dir())
        self.assertTrue((self.project / "content" / "director" / "inbox").is_dir())
        self.assertTrue((self.project / "content" / "appearance" / "inbox").is_dir())
        self.assertIn("Player look offers", steps[1]["title"])

    def test_nothing_changes_without_consent(self):
        rep = report(bridges={"npc_agents": False, "director": False, "looks": False})
        with mock.patch.object(setup, "probe", return_value=rep), mock.patch("sys.stdin.isatty", return_value=False), mock.patch("builtins.print"):
            self.assertEqual(setup.main(["--no-llm", "--project", str(self.project)]), 2)
        self.assertFalse((self.project / "content" / "agent_bridge").exists())
        with mock.patch.object(setup, "probe", return_value=rep), mock.patch("sys.stdin.isatty", return_value=True), mock.patch("builtins.print"):
            self.assertEqual(setup.main(["--no-llm", "--project", str(self.project)], ask=lambda q: "n"), 0)
        self.assertFalse((self.project / "content" / "agent_bridge").exists())
        with mock.patch.object(setup, "probe", return_value=rep), mock.patch("sys.stdin.isatty", return_value=True), mock.patch("builtins.print"):
            setup.main(["--no-llm", "--project", str(self.project)], ask=lambda q: "y")
        self.assertTrue((self.project / "content" / "agent_bridge" / "inbox").is_dir())

    def test_check_mode_reports_and_sets_the_exit_code(self):
        with mock.patch.object(setup, "probe", return_value=report()), mock.patch("builtins.print") as out:
            self.assertEqual(setup.main(["check", "--project", str(self.project)]), 0)
        text = " ".join(str(c.args[0]) for c in out.call_args_list if c.args)
        self.assertIn("NVIDIA GeForce RTX 4080, 16.0 GB", text)
        with mock.patch.object(setup, "probe", return_value=report(godot={"path": "", "version": None, "ok": False})), mock.patch("builtins.print"):
            self.assertEqual(setup.main(["check", "--project", str(self.project)]), 1)

    def test_a_failed_step_stops_the_run(self):
        rep = report(bridges={"npc_agents": False, "director": False, "looks": False})
        boom = [{"id": "x", "title": "explode", "why": "", "shows": [], "run": mock.Mock(side_effect=OSError("disk full"))},
                {"id": "y", "title": "never", "why": "", "shows": [], "run": mock.Mock()}]
        with mock.patch.object(setup, "probe", return_value=rep), mock.patch.object(setup, "plan", return_value=boom), mock.patch("builtins.print"):
            self.assertEqual(setup.main(["--yes", "--project", str(self.project)]), 1)
        boom[1]["run"].assert_not_called()


if __name__ == "__main__":
    unittest.main()
