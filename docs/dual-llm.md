# Dual LLM automatico: ChatGPT (OpenAI) + Nemotron no QuantumFlow AI

Caminho B: o robo chama os dois provedores sozinho, um propondo e o
outro revisando. **Somente analise e simulacao (paper)** — este fluxo
nao envia ordens e nao deve ser ligado a execucao real.

## Como funciona

1. **Proponente** (padrao: OpenAI/ChatGPT via API) recebe o contexto de
   mercado e propoe `BUY`, `SELL` ou `HOLD` em JSON.
2. **Revisor** (padrao: NVIDIA Nemotron) recebe contexto + proposta,
   critica riscos e dado faltante, e responde `BUY`/`SELL`/`HOLD`
   (`HOLD` = veto).
3. **Decisao final simulada**:
   - os dois concordam -> acao concordada;
   - divergem ou revisor veta -> `HOLD`;
   - erro ou falta de chave em qualquer provedor -> `HOLD`, com o
     motivo registrado (sem chave no registro).

```python
from dual_llm import dual_decision

resultado = dual_decision("WIN: tendencia de alta, volume subindo...")
print(resultado["final_action"])   # BUY, SELL ou HOLD (simulado)
print(resultado["agreement"])      # True, False ou None (erro)
print(resultado["proposal"]["text"])
print(resultado["review"]["text"])
```

## Como ativar

Chaves somente por variavel de ambiente (`.env` local, segredo do
GitHub Actions ou cofre/variavel na VM — nunca no codigo):

```bash
# OpenAI (ChatGPT via API)
OPENAI_API_KEY=
# opcionais:
OPENAI_MODEL=gpt-4o-mini
OPENAI_BASE_URL=https://api.openai.com/v1

# NVIDIA Nemotron
NVIDIA_API_KEY=
# opcionais:
NVIDIA_MODEL=nvidia/nemotron-3-ultra-550b-a55b
NVIDIA_BASE_URL=https://integrate.api.nvidia.com/v1

# Papeis (padrao: ChatGPT propoe, Nemotron revisa)
DUAL_PROPOSER=openai
DUAL_REVIEWER=nemotron
# Intervalo minimo entre chamadas ao Nemotron (padrao 1.5s = 40/min)
DUAL_NEMOTRON_MIN_INTERVAL_SECONDS=1.5
```

## Custos e limites

- **OpenAI API e paga por uso** e separada da assinatura do ChatGPT:
  cada chamada consome creditos em
  [platform.openai.com](https://platform.openai.com). O padrao
  `gpt-4o-mini` e o modelo economico; troque por `OPENAI_MODEL` se
  quiser outro. Defina limite de gasto na conta da OpenAI.
- **Nemotron gratuito e para teste/pesquisa**, nao producao, com limite
  de ate 40 requisicoes/minuto na conta. O orquestrador respeita o
  intervalo minimo configurado e faz retry com backoff em HTTP 429/5xx.
- Nao chame a cada tick: use para analise e decisao em baixa frequencia.
  Cada decisao dual custa 1 chamada OpenAI + 1 chamada Nemotron.

## Testes

```bash
python -m unittest tests/test_dual_llm.py tests/test_nemotron_client.py
```

Os testes usam mock dos dois provedores: nao chamam API de verdade e
nao precisam de chave. Cobrem concordancia, divergencia, veto, erro de
cada provedor e falta de chave.
