"""
RegDoc · pipeline de dados · p01 — baixa as Sinopses Estatísticas da Educação Básica (Inep).

Baixa os zips oficiais do Inep para os anos pedidos e extrai cada um numa subpasta
<PASTA>/sinopse_<ano>/. Não altera nenhum arquivo do aplicativo.

Uso local:
  python pipeline/p01_baixar_sinopses.py --pasta brutos/sinopses --anos 2007-2025

Uso no Google Colab:
  1. Cole este arquivo numa célula, ajuste PASTA_COLAB abaixo e rode.
  2. Os zips ficam no seu Google Drive, para não precisar baixar de novo.

Os endereços foram copiados da página de Sinopses Estatísticas do Inep em dez/2026.
Se algum ano falhar, baixe o zip manualmente nessa página e coloque-o na pasta, com o
nome original: o script reconhece qualquer .zip que tenha o ano no nome.
"""
import argparse
import os
import ssl
import urllib.request
import zipfile

URLS = {
    **{ano: ("https://download.inep.gov.br/dados_abertos/sinopses_estatisticas/"
             f"sinopse_estatistica_censo_escolar_{ano}.zip") for ano in (2023, 2024, 2025)},
    **{ano: ("https://download.inep.gov.br/dados_abertos/sinopses_estatisticas/"
             f"sinopses_estatisticas_censo_escolar_{ano}.zip") for ano in (2020, 2021, 2022)},
    2019: ("https://download.inep.gov.br/informacoes_estatisticas/sinopses_estatisticas/"
           "sinopses_educacao_basica/sinopse_estatistica_educacao_basica_2019.zip"),
    **{ano: ("https://download.inep.gov.br/informacoes_estatisticas/sinopses_estatisticas/"
             f"sinopses_educacao_basica/sinopse_estatistica_da_educacao_basica_{ano}.zip")
       for ano in range(2007, 2019)},
}

PASTA_COLAB = "/content/drive/MyDrive/RegDoc/brutos/sinopses"


def em_colab():
    try:
        import google.colab  # noqa: F401
        return True
    except ImportError:
        return False


def anos_de(texto):
    """'2007-2025' ou '2013 2019 2024' -> lista de anos."""
    anos = []
    for parte in texto.replace(",", " ").split():
        if "-" in parte:
            a, b = parte.split("-")
            anos.extend(range(int(a), int(b) + 1))
        else:
            anos.append(int(parte))
    return sorted(set(anos))


def contexto_tls(ca_extra):
    """Contexto TLS com as autoridades do sistema e, se dado, um certificado intermediário.

    O servidor download.inep.gov.br não envia o certificado intermediário da cadeia
    (RNP ICPEdu, emitido pela GlobalSign). Navegadores buscam esse elo sozinhos; o Python
    não. Em vez de desligar a verificação, passe o intermediário com --ca-extra
    (http://secure.globalsign.com/cacert/rnpicpedugr46ovtlsca2025.crt)."""
    ctx = ssl.create_default_context()
    if ca_extra:
        dados = open(ca_extra, "rb").read()
        pem = dados.decode("ascii") if b"BEGIN CERTIFICATE" in dados else ssl.DER_cert_to_PEM_cert(dados)
        ctx.load_verify_locations(cadata=pem)
    return ctx


def baixar(ano, pasta, ctx=None):
    destino_zip = os.path.join(pasta, f"sinopse_{ano}.zip")
    destino_dir = os.path.join(pasta, f"sinopse_{ano}")
    if os.path.isdir(destino_dir) and os.listdir(destino_dir):
        return "já extraído"
    if not os.path.exists(destino_zip):
        # zip baixado à mão, com o nome original do Inep (qualquer .zip com o ano no nome)
        manuais = [f for f in os.listdir(pasta) if f.lower().endswith(".zip") and str(ano) in f]
        if manuais:
            os.replace(os.path.join(pasta, manuais[0]), destino_zip)
    if not os.path.exists(destino_zip):
        url = URLS.get(ano)
        if url is None:
            return "ano sem endereço conhecido"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "RegDoc-pipeline"})
            with urllib.request.urlopen(req, timeout=300, context=ctx) as r, open(destino_zip + ".part", "wb") as f:
                while True:
                    bloco = r.read(1 << 20)
                    if not bloco:
                        break
                    f.write(bloco)
            os.replace(destino_zip + ".part", destino_zip)
        except Exception as e:  # noqa: BLE001 — relatar e seguir para o próximo ano
            if os.path.exists(destino_zip + ".part"):
                os.remove(destino_zip + ".part")
            return f"falhou ({e}); baixe manualmente: {url}"
    try:
        with zipfile.ZipFile(destino_zip) as z:
            z.extractall(destino_dir)
    except zipfile.BadZipFile:
        return "zip corrompido; apague-o e rode de novo"
    return "ok"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pasta", default=None, help="pasta onde salvar os zips (padrão: Drive no Colab)")
    ap.add_argument("--anos", default="2007-2025")
    ap.add_argument("--ca-extra", help="certificado intermediário (PEM ou DER) que o servidor do Inep não envia")
    a, _ = ap.parse_known_args()
    pasta = a.pasta or (PASTA_COLAB if em_colab() else "brutos/sinopses")
    if pasta == PASTA_COLAB:
        from google.colab import drive  # type: ignore
        drive.mount("/content/drive")
    os.makedirs(pasta, exist_ok=True)
    ctx = contexto_tls(a.ca_extra)
    for ano in anos_de(a.anos):
        print(f"{ano}: {baixar(ano, pasta, ctx)}", flush=True)


if __name__ == "__main__":
    main()
