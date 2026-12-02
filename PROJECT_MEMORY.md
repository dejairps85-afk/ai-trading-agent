# AI Trading Agent — memória persistente
Atualizado: 2026-12-01. Leia este arquivo antes de qualquer intervenção. Atualize após cada avanço material; preserve histórico e diferencie evidência de relato.

## Objetivo e regras
Robô inteligente WIN/WDO, tape reading, ML supervisionado, ensemble, Q-learning e aprendizado adaptativo. Usuário autorizou evolução autônoma sem confirmações repetitivas. Não alterar main, não substituir modelos existentes automaticamente, não habilitar ordens reais, não treinar capturas não verificadas. Disponibilidade pública dos dados não substitui verificação técnica. Não publicar segredos.
Branch: feature/win-wdo-trustworthy-ingestion.

## Infraestrutura existente
Google Drive (pasta 1hZtQZbTYN_icYhim_Q0JPyY86iSy546d), Google Cloud service account, OIDC/Workload Identity Federation, GitHub Actions. Workflow .github/workflows/b3-experimental-training.yml. Notebook notebooks/B3_Experimental_Training.ipynb. Script scripts/b3_actions_experiment.py. Não reconfigurar credenciais sem evidência de falha.
Fonte B3: https://www.b3.com.br/en_us/solutions/platforms/puma-trading-system/for-developers-and-vendors/fix-fast-umdf/

## Evidências confirmadas
- CI 46727264800, commit 53eca7af20f05008ca84fe987c02d62d1f4ce365: 602 testes, 601 aprovados, 1 ignorado; teste frozen candidate holdout aprovado.
- Commit 024912444920e57ff0ddc8e4b4efdb04920d568d: avaliação direcional do candidato congelado em holdout; commit 53eca7a adiciona testes.
- research_capture_retrain.py separa holdout do fit. research_capture_gate.py exige proveniência, catálogo, decoder, origem e datas verificadas.
- Notebook anterior contém extração de 500 mil frames e comparação experimental. Script Actions atual força validation_only=True; não confundir extração com treinamento.
- research_event_benchmark.py limita treino experimental a 500 amostras; research_forest.py a 1000, research_boosting.py a 500, research_event_walk.py a 500. Procurar implementações alternativas e histórico antes de modificar.

## Histórico relatado, verificar nos logs antes de usar como evidência
- Colab: 500 mil frames, 10.518 negócios; treino experimental 348/150 amostras WINJ25.
- Captura de 6,96 GB; 2 milhões de frames, 101.553 negócios selecionados; execução 46674328523.
- Execução 46692134439: relatados 5 milhões de frames, 1.054.276 negócios identificados, 255.667 selecionados, zero erros. Auditoria 46698597578. Limites de extração relatados 5 milhões/250 mil por contrato; não confundir com capacidade ML.
- Arquivos relatados: MBO_DRV_Incremental_FeedA.zip, SPRD261130.zip, IN261201.zip, PR261130.zip, boletins de outubro WIN/WDO. Verificar inventário e identidade antes de uso.

## Próxima ação concreta
1. Conferir HEAD e workflows recentes, especialmente auditoria 46698597578 e artefatos de dados. Registrar evidências e bloqueios específicos.
2. Localizar pipeline mais avançado e resultados de treino anteriores. Reutilizar, não reconstruir. Verificar origem, integridade e cronologia; não inferir agressor ausente.
3. Avançar treinamento offline somente com dados verificados; separar treino/validação/teste cronológicos; preservar modelos; comparar baseline, custos, drawdown e retorno fora da amostra. Se não houver dados elegíveis, resolver causa concreta ou informar ação necessária.
4. Conector atual não oferece dispatch direto; não afirmar execução sem run ID. Evitar gatilhos caros ou repetidos sem limites.
5. Registrar commit, run ID, resultado, dados/modelos utilizados, limitações e próximo passo aqui. Testes de software não equivalem a treino ou rentabilidade.

## Protocolo de retomada
Ler este arquivo, verificar HEAD e logs atuais, comparar com último checkpoint, executar próximo trabalho não concluído, atualizar este arquivo com evidência. Não repetir relatórios sem mudança; não inventar progresso. Se automação e sessão manual concorrerem, reler SHA antes de escrever e reconciliar.

