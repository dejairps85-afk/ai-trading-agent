# QuantumFlow × MT5: instalação do pacote Clear Demo

Instalação feita no Azure QuantumFlow-01, na noite de 14/12/2026 em Rondônia (15/12 UTC).

- Origem: opção **DEMO** do [site da Clear](https://corretora.clear.com.br/plataformas/metatrader/), instalador [clearinvestimentos5setup.exe](https://download.mql5.com/cdn/web/17456/mt5/clearinvestimentos5setup.exe). 7.164.496 bytes. SHA-256 `d42d7ed4413e04004d688fb370f8768a0267bbfb800650eff729bc6f8afc996b`, idêntico ao hash do arquivo enviado por Dejair. Authenticode: `Valid`, MetaQuotes Ltd.
- Terminal instalado em `C:\QuantumFlow\mt5-clear-demo\terminal\terminal64.exe`. Build **6411** (5.0.0.6411). Authenticode: `Valid`, MetaQuotes Ltd. SHA-256 `65d58a355635dfa38779b0f6fab9ec7e522007b47bddeb1df30a45b0c331c6c8`. O instalador saiu com código 1; a presença, a versão e a assinatura do executável no diretório separado foram verificadas diretamente.
- O binário principal tem o mesmo hash que o instalado pelo pacote genérico. Isso não demonstra que a lista de servidores ou a configuração dos pacotes é igual, nem resolve por si só a recusa de autenticação registrada no [teste anterior](QUANTUMFLOW_MT5_CLEAR_DEMO_RETEST_2026-12-14.md).
- MT5 anterior preservado como reserva; seu executável manteve o hash. O checkout original permaneceu em `cd9ab64b7f31165386a8b6b60f92a825729c4a1b`; não houve alteração no motor, na `main` ou no Profit. Não foram enviadas ordens.
- Pendente: abrir o novo terminal em sessão interativa, autenticar exclusivamente na Clear Demo e verificar o modo demo pela biblioteca Python antes de inventariar WIN/WDO/IND/DOL e medir o feed. Não houve tentativa de login nem coleta pelo novo terminal nesta etapa.
