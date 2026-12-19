# Produção de Petróleo e Gás Offshore no Brasil – Painel em Power BI

Painel de análise da produção de petróleo e gás no mar brasileiro, de 2019 a 2026, construído com **dados abertos da ANP** (Agência Nacional do Petróleo, Gás Natural e Biocombustíveis). O projeto cobre o caminho completo: download automático e rastreável dos dados em Python, tratamento num modelo estrela em Parquet e um relatório em Power BI com análises descritivas e diagnósticas.

> Projeto pessoal de portfólio. Usa apenas dados públicos da ANP. Nenhum dado de empresa empregadora foi utilizado.

### ▶ [Abrir o painel interativo](https://app.powerbi.com/view?r=eyJrIjoiMWY1NjhjYzItNzExMC00MmZmLWJkYTUtYmU3MzM4Mzc4NjJiIiwidCI6ImE3ZjljMWRiLTYzMTAtNDcxMy05YzVkLWUwYmRkMDU1MzViYSJ9)

Não precisa de conta nem de licença. Clique na imagem para abrir.

[![Página Visão geral do painel. Clique para abrir o painel interativo](docs/img/pagina-1-visao-geral.png)](https://app.powerbi.com/view?r=eyJrIjoiMWY1NjhjYzItNzExMC00MmZmLWJkYTUtYmU3MzM4Mzc4NjJiIiwidCI6ImE3ZjljMWRiLTYzMTAtNDcxMy05YzVkLWUwYmRkMDU1MzViYSJ9)

O painel também pode ser visto incorporado numa página: [lpaes93.github.io/anp-producao-offshore](https://lpaes93.github.io/anp-producao-offshore/)

## Perguntas que o painel responde

**Descritivas**
- Quanto o Brasil produziu de óleo e gás no mar, mês a mês?
- Quais bacias, campos e instalações mais produzem, e qual a participação de cada um?
- Quanto a produção está concentrada? (curva de Pareto dos poços)
- Quantos poços produzem e quantos injetam por mês?

**Diagnósticas**
- Por que a produção subiu ou caiu de um mês para o outro?
- Quais campos estão produzindo mais água? (BSW por campo ao longo do tempo)
- Onde a razão gás-óleo (RGO) é mais alta?
- A injeção de água e gás acompanha a produção?
- Quais poços pararam ou tiveram queda forte?

## Arquitetura

```
Site da ANP ──► src/download.py ──► data/raw/ (CSVs + manifesto)
                                         │
                                         ▼
                 src/transform.py ──► data/processed/ (Parquet + log)
                                         │
                                         ▼
                 Power BI (.pbip) ──► modelo estrela + relatório
```

1. **Download** (`src/download.py`): lê a página de dados abertos da ANP, baixa a produção no mar de 2019 em diante e as tabelas auxiliares, e registra cada arquivo em `data/raw/manifesto_download.csv` (URL, data, tamanho e hash SHA-256).
2. **Transformação** (`src/transform.py`): trata as diferenças de formato entre os anos (separador, codificação, números no formato brasileiro, linhas inteiras entre aspas em 2019 a 2021, nomes com grafias diferentes), separa produção e injeção e grava o modelo em Parquet. Cada execução grava `data/processed/log_transformacao.json` com os arquivos lidos, as tabelas geradas e os totais de conferência.
   Os cadastros auxiliares (empresas, plataformas em operação e previsão de produção) são lidos por `src/cadastros.py` e ligados à produção por de-paras versionados em `config/`.
3. **Power BI**: o relatório é salvo como Projeto do Power BI (.pbip), com o modelo e as medidas em arquivos de texto versionáveis.

## Modelo de dados

![Modelo de dados](docs/img/modelo-de-dados.png)

| Tabela | Tipo | Granularidade / conteúdo |
| --- | --- | --- |
| fProducao | Fato | Poço × campo × instalação × mês: óleo, condensado, gás associado e não associado, água |
| fInjecao | Fato | Poço × campo × instalação × mês: injeção de gás, água, CO₂, nitrogênio |
| dPoco | Dimensão | Poço, bacia, estado |
| dCampo | Dimensão | Campo, nome atual do campo, bacia, campo agrupado, tipo de área, situação e operador |
| dInstalacao | Dimensão | Instalação, tipo, operador, lâmina d'água, coordenadas e capacidade (lista oficial de plataformas da ANP) |
| dEmpresa | Dimensão | Empresas concessionárias, com nome curto e grupo |
| fParticipacao | Fato | Campo × empresa: participação no contrato e indicação do operador |
| dCampoPadrao | Dimensão (ponte) | Um campo por linha; liga empresas à produção |
| fPrevisao | Fato | Bacia × ano: previsão de produção publicada pela ANP (2025 a 2029) |
| dBacia | Dimensão | Bacias da produção e da previsão |
| dCalendario | Dimensão | Uma linha por dia até o último ano da previsão: ano, mês, trimestre, se o mês tem produção |

**Detalhe importante dos dados:** um mesmo poço pode aparecer em várias linhas no mesmo mês, uma por campo. Isso acontece em reservatórios compartilhados, em que a produção do poço é rateada entre campos (por exemplo, TUPI, SUL DE TUPI e AnC_TUPI, onde "AnC" significa área não contratada). Por isso a contagem de poços usa `DISTINCTCOUNT`, e a dimensão `dCampo` traz a coluna `CampoAgrupado` para somar o campo inteiro.

## Indicadores

| Indicador | Definição |
| --- | --- |
| BSW | Água ÷ (água + óleo): percentual de água no líquido produzido |
| RGO | Gás associado (m³) ÷ óleo (m³) |
| Óleo por dia | Volume ÷ dias dos meses com produção no período |
| Óleo em barris | m³ × 6,2898 |

As 34 medidas DAX, com pasta, formato e descrição, estão em `powerbi/medidas.tmdl`.

## Validação

Os totais gerados pelo Python foram conferidos no Power BI:

| Ano | Óleo (m³) |
| --- | --- |
| 2026 (jan a out) | 207.053.804 |
| 2025 | 213.454.514 |
| 2024 | 190.276.223 |
| 2023 | 192.658.955 |
| 2022 | 170.522.462 |
| 2021 | 163.376.975 |
| 2020 | 165.278.635 |
| 2019 | 155.357.559 |

Total de 01/2019 a 10/2026: 1.457.979.128 m³ de óleo, com BSW médio de 34,6%.

## Estrutura do repositório

```
anp-producao-offshore/
├── src/
│   ├── download.py                 # baixa os dados e grava o manifesto
│   ├── transform.py                # gera o modelo estrela em Parquet e o log
│   └── cadastros.py                # lê empresas, plataformas e previsão da ANP
├── config/                         # de-paras manuais versionados, com motivo e fonte
│   ├── depara_campos.csv           # nomes antigos de campo -> nome atual
│   ├── depara_instalacoes.csv      # nomes de instalação -> lista oficial
│   └── empresas.csv                # CNPJ -> nome curto e grupo
├── powerbi/
│   ├── consultas.pq                # consultas Power Query que leem os Parquet
│   ├── medidas.tmdl                # medidas DAX (aplicar pela exibição TMDL)
│   ├── tema-anp-offshore.json      # tema do relatório
│   ├── fundos/                     # planos de fundo 1920 × 1080 (PowerPoint e PNG)
│   ├── Painel de Produção Offshore no Brasil.pbip              # abra este arquivo no Power BI
│   ├── Painel de Produção Offshore no Brasil.Report/           # páginas e visuais (PBIR)
│   └── Painel de Produção Offshore no Brasil.SemanticModel/    # modelo, relacionamentos e medidas (TMDL)
├── docs/img/                       # imagens do README
├── data/                           # gerada pelos scripts (não versionada)
├── requirements.txt
└── README.md
```

## Como rodar

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows (no Linux/Mac: source .venv/bin/activate)
pip install -r requirements.txt

python src/download.py            # baixa os dados da ANP
python src/transform.py           # gera data/processed/*.parquet e mostra os totais de conferência
```

Depois, abra `powerbi/Painel de Produção Offshore no Brasil.pbip` no Power BI Desktop e ajuste o parâmetro `PastaDados` (Transformar dados > Gerenciar parâmetros) para o caminho da pasta `data\processed\` no seu computador.

## Próximos passos

- Páginas de campos e instalações, variação mensal, reservatório e alertas de poços.
- Páginas de empresas e de previsto x realizado (os dados já estão no modelo desde a versão 1.6).
- Atualização mensal automática com Apache Airflow em Docker.
- Atualização automática do painel publicado (hoje, a versão na web é republicada manualmente a partir do Power BI Desktop).

## Fonte

[ANP – Dados abertos: Fase de Desenvolvimento e Produção](https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/fase-de-desenvolvimento-e-producao)

## Autor

Lucas Paes – Analista de Dados e BI | Power BI (PL-300) | SQL · Python · Fabric
