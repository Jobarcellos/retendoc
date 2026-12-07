# Pipeline de dados do RegDoc (em construção)

Scripts que montam, a partir de dados públicos, o painel **município × ano** usado no
artigo científico da tese (efeito da regra dos 70% do Novo Fundeb sobre o vínculo, a
estabilidade docente e a aprendizagem). Nada nesta pasta é lido pelo aplicativo: o deploy
do Streamlit continua usando apenas os arquivos da raiz e de `pages/` e `utils/`.

## Etapas

| Script | O que faz | Fonte | Saída |
| --- | --- | --- | --- |
| `p01_baixar_sinopses.py` | Baixa e extrai as Sinopses Estatísticas da Educação Básica, 2007–2025 | Inep | `brutos/sinopses/sinopse_<ano>/` |
| `p02_sinopse_vinculo.py` | Docentes da rede municipal por vínculo (efetivo, temporário, terceirizado, CLT), 2011–2025 | Sinopses | `saida/vinculo_rede_municipal.parquet` e log |
| `p04_siope_indicadores.py` | Indicadores do SIOPE (remuneração com o Fundeb, 2008–2025) e dose da regra dos 70% | FNDE, Plataforma Antonieta de Barros (Indicadores_SIOPE_ate_2025.txt.gz) | `saida/siope_indicadores_municipio.parquet` e `saida/dose_regra_70.parquet` |
| `p03_ird_rede_municipal.py` | IRD médio só das escolas municipais, por município e ano | `escola_consolidado.parquet` | `saida/ird_rede_municipal.parquet` |

Próximas etapas previstas: Saeb por município, forma de acesso do diretor (Censo 2019,
base Gestor), eleições municipais (TSE) e receitas (STN).

## Como rodar

No computador ou no Google Colab (o ambiente precisa acessar `download.inep.gov.br`):

```
pip install pandas pyarrow openpyxl xlrd
python pipeline/p01_baixar_sinopses.py --pasta brutos/sinopses --anos 2007-2025
python pipeline/p02_sinopse_vinculo.py --pasta brutos/sinopses --saida saida
python pipeline/p03_ird_rede_municipal.py --repo . --saida saida
```

As pastas `brutos/` e `saida/` estão no `.gitignore`: os dados brutos não entram no
repositório. A base final do artigo será publicada à parte, congelada, com DOI próprio.

## Cuidados de interpretação

- **Cobertura.** A tabela de docentes por vínculo só aparece nas Sinopses a partir de 2011
  (as edições de 2007 e 2010 foram conferidas e não a têm). A categoria CLT surge em 2012;
  por isso o `p02` traz também `PCT_TEMPORARIO_SEM_CLT`, comparável em toda a série.
- **Certificado do Inep.** O servidor `download.inep.gov.br` não envia o certificado
  intermediário da cadeia. Em vez de desligar a verificação, passe-o ao `p01` com
  `--ca-extra` (endereço na ajuda do script).
- **Conferência externa.** A soma de temporários das redes municipais em 2024 (471.366)
  coincide com o valor divulgado pelo IBRE/FGV.

- **Vínculos, não pessoas.** A Sinopse conta o docente uma vez em cada vínculo e
  dependência; `PCT_TEMPORARIO` é a proporção de vínculos temporários na rede municipal.
- **Leiaute variável.** O `p02` localiza a tabela pelo título e pelos cabeçalhos, não por
  número de tabela. Cada ano fica registrado no log, com o arquivo, a aba e as colunas
  usadas. Se um ano não for reconhecido, `--inspecionar <ano>` mostra as abas candidatas
  e `--aba <ano>="nome da aba"` força a escolha. Se as planilhas mais antigas trouxerem o
  município só pelo nome, sem o código IBGE, o ano aparece no log como não encontrado e
  precisará de uma tabela de correspondência.
- **IRD da rede municipal.** O `p03` difere do IRD municipal do aplicativo, que é a média
  de todas as redes. A coluna `IRD_TODAS` reproduz o valor do aplicativo, para conferência.
