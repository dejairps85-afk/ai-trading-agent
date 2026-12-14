# QF Aggression Observer — instruções exatas de exportação

Arquivo: `QF_Aggression_Observer.ntsl` — somente leitura, sem ordens,
sem automação. Não associar a robô; usar como indicador em painel separado.

## 1. Compilar
1. Profit Pro → Editor de Estratégias → nova aba isolada.
2. Colar o conteúdo integral de `QF_Aggression_Observer.ntsl`.
3. Check Syntax: esperado **Code compiled** sem avisos. Se houver erro/aviso,
   registrar a mensagem exata (linha/coluna) e parar — não corrigir por conta.

## 2. Aplicar no gráfico
1. Gráfico novo: contrato WIN explícito (ex.: `WINZ26`, sem contínuo implícito),
   periodicidade **1 minuto**, mesmo período dos painéis de preços/sinais QF019.
2. Inserir o indicador compilado em **painel separado** (não sobreposto).
3. Aguardar o carregamento completo do histórico antes de exportar.
4. Não habilitar automação/Replay; a última barra em formação pode mudar —
   exportar após o fechamento do período ou descartar a última linha.

## 3. Exportar (Copy studies to Excel)
1. Clicar **no painel do indicador** (o painel clicado define o conteúdo;
   painel de preço exporta OHLC, painel do indicador exporta os Plots).
2. Menu do gráfico → Export / Copy studies to Excel (limite documentado de
   20.000 linhas; conferir se o período cabe — QF019 tinha 20.001 minutos,
   então validar a contagem e, se truncar, exportar em duas metades com
   sobreposição de 1 minuto para conferência).
3. Colar em arquivo texto TSV (tabulação), sem editar valores:
   `QF_WINZ26_M1_agressao_AAAAMMDD.tsv`.
4. Colunas por posição (cabeçalhos repetem o nome do indicador):
   `Date | Plot=AggBuy | Plot2=AggSell | Plot3=Open`.
5. Não publicar o TSV bruto; registrar só SHA-256, bytes, linhas e cobertura.

## 4. Conferência mínima antes de entregar
- Linhas de dados = minutos esperados do período; sem duplicatas de `Date`.
- `Plot3 (Open)` igual ao Open do painel de preços nos mesmos minutos
  (amostra + contagem de divergências = 0 esperado).
- AggBuy/AggSell ≥ 0, finitos; zeros contados e reportados (indisponível,
  não reconstruir de volume total).
- Unidade atestada: contratos por barra M1 fechada — confirmar na fonte;
  se a unidade não for essa, parar e reportar, não assumir.
- Manifesto: contrato, timezone America/Sao_Paulo, timestamp = abertura da
  barra (bar_open), fonte, uso autorizado e SHA-256 dos três TSVs
  (preços, sinais, agressão) obtidos independentemente.

## 5. Entrega
Publicar na issue #3 apenas agregados: commit/blob do observador, log de
compilação, SHA-256/bytes/linhas do TSV, cobertura por sessão (286 aberturas
09:15–14:00 inclusive nas sessões completas), contagem de zeros e
divergências de Open. Sem dados brutos, sem ordens reais, sem alterar main.
