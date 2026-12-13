# NVIDIA Nemotron no QuantumFlow AI

Integracao opcional do modelo **Nemotron 3 Ultra**
(`nvidia/nemotron-3-ultra-550b-a55b`) via endpoint OpenAI-compativel da
NVIDIA, para **analise, pesquisa e simulacao**. Nao envia ordens e nao
substitui o fluxo atual: sem configuracao nova, o comportamento do
`llm_client.py` continua o mesmo (OpenRouter).

> O tier gratuito da NVIDIA e para teste/pesquisa, nao producao, e tem
> limite de requisicoes por minuto (ate 40 rpm na conta). Nao chame a cada
> tick; use para analise e decisao em baixa frequencia.

## Como ativar

1. Gere a chave em [build.nvidia.com](https://build.nvidia.com)
   (Perfil > API Keys), na pagina de um modelo com *Free Endpoint*.
2. Configure o ambiente (`.env` local, segredo do GitHub Actions ou
   variavel na VM — nunca no codigo):

   ```bash
   LLM_PROVIDER=nemotron
   NVIDIA_API_KEY=<sua-chave>
   # opcionais:
   NVIDIA_BASE_URL=https://integrate.api.nvidia.com/v1
   NVIDIA_MODEL=nvidia/nemotron-3-ultra-550b-a55b
   NVIDIA_TIMEOUT_SECONDS=60
   NVIDIA_MAX_RETRIES=2
   ```

3. Use como ja usa hoje: `llm.py` / `llm_client.call_llama(...)` passam a
   rotear para o Nemotron quando `LLM_PROVIDER=nemotron`. Ou chame direto:

   ```python
   from nemotron_client import chat, safe_chat

   texto = chat("Resuma o cenario do WIN hoje.", system="Voce e um analista.")
   texto_seguro = safe_chat("...")  # em erro, retorna fallback NEUTRAL/HOLD
   ```

## Erros e limite de taxa

- Sem `NVIDIA_API_KEY`: `chat()` levanta `NemotronConfigError`;
  `safe_chat()` retorna o JSON de fallback `NEUTRAL/HOLD` ja usado pelo
  projeto, sem travar o robo.
- HTTP 429/5xx: tenta de novo ate `NVIDIA_MAX_RETRIES` vezes, respeitando
  `Retry-After` (teto de 30s). Persistindo o 429, levanta
  `NemotronRateLimitError` (ou fallback, no `safe_chat`).
- Timeout configuravel por `NVIDIA_TIMEOUT_SECONDS`.

## Testes

```bash
python -m unittest tests/test_nemotron_client.py
```

Os testes usam mock de transporte: nao chamam a API de verdade e nao
precisam de chave.