## Checkpoint confirmado — auditoria 46698597578
Job 142825460655 concluído com sucesso. Logs confirmam OIDC, ZIP CRC, arquivo 20250408_MBO_010_Incremental_FeedA.pcap de 6960352846 bytes, ZIP SHA256 177e856bc7e9c4c4726464d5cec8d4de4282d8b68968b1a0d5582cead549f8f8.
5.000.000 frames, 1.054.276 entradas de negócio antes do cap, 255.667 selecionadas (WINJ25 250000, WINM25 5664, WINQ25 3), 798609 descartadas pelo cap, errors={}, unmapped_entries=0. Nenhum WDO no trecho. Nenhuma anomalia de sequência registrada no prefixo, mas sequence_certified=false e exchange_trade_chronology_verified=false. MDEntryDate, MDEntryTime e RptSeq presentes em todas as entradas de negócio desses três contratos; aggressor_field_presence={}. Book não reconstruído. validation_only=true, training_approved=false. Não repetir extração idêntica: próximo passo auditar valores e semântica de MDEntryDate/Time e RptSeq, verificar origem e localizar dados WDO independentes. Não há novo treinamento confirmado.

## Checkpoint — instrumentação cronológica 43e997e
Commit 43e997eb2304c3d58432d82aa173621d7059f512 adiciona observações por contrato de MDEntryDate, MDEntryTime e RptSeq antes do cap, contagem de regressões e campos inválidos, limites brutos e resumo nos logs. Não certifica semântica nem autoriza treino. Próximo: validar CI e executar auditoria instrumentada, verificar tipos e semântica dos campos, localizar WDO. Nenhuma execução nova confirmada; não repetir alteração.

## Checkpoint — acionamento remoto 116a03e
CI 46730159747 do commit 43e997e concluído com sucesso. Commit 116a03e882479c39a3d27f8f5f482758d291ab58 configura push restrito à branch e ao próprio workflow B3, com limite automático de 2 milhões de frames e 100 mil negócios por contrato, validation_only preservado. IDs de entrada reutilizados dos logs do job 142825460655. Consulta inicial de workflows retornou lista vazia; verificar novamente antes de qualquer novo disparo. Não modificar workflow repetidamente para forçar execução. Após resultado, considerar retirar gatilho push para evitar custos. Nenhum treinamento novo confirmado.

## Checkpoint — dataset existente recuperado do Drive
Pasta dataset 1e_zPP79XS-W9HtVMaoyUoGLGpv831que: B3_trades_experimental_clean.parquet (71365570 bytes), B3_trades_experimental.csv (372917326 bytes), extraction_report.json (426 bytes). Relatório efetivamente lido: 23324425 frames, WINJ25 3970914, WINM25 19719, WINQ25 26, total 3990659. Erros Unsupported presence map 8, Missing stop bit 1. EXPLORATORY_ONLY, provenance_verified=false, training_approved=false, live_approved=false. Não repetir extração integral antes de examinar schema, integridade e cronologia do parquet existente. Nenhum WDO nesse relatório. Pasta raiz contém 31 pesquisa-pregao.zip (inclui nove de 22 bytes, investigar), TOB incremental e snapshots MBO/MBP/TOB. CI 46730670606 aprovado; workflow B3 do commit 116a03e ainda não confirmado. Priorizar reaproveitamento do parquet e inventário dos boletins WDO.

## Checkpoint — auditoria Parquet eb20ed7
Arquivo Parquet recuperado integralmente (71365570 bytes); ambiente local sem pyarrow/duckdb/polars/fastparquet. Commit eb20ed71c3040a87ad1e3fbfda9d8d1cd1c0c9b9 cria scripts/audit_existing_parquet.py, leitura em lotes, SHA256, schema, contagem de linhas/nulos/contratos. Ainda não executado; próximo integrar ao ambiente remoto existente ou usar CSV para auditoria local. Cronologia, duplicidades e validade econômica ainda pendentes. Sem aprovação de treino/live.

## Checkpoint — workflow Parquet d1033f1
Criado .github/workflows/recovered-parquet-audit.yml no commit d1033f1c4edb05ac083c5fcf26f22eae2c46f2ad. OIDC existente, download somente do parquet 71365570 bytes com verificação MD5/tamanho, PyArrow 18.1.0, auditoria em lotes, artefato audit.json, timeout 20 minutos. Push restrito aos arquivos do auditor e workflow; dispatch manual disponível na configuração. Consulta inicial: {"workflow_runs":[]} . Não afirmar execução sem run confirmado; verificar acesso do service account ao parquet e resultado antes de avançar. Sem treinamento ou alteração de modelos.

