# CLI amostra real MT5 → QF016 (shadow, sem ordens)

Uso não-fixture exige três pins externos independentes: manifesto/modelo, calendário e evidência de agressor. Pins não devem ser recalculados do próprio arquivo como prova de identidade; obtenha-os do inventário/auditoria independente.

```bash
cd scripts
python3 qf_mt5_offline_runner.py \
  --mini-csv /caminho/WIN_ticks.csv --full-csv /caminho/IND_ticks.csv \
  --manifest /caminho/model_manifest.json --evidence /caminho/aggressor_evidence.json \
  --asset WIN --session AAAA-MM-DD --contract-mini WINZ26 --contract-full INDZ26 \
  --expected-model-sha256 <pin> --expected-calendar-sha256 <pin> \
  --expected-evidence-sha256 <pin> --output resultado.json
```

CSV: cabeçalho único com `time,time_msc,bid,ask,last,volume,volume_real,flags`, ordem original, uma sessão. Manifesto: formato `qf016b-frozen-model-v3`, perfil não-fixture. Evidência: produzida por auditoria independente e vinculada a ativo/contratos/sessão/janela e hashes dos lotes mini/full. Sem artefato treinado real ou evidência válida, não executar como integração real; registrar bloqueio. Saída agregada sem ticks/vetores, decisões/abstenções, gates e latências por etapa. Nenhuma ordem é enviada.
