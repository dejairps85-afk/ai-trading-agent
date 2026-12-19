# Endurecimento do executor MT5 (Clear Demo)

Somente demo. Nenhuma mudança em `main`, nos modelos, no corte de 53% ou nos gates de entrada. Base: `research/qf-paper-gate`.

## O que mudou

| Tema | Antes | Agora |
|---|---|---|
| Saída por tempo | A posição só saía por stop/alvo do broker, ou ficava aberta quando a supervisão (900 s) estourava | Se o diário traz `target_deadline_epoch`, o runner fecha a posição própria ao fim da janela do modelo (`--exit-slack-seconds`, padrão 0). O prazo é gravado no ledger e sobrevive a reinício |
| Posição sem proteção | Só registrava `uncertain_unprotected_position` e encerrava, deixando a posição aberta | Fecha a posição própria. Falha vira parada persistente (`uncertain_exit_*`) com evento `ALERT_*`; reinício retoma a recuperação |
| Fim do tempo de supervisão | Registrava `uncertain_supervise_timeout` e saía | Antes de sair, tenta fechar a posição própria; a fase persiste e a próxima execução continua a recuperação |
| Retorno do broker (entrada) | Só 10009 era tratado como enviada; qualquer outro código virava "sem entrada" | Códigos de recusa conhecidos (`REJECTED_RETCODES`) viram "sem entrada". Qualquer outro (10008, 10010, 10011, 10012, 10031, desconhecidos) vai para reconciliação por posição, ordem e histórico |
| Identificador da posição | Só aparecia se o polling de 1 s visse a posição | Vem do histórico da **ordem** de entrada: `history_deals_get(ticket=<order>)` (o parâmetro `ticket` é o ticket da ORDEM, não do deal). Só vale deal com `order`, magic, símbolo e `entry=IN` conferidos, com tentativas limitadas |
| Identifier x ticket | Ticket diferente do guardado virava `uncertain_ticket_changed` sem fechar | Guarda os dois. A posição é casada pelo `identifier` (com ticket como alternativa); o fechamento usa o ticket atual. Identificador diferente vira `uncertain_position_mismatch` e nunca fecha |
| Saída (fechamento) | Um único envio por tentativa, sem registro prévio | Tabela `integrated_exits`: a intenção é gravada **antes** do envio. 10009 = aceita, nunca reenviada. Recusa conhecida (inclui `order_check` recusado) = nova tentativa contada. 10008/10010/10011/10012/10031, resposta nula, exceção ou queda no meio do envio = ambígua: só reenvia depois da janela de reconciliação **e** se não há ordem pendente nem deal de saída na posição |
| Guarda demo no fechamento | Conta checada só antes do `order_check` | Conta, servidor, terminal e a própria posição são revalidados imediatamente antes do `order_send` do fechamento |
| Parada com alerta | Fases `uncertain_*` sem aviso | Parada persistente grava o evento `ALERT_<fase>` no ledger |
| Latência | Não havia | `dispatch_result` traz `timing` (corte, ACK, início do alvo, leitura do diário, fim do despacho). Sinais abaixo do corte também gravam corte e leitura em `abstain_below_cut_or_unpinned` |

`Dispatcher.close_position` só toca posição com o nosso magic, símbolo `WDOF27` e volume 1, exige `armed` e repete as checagens de conta demo antes do `order_check` e de novo antes do `order_send`. Posição de terceiros nunca é fechada.

## Compatibilidade

- `Inputs` ganhou o campo opcional `exit_deadline_utc` (padrão `None`: sem saída por tempo, como antes).
- Ledgers antigos recebem a coluna `exit_deadline` automaticamente.
- O prazo de saída é guardado por sinal e não é herdado por outro.

## Segunda rodada (auditoria do Chat, 19/12)

Corrige os 5 pontos P0 do comentário 7866467824: (1) consulta de histórico pelo ticket da ordem, (2) identifier x ticket, (3) guarda demo revalidada antes do `order_send` do fechamento, (4) saída ambígua sem reenvio cego, (5) recuperação persistente com alerta. O mock do broker agora segue a API real (`ticket` filtra por `DEAL_ORDER`, `position` por `DEAL_POSITION_ID`); o mock anterior aceitava o ticket do deal e escondia o erro (1). `test_qf_hardening` importa o módulo-base em vez da classe, então não reexecuta os casos antigos.

## Testes

`python -m unittest -q test_gate test_demo_dispatch test_qf_demo_integrated test_qf_hardening` roda 75 testes (45 anteriores e 30 em `test_qf_hardening`), todos aprovados no ambiente de desenvolvimento (Linux, sem MT5). **Não foi validado no Windows da VM nem contra o MT5 real.** Os testes usam um broker simulado, então o comportamento real dos códigos de retorno, do fechamento por `position` e de `history_deals_get(ticket=<order>)` / `history_deals_get(position=...)` precisa ser confirmado na Clear Demo antes de armar.

Observação para a avaliação de estratégia: a saída por tempo muda o P&L da estratégia em relação ao bracket puro; deve ser avaliada separadamente antes de ser tratada como equivalente.

## Não feito (decisões ou medições pendentes)

1. Contrato de tempo: o sinal precisa estar gravado antes do início da janela-alvo (`deadline_utc = target_start`), cerca de 1 s após o corte, e a confirmação chega 2 a 3,6 s depois. Requer medir o atraso (agora há `timing`) e redefinir o início do alvo, com reavaliação do modelo.
2. Corte de 53% contra o ponto de empate do bracket (stop a `4 + spread` pontos, alvo a 4).
3. Modo com várias operações (hoje `demo_pilot` aceita uma só).
4. Tolerância de 1 tick na mudança de cotação entre a checagem e o envio.
5. `CLOCK_SHIFT` medido na partida em vez de constante.
6. Leitura incremental do diário.
