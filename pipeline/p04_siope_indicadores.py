"""
RegDoc · pipeline de dados · p04 — indicadores do SIOPE por município e ano (FNDE).

Lê o arquivo de dados abertos "Indicadores - SIOPE" (Indicadores_SIOPE_ate_2025.txt.gz),
publicado pelo FNDE na Plataforma Antonieta de Barros, e monta um painel município × ano
com os indicadores usados no artigo científico:

  COD_INDI 67 (exibição 1.2) -> IND_REMUNERACAO
      até 2020: % do Fundeb aplicado na remuneração do MAGISTÉRIO (mínimo de 60%);
      desde 2021: % do Fundeb aplicado na remuneração dos PROFISSIONAIS DA EDUCAÇÃO (mínimo de 70%).
  COD_INDI 42 (3.5)  -> IND_FUNDEB_PROF_MDE   (% das despesas com Fundeb com professores sobre a MDE)
  COD_INDI 43 (3.6)  -> IND_FUNDEB_NDOC_MDE   (% das despesas com Fundeb com não docentes sobre a MDE)
  COD_INDI 27 (1.4)  -> IND_FUNDEB_NAO_APLIC  (% das receitas do Fundeb não aplicadas no exercício)

Valor anual: de 2008 a 2016 o SIOPE municipal era anual (período 1); a partir de 2017 é
bimestral e acumulado, e o 6º bimestre fecha o ano. O script usa o 6º bimestre quando existe
e, nos demais casos, o maior período informado (coluna PERIODO_USADO).

O código de município do SIOPE tem 6 dígitos (IBGE sem o dígito verificador); o script o
converte para o código de 7 dígitos usando a lista de municípios do RegDoc.

Saídas em <SAIDA>/:
  siope_indicadores_municipio.parquet  (painel anual)
  dose_regra_70.parquet                (S = média de IND_REMUNERACAO em 2018–2020 e
                                        DOSE = max(0, 70 − S), conceito antigo, magistério)

Uso:
  python pipeline/p04_siope_indicadores.py --arquivo brutos/siope/Indicadores_SIOPE_ate_2025.txt.gz \\
         --repo . --saida saida
"""
import argparse
import gzip
import os

import pandas as pd

INDICADORES = {"67": "IND_REMUNERACAO", "42": "IND_FUNDEB_PROF_MDE",
               "43": "IND_FUNDEB_NDOC_MDE", "27": "IND_FUNDEB_NAO_APLIC"}


def ler(arquivo):
    """Linhas municipais dos indicadores de interesse, sem carregar o arquivo inteiro."""
    regs = []
    with gzip.open(arquivo, "rt", encoding="utf-8", errors="replace") as f:
        cab = next(f).rstrip("\n").split(";")
        ix = {c: i for i, c in enumerate(cab)}
        for linha in f:
            p = linha.rstrip("\n").split(";")
            if len(p) < len(cab) or p[ix["TIPO"]] != "Municipal" or p[ix["COD_INDI"]] not in INDICADORES:
                continue
            regs.append((int(p[ix["COD_MUNI"]]), int(p[ix["NUM_ANO"]]), int(p[ix["NUM_PERI"]]),
                         INDICADORES[p[ix["COD_INDI"]]], p[ix["VAL_INDI"]]))
    d = pd.DataFrame(regs, columns=["COD6", "ANO", "PERIODO", "INDICADOR", "VALOR"])
    d["VALOR"] = pd.to_numeric(d["VALOR"].str.replace(",", "."), errors="coerce")
    return d


def anual(d):
    """Um valor por município, ano e indicador: 6º bimestre, ou o maior período informado."""
    d = d.sort_values("PERIODO")
    ult = d.groupby(["COD6", "ANO", "INDICADOR"], as_index=False).last()
    largo = ult.pivot_table(index=["COD6", "ANO"], columns="INDICADOR", values="VALOR").reset_index()
    per = d.groupby(["COD6", "ANO"])["PERIODO"].max().rename("PERIODO_USADO").reset_index()
    return largo.merge(per, on=["COD6", "ANO"], how="left")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--arquivo", required=True)
    ap.add_argument("--repo", default=".", help="pasta com municipal_consolidado.parquet (códigos de 7 dígitos)")
    ap.add_argument("--saida", default="saida")
    a = ap.parse_args()

    painel = anual(ler(a.arquivo))
    mun = pd.read_parquet(os.path.join(a.repo, "municipal_consolidado.parquet"), columns=["CO_MUNICIPIO"])
    cod7 = mun["CO_MUNICIPIO"].drop_duplicates()
    mapa = pd.DataFrame({"CO_MUNICIPIO": cod7, "COD6": cod7 // 10})
    painel = painel.merge(mapa, on="COD6", how="left")
    sem = painel["CO_MUNICIPIO"].isna().sum()
    painel = painel.dropna(subset=["CO_MUNICIPIO"]).drop(columns="COD6")
    painel["CO_MUNICIPIO"] = painel["CO_MUNICIPIO"].astype("int64")
    painel["REGRA"] = painel["ANO"].map(lambda t: "70% profissionais" if t >= 2021 else "60% magisterio")
    cols = ["CO_MUNICIPIO", "ANO", "REGRA", "PERIODO_USADO"] + [c for c in INDICADORES.values() if c in painel]
    painel = painel[cols].sort_values(["CO_MUNICIPIO", "ANO"])

    base = painel[painel["ANO"].between(2018, 2020)].groupby("CO_MUNICIPIO")
    dose = base["IND_REMUNERACAO"].agg(S_2018_2020="mean", N_ANOS="count").reset_index()
    dose["DOSE"] = (70 - dose["S_2018_2020"]).clip(lower=0)
    dose["ABAIXO_70"] = dose["S_2018_2020"] < 70

    os.makedirs(a.saida, exist_ok=True)
    painel.to_parquet(os.path.join(a.saida, "siope_indicadores_municipio.parquet"), index=False)
    dose.to_parquet(os.path.join(a.saida, "dose_regra_70.parquet"), index=False)

    print(painel.groupby("ANO").agg(municipios=("CO_MUNICIPIO", "nunique"),
                                    remuneracao_mediana=("IND_REMUNERACAO", "median")).round(1).to_string())
    print(f"\nLinhas sem código de 7 dígitos: {sem}")
    print(f"Municípios com S (média 2018–2020): {len(dose)}; abaixo de 70%: {int(dose['ABAIXO_70'].sum())} "
          f"({dose['ABAIXO_70'].mean():.1%}); DOSE entre os pressionados: mediana "
          f"{dose.loc[dose['ABAIXO_70'], 'DOSE'].median():.1f} p.p.")
    print("Distribuição de S:", dose["S_2018_2020"].describe(percentiles=[.05, .1, .25, .5, .75, .9]).round(1).to_dict())


if __name__ == "__main__":
    main()
