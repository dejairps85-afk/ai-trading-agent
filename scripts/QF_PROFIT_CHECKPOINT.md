# Checkpoint imutável ProfitChart — QuantumFlow (Chat 7738729120)

Registro de congelamento. **Nada aqui altera `main`, pesos, gates ou
resultados históricos.** Profit é referência histórica opcional; a
trilha MT5 vive em branch separada. Sem fit executado nesta entrega,
sem ordem real, sem promoção.

## Código Profit original (consolidação verificada)
- Commit `ae82409e4d4a17f70b5bd64051b52c70fa757e6a` (branch
  `research/qf-paper-gate`), módulos originais inalterados:
  - `scripts/profit_rf_confidence.py` blob `05b11179849bfbc58647f47ab35745acdb915dc9` (QF008)
  - `scripts/profit_rf_pilot.py` blob `ce45ff4024771919d525f15ccb06ac04a2690093` (QF005)
  - `scripts/profit_rf_multiday.py` blob `afd8721d35e6812520ec31f41419d406e1f4a350` (QF007)
  - Proveniência: `scripts/PROVENANCE_profit_rf.md`
- QF005/QF007/QF008 **não persistiram pesos** (provado por código,
  comentário 7734673996): RF local descartado, só métricas.
  `cut_selected=None`, nenhum corte aprovado (cortes ≥0,65: zero
  aceitos), `promotion_approved=false`, `order_permission=false`.
- Entrypoint de reprodução QF008 (sem fit executado):
  commit `85f7e692ae9cd2e57a343ba72acf19d20db8894c`,
  `scripts/qf008_reproduction_entrypoint.py`; `--reproduce` sem
  `--authorize-real-fit` bloqueia (exit 2).

## Dados Profit originais recuperados (VM, não publicados)
- Manifesto `pesquisa-offline/qf007-20261212-015357/manifest.json`
  SHA-256 `abc548ffc10d7e246784acf777ee24477cb52f42c6f7eed82c012a4f77ef6f46`
- 75/75 CSVs presentes e idênticos ao manifesto
  (7.767.495.993 bytes; 44/44 DOL/WDO em 22 datas), comentário 7735443595.
- Referência diária QF008 `result.json` (135.171 bytes)
  SHA-256 `ce0948f497d2bd35bc739e563dbd1eaee5d22c1290fcbfdb1f32ed2e9e94129d`
- Sem dados brutos no GitHub; backup privado autorizado pendente.

## Artefatos/modelos WIN congelados (Actions, preservados localmente)
Todos `selected=flat`, sem limiar elegível, sem aprovação econômica/live;
não são pesos QF016B nem WDO; não converter nem inventar features.
- `frozen-win-candidate` ZIP SHA-256 `6a2d968caf96f82ce2292ebdbce53c0c4174ed8177335e238556d733ed6d570f`
- `win-v2-frozen` ZIP SHA-256 `4b302d648085f9c9b20dcb32dd6a96a0034241de82f7c640613a33ff9fdc61c7`
- `win-v3-frozen` ZIP SHA-256 `8fb95bf56eafd7bc9760d7057ad0d6427e4dadede58611228f448a3b8bf62834`
- Inferência original reproduzida byte a byte (comentário 7722843007);
  gates filtrados flat (0 sinais).

## Trilha MT5 (separada, diagnóstica)
- Shadow link revisão congelada `654d520d6b302ee74cd69a06dbf3d0cd71862dc3`
- Parser diagnóstico flags commit `a22e30fd7bbf77f9422701a4dbabd8c9d8222311`
- Comparador MT5×Profit v2 commit `9a812cd46444a5e4d0c6a01b3e2e6a009595e848`
- Sonda MQL5 nativa (Chat) commit `9d990d433f03b1e4cfb758f900f74f1036b5172a`
- Evidência histórica 09/10/11-12 (Galego 7738298270): 537/1.629
  exatos vs Profit; fontes não intercambiáveis; 0x400 sem semântica
  validada; zero elegíveis para inferência.

## Regras do congelamento
1. Não alterar `main`, pesos, gates, `selected=flat`, `cut_selected=None`.
2. Fit histórico QF008 e treino MT5 experimental só com autorização
   específica confirmada do titular registrada; nesta entrega, nenhum.
3. Nenhuma ordem real; shadow/Demo somente com critérios aprovados.
