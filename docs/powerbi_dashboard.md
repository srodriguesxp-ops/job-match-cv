# Dashboard Power BI (projeto Curriculo)

## Fontes de dados (geradas automaticamente pelo agente)
Ao executar `python -m src.main`, o projeto gera em `output/`:
- `relatorio.csv` — base detalhada (1 linha por vaga)
- `resumo_efetividade.csv` — histórico de execuções (1 linha por execução, append)
- `relatorio.md` — relatório legível

## Como conectar no Power BI Desktop
1. **Obter Dados > Texto/CSV** (ou **Pasta** se quiser consolidar histórico).
2. Selecione `output/relatorio.csv`.
3. Em origem/locale, use **UTF-8** e delimitador **;** (ponto e vírgula).
4. Marque `nota` e `nota_minima` como número decimal; `match_minimo` como inteiro.
5. (Opcional) Conecte também `output/resumo_efetividade.csv` para a visão de tendência por execução.

## Medidas DAX sugeridas (tabela `relatorio`)
Crie uma medida para o parâmetro de corte (ou use a coluna `nota_minima`):
- `Nota Minima = SELECTEDVALUE(relatorio[nota_minima], 7)`

Medidas:
- `Vagas = COUNTROWS(relatorio)`
- `Vagas Avaliadas = CALCULATE(COUNTROWS(relatorio), NOT ISBLANK(relatorio[nota]))`
- `Vagas Match = CALCULATE([Vagas Avaliadas], relatorio[nota] >= [Nota Minima])`
- `Efetividade Match (%) = DIVIDE([Vagas Match], [Vagas Avaliadas], 0) * 100`
- `Vagas Adaptadas = CALCULATE(COUNTROWS(relatorio), LEFT(relatorio[status], 8) = "adaptada")`
- `Taxa Adaptacao (%) = DIVIDE([Vagas Adaptadas], [Vagas Match], 0) * 100`
- `Vagas com Erro = CALCULATE(COUNTROWS(relatorio), LEFT(relatorio[status], 4) = "erro")`
- `Taxa Erro (%) = DIVIDE([Vagas com Erro], [Vagas], 0) * 100`

## Visuais recomendados
- **Cartões**: Efetividade Match (%), Vagas Avaliadas, Vagas Match, Vagas Adaptadas.
- **Indicador (Gauge)**: Efetividade Match (%) com meta (ex.: 30%).
- **Barras**: Vagas por `status`.
- **Barras/colunas**: Vagas por `fonte`.
- **Tabela**: empresa, titulo, nota, status, url (ordenada por nota desc).
- **Linha (tendência)**: usando `resumo_efetividade.csv` por `data_execucao` com `efetividade_match_pct`.

## Observação sobre "Match de X"
`X` é a `nota_minima` (configurada no `config.yaml` / `--nota-minima`). A coluna `match_minimo` no CSV já vem como 1/0 (nota >= nota_minima), pronta para uso no Excel/Power BI.
