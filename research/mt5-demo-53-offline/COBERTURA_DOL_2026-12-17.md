# Cobertura DOLF27 — comparação ALL × TRADE em 17/12/2026

Conta Clear Demo verificada; nenhuma ordem. Mesmo vencimento e quatro janelas de 10 segundos, hora de Brasília. UTC real = BRT + 3 h; para a consulta das quatro janelas no terminal, rótulo bruto conforme o perfil Clear verificado. Comparação por multiconjunto de `time_msc,bid,ask,last,volume,volume_real,flags`. Na sobreposição de janelas, união pelo máximo de ocorrências do mesmo registro, não por soma nem descarte de ocorrências legítimas. Não foram publicados registros, preços, quantidades ou arquivos brutos.

| Início BRT | Ticks ALL históricos | ALL com flag Last/Volume | TRADE histórico | TRADE já capturado até o prazo | Registros somente cotação em ALL |
|---|---:|---:|---:|---:|---:|
| 12:23:10 | 7 | 2 | 2 | 2 | 5 |
| 12:23:40 | 6 | 1 | 1 | 1 | 5 |
| 12:23:50 | 6 | 1 | 1 | 1 | 5 |
| 12:24:00 | 7 | 3 | 3 | 3 | 4 |

Todos os 7 registros TRADE bateram, incluindo flags, milissegundo e multiplicidade, com a seleção de ALL pelos bits Last/Volume. Quatro janelas completas e a união das subconsultas sobrepostas retornaram os mesmos 26 registros ALL. Os 7 negócios também já constavam da captura prospectiva no prazo do alvo. Nenhum negócio adicional apareceu na reconsulta do próprio servidor nessas janelas. Isso não prova completude em relação à B3 ou ausência de lacunas mais amplas.

A ausência dos 19 registros de cotação no diário prospectivo é explicada pela configuração do wrapper dessa rodada: ele expõe a constante interna `COPY_TICKS_ALL` como `mt.COPY_TICKS_TRADE`. Assim, o motor naquela rodada esperava um **novo negócio** do DOL para avançar a marca, embora os negócios das quatro janelas já tivessem sido recebidos antes do prazo. Não confundir esse filtro intencional com perda de 19 cotações pelo feed. Não alterar essa constante no caminho vivo: incluir cotações na reconstrução pode mudar as entradas do modelo, e cotação isolada não certifica ausência de negócio faltante.

A [referência oficial de copy_ticks_range](https://www.mql5.com/en/docs/python_metatrader5/mt5copyticksrange_py) distingue os modos e flags; não estabelece garantia de completude de uma janela já no prazo do sinal. A [documentação de CopyTicks](https://www.mql5.com/en/docs/series/copyticks) também separa sincronização do histórico e disponibilidade atual. A comparação anterior com Profit validou o sentido da correção do relógio, **não** a cobertura nestas quatro janelas. Não houve confronto independente com Times & Trades nesta amostra e a variante do Céu segue com o envio desativado.

Próximo teste: confrontar o mesmo intervalo em uma fonte independente e verificar uma garantia documentada de completude por janela. Sem isso, o pareado mantém a trava. Um teste prospectivo do mini original pode ser conduzido separadamente, sem substituir o modelo, treinar ou enviar ordens.
