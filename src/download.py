"""
Baixa os dados abertos da ANP usados no projeto.

- Produção de petróleo e gás no mar, por poço e mês (de ANO_MINIMO em diante)
- Tabelas auxiliares: campos, concessionários dos campos, plataformas em
  operação e previsão de produção

Uso (na pasta do projeto, com o ambiente virtual ativado):
    python src/download.py

Os arquivos vão para data/raw/<conjunto>/. Arquivos que já existem não são
baixados de novo; apague-os para forçar um novo download.

Rastreabilidade: cada arquivo baixado é registrado em
data/raw/manifesto_download.csv, com o conjunto, o nome do arquivo, a URL de
origem, a data e hora do download (UTC), o tamanho e o hash SHA-256.
"""

import csv
import hashlib
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

import requests

PAGINA = (
    "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/"
    "fase-de-desenvolvimento-e-producao"
)
ANO_MINIMO = 2019

# Conjunto -> texto que o link precisa conter. "producao_mar" usa a pasta /pm/,
# porque o arquivo de 2024 se chama "producao_por_poco_2024.csv", sem "mar".
CONJUNTOS = {
    "producao_mar": "/pm/",
    "campos": "extracao-campo.csv",
    "campos_concessionarios": "extracao-campo-concessionarios",
    "plataformas": "dados-abertos-plataformas-operacao",
    "previsao_producao": "previsao-producao",
}

RAIZ = Path(__file__).resolve().parents[1]
PASTA_RAW = RAIZ / "data" / "raw"
MANIFESTO = PASTA_RAW / "manifesto_download.csv"
CAMPOS_MANIFESTO = ["conjunto", "arquivo", "url", "baixado_em_utc", "bytes", "sha256"]
HEADERS = {"User-Agent": "Mozilla/5.0 (projeto de portfolio - dados abertos ANP)"}


def links_da_pagina() -> list[str]:
    html = requests.get(PAGINA, headers=HEADERS, timeout=60).text
    links = re.findall(r'href="([^"]+\.csv)"', html, flags=re.IGNORECASE)
    return [urljoin(PAGINA, link) for link in dict.fromkeys(links)]


def ano_maximo_no_nome(nome: str) -> int | None:
    anos = [int(a) for a in re.findall(r"(19\d{2}|20\d{2})", nome)]
    return max(anos) if anos else None


def selecionar(links: list[str], filtro: str, filtrar_ano: bool) -> list[str]:
    escolhidos = []
    for link in links:
        if filtro.lower() not in link.lower():
            continue
        if filtrar_ano:
            ano = ano_maximo_no_nome(link.rsplit("/", 1)[-1])
            if ano is not None and ano < ANO_MINIMO:
                continue
        escolhidos.append(link)
    return escolhidos


def sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def ler_manifesto() -> dict[str, dict]:
    if not MANIFESTO.exists():
        return {}
    with open(MANIFESTO, newline="", encoding="utf-8") as f:
        return {linha["arquivo"]: linha for linha in csv.DictReader(f)}


def gravar_manifesto(registros: dict[str, dict]) -> None:
    PASTA_RAW.mkdir(parents=True, exist_ok=True)
    with open(MANIFESTO, "w", newline="", encoding="utf-8") as f:
        escritor = csv.DictWriter(f, fieldnames=CAMPOS_MANIFESTO)
        escritor.writeheader()
        for chave in sorted(registros):
            escritor.writerow(registros[chave])


def baixar(link: str, conjunto: str, registros: dict[str, dict]) -> None:
    pasta = PASTA_RAW / conjunto
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / link.rsplit("/", 1)[-1]
    chave = f"{conjunto}/{destino.name}"
    if destino.exists():
        print(f"  já existe: {destino.name}")
        if chave not in registros:  # arquivo antigo, sem registro: registra agora
            registros[chave] = {
                "conjunto": conjunto, "arquivo": chave, "url": link,
                "baixado_em_utc": "desconhecido (já existia)",
                "bytes": destino.stat().st_size, "sha256": sha256(destino),
            }
        return
    print(f"  baixando: {destino.name}")
    resp = requests.get(link, headers=HEADERS, timeout=300)
    resp.raise_for_status()
    destino.write_bytes(resp.content)
    registros[chave] = {
        "conjunto": conjunto, "arquivo": chave, "url": link,
        "baixado_em_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        "bytes": len(resp.content), "sha256": hashlib.sha256(resp.content).hexdigest(),
    }
    time.sleep(1)  # pausa para não sobrecarregar o site da ANP


def main() -> None:
    links = links_da_pagina()
    print(f"{len(links)} arquivos CSV na página da ANP.")
    registros = ler_manifesto()
    for conjunto, filtro in CONJUNTOS.items():
        escolhidos = selecionar(links, filtro, filtrar_ano=(conjunto == "producao_mar"))
        print(f"\n{conjunto}: {len(escolhidos)} arquivo(s)")
        if not escolhidos:
            print("  nenhum link encontrado: confira se a ANP mudou o nome do arquivo")
        for link in escolhidos:
            baixar(link, conjunto, registros)
            gravar_manifesto(registros)  # grava a cada arquivo, para não perder o registro se algo falhar
    gravar_manifesto(registros)
    print(f"\nManifesto atualizado: {MANIFESTO.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
