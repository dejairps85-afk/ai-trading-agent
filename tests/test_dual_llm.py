"""
Testes do dual_llm e do openai_client com mock dos dois provedores:
nenhuma chamada real a API, nenhuma chave de verdade.
"""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import dual_llm
import openai_client
from dual_llm import dual_decision, parse_action
from openai_client import (
    FALLBACK_JSON,
    OpenAIConfigError,
    OpenAIError,
    OpenAIRateLimitError,
)


def fake_provider(text, calls=None):
    def fn(prompt, system=""):
        if calls is not None:
            calls.append((prompt, system))
        return text
    return fn


def failing_provider(message):
    def fn(prompt, system=""):
        raise RuntimeError(message)
    return fn


BUY_JSON = '{"action": "BUY", "confidence": 0.7, "summary": "alta"}'
SELL_JSON = '{"action": "SELL", "confidence": 0.6, "summary": "queda"}'
HOLD_JSON = '{"action": "HOLD", "confidence": 0.5, "summary": "veto"}'


class DualDecisionTest(unittest.TestCase):
    def setUp(self):
        # Sem espera real do throttle do Nemotron nos testes.
        dual_llm._last_nemotron_call = 0.0
        self.env = mock.patch.dict(
            os.environ,
            {"DUAL_NEMOTRON_MIN_INTERVAL_SECONDS": "0"},
            clear=False,
        )
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_agreement_uses_agreed_action_simulated(self):
        providers = {
            "openai": fake_provider(BUY_JSON),
            "nemotron": fake_provider(BUY_JSON),
        }
        result = dual_decision("WIN subindo", providers=providers)
        self.assertTrue(result["simulated"])
        self.assertTrue(result["agreement"])
        self.assertEqual(result["final_action"], "BUY")
        self.assertEqual(result["proposal"]["provider"], "openai")
        self.assertEqual(result["review"]["provider"], "nemotron")
        self.assertIsNone(result["error"])

    def test_divergence_falls_back_to_hold(self):
        providers = {
            "openai": fake_provider(BUY_JSON),
            "nemotron": fake_provider(SELL_JSON),
        }
        result = dual_decision("WIN incerto", providers=providers)
        self.assertFalse(result["agreement"])
        self.assertEqual(result["final_action"], "HOLD")

    def test_reviewer_veto_is_hold(self):
        providers = {
            "openai": fake_provider(BUY_JSON),
            "nemotron": fake_provider(HOLD_JSON),
        }
        result = dual_decision("WIN esticado", providers=providers)
        self.assertFalse(result["agreement"])
        self.assertEqual(result["final_action"], "HOLD")

    def test_proposer_error_is_hold_without_review(self):
        review_calls = []
        providers = {
            "openai": failing_provider("OPENAI_API_KEY nao definida"),
            "nemotron": fake_provider(BUY_JSON, review_calls),
        }
        result = dual_decision("WIN", providers=providers)
        self.assertEqual(result["final_action"], "HOLD")
        self.assertIsNone(result["agreement"])
        self.assertIn("proponente (openai)", result["error"])
        self.assertEqual(review_calls, [])  # nao chama o revisor a toa

    def test_reviewer_error_is_hold_with_proposal_kept(self):
        providers = {
            "openai": fake_provider(BUY_JSON),
            "nemotron": failing_provider("NVIDIA retornou 429"),
        }
        result = dual_decision("WIN", providers=providers)
        self.assertEqual(result["final_action"], "HOLD")
        self.assertEqual(result["proposal"]["action"], "BUY")
        self.assertIn("revisor (nemotron)", result["error"])

    def test_roles_are_configurable(self):
        providers = {
            "openai": fake_provider(SELL_JSON),
            "nemotron": fake_provider(SELL_JSON),
        }
        result = dual_decision(
            "WDO caindo", proposer="nemotron", reviewer="openai",
            providers=providers,
        )
        self.assertEqual(result["proposal"]["provider"], "nemotron")
        self.assertEqual(result["review"]["provider"], "openai")
        self.assertEqual(result["final_action"], "SELL")

    def test_parse_action(self):
        self.assertEqual(parse_action(BUY_JSON), "BUY")
        self.assertEqual(parse_action("acho que e SELL aqui"), "SELL")
        self.assertEqual(parse_action("sem acao clara"), "HOLD")
        self.assertEqual(parse_action(""), "HOLD")
        self.assertEqual(parse_action(None), "HOLD")


class OpenAIClientTest(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(
            os.environ, {"OPENAI_API_KEY": "chave-de-teste"}, clear=False
        )
        self.env.start()
        for name in ("OPENAI_BASE_URL", "OPENAI_MODEL",
                     "OPENAI_TIMEOUT_SECONDS", "OPENAI_MAX_RETRIES"):
            os.environ.pop(name, None)

    def tearDown(self):
        self.env.stop()

    def test_defaults_and_payload(self):
        captured = {}

        def transport(url, headers, payload, timeout):
            captured.update(url=url, headers=headers, payload=payload)
            body = json.dumps(
                {"choices": [{"message": {"content": "  ok  "}}]}
            )
            return 200, {}, body

        result = openai_client.chat("oi", system="sistema",
                                    transport=transport)
        self.assertEqual(result, "ok")
        self.assertEqual(
            captured["url"], "https://api.openai.com/v1/chat/completions"
        )
        self.assertEqual(captured["payload"]["model"], "gpt-4o-mini")
        self.assertEqual(
            captured["headers"]["Authorization"], "Bearer chave-de-teste"
        )

    def test_missing_key_raises_and_safe_falls_back(self):
        os.environ.pop("OPENAI_API_KEY", None)
        with self.assertRaises(OpenAIConfigError):
            openai_client.chat("oi", transport=lambda *a: (200, {}, "{}"))
        self.assertEqual(
            openai_client.safe_chat("oi", transport=lambda *a: (200, {}, "{}")),
            FALLBACK_JSON,
        )

    def test_rate_limit_retries_then_raises(self):
        calls = []

        def transport(url, headers, payload, timeout):
            calls.append(1)
            return 429, {"Retry-After": "0"}, "{}"

        with self.assertRaises(OpenAIRateLimitError):
            openai_client.chat("oi", transport=transport,
                               sleep=lambda s: None)
        self.assertEqual(len(calls), 3)  # 1 tentativa + 2 retries padrao

    def test_http_error_and_safe_fallback(self):
        def transport(url, headers, payload, timeout):
            return 401, {}, "{}"

        with self.assertRaises(OpenAIError):
            openai_client.chat("oi", transport=transport,
                               sleep=lambda s: None)
        self.assertEqual(
            openai_client.safe_chat("oi", transport=transport,
                                    sleep=lambda s: None),
            FALLBACK_JSON,
        )


if __name__ == "__main__":
    unittest.main()