## Checkpoint — metadados Parquet verificados localmente
Leitura direta do footer via Apache Thrift TCompactProtocol, sem PyArrow. Magic PAR1 inicial/final, footer 10824 bytes, SHA256 29c9c6258eedd7bf6196456c9cfbbf2507c56ac4b6a001ad2b564527f153954a. 3990659 linhas declaradas, 4 row groups (1048576,1048576,1048576,844931). Schema: timestamp double, sequence int64, symbol string, security_id int64, price double, quantity int64, trade_id string, rpt_seq int64, entry_time int64, buyer int64, seller int64, tick_direction double. Primeiro grupo: quantity min 1 max 3000, tick_direction 1246 nulos, demais colunas zero nulos conforme footer. Não equivale a leitura dos registros, não certifica cronologia/proveniência/agressor. CI 46732742327 em andamento; workflow Parquet ainda não listado. Próximo: ler registros efetivos e verificar semântica temporal, duplicidade e cobertura antes de treino.

## Checkpoint — auditoria Parquet concluída
Commit 6d18c499aff683ff979796aa2ea7d5ae0086c5e4 integrou modo parquet_only ao workflow B3 manual. Execução número 11, 22s, parquet_audit 18s, experiment pulado, um artefato; evidência fornecida pelo usuário (print e log cat audit.json 2026-12-01T20:20:20Z). Run ID numérico ainda não recuperado; CI separado 46736157021 aprovado. OIDC e download funcionaram. SHA256 29c9c6258eedd7bf6196456c9cfbbf2507c56ac4b6a001ad2b564527f153954a, 71365570 bytes, 3990659 linhas efetivamente lidas, quatro row groups, WINJ25 3970914, WINM25 19719, WINQ25 26. Nulos: tick_direction 1246, demais 11 colunas zero. chronology_verified=false, provenance_verified=false, training_approved=false, live_approved=false. Falha anterior OIDC unauthorized_client attribute condition em execução automática; modo manual resolveu sem ampliar permissões. Próximo: auditoria de valores finitos/positivos, duplicidade e regressões temporais por contrato, sem inferir agressor de tick_direction; localizar WDO. Não repetir auditoria básica nem extração integral.

## Checkpoint — auditoria de qualidade ampliada
Commit e5187dd418061e50d20e56045020312817dcc528 amplia auditor Parquet: preços/quantidades não finitos ou não positivos, IDs repetidos por símbolo/security_id, regressões e empates de timestamp/entry_time/sequence/rpt_seq na ordem original, estado entre lotes. IDs repetidos são observações, não duplicidades certificadas. Set em memória cresce com número de IDs; verificar consumo remoto. Commit cc99d08665520d6fde7b9ee77c605292ab2b0856 adiciona teste sintético sem PyArrow. CI anterior 46738221558 aprovado; novo CI e auditoria real ainda não confirmados. Próximo executar manualmente B3 experimental training parquet_only na branch existente, obter relatório quality_observations. Sem treino, sem alteração main/modelos/ordens.

## Checkpoint — qualidade Parquet real 2026-12-01 20:54:34 UTC
Log cat audit.json fornecido pelo usuário: SHA256 idêntico 29c9c6258eedd7bf6196456c9cfbbf2507c56ac4b6a001ad2b564527f153954a; 3990659 linhas, quality_missing_columns=[], WINJ25 3970914 linhas, timestamp_ties=2343329, entry_time_ties=2930018, sequence_ties=2343329; WINM25 19719 linhas, respectivos empates 7000,8319,7000; WINQ25 26 linhas, entry_time_ties=1. Nenhum contador de regressão, ID repetido ou preço/quantidade inválidos apareceu (contadores esparsos). Não certifica semântica temporal, continuidade ou proveniência. chronology_verified=false, provenance_verified=false, training_approved=false, live_approved=false. Run ID numérico não fornecido. CI 46738448788 job 142968660786 confirmou 603 testes, 1 skip, test_raw_observations ok. Próximo: reconciliar origem e transformação Parquet com captura original, verificar semântica dos relógios e RptSeq, cobertura WDO; não repetir auditorias já realizadas. Sem treinamento ou promoção de modelos.

## Checkpoint — boletins diários reais WIN/WDO
Importador scripts/import_b3_daily_reports.py commit 3ca0c8d0d367b0d7e8da35dc2986fc189a950a8d; CI 46747424947 success (não comprova teste específico). Usuário renomeou 31 ZIPs no Drive; 22 não vazios baixados. Inspeção local independente com ElementTree iterparse dos membros SPRD: 750 chaves data/contrato, 485 WDO, 265 WIN, 22 datas (21 pregões outubro 2026 e 30 novembro), zero conflitos entre versões nos atributos. Arquivo 17 também contém IN261201.zip e PR261130.zip ainda não analisados. Não confundir 750 linhas com 750 sessões independentes; 22 dias insuficientes para validar ML diário robusto. Sem treino, promoção ou ordens. Próximo testar importador publicado nos arquivos reais, avaliar conteúdo PR/IN e ampliar histórico diário.

