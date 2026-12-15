"""Проверка команд запуска без привязки к профилю Windows и наличию GPU."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from scripts import launch


class LaunchTests(unittest.TestCase):
    def test_llm_uses_separate_python(self):
        with patch.dict(os.environ, {"AI_LLM_PYTHON": sys.executable}):
            args, env = launch.command("llm")
        self.assertEqual(args, [sys.executable, "-m", "app.inference.worker"])
        self.assertEqual(env["AI_LLM_MODE"], "embedded")

    def test_missing_python_never_falls_back_to_another_model(self):
        with patch.dict(os.environ, {"AI_LLM_PYTHON": "absent/unknown.exe"}):
            with self.assertRaisesRegex(SystemExit, "AI_LLM_PYTHON"):
                launch.command("llm")

    def test_backend_does_not_use_model_interpreter(self):
        with patch.dict(os.environ, {"AI_LLM_PYTHON": "absent/unknown.exe"}):
            args, env = launch.command("backend")
        self.assertEqual(args[0], sys.executable)
        self.assertIn("app.main:app", args)
        self.assertIn("127.0.0.1", args)
        self.assertEqual(env["AI_LLM_MODE"], "worker")
        self.assertEqual(args[-2:], ["--workers", "1"])

    def test_windows_shortcuts(self):
        for name in ("run_backend", "run_frontend_dev", "run_llm"):
            script = Path(__file__).with_name(name + ".cmd").read_text(encoding="ascii")
            self.assertIn("%~dp0", script)
            self.assertNotIn("D:\\", script)
            self.assertIn("exit /b", script)
