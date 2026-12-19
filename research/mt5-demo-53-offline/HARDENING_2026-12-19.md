# Endurecimento do executor MT5 (Clear Demo)

Somente demo. Nenhuma mudança em `main`, nos modelos, no corte de 53% ou nos gates de entrada. Base: `research/qf-paper-gate`.

## O que mudou

| Tema | Antes | Agora |
|---|---|---|
| Saída por tempo | A posição só saía por stop/alvo do broker, ou ficava aberta quando a supervisão (900 s) estourava | Se o diário traz `target_deadline_epoch`, o runner fecha a posição própria ao fim da janela do modelo (`--exit-slack-seconds`, padrão 0). O prazo é gravado no ledger e sobrevive a reinício |
| Posição sem proteção | Só registrava `uncertain_unprotected_position` e encerrava, deixando a posição aberta | Tenta fechar a posição própria (no máximo 5 tentativas); se falhar, mantém `uncertain_unprotected_position` |
| Fim do tempo de supervisão | Registrava `uncertain_supervise_timeout` e saía | Antes de sair, tenta fechar a posição própria |
| Retorno do broker | Só 10009 era tratado como enviada; qualquer outro código virava "sem entrada" | Códigos de recusa conhecidos (`REJECTED_RETCODES`) viram "sem entrada". Qualquer outro (10008, 10010, 10011, 10012, 10031, desconhecidos) vai para reconciliação por posição, ordem e histórico |
| Ticket da posição | Só aparecia se o polling de 1 s visse a posição | Vem do `deal` devolvido no envio (`history_deals_get(ticket=...)`); uma posição que abre e fecha entre dois ciclos é reconciliada |
| Latência | Não havia | O evento `dispatch_result` do ledger traz `timing`: corte, ACK, início do alvo, leitura do diário, fim do despacho, e os intervalos corte→fim e ACK→fim |

`Dispatcher.close_position` só toca posição com o nosso magic, símbolo `WDOF27` e volume 1, exige `armed` e repete as checagens de conta demo. Posição de terceiros nunca é fechada.

## Compatibilidade

- `Inputs` ganhou o campo opcional `exit_deadline_utc` (padrão `None`: sem saída por tempo, como antes).
- Ledgers antigos recebem a coluna `exit_deadline` automaticamente.
- O prazo de saída é guardado por sinal e não é herdado por outro.

## Testes

`python -m unittest -q test_gate test_demo_dispatch test_qf_demo_integrated test_qf_hardening` roda 71 testes, todos aprovados no ambiente de desenvolvimento (Linux, sem MT5). **Não foi validado no Windows da VM nem contra o MT5 real.** Os testes usam um broker simulado, então o comportamento real dos códigos de retorno, do fechamento por `position` e do `history_deals_get(ticket=...)` precisa ser confirmado na Clear Demo antes de armar.

## Não feito (decisões ou medições pendentes)

1. Contrato de tempo: o sinal precisa estar gravado antes do início da janela-alvo (`deadline_utc = target_start`), cerca de 1 s após o corte, e a confirmação chega 2 a 3,6 s depois. Requer medir o atraso (agora há `timing`) e redefinir o início do alvo, com reavaliação do modelo.
2. Corte de 53% contra o ponto de empate do bracket (stop a `4 + spread` pontos, alvo a 4).
3. Modo com várias operações (hoje `demo_pilot` aceita uma só).
4. Tolerância de 1 tick na mudança de cotação entre a checagem e o envio.
5. `CLOCK_SHIFT` medido na partida em vez de constante.
6. Leitura incremental do diário.
