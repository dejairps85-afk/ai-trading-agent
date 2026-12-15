# Provenance — módulos originais profit_rf_* (sem alterações)

Copiados byte a byte da branch `research/qf-core-recovery` (base a24e9261)
para a branch `research/qf-paper-gate`, para o runner ser reproduzível em
SHA único. Nenhuma linha alterada; blobs git conferidos após a cópia.

| arquivo | linhas | blob git | sha256 |
|---|---|---|---|
| scripts/profit_rf_confidence.py | 133 | 05b11179849bfbc58647f47ab35745acdb915dc9 | e77e7b0deea1139649b01765abebe0deb3389929dad1cd1c8427dea08ba6a9fd |
| scripts/profit_rf_pilot.py | 130 | ce45ff4024771919d525f15ccb06ac04a2690093 | 93d4082b729fe7a4fcd37e4622cb8b12361eb5cdb33fddcb94ab0ce192eb7e30 |
| scripts/profit_rf_multiday.py | 74 | afd8721d35e6812520ec31f41419d406e1f4a350 | e1795e667be182b53e4c766443a69c98ef3dd28720a64d22c68350fe6180f9ac |

Comando reproduzível (fixture rotulada, sem ordens):
`cd scripts && python3 qf_mt5_offline_runner.py`
