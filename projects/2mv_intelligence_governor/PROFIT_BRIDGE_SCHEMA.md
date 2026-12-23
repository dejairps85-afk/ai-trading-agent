# Ponte Profit → Governor, somente leitura

A ponte não presume que `ConsoleLog` seja arquivo persistente. Ela recebe linhas
JSON somente depois que Galego comprovar uma interface oficial de exportação ou
captura suportada. Não usa DLL, RTD como prova Renko, automação de mouse nem
funções de ordem.

## Evento `qf-gov-profit-observer-v1`

Campos obrigatórios:

- `schema_version`, `observer_version`;
- `environment`: apenas `SIMULATOR` ou `REPLAY`;
- `clock_context`: `live_simulator` para Simulador ou `historical_replay`
  para Replay; histórico nunca é tratado como freshness ao vivo;
- `symbol`: `WINFUT`/`WIN`; `chart`: `RENKO8R`;
- `session`, `brick_seq` inteiro crescente;
- `event_timestamp_brt` com fuso e `received_at_utc` medido pela ponte;
- OHLC, volume e agressão;
- `market_provenance` e `book_provenance`: `independent`,
  `replay_reconstructed` ou `unknown`;
- bid/ask são opcionais, mas precisam vir juntos.
  Se `book_provenance=independent`, ambos tornam-se obrigatórios.

Nenhum campo de PnL, posição ou sequência de perdas é inferido do observador.
Esses estados só podem ser adicionados depois por conciliação independente dos
fills da carteira 8R.

## Comportamento

- cada registro é anexado a um JSONL encadeado por SHA-256;
- o arquivo é sincronizado no disco e, após reinício, toda a cadeia é validada
  e o estado de deduplicação/sequência é reidratado;
- reavaliação idêntica é deduplicada;
- mudança no mesmo tijolo vira revisão, nunca sobrescrita;
- gaps e eventos fora de ordem são contabilizados;
- idade é `recepção real - timestamp do evento`;
- proveniência reconstruída continua registrada, mas não habilita treino pleno;
- toda saída tem `effective_action=hold`.

Antes de qualquer ligação ao Profit, a VM deve provar como as linhas são
obtidas continuamente. Se só houver exportação periódica, ela será declarada
como lote com sua latência real; não será chamada de stream.
