"""Unit tests for configuration loading and validation."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from laptop.core.config import ConfigError, load_app_config, load_permissions_config


class TestConfigLoading(unittest.TestCase):
    def test_load_default_configs(self) -> None:
        app_cfg = load_app_config(Path("configs"))
        self.assertEqual(app_cfg.permissions.server.host, "127.0.0.1")
        self.assertEqual(app_cfg.permissions.server.port, 8765)
        self.assertTrue(app_cfg.permissions.server.require_auth)
        self.assertFalse(app_cfg.permissions.execution.allow_shell_interpolation)
        self.assertIn("arbitrary_shell", app_cfg.permissions.prohibited_operations)

        self.assertEqual(app_cfg.workers.mobile.qwen_port, 8080)
        self.assertEqual(app_cfg.workers.mobile.max_concurrent_llm, 1)
        self.assertTrue(app_cfg.workers.workers["bluetooth"].enabled)

    def test_reject_shell_interpolation_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            bad_file = Path(tmpdir) / "permissions.yaml"
            bad_file.write_text(
                "version: 1\nexecution:\n  allow_shell_interpolation: true\n",
                encoding="utf-8",
            )
            with self.assertRaises(ConfigError):
                load_permissions_config(bad_file)

    def test_reject_missing_config_file(self) -> None:
        with self.assertRaises(ConfigError):
            load_permissions_config(Path("/nonexistent/permissions.yaml"))

    def test_reject_non_bool_and_invalid_port_and_unauth_network(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            bad_bool = Path(tmpdir) / "bad_bool.yaml"
            bad_bool.write_text(
                'version: 1\nserver:\n  require_auth: "true"\n',
                encoding="utf-8",
            )
            with self.assertRaises(ConfigError):
                load_permissions_config(bad_bool)

            bad_port = Path(tmpdir) / "bad_port.yaml"
            bad_port.write_text(
                "version: 1\nserver:\n  port: 70000\n",
                encoding="utf-8",
            )
            with self.assertRaises(ConfigError):
                load_permissions_config(bad_port)

            bad_net = Path(tmpdir) / "bad_net.yaml"
            bad_net.write_text(
                'version: 1\nserver:\n  host: "0.0.0.0"\n  require_auth: false\n',
                encoding="utf-8",
            )
            with self.assertRaises(ConfigError):
                load_permissions_config(bad_net)


if __name__ == "__main__":
    unittest.main()
