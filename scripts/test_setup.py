"""Проверки setup.py в одноразовом проекте без доступа к реестрам пакетов."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile


class SetupTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="setup test ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for folder in ("scripts", "backend", "frontend/dist", "wheelhouse"):
            (self.root / folder).mkdir(parents=True)
        self.script = self.root / "scripts/setup.py"
        shutil.copyfile(Path(__file__).with_name("setup.py"), self.script)
        (self.root / "backend/requirements.txt").write_text("sample_local==1.0\n")
        (self.root / "frontend/dist/index.html").write_text("ready")

    def install(self, *args):
        return subprocess.run(
            [sys.executable, self.script, "--offline", *args],
            capture_output=True, text=True, encoding="utf-8",
            env={**os.environ, "PYTHONUTF8": "1", "PATH": ""},
        )

    def test_requires_dist_before_creating_environment(self):
        (self.root / "frontend/dist/index.html").unlink()
        result = self.install()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("frontend/dist", result.stderr)
        self.assertFalse((self.root / ".venv").exists())

    def test_requires_local_llm_wheel(self):
        result = self.install("--llm")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("llama_cpp_python", result.stderr)
        self.assertFalse((self.root / ".venv").exists())

    def test_preserves_broken_venv_and_reuses_local_packages(self):
        old = self.root / ".venv"
        old.mkdir()
        (old / "pyvenv.cfg").write_text("home = missing")
        self.check_install()
        backup, = self.root.glob(".venv.previous-*")
        self.assertEqual((backup / "pyvenv.cfg").read_text(), "home = missing")

    def test_bundled_ldap_packages_are_available_to_offline_installer(self):
        optional = self.root / "backend/offline"
        optional.mkdir()
        name = "directory_test-1.0"
        with zipfile.ZipFile(optional / f"{name}-py3-none-any.whl", "w") as wheel:
            info = f"{name}.dist-info/"
            wheel.writestr(info + "WHEEL", "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
            wheel.writestr(info + "METADATA", "Metadata-Version: 2.1\nName: directory-test\nVersion: 1.0\n")
            wheel.writestr(info + "RECORD", "")
        (self.root / "backend/requirements.txt").write_text("directory-test==1.0\nsample_local==1.0\n")
        self.check_install()

    def test_installs_only_in_project_without_node(self):
        self.check_install()

    def check_install(self):
        name = "sample_local-1.0"
        with zipfile.ZipFile(self.root / f"wheelhouse/{name}-py3-none-any.whl", "w") as wheel:
            info = f"{name}.dist-info/"
            wheel.writestr(info + "WHEEL", "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
            wheel.writestr(info + "METADATA", "Metadata-Version: 2.1\nName: sample_local\nVersion: 1.0\n")
            wheel.writestr(info + "RECORD", "")
            wheel.writestr("sample_local.py", "value = 42\n")
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        python = self.root / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        subprocess.run([python, "-I", "-c", "import sample_local; assert sample_local.value == 42"], check=True)
        self.assertEqual((self.root / "frontend/dist/index.html").read_text(), "ready")


if __name__ == "__main__":
    unittest.main()
