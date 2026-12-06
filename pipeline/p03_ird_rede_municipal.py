"""
RegDoc · pipeline de dados · p03 — IRD da rede municipal por município e ano.

O arquivo municipal_consolidado.parquet do aplicativo traz o IRD municipal como média
simples de todas as escolas do município (todas as redes). Para o artigo científico, o
recorte é a rede MUNICIPAL. Este script recalcula, a partir de escola_consolidado.parquet,
a média simples do IRD só das escolas municipais (TP_DEPENDENCIA = 3).

Saída: <SAIDA>/ird_rede_municipal.parquet, com as colunas
  CO_MUNICIPIO, ANO, IRD_REDE_MUN (média das escolas municipais), N_ESCOLAS_MUN,
  IRD_TODAS (média de todas as redes, para conferência com o aplicativo)

Uso:
  python pipeline/p03_ird_rede_municipal.py --repo . --saida saida
Não altera os arquivos do aplicativo.
"""
import argparse
import os

import pandas as pd


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", default=".", help="pasta com escola_consolidado.parquet")
    ap.add_argument("--saida", default="saida")
    a = ap.parse_args()
    esc = pd.read_parquet(os.path.join(a.repo, "escola_consolidado.parquet"),
                          columns=["CO_MUNICIPIO", "ANO", "TP_DEPENDENCIA", "IRD"])
    esc["CO_MUNICIPIO"] = pd.to_numeric(esc["CO_MUNICIPIO"], errors="coerce").astype("Int64")
    esc = esc.dropna(subset=["CO_MUNICIPIO", "IRD"])
    todas = esc.groupby(["CO_MUNICIPIO", "ANO"])["IRD"].mean().rename("IRD_TODAS")
    mun = (esc[esc["TP_DEPENDENCIA"] == 3].groupby(["CO_MUNICIPIO", "ANO"])["IRD"]
           .agg(IRD_REDE_MUN="mean", N_ESCOLAS_MUN="size"))
    painel = mun.join(todas, how="outer").reset_index()
    painel["N_ESCOLAS_MUN"] = painel["N_ESCOLAS_MUN"].fillna(0).astype("int64")
    painel["CO_MUNICIPIO"] = painel["CO_MUNICIPIO"].astype("int64")
    os.makedirs(a.saida, exist_ok=True)
    destino = os.path.join(a.saida, "ird_rede_municipal.parquet")
    painel.to_parquet(destino, index=False)
    resumo = painel.groupby("ANO").agg(municipios=("CO_MUNICIPIO", "nunique"),
                                       com_rede_mun=("N_ESCOLAS_MUN", lambda s: int((s > 0).sum())),
                                       ird_rede_mun_medio=("IRD_REDE_MUN", "mean"))
    print(resumo.round(3).to_string())
    print(f"\nSalvo em {destino}: {len(painel)} linhas.")


if __name__ == "__main__":
    main()
