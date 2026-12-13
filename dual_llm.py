"""
dual_llm.py - Orquestrador dual ChatGPT (OpenAI) + Nemotron (QuantumFlow AI)

Caminho B automatico: o robo chama os dois provedores sozinho.
    1. Proponente (padrao: OpenAI/ChatGPT) propoe uma acao a partir do
       contexto de mercado.
    2. Revisor (padrao: NVIDIA Nemotron) critica a proposta: riscos,
       dado faltante, concordancia ou veto.
    3. A acao final e SOMENTE SIMULADA (paper/analise). Este modulo nao
       envia ordens e nao deve ser ligado a execucao real.

Regras de seguranca:
    - Concordancia dos dois: acao final = acao concordada (simulada).
    - Divergencia ou veto do revisor: acao final = HOLD.
    - Erro/falta de chave em qualquer provedor: acao final = HOLD,
      com o motivo registrado (sem nenhuma chave no registro).
    - Nemotron gratuito: ate 40 requisicoes/minuto, teste/pesquisa.
      As chamadas ao Nemotron respeitam um intervalo minimo configuravel
      (DUAL_NEMOTRON_MIN_INTERVAL_SECONDS, padrao 1.5s = 40/min).
    - OpenAI API e paga por uso, separada da assinatura do ChatGPT.

Configuracao por variaveis de ambiente (nenhuma chave no codigo):
    DUAL_PROPOSER   openai (padrao) ou nemotron
    DUAL_REVIEWER   nemotron (padrao) ou openai
    OPENAI_API_KEY / NVIDIA_API_KEY   chaves de cada provedor
"""

import json
import os
import re
import time

ACTIONS = ("BUY", "SELL", "HOLD")

PROPOSER_SYSTEM = (
    "Voce e o analista proponente do QuantumFlow AI, em fase de testes. "
    "Analise o contexto de mercado e proponha UMA acao simulada. "
    "Responda somente com JSON valido no formato: "
    '{"action": "BUY|SELL|HOLD", "confidence": 0.0, '
    '"summary": "resumo curto", "reasoning": "motivos e riscos"}'
)

REVIEWER_SYSTEM = (
    "Voce e o analista revisor do QuantumFlow AI, em fase de testes. "
    "Critique a proposta recebida: riscos, dado faltante e se voce "
    "concorda ou veta. Responda somente com JSON valido no formato: "
    '{"action": "BUY|SELL|HOLD", "confidence": 0.0, '
    '"summary": "resumo curto", "reasoning": "critica e motivos"} '
    "Use HOLD para vetar a proposta."
)

_last_nemotron_call = 0.0


def _provider_chat(name):
    """Retorna a funcao chat() do provedor, importando sob demanda."""
    if name == "openai":
        from openai_client import chat
        return chat
    if name == "nemotron":
        from nemotron_client import chat
        return chat
    raise ValueError(
        f"Provedor desconhecido: {name!r}. Use 'openai' ou 'nemotron'."
    )


def _throttle_nemotron(sleep=time.sleep, clock=time.monotonic):
    """Respeita o limite do Nemotron gratuito (padrao 40/min)."""
    global _last_nemotron_call
    try:
        interval = float(
            os.getenv("DUAL_NEMOTRON_MIN_INTERVAL_SECONDS") or 1.5
        )
    except ValueError:
        interval = 1.5
    if interval <= 0:
        return
    now = clock()
    wait = _last_nemotron_call + interval - now
    if wait > 0:
        sleep(wait)
        now = clock()
    _last_nemotron_call = now


def parse_action(text):
    """
    Extrai a acao (BUY/SELL/HOLD) de uma resposta em JSON ou texto livre.
    Sem acao reconhecivel, retorna HOLD (padrao seguro).
    """
    if not text:
        return "HOLD"
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            data = json.loads(match.group(0))
            action = str(data.get("action", "")).strip().upper()
            if action in ACTIONS:
                return action
        except ValueError:
            pass
    upper = text.upper()
    for action in ("BUY", "SELL", "HOLD"):
        if re.search(rf"\b{action}\b", upper):
            return action
    return "HOLD"


def _call(name, prompt, system, providers, sleep):
    fn = (providers or {}).get(name) or _provider_chat(name)
    if name == "nemotron":
        _throttle_nemotron(sleep=sleep)
    return fn(prompt, system=system)


def _result(proposer, proposal_text, reviewer, review_text,
            agreement, final_action, error=None):
    return {
        "simulated": True,
        "proposal": {
            "provider": proposer,
            "action": parse_action(proposal_text) if proposal_text else None,
            "text": proposal_text,
        },
        "review": {
            "provider": reviewer,
            "action": parse_action(review_text) if review_text else None,
            "text": review_text,
        },
        "agreement": agreement,
        "final_action": final_action,
        "error": error,
    }


def dual_decision(market_context, proposer=None, reviewer=None,
                  providers=None, sleep=time.sleep):
    """
    Roda proponente -> revisor e retorna a decisao estruturada simulada.

    `providers` e injetavel para testes: dict nome -> funcao
    (prompt, system=...) -> texto. Sem injecao, usa openai_client e
    nemotron_client de verdade, com as chaves do ambiente.
    Nunca levanta excecao por erro de provedor: em erro, HOLD + motivo.
    """
    proposer = (proposer or os.getenv("DUAL_PROPOSER")
                or "openai").strip().lower()
    reviewer = (reviewer or os.getenv("DUAL_REVIEWER")
                or "nemotron").strip().lower()

    proposal_prompt = (
        "Contexto de mercado (simulacao, sem ordem real):\n"
        f"{market_context}\n\n"
        "Proponha a acao simulada no JSON pedido."
    )
    try:
        proposal_text = _call(proposer, proposal_prompt,
                              PROPOSER_SYSTEM, providers, sleep)
    except Exception as exc:  # erro de provedor nao trava o robo
        return _result(proposer, None, reviewer, None, None, "HOLD",
                       error=f"proponente ({proposer}): {exc}")

    review_prompt = (
        "Contexto de mercado (simulacao, sem ordem real):\n"
        f"{market_context}\n\n"
        f"Proposta do analista {proposer}:\n{proposal_text}\n\n"
        "Revise a proposta e responda no JSON pedido. "
        "HOLD significa veto."
    )
    try:
        review_text = _call(reviewer, review_prompt,
                            REVIEWER_SYSTEM, providers, sleep)
    except Exception as exc:
        return _result(proposer, proposal_text, reviewer, None,
                       None, "HOLD",
                       error=f"revisor ({reviewer}): {exc}")

    proposal_action = parse_action(proposal_text)
    review_action = parse_action(review_text)
    agreement = proposal_action == review_action
    final_action = proposal_action if agreement else "HOLD"
    return _result(proposer, proposal_text, reviewer, review_text,
                   agreement, final_action)
