"""В раздельном режиме диагностика опрашивает worker, не загружая вторую модель."""
from unittest import TestCase
from unittest.mock import patch

from app.core import config
from app.inference import runtime
from app.modules.diagnostics import service


class LaunchModeTest(TestCase):
    def test_worker_probe_without_local_llama(self):
        with patch.object(config, "AI_LLM_MODE", "worker"), \
                patch.object(service, "run_probe", side_effect=AssertionError), \
                patch.object(runtime, "worker_available", create=True) as ready:
            ready.return_value = True
            self.assertEqual(service.llama()[0], "ok")
            ready.return_value = False
            self.assertEqual(service.llama()[0], "error")
