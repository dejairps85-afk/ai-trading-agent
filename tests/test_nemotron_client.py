"""Testes do nemotron_client com mock: nenhuma chamada real a API, sem chave."""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import nemotron_client
from nemotron_client import (
    FALLBACK_JSON,
    NemotronConfigError,
    NemotronError,
    NemotronRateLimitError,
    chat,
    safe_chat,
)


def ok_transport(captured):
    def transport(url, headers, payload, timeout):
        captured.update(url=url, headers=headers, payload=payload, timeout=timeout)
        body = json.dumps(
            {"choices": [{"message": {"content": "  resposta teste  "}}]}
        )
        return 200, {}, body
    return transport


class NemotronClientTest(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(
            os.environ, {"NVIDIA_API_KEY": "chave-de-teste"}, clear=False
        )
        self.env.start()
        for name in ("NVIDIA_BASE_URL", "NVIDIA_MODEL",
                     "NVIDIA_TIMEOUT_SECONDS", "NVIDIA_MAX_RETRIES"):
            os.environ.pop(name, None)

    def tearDown(self):
        self.env.stop()

    def test_defaults_and_payload(self):
        captured = {}
        result = chat("oi", system="sistema", transport=ok_transport(captured))
        self.assertEqual(result, "resposta teste")
        self.assertEqual(
            captured["url"], "https://integrate.api.nvidia.com/v1/chat/completions"
        )
        self.assertEqual(
            captured["payload"]["model"], "nvidia/nemotron-3-ultra-550b-a55b"
        )
        self.assertEqual(
            captured["headers"]["Authorization"], "Bearer chave-de-teste"
        )
        self.assertEqual(captured["payload"]["messages"][0]["content"], "sistema")

    def test_env_overrides(self):
        os.environ["NVIDIA_BASE_URL"] = "https://exemplo.invalid/v1/"
        os.environ["NVIDIA_MODEL"] = "nvidia/outro-modelo"
        captured = {}
        chat("oi", transport=ok_transport(captured))
        self.assertEqual(captured["url"], "https://exemplo.invalid/v1/chat/completions")
        self.assertEqual(captured["payload"]["model"], "nvidia/outro-modelo")

    def test_missing_key_raises_and_safe_falls_back(self):
        os.environ.pop("NVIDIA_API_KEY", None)
        with self.assertRaises(NemotronConfigError):
            chat("oi", transport=ok_transport({}))
        self.assertEqual(safe_chat("oi", transport=ok_transport({})), FALLBACK_JSON)

    def test_rate_limit_retries_then_raises(self):
        calls = []

        def transport(url, headers, payload, timeout):
            calls.append(1)
            return 429, {"Retry-After": "0"}, "{}"

        with self.assertRaises(NemotronRateLimitError):
            chat("oi", transport=transport, sleep=lambda s: None)
        self.assertEqual(len(calls), 3)  # 1 tentativa + 2 retries padrao

    def test_rate_limit_recovers(self):
        responses = [(429, {"Retry-After": "0"}, "{}"),
                     (200, {}, json.dumps(
                         {"choices": [{"message": {"content": "ok"}}]}))]

        def transport(url, headers, payload, timeout):
            return responses.pop(0)

        self.assertEqual(
            chat("oi", transport=transport, sleep=lambda s: None), "ok"
        )

    def test_http_error_and_safe_fallback(self):
        def transport(url, headers, payload, timeout):
            return 401, {}, "{}"

        with self.assertRaises(NemotronError):
            chat("oi", transport=transport, sleep=lambda s: None)
        self.assertEqual(
            safe_chat("oi", transport=transport, sleep=lambda s: None),
            FALLBACK_JSON,
        )


if __name__ == "__main__":
    unittest.main()