## Checkpoint — primeiro ajuste experimental diário local
Execução local Python sobre 22 ZIPs reais Drive, somente membros SPRD, XML iterparse; 186 linhas contrato/data com OHLC positivo coerente e negócios positivos. Seleção contrato de maior número de negócios na data anterior, mesmo contrato na data alvo, intervalo máximo 4 dias; exclui alvos flat (limitação de seleção retrospectiva). Feature retorno intradiário anterior, alvo direção abertura-fechamento seguinte. Centroides por classe ajustados a cada janela com mínimo 8 amostras e data alvo do treino estritamente anterior à data da feature; baseline maioria histórica. WIN 20 amostras, 11 previsões 5 acertos, baseline 5; WDO 20 amostras, 11 previsões 6 acertos, baseline 3. Datas alvo 16–30 outubro 2026. Não comprova rentabilidade, publicação temporal ou generalização; duplicatas sobrescritas no script exploratório, sem verificação adicional de conflitos. Sem custos, sem modelo persistido, sem promoção ou ordens. Próximo versionar experimento reproduzível incluindo alvos flat e verificar publicação e duplicatas. daily_context c62ae5e, testes e3783df, CI 46751415077 success.

## Checkpoint — reprodução diária e fonte externa WDO
20b18f0 ignora ZIPs internos não SPRD e rejeita importação vazia; 955905e adiciona scripts/daily_walk_forward.py com alvos flat, seleção por negócios anteriores, baseline e centroides; c93e160 adiciona testes de cronologia e conflitos. 336e507 cria workflow external-wdo-audit.yml para clonar arturfc/channel-breakout-analysis, ler WDO_dados.parquet e registrar SHA256, schema, nulos e contagem. CI 46757310144 (Ingestion regression tests #955) success; não confirma execução do workflow externo, que não aparece na consulta de runs filtrada por PR. Licença dos dados ainda não verificada. Nenhum novo treinamento confirmado. Próximo obter run externo pela aba Actions, inspecionar schema e licença e preparar benchmark cronológico intradiário; não repetir consultas idênticas nem promover modelos.

## Checkpoint — WDO externo efetivamente lido
Execução External WDO data audit #1, 18s, sucesso, log fornecido pelo usuário 2026-12-01T22:13:00Z. Fonte arturfc/channel-breakout-analysis commit fbee55622c7b5889c1fb90cf1d4b5facbd1e5937, SHA256 e3c7ac3ad0eebf909582a35828a7d78e1eec8bed83026a1dbdd042c5ff102315, 99999 linhas, oito colunas time string, open/high/low/close double, tick_volume/spread/real_volume int64, todas zero nulos. license_verified=false, training_approved=false, live_approved=false. Não repetir download básico; próximo validar timestamps, duplicatas, OHLC, volumes e continuidade, licença específica; fixar SHA da fonte e preparar benchmark intradiário com split por sessão e custos. Não equivale a tick a tick nem treinamento. Run ID numérico ainda não fornecido.

## Checkpoint — motor WDO
 a7416fa implementa benchmark cronológico; dedb32f cria workflow manual; bb78108 integra ao workflow externo existente, auditoria #2 sucesso 14s conforme screenshot; dbe6171 adiciona teste sintético automático e validação técnica. CI regressão 46760068995 sucesso, execução externa ainda não confirmada. README da fonte declara MT5 WDO@N M1 e MIT para projeto, direitos específicos dos dados não explícitos. Benchmark agora inclui acurácia balanceada, matriz de confusão, sensibilidade a custos e datas dos splits. Não houve treinamento histórico confirmado, main e modelos existentes preservados. Próximo verificar execução externa e direitos específicos.

## Checkpoint — abstencao WDO
175cf40 calibra limiar por lucro liquido na validacao, congela para teste, inclui opcao flat e sensibilidade a custos. Workflow externo atualizado para disparar em mudancas do benchmark e verificar limiares em dados sinteticos. Resultados ainda pendentes; direitos especificos dos dados externos nao confirmados. Sem promocao ou ordens reais.

## Checkpoint — autorização WDO
Usuário confirmou direitos de pesquisa e autorizou uso da base externa em 2026-12-01. 41f114e adicionou teste sintético de isolamento do holdout; 2ef3589 habilitou benchmark histórico em push na branch de desenvolvimento, mantendo hash e validação técnica obrigatórios. CI regressão 46777502452 (#979), job 143106743711, sucesso. Consulta filtrada não retornou workflow externo; resultado histórico não confirmado. Não promover modelos nem repetir treinamento sem verificar benchmark.json.
