# QuantumFlow: cobertura futura no supervisor — 17/12/2026

Teste offline na QuantumFlow-01, sem abrir MT5 nem Bastion. O arquivo da cópia no Azure coincidiu byte a byte após normalização de quebras de linha com o conteúdo da branch de pesquisa. A regressão falhou nos dois casos antes da correção; após a correção, 14/14 testes passaram.

O supervisor agora exige coverage_until_msc <= observed_msc <= now_msc, no mesmo domínio UTC epoch ms. Cobertura posterior à observação é recusada antes de salvar o watermark ou contar aquecimento. No teste, o braço pareado fica bloqueado, o mini independente segue, e três janelas válidas sucessivas permitem a recuperação. O teste cobre o caso em que a cobertura também está depois da decisão e o caso em que está antes da decisão mas depois da observação.

A mudança é só da peça isolada de pesquisa. Nenhum deploy, nova coleta, ordem, ajuste no modelo ou corte de 53%. A rodada ao vivo anterior nunca concedeu cobertura ao DOL: este defeito foi reproduzido em teste sintético, não observado durante aquela sessão.
