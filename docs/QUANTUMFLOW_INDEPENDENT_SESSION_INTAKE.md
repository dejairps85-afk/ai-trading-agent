# QuantumFlow — entrada local de novos pregões

A aquisição de dados independentes é o bloqueio científico atual. Não usar a captura B3 de demonstração nem os antigos dados FAST em quarentena como novos pregões. Não enviar dados licenciados brutos ao GitHub.

## Arquivos necessários

- Negócios tick a tick, com contrato explícito, data, hora, número do negócio, preço, quantidade e código do agressor documentado. Preservar arquivo original.
- Para estudar SuperDOM, obter também atualizações e snapshots de profundidade, com sequência, identificação do instrumento e evidência de continuidade. Um CSV de negócios não comprova absorção ou reconstrução do book.
- Solicitar inicialmente um conjunto de pregões distintos de WIN e WDO, com datas e contratos documentados. Dez pregões é o mínimo experimental do filtro, não garantia de suficiência; a confiança conservadora pode exigir muito mais.
- Não selecionar dias por resultado ou volatilidade depois de olhar o desempenho. Reservar cronologicamente descoberta e validação.

## Auditoria local

O arquivo examples/nelogica_tick_mapping.example.json é **ilustrativo**, não um cabeçalho confirmado da Nelogica. Copiar o exemplo e ajustar ao arquivo real, incluindo códigos do agressor, formatos de data/hora, contrato e tamanho do tick. Não presumir que códigos C/V/N sejam oficiais.

Na raiz do repositório:

```sh
python -m scripts.audit_nelogica_ticks /caminho/negocios.csv /caminho/mapping.json /caminho/relatorio.json
```

Saída 0 significa estrutura válida; saída 2 significa reprovação. O relatório JSON contém hash do original, quantidades e contagens por lado, grandes negócios e erros de estrutura. Ele não verifica por si só origem, licença, completude ou independência. Nenhum arquivo bruto é enviado; o relatório não sobrescreve arquivos existentes. A liberação de negociação e de treinamento permanece falsa.

A análise quantitativa de negócios e a análise de profundidade devem permanecer separadas. O motor seletivo continua em observação até que as evidências independentes sejam aceitas.
