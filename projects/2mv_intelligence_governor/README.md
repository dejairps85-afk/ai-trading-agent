# 2MV Intelligence Governor

Projeto isolado para supervisionar o robô **2MV 8R**, sem alterar seu código original.

## Objetivo

Classificar o regime do WIN e decidir, dentro de limites pré-validados, se o 2MV 8R deve:

- operar normalmente;
- bloquear novas entradas;
- proteger lucro após horário/regime adverso;
- encerrar somente uma posição de Simulador;
- permanecer suspenso por dados insuficientes.

A primeira versão é treinável e auditável. Ela **não altera parâmetros livremente durante o pregão**.

## Estados

- `LIQUID_DIRECTIONAL`: liquidez e deslocamento adequados.
- `LIQUID_CHOPPY`: volume presente, mas pouco deslocamento/alta devolução.
- `SLOW_SIDEWAYS`: baixa liquidez e lateralidade.
- `STRESSED`: spread, volatilidade ou dados anormais.
- `UNKNOWN`: evidência insuficiente.

## Variáveis iniciais

Volume/agressão, spread, ATR, volatilidade realizada, eficiência do movimento, velocidade, horário, operações, resultado, pico, devolução e sequência de perdas.

## Segurança

- `account_mode=SIMULATOR` é obrigatório para qualquer interferência.
- Conta real é negada por código nesta fase.
- Falta/atraso de dados resulta em veto.
- A IA não pode aumentar contratos, ampliar stop ou reativar após trava diária.
- Toda decisão inclui motivo, confiança, versão do modelo e snapshot das entradas.

## Validação

1. Extrair os replays já conciliados do 8R.
2. Rotular regimes sem usar informação futura.
3. Treinar em janela passada.
4. Validar nos pregões seguintes (walk-forward).
5. Rodar em shadow sem interferência.
6. Liberar intervenção apenas no Simulador.
7. Considerar conta real somente depois de validação fora da amostra, estabilidade e autorização expressa de Dejair.

NOCA poderá ser avaliado futuramente apenas como camada operacional/observacional, nunca como classificador financeiro.
