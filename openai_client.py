"""
openai_client.py - Cliente OpenAI / ChatGPT via API (QuantumFlow AI)

Uso restrito a analise, pesquisa e simulacao. Este modulo nao envia ordens.
A API da OpenAI e paga por uso e e separada da assinatura do ChatGPT:
cada chamada consome creditos da conta em platform.openai.com.

Configuracao por variaveis de ambiente (nenhuma chave no codigo):
    OPENAI_API_KEY          chave da API OpenAI (obrigatoria)
    OPENAI_BASE_URL         padrao https://api.openai.com/v1
    OPENAI_MODEL            padrao gpt-4o-mini (economico)
    OPENAI_TIMEOUT_SECONDS  padrao 60
    OPENAI_MAX_RETRIES      padrao 2 (apenas para HTTP 429/5xx)

Somente biblioteca padrao, mesmo padrao do nemotron_client.py.
"""

import json
import os
import time
import urllib.error
import urllib.request

DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-4o-mini"

FALLBACK_JSON = (
    '{"sentiment": "NEUTRAL", "confidence": 0.5, '
    '"summary": "OpenAI offline fallback", "action": "HOLD", '
    '"time_horizon": "DAY_TRADE", '
    '"reasoning": "OpenAI indisponivel, mantendo posicao"}'
)


class OpenAIError(Exception):
    """Erro ao chamar a API da OpenAI."""


class OpenAIConfigError(OpenAIError):
    """Configuracao ausente ou invalida (ex.: sem OPENAI_API_KEY)."""


class OpenAIRateLimitError(OpenAIError):
    """HTTP 429 mesmo apos as tentativas configuradas."""


def _config():
    api_key = (os.getenv("OPENAI_API_KEY") or "").strip()
    base_url = (os.getenv("OPENAI_BASE_URL") or DEFAULT_BASE_URL).strip().rstrip("/")
    model = (os.getenv("OPENAI_MODEL") or DEFAULT_MODEL).strip()
    try:
        timeout = float(os.getenv("OPENAI_TIMEOUT_SECONDS") or 60)
    except ValueError:
        timeout = 60.0
    try:
        max_retries = int(os.getenv("OPENAI_MAX_RETRIES") or 2)
    except ValueError:
        max_retries = 2
    return api_key, base_url, model, timeout, max(0, max_retries)


def _default_transport(url, headers, payload, timeout):
    """POST JSON via urllib. Retorna (status, headers_dict, body_text)."""
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, dict(response.headers), response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers or {}), exc.read().decode("utf-8", "replace")


def chat(prompt, system="Voce e um assistente.", temperature=0.3,
         max_tokens=500, transport=None, sleep=time.sleep):
    """
    Chama a OpenAI e retorna o texto da resposta.

    Levanta OpenAIConfigError sem chave, OpenAIRateLimitError em 429
    persistente e OpenAIError nos demais erros. `transport` e injetavel
    para testes (mock), sem chamar a API de verdade.
    """
    api_key, base_url, model, timeout, max_retries = _config()
    if not api_key:
        raise OpenAIConfigError(
            "OPENAI_API_KEY nao definida. Gere a chave em "
            "platform.openai.com e exporte a variavel de ambiente; "
            "nunca escreva a chave no codigo."
        )

    url = f"{base_url}/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    send = transport or _default_transport

    attempt = 0
    while True:
        try:
            status, resp_headers, body = send(url, headers, payload, timeout)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise OpenAIError(f"Falha de rede ao chamar a OpenAI: {exc}") from exc

        if status == 200:
            try:
                data = json.loads(body)
                return data["choices"][0]["message"]["content"].strip()
            except (ValueError, KeyError, IndexError, AttributeError) as exc:
                raise OpenAIError("Resposta inesperada da API da OpenAI.") from exc

        retryable = status == 429 or 500 <= status < 600
        if retryable and attempt < max_retries:
            attempt += 1
            sleep(_retry_delay(resp_headers, attempt))
            continue
        if status == 429:
            raise OpenAIRateLimitError(
                "OpenAI retornou 429 (limite de requisicoes ou de "
                "creditos). Verifique o uso em platform.openai.com."
            )
        raise OpenAIError(f"OpenAI retornou HTTP {status}.")


def _retry_delay(headers, attempt):
    retry_after = None
    for name, value in (headers or {}).items():
        if name.lower() == "retry-after":
            retry_after = value
            break
    if retry_after is not None:
        try:
            return min(max(float(retry_after), 0.0), 30.0)
        except (TypeError, ValueError):
            pass
    return min(2 ** attempt, 30)


def safe_chat(prompt, system="Voce e um assistente.", temperature=0.3,
              max_tokens=500, transport=None, sleep=time.sleep):
    """
    Igual a chat(), mas nunca levanta excecao: em erro retorna o JSON de
    fallback NEUTRAL/HOLD ja usado pelo projeto, para nao travar o robo.
    """
    try:
        return chat(prompt, system=system, temperature=temperature,
                    max_tokens=max_tokens, transport=transport, sleep=sleep)
    except OpenAIError as exc:
        print(f"[OPENAI ERROR] {exc}")
        return FALLBACK_JSON
