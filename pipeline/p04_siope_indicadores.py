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
  dose_regra_70.parquet                (S = média 2018–2020 do indicador 1.2, conceito antigo;
                                        DOSE = max(0, 70 − S); DOSE_NOVO_EXPERIMENTAL com o conceito
                                        novo reconstruído, reprovado no teste de continuidade;
                                        EXTREMO marca valores ≤ 20 ou ≥ 99,5)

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

    # Conceito novo reconstruído para os anos até 2020: o indicador 1.2 cobria só o magistério.
    # Escala-se o percentual do magistério pela razão entre o gasto do Fundeb com professores e
    # não docentes e o gasto com professores (indicadores 3.5 e 3.6, ambos sobre a MDE):
    #   S_novo = IND_REMUNERACAO × (IND_FUNDEB_PROF_MDE + IND_FUNDEB_NDOC_MDE) / IND_FUNDEB_PROF_MDE
    # É uma aproximação (professores não são todo o magistério); limitada a 100.
    # ATENÇÃO: falhou no teste de continuidade com 2021 (correlação 0,27), porque o indicador
    # 3.5 vem zerado em cerca de um quarto dos municípios. Fica como coluna experimental;
    # a DOSE usa o conceito antigo até a decisão sobre o tratamento.
    for c in INDICADORES.values():
        if c not in painel:
            painel[c] = float("nan")
    antigo = painel["ANO"] <= 2020
    fator = (painel["IND_FUNDEB_PROF_MDE"] + painel["IND_FUNDEB_NDOC_MDE"]) / painel["IND_FUNDEB_PROF_MDE"]
    fator = fator.where(painel["IND_FUNDEB_PROF_MDE"] > 0)
    painel["IND_REMUNERACAO_CONCEITO_NOVO"] = painel["IND_REMUNERACAO"].where(~antigo,
                                                                              (painel["IND_REMUNERACAO"] * fator).clip(upper=100))

    base = painel[painel["ANO"].between(2018, 2020)].groupby("CO_MUNICIPIO")
    dose = base.agg(S_2018_2020=("IND_REMUNERACAO", "mean"),
                    S_NOVO_2018_2020=("IND_REMUNERACAO_CONCEITO_NOVO", "mean"),
                    N_ANOS=("IND_REMUNERACAO", "count")).reset_index()
    # valores extremos (0 ou 100) costumam ser erro de declaração: marcados, não apagados
    dose["EXTREMO"] = (dose["S_2018_2020"] <= 20) | (dose["S_2018_2020"] >= 99.5)
    dose["DOSE"] = (70 - dose["S_2018_2020"]).clip(lower=0)
    dose["DOSE_NOVO_EXPERIMENTAL"] = (70 - dose["S_NOVO_2018_2020"]).clip(lower=0)
    dose["ABAIXO_70"] = dose["S_2018_2020"] < 70

    os.makedirs(a.saida, exist_ok=True)
    painel.to_parquet(os.path.join(a.saida, "siope_indicadores_municipio.parquet"), index=False)
    dose.to_parquet(os.path.join(a.saida, "dose_regra_70.parquet"), index=False)

    print(painel.groupby("ANO").agg(municipios=("CO_MUNICIPIO", "nunique"),
                                    remuneracao_mediana=("IND_REMUNERACAO", "median")).round(1).to_string())
    print(f"\nLinhas sem código de 7 dígitos: {sem}")
    ok = dose[~dose["EXTREMO"]]
    print(f"Municípios com S (2018–2020): {len(dose)}; valores extremos marcados: {int(dose['EXTREMO'].sum())}")
    for s, rot in (("S_2018_2020", "conceito antigo (magistério)"), ("S_NOVO_2018_2020", "conceito novo reconstruído")):
        abaixo = ok[s] < 70
        print(f"  {rot}: abaixo de 70% = {int(abaixo.sum())} ({abaixo.mean():.1%}); "
              f"distância mediana entre eles = {(70 - ok.loc[abaixo, s]).median():.1f} p.p.; "
              f"sem dado = {int(ok[s].isna().sum())}")
    # continuidade: o conceito novo reconstruído de 2020 deve se parecer com o indicador oficial de 2021
    w = painel.pivot_table(index="CO_MUNICIPIO", columns="ANO", values="IND_REMUNERACAO_CONCEITO_NOVO")
    if 2020 in w and 2021 in w:
        par = w[[2020, 2021]].dropna()
        par = par[(par > 20).all(axis=1) & (par < 99.5).all(axis=1)]
        print(f"Continuidade 2020 (reconstruído) × 2021 (oficial): correlação {par.corr().iloc[0, 1]:.2f}; "
              f"medianas {par[2020].median():.1f} e {par[2021].median():.1f}; n = {len(par)}")


if __name__ == "__main__":
    main()
