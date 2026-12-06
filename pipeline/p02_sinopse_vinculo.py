"""
RegDoc · pipeline de dados · p02 — docentes da rede municipal por tipo de vínculo (Sinopses do Inep).

Lê as Sinopses Estatísticas extraídas pelo p01 e monta um painel município × ano com o
número de docentes da dependência MUNICIPAL em cada vínculo funcional:
concursado/efetivo/estável, contrato temporário, contrato terceirizado e contrato CLT.

Saída: <SAIDA>/vinculo_rede_municipal.parquet, com as colunas
  CO_MUNICIPIO, ANO, DOC_EFETIVO, DOC_TEMPORARIO, DOC_TERCEIRIZADO, DOC_CLT,
  VINC_TOTAL (soma dos quatro), PCT_TEMPORARIO (DOC_TEMPORARIO / VINC_TOTAL),
  PCT_TEMPORARIO_SEM_CLT (sem a categoria CLT, comparável em toda a série), TEM_CLT,
  ABA_FONTE (arquivo e aba de onde o ano foi lido)
e <SAIDA>/vinculo_rede_municipal_log.csv, com o que foi lido em cada ano.

Atenção à interpretação: a Sinopse conta o docente uma vez em cada vínculo e dependência.
Quem tem dois vínculos na mesma rede aparece nos dois. PCT_TEMPORARIO é, portanto, a
proporção de vínculos temporários, não de pessoas.

Como o leiaute das planilhas muda entre os anos, o script não depende de número de
tabela nem de posição de coluna. Ele procura a aba cujo título fala de docentes da
educação básica por situação funcional ou vínculo, lê os cabeçalhos e escolhe as colunas
que combinam "Municipal" com cada tipo de vínculo. Se um ano não for reconhecido:
  python pipeline/p02_sinopse_vinculo.py --pasta brutos/sinopses --inspecionar 2010
mostra as abas candidatas e as primeiras linhas, para ajustar com --aba.

Uso:
  python pipeline/p02_sinopse_vinculo.py --pasta brutos/sinopses --saida saida
  python pipeline/p02_sinopse_vinculo.py --pasta brutos/sinopses --saida saida --aba 2010="Tabela 2.5"
Dependências: pandas, pyarrow, openpyxl (xlsx) e xlrd (xls, anos antigos).
"""
import argparse
import glob
import os
import re
import unicodedata

import pandas as pd

VINCULOS = {
    "DOC_EFETIVO": ("concursad", "efetiv", "estavel"),
    "DOC_TEMPORARIO": ("temporar",),
    "DOC_TERCEIRIZADO": ("terceiriz",),
    "DOC_CLT": ("clt",),
}
DEPENDENCIAS = ("total", "federal", "estadual", "municipal", "privada", "publica")
OPCIONAIS = ("DOC_CLT",)  # a categoria CLT não existe nas edições até 2011
TITULO_OBRIGATORIO = ("docente",)
TITULO_VINCULO = ("vinculo", "situacao funcional", "contratacao")
TITULO_ETAPAS = ("infantil", "creche", "pre-escola", "fundamental", "medio", "eja",
                 "profissional", "especial", "anos iniciais", "anos finais")


