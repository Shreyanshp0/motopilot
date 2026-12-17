"""Opt-in live integration tests against a running PhoneBox Agent on 127.0.0.1:8765.

Run manually on a host where PhoneBox is running:
    MOTOPILOT_TEST_LIVE_PHONEBOX=1 .venv/bin/pytest tests/test_phonebox_live.py -v
"""

from __future__ import annotations

import asyncio
import os
import unittest

from laptop.integrations.phonebox import FreshnessStatus, PhoneBoxClient

LIVE_ENABLED = os.environ.get("MOTOPILOT_TEST_LIVE_PHONEBOX") == "1"


@unittest.skipUnless(LIVE_ENABLED, "Set MOTOPILOT_TEST_LIVE_PHONEBOX=1 to run live PhoneBox tests")
class TestPhoneBoxLive(unittest.TestCase):
    def test_live_state_and_procs(self) -> None:
        client = PhoneBoxClient(base_url="http://127.0.0.1:8765", timeout_seconds=3.0)
        snap = asyncio.run(client.get_telemetry_snapshot())
        self.assertIn(snap.freshness, (FreshnessStatus.FRESH, FreshnessStatus.PARTIAL))
        procs = asyncio.run(client.get_processes(limit=10))
        self.assertIsInstance(procs, list)
