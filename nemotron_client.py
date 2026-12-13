"""
nemotron_client.py - Cliente NVIDIA Nemotron (QuantumFlow AI)

Uso restrito a analise, pesquisa e simulacao. Este modulo nao envia ordens
e nao deve ser usado para execucao real: o tier gratuito da NVIDIA e para
teste/pesquisa, nao producao, e tem limite de requisicoes por minuto.

Configuracao por variaveis de ambiente (nenhuma chave no codigo):
    NVIDIA_API_KEY          chave gerada em build.nvidia.com (obrigatoria)
    NVIDIA_BASE_URL         padrao https://integrate.api.nvidia.com/v1
    NVIDIA_MODEL            padrao nvidia/nemotron-3-ultra-550b-a55b
    NVIDIA_TIMEOUT_SECONDS  padrao 60
    NVIDIA_MAX_RETRIES      padrao 2 (apenas para HTTP 429/5xx)

Somente biblioteca padrao: nao exige pacote novo alem do que o projeto ja usa.
"""

import json
import os
import time
import urllib.error
import urllib.request

DEFAULT_BASE_URL = "https://integrate.api.nvidia.com/v1"
DEFAULT_MODEL = "nvidia/nemotron-3-ultra-550b-a55b"

FALLBACK_JSON = (
    '{"sentiment": "NEUTRAL", "confidence": 0.5, '
    '"summary": "Nemotron offline fallback", "action": "HOLD", '
    '"time_horizon": "DAY_TRADE", '
    '"reasoning": "Nemotron indisponivel, mantendo posicao"}'
)


class NemotronError(Exception):
    """Erro ao chamar a API da NVIDIA."""


class NemotronConfigError(NemotronError):
    """Configuracao ausente ou invalida (ex.: sem NVIDIA_API_KEY)."""


class NemotronRateLimitError(NemotronError):
    """HTTP 429 mesmo apos as tentativas configuradas."""


def _config():
    api_key = (os.getenv("NVIDIA_API_KEY") or "").strip()
    base_url = (os.getenv("NVIDIA_BASE_URL") or DEFAULT_BASE_URL).strip().rstrip("/")
    model = (os.getenv("NVIDIA_MODEL") or DEFAULT_MODEL).strip()
    try:
        timeout = float(os.getenv("NVIDIA_TIMEOUT_SECONDS") or 60)
    except ValueError:
        timeout = 60.0
    try:
        max_retries = int(os.getenv("NVIDIA_MAX_RETRIES") or 2)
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
    Chama o Nemotron e retorna o texto da resposta.

    Levanta NemotronConfigError sem chave, NemotronRateLimitError em 429
    persistente e NemotronError nos demais erros. `transport` e injetavel
    para testes (mock), sem chamar a API de verdade.
    """
    api_key, base_url, model, timeout, max_retries = _config()
    if not api_key:
        raise NemotronConfigError(
            "NVIDIA_API_KEY nao definida. Gere a chave em build.nvidia.com "
            "e exporte a variavel de ambiente; nunca escreva a chave no codigo."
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
            raise NemotronError(f"Falha de rede ao chamar a NVIDIA: {exc}") from exc

        if status == 200:
            try:
                data = json.loads(body)
                return data["choices"][0]["message"]["content"].strip()
            except (ValueError, KeyError, IndexError, AttributeError) as exc:
                raise NemotronError("Resposta inesperada da API da NVIDIA.") from exc

        retryable = status == 429 or 500 <= status < 600
        if retryable and attempt < max_retries:
            attempt += 1
            delay = _retry_delay(resp_headers, attempt)
            sleep(delay)
            continue
        if status == 429:
            raise NemotronRateLimitError(
                "NVIDIA retornou 429 (limite de requisicoes). "
                "Reduza a frequencia das chamadas e tente depois."
            )
        raise NemotronError(f"NVIDIA retornou HTTP {status}.")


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
    fallback NEUTRAL/HOLD ja usado pelo llm_client, para nao travar o robo.
    """
    try:
        return chat(prompt, system=system, temperature=temperature,
                    max_tokens=max_tokens, transport=transport, sleep=sleep)
    except NemotronError as exc:
        print(f"[NEMOTRON ERROR] {exc}")
        return FALLBACK_JSON
