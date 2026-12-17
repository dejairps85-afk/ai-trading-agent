# Motor original QuantumFlow: janela prospectiva parcial na Clear Demo

17/12/2026, Azure QuantumFlow-01. A rodada de 30 min foi iniciada por volta de 13:01:23 BRT e **interrompeu às 13:05:13,785 BRT**, cerca de 3 min 50 s após a confirmação inicial. A tarefa terminou no estado Ready, código 2; status e relatório finais `blocked`. Modo observação, sem emissor; **zero ordens**. O diário local tem 817 eventos e 30 janelas distintas, incluindo aquecimento de dados anteriores ao início.

| Modelo | Previsões | Abstenções | Acks de previsão no prazo | Confiança ≥53% | Ambos | Confiança máx. |
|---|---:|---:|---:|---:|---:|---:|
| Observável | 30 | 0 | 7 | 0 | 0 | 51,01% |
| Mini estendido | 23 | 7 | 7 | 0 | 0 | 51,16% |
| Mini original | 23 | 7 | 7 | 0 | 0 | 51,37% |
| Pareado estendido | 23 | 7 | 7 | 0 | 0 | 50,41% |
| Pareado original | 23 | 7 | 7 | 0 | 0 | 50,72% |
| Total | 122 | 28 | 35 | 0 | 0 | 51,37% |

Previsões unidas aos acks por `ref_seq`; 122/122 acks encontrados. O prazo é o início do alvo, não o envio ou aceite da corretora. Acks compartilhados no mesmo período/modelos não são 35 janelas independentes. No pareado original, atrasos do ack em relação ao alvo de −0,595 a +52,261 s, incluindo aquecimento.

## Motivo da interrupção

`corrected_tick_outside_diagnostic_window_DOLF27_12380ms`. O verificador global do coletor consulta `symbol_info_tick` de cada instrumento e encerra quando a idade corrigida passa de 12.000 ms (ou é menor que −250 ms); no DOLF27 a idade observada foi 12.380 ms. Isso mede idade do último carimbo após correção, **não** latência de rede nem, sozinho, uma lacuna no feed.

Próxima hipótese a testar separadamente, sem baixar o corte ou alongar a validade de ordem: manter observação quando o DOL fica velho, registrar a ocorrência e impedir sinais pareados naquela janela até restabelecer cobertura verificável, sem substituir dados por cotações ou imputar negócios. Comparar com fonte independente antes de liberar o caminho pareado. Nenhuma alteração no coletor ativo, emissor, modelos ou `main`; ticks e diário brutos permanecem na VM.
