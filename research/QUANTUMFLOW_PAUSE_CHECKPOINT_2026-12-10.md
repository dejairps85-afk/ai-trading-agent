# QuantumFlow AI — checkpoint de pausa, 10/12/2026

## Decisão do usuário
Pausar a evolução nesta etapa até obter acesso autorizado à ProfitDLL. Retomar deste checkpoint, sem reconstruir o projeto. Objetivo WIN/WDO: estudar muito, operar pouco, identificar vantagens estatísticas consistentes. Aprender com todos os movimentos, inclusive sem operar; não confundir agressão com direção futura, nem possível absorção com prova de reposição de ordens. Stop experimental por fluxo contrário e falta de progresso, reversão somente após nova confirmação. Não habilitar ordens reais, não alterar main, não promover modelos sem validação independente. Custos ida e volta por contrato: WIN R$1, WDO R$2,40. 

## Estado verificado
Branch feature/win-wdo-trustworthy-ingestion. Último checkpoint de código 5e04413098d8884d7290d7c351639543361815f5. CI 48558435307, 48558427344 e segurança 48558427462 concluídos com sucesso. CI 48558199895: 792 testes, 791 aprovados, 1 ignorado, nenhuma falha. Demonstração integrada 48558427443: 49 negócios sintéticos, 12 janelas, 8 altas/4 baixas, armazenamento SQLite e leitura após reinicialização aprovados, duplicação bloqueada. Nenhuma evidência financeira a partir de dados sintéticos.

## Pesquisa quantitativa e resultados negativos preservados
- 1.346.033 observações símbolo-pacote em segmentos de replay (não negócios independentes, nem pregões completos). Holdout WINJ25: 776312 linhas, 96,4999 s, 18 intervalos reconciliados; desenvolvimento e holdout da mesma captura, data original incerta. Ver research/SBE_SCALP_HOLDOUT_CHECKPOINT.md.
- Holdout 48546183275: todos os 13 candidatos anteriormente positivos passaram a negativos. Inversão de sinais 48548809392: melhorou 64 de 96 comparações, zero configurações positivas. Stop por fluxo e reversão 48549452867: zero configurações positivas; máximos 36/66/85 operações por configuração em amostra curta, não frequência diária observada. Diagnóstico pareado 48549761553: 12 configurações, ambas direções negativas em todas. Absorção 48550049495: um resultado invertido +R$1 antes do slippage adicional, insuficiente e não independente.
- Resposta do mercado 48550618378: seis combinações de janelas, 140 grupos de padrões incluindo grupos incondicionais; auditoria seletiva 48551497471: 140/140 em observação, nenhuma direção elegível. 
- Filtros iniciais de pesquisa: >=100 ocorrências, >=10 pregões independentes com ocorrências, limite inferior de confiança da taxa de acerto líquido sob estresse >=55%, expectativa média sob estresse >=R$1. Limite conservador balanceado por sessão (Hoeffding + Bonferroni) pode exigir muito mais dias. Esses limiares não são otimizados nem garantia de lucro.
- Nenhum novo pregão independente confirmado, nenhum modelo comprovadamente lucrativo, treinamento e negociação real não autorizados.

## Implementações a reutilizar
- futures_lab/sbe_scalp_flow_exit.py, sbe_paired_direction.py, sbe_absorption_time.py, sbe_market_response.py: estudos causais experimentais, não sinais validados.
- futures_lab/selective_pattern_gate.py, session_pattern_evidence.py, frozen_pattern_review.py: seleção, evidência por sessão, congelamento cronológico. frozen_pattern_review restrito a WIN; não aplicar custos WIN ao WDO.
- futures_lab/trade_tick_csv_audit.py, nelogica_tick_export.py, trade_response_windows.py: auditoria de negócios e frequências de movimento; negócios não equivalem a book, não inferir agressor de candles ou agente. Sem PnL executável no estudo de negócios.
- scripts/audit_nelogica_ticks.py, examples/nelogica_tick_mapping.example.json, docs/QUANTUMFLOW_INDEPENDENT_SESSION_INTAKE.md: ingestão local; mapeamento ilustrativo, confirmar cabeçalhos/códigos reais.
- futures_lab/profit_feed_buffer.py, session_observer.py: fila e observador por contrato/dia, invalidar em overflow/desconexão/duplicidade/retrocesso.
- futures_lab/observer_archive.py, observer_replay_archive.py, scripts/quantumflow_observer.py: memória SQLite local de relatórios descritivos, integridade SHA256 e deduplicação de relatórios, replay JSONL e inspeção. Não confundir relatório arquivado com modelo treinado. Não há arquivo SQLite de produção alimentado por mercado real; demo sintética no Actions.
- docs/profitdll_market_data.md: plano de integração, não conector implementado.

## Retomada concreta
1. Ler este checkpoint e PROJECT_MEMORY.md, conferir HEAD e CI. Preservar branch e histórico.
2. Confirmar acesso à DLL oficial/versão, licença de market data, ambiente Windows compatível, documentação de callbacks e permissões de uso. Não solicitar credenciais no chat nem publicar DLL/segredos.
3. Implementar adaptador exclusivamente de market data, sem bindings de roteamento/ordens, usando especificação oficial verificada. Testar callbacks sintéticos antes de conexão real. Integrar fila e Observer, normalizar preço em ticks conforme instrumento, horário e trade ID; preservar identificação e proveniência.
4. Executar observação real, sem ordens, verificar continuidade, guardar relatórios locais e evidência de origem. Book/snapshots e trades separados, não inventar profundidade. Confirmar novos pregões independentes antes de usar em validação congelada.
5. Continuar inteligência contextual e painel de probabilidades/qualidade; somente simulação seletiva após aprovação de evidência. Nunca alegar lucro, treinamento ou execução sem logs reais.

Estado: PAUSADO A PEDIDO DO USUÁRIO, aguardando acesso autorizado à ProfitDLL. Nenhum processo de observação real está rodando.
