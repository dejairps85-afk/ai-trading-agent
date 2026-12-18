# Calendário explícito do piloto Clear Demo

Cobre somente as sessões de derivativos listados de 17 a 30/12/2026 confirmadas neste recorte: 17, 18, 21, 22, 23, 28, 29 e 30. Datas ausentes, feriados, fins de semana e janeiro em diante recusados. O calendário não é autorização: exigir data explícita, correspondência com o relógio em America/Sao_Paulo e janela 09h15–13h55 preservada. A CLI armada recusa datas fora da lista antes de importar MetaTrader5. Atualizar snapshots de calendário antes do próximo período e validar instrução operacional de armar em separado.

Fontes da B3: [calendário 2026](https://www.b3.com.br/pt_br/noticias/calendario-de-negociacao-da-b3-confira-o-funcionamento-da-bolsa-em-2026.htm) e [funcionamento de Natal/Ano Novo](https://b3.com.br/pt_br/noticias/confira-o-funcionamento-da-b3-nos-feriados-de-natal-e-ano-novo.htm).

Azure: seis testes focados passaram com o despachante e ponto de entrada da CLI, bloqueando a importação do MT5. Incluem feriados, fim de semana, expiração, dia autorizado chegando à próxima trava, data ausente ou reaproveitada, limites horários e recusa da CLI antes de conexão. Artefato candidato somente nesta branch: sem deploy, sem ordens, sem alteração no corte de 53%, sem comprovar completude do feed.