def norm(x):
    """Texto minúsculo, sem acento e com espaços simples; '' para vazio."""
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return ""
    s = unicodedata.normalize("NFKD", str(x)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip().lower()


def codigo_municipio(v):
    """Código IBGE de 7 dígitos ou None."""
    try:
        n = int(float(str(v).strip()))
    except (TypeError, ValueError):
        return None
    return n if 1100000 <= n <= 5399999 else None


def titulos_das_abas(arquivo, linhas=8):
    """{aba: texto das primeiras linhas}, sem carregar as abas inteiras.

    As Sinopses recentes têm mais de 170 abas e quase 90 MB; ler tudo com pandas leva
    minutos. Aqui só o topo de cada aba é lido, para escolher a tabela certa."""
    out = {}
    try:
        if arquivo.lower().endswith(".xlsx"):
            import openpyxl
            wb = openpyxl.load_workbook(arquivo, read_only=True, data_only=True)
            for nome in wb.sheetnames:
                ws = wb[nome]
                out[nome] = " ".join(norm(c) for r in ws.iter_rows(min_row=1, max_row=linhas, values_only=True)
                                     for c in r if norm(c))
            wb.close()
        else:
            import xlrd
            wb = xlrd.open_workbook(arquivo, on_demand=True)
            for nome in wb.sheet_names():
                sh = wb.sheet_by_name(nome)
                out[nome] = " ".join(norm(sh.cell_value(i, j)) for i in range(min(linhas, sh.nrows))
                                     for j in range(sh.ncols) if norm(sh.cell_value(i, j)))
                wb.unload_sheet(nome)
    except Exception as e:  # noqa: BLE001
        print(f"  não abriu {os.path.basename(arquivo)}: {e}")
    return out


def ler_aba(arquivo, nome):
    return pd.read_excel(arquivo, sheet_name=nome, header=None, dtype=object)


def pontua_titulo(t):
    """Pontua se o título parece a tabela de docentes da educação básica por vínculo."""
    if not all(k in t for k in TITULO_OBRIGATORIO) or not any(k in t for k in TITULO_VINCULO):
        return -1
    p = 0
    p += 3 if "educacao basica" in t else 0
    p -= sum(1 for k in TITULO_ETAPAS if k in t)
    p += 1 if "rede publica" in t else 0
    p += 1 if "municipio" in t else 0
    return p


def coluna_codigo(df):
    """Coluna com mais códigos de município válidos."""
    melhor, n_melhor = None, 0
    for c in df.columns:
        n = df[c].map(codigo_municipio).notna().sum()
        if n > n_melhor:
            melhor, n_melhor = c, n
    return melhor, n_melhor


def mapa_colunas(df, primeira_linha_dados):
    """Para cada vínculo, a coluna da dependência Municipal, a partir dos cabeçalhos."""
    cab = df.iloc[:primeira_linha_dados].copy()
    # o cabeçalho começa na primeira linha que cita um vínculo ou uma dependência
    # administrativa (o título da tabela, acima, não cita nenhum dos dois por extenso)
    chaves = [k for ks in VINCULOS.values() for k in ks] + list(DEPENDENCIAS)
    inicio = cab.apply(lambda r: any(norm(v) in DEPENDENCIAS or any(k in norm(v) for k in chaves[:-len(DEPENDENCIAS)])
                                     for v in r), axis=1)
    if not inicio.any():
        return {}
    cab = cab.loc[inicio.idxmax():]
    # células mescladas chegam vazias: repetir o rótulo para a direita, linha a linha
    cab = cab.apply(lambda r: r.map(norm).replace("", pd.NA).ffill(), axis=1).fillna("")
    rotulo = {c: " | ".join(cab[c].tolist()) for c in df.columns}
    mapa = {}
    for var, chaves in VINCULOS.items():
        cands = [c for c, r in rotulo.items()
                 if "municipal" in r and any(k in r for k in chaves)
                 and not any(k in r for ks in VINCULOS.values() if ks is not chaves for k in ks)]
        if len(cands) == 1:
            mapa[var] = cands[0]
        elif len(cands) > 1:
            # prefere a coluna cujo último nível do cabeçalho é exatamente "municipal"
            exatas = [c for c in cands if cab[c].iloc[-1] == "municipal"]
            mapa[var] = exatas[0] if exatas else cands[0]
    return mapa


def extrair_ano(ano, arquivos, aba_forcada=None):
    """Devolve (DataFrame, log) para um ano."""
    cands = []
    for arq in arquivos:
        for nome, t in titulos_das_abas(arq).items():
            if aba_forcada:
                if norm(aba_forcada) == norm(nome):
                    cands.append((99, arq, nome))
            elif pontua_titulo(t) >= 0:
                cands.append((pontua_titulo(t), arq, nome))
    cands.sort(key=lambda x: x[0], reverse=True)
    melhores = []
    for p, arq, nome in cands[:4]:  # só as abas mais prováveis são lidas por inteiro
        df = ler_aba(arq, nome)
        col_cod, n_cod = coluna_codigo(df)
        if n_cod >= 1000:  # tabela por município, não por UF ou região
            melhores.append((p, n_cod, arq, nome, df, col_cod))
    if not melhores:
        return None, {"ANO": ano, "STATUS": "aba não encontrada"}
    melhores.sort(key=lambda x: (x[0], x[1]), reverse=True)
    p, n_cod, arq, nome, df, col_cod = melhores[0]
    cods = df[col_cod].map(codigo_municipio)
    primeira = cods.first_valid_index()
    mapa = mapa_colunas(df, df.index.get_loc(primeira))
    faltam = [v for v in VINCULOS if v not in mapa and v not in OPCIONAIS]
    if faltam:
        return None, {"ANO": ano, "STATUS": f"colunas não reconhecidas: {faltam}",
                      "ARQUIVO": os.path.basename(arq), "ABA": nome}
    presentes = [v for v in VINCULOS if v in mapa]
    dados = df.loc[cods.notna(), [col_cod] + [mapa[v] for v in presentes]].copy()
    dados.columns = ["CO_MUNICIPIO"] + presentes
    for v in VINCULOS:
        if v not in presentes:
            dados[v] = 0
    dados["CO_MUNICIPIO"] = dados["CO_MUNICIPIO"].map(codigo_municipio).astype("int64")
    for v in VINCULOS:
        # a Sinopse usa "-" ou vazio para zero
        dados[v] = pd.to_numeric(dados[v].map(lambda x: 0 if str(x).strip() in ("-", "–") else x),
                                 errors="coerce").fillna(0).astype("int64")
    dados = dados.groupby("CO_MUNICIPIO", as_index=False).sum()
    dados.insert(1, "ANO", ano)
    dados["VINC_TOTAL"] = dados[list(VINCULOS)].sum(axis=1)
    dados["PCT_TEMPORARIO"] = (dados["DOC_TEMPORARIO"] / dados["VINC_TOTAL"]).where(dados["VINC_TOTAL"] > 0)
    # versão comparável em toda a série, sem a categoria CLT (ausente até 2011)
    base3 = dados["DOC_EFETIVO"] + dados["DOC_TEMPORARIO"] + dados["DOC_TERCEIRIZADO"]
    dados["PCT_TEMPORARIO_SEM_CLT"] = (dados["DOC_TEMPORARIO"] / base3).where(base3 > 0)
    dados["TEM_CLT"] = "DOC_CLT" in presentes
    dados["ABA_FONTE"] = f"{os.path.basename(arq)} :: {nome}"
    log = {"ANO": ano, "STATUS": "ok", "ARQUIVO": os.path.basename(arq), "ABA": nome,
           "MUNICIPIOS": len(dados), "VINC_TOTAL_BR": int(dados["VINC_TOTAL"].sum()),
           "PCT_TEMP_BR": round(dados["DOC_TEMPORARIO"].sum() / max(dados["VINC_TOTAL"].sum(), 1), 4),
           "COLUNAS": {v: str(c) for v, c in mapa.items()},
           "OBS": "" if "DOC_CLT" in presentes else "edição sem a categoria CLT"}
    return dados, log


def arquivos_do_ano(pasta, ano):
    base = os.path.join(pasta, f"sinopse_{ano}")
    return sorted(f for f in glob.glob(os.path.join(base, "**", "*"), recursive=True)
                  if f.lower().endswith((".xlsx", ".xls")) and not os.path.basename(f).startswith("~$"))


def inspecionar(pasta, ano):
    for arq in arquivos_do_ano(pasta, ano):
        for nome, t in titulos_das_abas(arq).items():
            p = pontua_titulo(t)
            if p < 0:
                continue
            df = ler_aba(arq, nome)
            _, n_cod = coluna_codigo(df)
            print(f"\n== {os.path.basename(arq)} :: {nome} (pontos {p}, códigos de município {n_cod})")
            print(df.head(12).to_string(max_colwidth=25))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pasta", required=True, help="pasta com as subpastas sinopse_<ano> do p01")
    ap.add_argument("--saida", default="saida")
    ap.add_argument("--anos", default="2007-2025")
    ap.add_argument("--aba", action="append", default=[], help='força a aba de um ano: 2010="Tabela 2.5"')
    ap.add_argument("--inspecionar", type=int, help="mostra as abas candidatas de um ano e sai")
    a = ap.parse_args()
    if a.inspecionar:
        inspecionar(a.pasta, a.inspecionar)
        return
    ini, fim = (int(x) for x in a.anos.split("-")) if "-" in a.anos else (int(a.anos),) * 2
    forcadas = dict(x.split("=", 1) for x in a.aba)
    partes, logs = [], []
    for ano in range(ini, fim + 1):
        arqs = arquivos_do_ano(a.pasta, ano)
        if not arqs:
            logs.append({"ANO": ano, "STATUS": "sem arquivos (rode o p01)"})
            print(f"{ano}: sem arquivos")
            continue
        d, log = extrair_ano(ano, arqs, forcadas.get(str(ano), "").strip('"') or None)
        logs.append(log)
        print(f"{ano}: {log['STATUS']}" + (f" · {log['MUNICIPIOS']} municípios · temporários {log['PCT_TEMP_BR']:.1%}"
                                          if d is not None else ""), flush=True)
        if d is not None:
            partes.append(d)
    os.makedirs(a.saida, exist_ok=True)
    pd.DataFrame(logs).to_csv(os.path.join(a.saida, "vinculo_rede_municipal_log.csv"), index=False)
    if partes:
        painel = pd.concat(partes, ignore_index=True)
        painel.to_parquet(os.path.join(a.saida, "vinculo_rede_municipal.parquet"), index=False)
        print(f"\nSalvo: {len(painel)} linhas, anos {painel.ANO.min()}–{painel.ANO.max()}.")
        poucos = painel.groupby("ANO").size().loc[lambda s: s < 5000]
        if len(poucos):
            print("Atenção, anos com menos de 5.000 municípios:", poucos.to_dict())


if __name__ == "__main__":
    main()
