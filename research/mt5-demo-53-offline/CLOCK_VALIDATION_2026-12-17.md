# Validação de relógio Clear Demo — 2026-12-17

Azure QuantumFlow-01, Windows configurado em UTC, VM IC Time Synchronization Provider sincronizado. Consulta a time.windows.com: +1,5369 ms, +0,4856 ms e +0,3770 ms. Não foi necessário alterar o relógio do Windows.

Fonte independente: [Negócios do Times & Trades do Profit](https://ajuda.nelogica.com.br/hc/pt-br/articles/360054569632-Times-Trades), BMF ao vivo, vencimentos exatos WDOF27/DOLF27 e cerca de 10:11 BRT. Exportação local Trade indisponível intradia; amostra manual de tuplas distintas, sem arquivo bruto publicado. A rodada B do MT5 foi lida localmente, considerando tuplas de negócios com último preço e quantidade positiva. Busca por correspondência de horário ao milissegundo, preço e quantidade; sem atribuição de lado entre feeds.

| Correção interpretativa sobre epoch bruto MT5 | WDOF27 | DOLF27 |
| --- | ---: | ---: |
| −3 h | 0/22 | 0/11 |
| 0 h | 0/22 | 0/11 |
| +3 h | 17/22 | 8/11 |

Com +3 h e sem exigir igualdade da quantidade, coincidiram 19/22 WDO e 11/11 DOL com milissegundo e preço iguais. Evidência de que neste feed Clear Demo, contratos e amostra, o rótulo bruto corresponde à hora de Brasília, não de que todo feed MT5 precise do ajuste. Não inferir completude ou latência de rede.

Teste de 90,6 s, 13:16:56–13:18:27 UTC, Clear Demo em observação. Variante isolada na VM QF-MT5-DEMO-CLOCK-20261217-C, SHA256 do runner 64a1db37fdfb1dc23e2d83e5ef9db8de3f7d526a9bc99b16aeab0f01f6f77740. Compilação Python e verificação estática de chamadas sem order_send, order_check ou login aprovadas. Apenas shift_seconds=10800 no perfil experimental, raw preservado e limites das consultas continuam no relógio bruto. Modelos e motor de inferência preservados, sem mudança em main. Teste interromperia se última atualização corrigida ficasse mais de 12 s atrás ou 250 ms no futuro; esse intervalo é de diagnóstico, não limite aprovado para execução.

86 consultas; 1.415 avanços WDO / 148 DOL, não negócios únicos. Idade da última atualização corrigida: mediana/p95 de 0,944/2,367 s WDO e 1,513/4,324 s DOL, não latência de rede. 65 previsões e 20 abstenções. Nenhum modelo com lado chegou a 53%; observável sem lado chegou a 53,63%, pareado original a 48,95%. Zero ordens. Validação não cobre limiar de frescor para execução nem stop e reconciliação na corretora. Não promover o perfil a execução, nem estender o ajuste a outro servidor, dia ou contrato sem verificação.