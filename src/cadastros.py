"""
Cadastros auxiliares da ANP que enriquecem o modelo de produção.

Entradas (baixadas por src/download.py):
    data/raw/campos_concessionarios/extracao-campo-concessionarios.csv
    data/raw/plataformas/dados-abertos-plataformas-operacao.csv
    data/raw/previsao_producao/previsao-producao.csv

De-paras manuais e versionados (config/):
    depara_campos.csv        nomes históricos de campo -> nome atual (R12)
    depara_instalacoes.csv   nomes de instalação que a chave normalizada não resolve (R13)
    empresas.csv             CNPJ -> nome curto e grupo da empresa

Saídas (gravadas por src/transform.py):
    dInstalacao   enriquecida com a lista oficial de plataformas em operação
    dCampo        enriquecida com código, situação e operador do campo
    dEmpresa      empresas concessionárias
    fParticipacao campo x empresa, participação no contrato (fração de 0 a 1)
    fPrevisao     previsão anual de produção no mar por bacia
    dBacia        bacias presentes na produção e na previsão
"""

import re
import unicodedata
from io import StringIO
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
RAW = RAIZ / "data" / "raw"
CONFIG = RAIZ / "config"

ARQ_CONCESSIONARIOS = RAW / "campos_concessionarios" / "extracao-campo-concessionarios.csv"
ARQ_PLATAFORMAS = RAW / "plataformas" / "dados-abertos-plataformas-operacao.csv"
ARQ_PREVISAO = RAW / "previsao_producao" / "previsao-producao.csv"

M3_POR_BARRIL = 0.158987294928  # 1 bbl = 0,158987 m³
CNPJ_UNIAO = "00000000000000"   # código interno para áreas não contratadas

TIPOS_PLATAFORMA = {
    "Floating Production Storage Offloading - FPSO": "FPSO",
    "Semissubmersível - SS": "Semissubmersível",
    "Plataforma Fixa - Jaqueta": "Fixa (jaqueta)",
    "Plataforma Fixa - Caisson": "Fixa (caisson)",
    "Tension Leg Platform - TLP": "TLP",
}
ROMANOS = {"I": "1", "II": "2", "III": "3", "IV": "4", "V": "5"}


# ---------------------------------------------------------------- utilitários

def chave(texto) -> str:
    """Chave de comparação de nomes (regra R13).

    Maiúsculas, sem acento, sem texto entre parênteses, hífen e sublinhado viram
    espaço, numerais romanos isolados viram arábicos, zeros à esquerda saem e,
    no fim, só ficam letras e números. Exemplos:
        'Petrobras 66 (P-66)'           -> 'PETROBRAS66'
        'FPSO CIDADE DE ILHA BELA'      -> 'FPSOCIDADEDEILHABELA'
        'PLATAFORMA DE VERMELHO-III'    -> 'PLATAFORMADEVERMELHO3'
        'PETROBRAS 08'                  -> 'PETROBRAS8'
    """
    s = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode().upper()
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"[-_/]", " ", s)
    s = " ".join(ROMANOS.get(t, t) for t in s.split())
    s = re.sub(r"\b0+(\d)", r"\1", s)
    return re.sub(r"[^A-Z0-9]", "", s)


def numero_br(serie: pd.Series) -> pd.Series:
    """'1.234,56' -> 1234.56; vazio -> NaN."""
    s = serie.astype("string").str.strip().str.replace(".", "", regex=False)
    return pd.to_numeric(s.str.replace(",", ".", regex=False), errors="coerce")


def ler(caminho: Path) -> pd.DataFrame:
    """Lê um cadastro da ANP como texto; tira colchetes e espaços dos cabeçalhos."""
    if not caminho.exists():
        raise SystemExit(f"Arquivo não encontrado: {caminho.relative_to(RAIZ)}. "
                         "Rode src/download.py antes.")
    bruto = caminho.read_bytes()
    try:
        texto = bruto.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = bruto.decode("latin-1")
    cab = texto.split("\n", 1)[0]
    sep = ";" if cab.count(";") > cab.count(",") else ","
    df = pd.read_csv(StringIO(texto), sep=sep, dtype=str, keep_default_na=False)
    df.columns = [c.strip().strip("[]").strip() for c in df.columns]
    return df.apply(lambda c: c.str.strip())


def ler_config(nome: str) -> pd.DataFrame:
    return pd.read_csv(CONFIG / nome, dtype=str, keep_default_na=False)


# ---------------------------------------------------------- R12: campo padrão

def depara_campos() -> dict:
    d = ler_config("depara_campos.csv")
    return {chave(a): b for a, b in zip(d["campo_anp"], d["campo_padrao"])}


def campo_padrao(campo: str, depara: dict) -> str:
    return depara.get(chave(campo), campo)


# ---------------------------------------------------------------- plataformas

def plataformas(log: dict) -> pd.DataFrame:
    p = ler(ARQ_PLATAFORMAS)
    out = pd.DataFrame({
        "InstalacaoOficial": p["NOME DA INSTALAÇÃO"],
        "Sigla": p["SIGLA DA INSTALAÇÃO"],
        "TipoInstalacao": p["CLASSIFICAÇÃO"].map(TIPOS_PLATAFORMA).fillna(p["CLASSIFICAÇÃO"]),
        "ClassificacaoANP": p["CLASSIFICAÇÃO"],
        "OperadorInstalacao": p["OPERADOR"],
        "BaciaInstalacao": p["BACIA"],
        "CamposAtendidos": p["CAMPOS"],
        "LaminaDagua_m": numero_br(p["LÂMINA D'ÁGUA (m)"]),
        "SistemaEscoamento": p["SISTEMA DE ESCOAMENTO"],
        "AnoInicioOperacao": numero_br(p["ANO DE INÍCIO DE OPERAÇÃO"]).astype("Int64"),
        "Latitude": numero_br(p["LATITUDE"]),
        "Longitude": numero_br(p["LONGITUDE"]),
        "CapOleo_bbl_d": numero_br(p["CAPACIDADE DE PRODUÇÃO DE PETRÓLEO (bbl/d)"]),
        "CapGas_mil_m3_d": numero_br(p["CAPACIDADE DE PRODUÇÃO DE GÁS NATURAL (Mil m³/d)"]),
    })
    out["CapOleo_m3_d"] = (out["CapOleo_bbl_d"] * M3_POR_BARRIL).round(1)

    # Alertas de qualidade: registrados no log, valores mantidos como a ANP publica,
    # exceto lâmina d'água 0 m, que é impossível no mar e vira vazio.
    alertas = []
    for _, r in out.iterrows():
        if r["LaminaDagua_m"] == 0:
            alertas.append(f"{r['InstalacaoOficial']}: lâmina d'água 0 m (gravada como vazio)")
        if pd.notna(r["CapGas_mil_m3_d"]) and r["CapGas_mil_m3_d"] > 50_000:
            alertas.append(f"{r['InstalacaoOficial']}: capacidade de gás {r['CapGas_mil_m3_d']:,.0f} mil m³/d, "
                           "muito acima das demais (possível erro de unidade na fonte)")
        if pd.notna(r["AnoInicioOperacao"]) and r["AnoInicioOperacao"] < 1970:
            alertas.append(f"{r['InstalacaoOficial']}: ano de início {r['AnoInicioOperacao']} (conferir)")
    out.loc[out["LaminaDagua_m"] == 0, "LaminaDagua_m"] = pd.NA
    log["alertas_qualidade_plataformas"] = alertas
    return out


def enriquecer_instalacoes(base: pd.DataFrame, log: dict) -> pd.DataFrame:
    """Uma linha por nome de instalação que aparece na produção (chave da fato).

    R13: o nome da ANP é ligado à lista oficial pela chave normalizada (nome ou
    sigla) ou pelo de-para manual. InstalacaoPadrao junta nomes diferentes da
    mesma instalação ao longo dos anos: nome oficial, se casou; senão, a grafia
    mais recente entre os nomes com a mesma chave.
    """
    oficial = plataformas(log)
    por_chave = {chave(n): n for n in oficial["InstalacaoOficial"]}
    por_chave.update({chave(s): n for s, n in zip(oficial["Sigla"], oficial["InstalacaoOficial"])})
    manual = ler_config("depara_instalacoes.csv")
    manual = {chave(a): b for a, b in zip(manual["instalacao_anp"], manual["instalacao_oficial"])}

    ultima = base.groupby("Instalacao")["Data"].max()
    oleo = base.groupby("Instalacao")["Oleo_m3"].sum()
    d = pd.DataFrame({"Instalacao": ultima.index, "UltimaData": ultima.values})
    d["Chave"] = d["Instalacao"].map(chave)
    d["InstalacaoOficial"] = d["Chave"].map(manual).fillna(d["Chave"].map(por_chave))
    d["Origem"] = d["Chave"].map(lambda k: "de-para manual" if k in manual
                                 else ("chave normalizada" if k in por_chave else "sem correspondência"))

    recente = d.sort_values("UltimaData").groupby("Chave")["Instalacao"].last()
    d["InstalacaoPadrao"] = d["InstalacaoOficial"].fillna(d["Chave"].map(recente))
    d = d.merge(oficial, on="InstalacaoOficial", how="left")

    # Fora da lista oficial atual (instalações descomissionadas): tipo pela regra R8
    sem = d["TipoInstalacao"].isna()
    d.loc[sem, "TipoInstalacao"] = d.loc[sem, "Instalacao"].str.upper().str.contains("FPSO").map(
        {True: "FPSO", False: "Outra"})
    d["NaListaOficial"] = (~sem).map({True: "Sim", False: "Não"})

    total = float(oleo.sum())
    casadas = d.loc[d["NaListaOficial"] == "Sim", "Instalacao"]
    log["cobertura_instalacoes"] = {
        "nomes_na_producao": int(len(d)),
        "casados_com_lista_oficial": int(len(casadas)),
        "pct_oleo_casado": round(100 * float(oleo[casadas].sum()) / total, 2) if total else None,
        "por_origem": d["Origem"].value_counts().to_dict(),
        "nomes_unificados": {p: sorted(g) for p, g in d.groupby("InstalacaoPadrao")["Instalacao"]
                             if len(g) > 1},
        "plataformas_oficiais_sem_producao": sorted(set(oficial["InstalacaoOficial"])
                                                    - set(d["InstalacaoOficial"].dropna())),
    }
    colunas = ["Instalacao", "InstalacaoPadrao", "Sigla", "TipoInstalacao", "NaListaOficial",
               "OperadorInstalacao", "BaciaInstalacao", "LaminaDagua_m", "SistemaEscoamento",
               "AnoInicioOperacao", "Latitude", "Longitude", "CapOleo_bbl_d", "CapOleo_m3_d",
               "CapGas_mil_m3_d", "ClassificacaoANP", "Origem"]
    return d[colunas].sort_values("Instalacao").reset_index(drop=True)


# ---------------------------------------------------- concessionários/empresas

def concessionarios() -> pd.DataFrame:
    """Cadastro de concessionários, uma linha por campo x empresa.

    O cadastro é ligado pelo nome do campo. Primeiro vale o registro de ambiente
    Mar; um campo que só existe como Terra (campos terrestres com poços no mar,
    como Candeias e Dom João) entra se o nome tiver um único código de campo.
    Nomes repetidos com códigos diferentes, todos em terra, ficam de fora.
    """
    c = ler(ARQ_CONCESSIONARIOS)
    c["Participacao"] = numero_br(c["PARTICIPACAO (%)"]) / 100
    c["Chave"] = c["CAMPO"].map(chave)
    mar = c[c["AMBIENTE"].str.upper() == "MAR"]
    codigos = c.groupby("Chave")["CODIGO_CAMPO"].nunique()
    unicos = set(codigos[codigos == 1].index)
    terra = c[~c["Chave"].isin(mar["Chave"]) & c["Chave"].isin(unicos)]
    return pd.concat([mar, terra], ignore_index=True)


def empresas_e_participacoes(d_campo: pd.DataFrame, base: pd.DataFrame,
                             log: dict) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Liga cada CampoPadrao ao cadastro de concessionários (R14).

    Áreas não contratadas (AnC_) pertencem à União: recebem a empresa
    'União (área não contratada)' com 100%. Campos sem registro no cadastro
    atual ficam sem empresa e são listados no log.
    """
    c = concessionarios()
    padroes = d_campo[["CampoPadrao", "TipoArea"]].drop_duplicates("CampoPadrao")
    padroes["Chave"] = padroes["CampoPadrao"].map(chave)

    part = padroes.merge(c, on="Chave", how="inner")
    part = part.rename(columns={"CNPJ": "CNPJ", "RAZAO_SOCIAL/CONCESSIONARIO": "RazaoSocial"})
    part["Operador"] = part["OPERADOR"].map({"S": "Sim", "N": "Não"})

    anc = padroes[(padroes["TipoArea"] == "Área não contratada")
                  & ~padroes["CampoPadrao"].isin(part["CampoPadrao"])]
    uniao = pd.DataFrame({"CampoPadrao": anc["CampoPadrao"], "CNPJ": CNPJ_UNIAO,
                          "RazaoSocial": "UNIÃO (ÁREA NÃO CONTRATADA)", "Participacao": 1.0,
                          "Operador": "Não"})
    f_part = pd.concat([part[["CampoPadrao", "CNPJ", "RazaoSocial", "Participacao", "Operador"]],
                        uniao], ignore_index=True)

    # Atributos do campo vindos do cadastro (uma linha por campo)
    info = part.drop_duplicates("CampoPadrao").set_index("CampoPadrao")
    operador = part[part["Operador"] == "Sim"].drop_duplicates("CampoPadrao").set_index("CampoPadrao")
    d_campo["CodigoCampoANP"] = d_campo["CampoPadrao"].map(info["CODIGO_CAMPO"])
    d_campo["SituacaoCampo"] = d_campo["CampoPadrao"].map(info["SITUACAO"])
    d_campo["EstadoCampo"] = d_campo["CampoPadrao"].map(info["ESTADO"])
    d_campo["Rodada"] = d_campo["CampoPadrao"].map(info["RODADA"])
    nomes = ler_config("empresas.csv").set_index("cnpj")
    d_emp = f_part.drop_duplicates("CNPJ")[["CNPJ", "RazaoSocial"]].copy()
    d_emp["Empresa"] = d_emp["CNPJ"].map(nomes["empresa_curta"]).fillna(d_emp["RazaoSocial"].str.title())
    d_emp["Grupo"] = d_emp["CNPJ"].map(nomes["grupo"]).fillna(d_emp["Empresa"])
    d_emp = d_emp.sort_values("Empresa").reset_index(drop=True)

    curto = d_emp.set_index("CNPJ")["Empresa"]
    d_campo["OperadorCampo"] = d_campo["CampoPadrao"].map(operador["CNPJ"]).map(curto)
    d_campo.loc[d_campo["TipoArea"] == "Área não contratada", "OperadorCampo"] = \
        d_campo["OperadorCampo"].fillna("União (área não contratada)")

    # Diagnóstico de cobertura, ponderado pelo óleo produzido
    oleo = base.assign(CampoPadrao=base["Campo"].map(
        d_campo.set_index("Campo")["CampoPadrao"])).groupby("CampoPadrao")["Oleo_m3"].sum()
    sem = sorted(set(padroes["CampoPadrao"]) - set(f_part["CampoPadrao"]))
    soma = f_part.groupby("CampoPadrao")["Participacao"].sum()
    log["cobertura_empresas"] = {
        "campos_padrao": int(len(padroes)),
        "campos_com_empresa": int(f_part["CampoPadrao"].nunique()),
        "pct_oleo_com_empresa": round(100 * (1 - float(oleo.reindex(sem).fillna(0).sum())
                                             / float(oleo.sum())), 2),
        "campos_sem_registro": {c_: round(float(oleo.get(c_, 0)), 1) for c_ in sem},
        "campos_com_soma_diferente_de_100pct": {k: round(float(v) * 100, 2) for k, v in soma.items()
                                                if abs(v - 1) > 1e-6},
        "nao_cadastradas_em_empresas_csv": sorted(set(d_emp["CNPJ"]) - set(nomes.index)),
    }
    f_part = f_part.drop(columns="RazaoSocial")
    return d_campo, d_emp, f_part


# ------------------------------------------------------------------- previsão

PREVISAO = {
    "VOLUME PETRÓLEO": "OleoPrev_m3",
    "VAZÃO PETRÓLEO": "OleoPrevVazao_m3_d",
    "VOLUME GÁS": "GasPrev_mil_m3",
    "VAZÃO GÁS": "GasPrevVazao_mil_m3_d",
    "VOLUME PETRÓLEO EQUIVALENTE": "OleoEqPrev_m3",
    "VOLUME INJEÇÃO ÁGUA": "InjAguaPrev_m3",
    "VOLUME INJEÇÃO GÁS": "InjGasPrev_mil_m3",
    "VOLUME QUEIMA": "QueimaPrev_mil_m3",
}


def previsao(log: dict) -> pd.DataFrame:
    """Previsão anual por bacia (R15): só ambiente MAR, linhas todas zeradas saem."""
    p = ler(ARQ_PREVISAO)
    p = p[p["AMBIENTE"].str.upper() == "MAR"].copy()
    f = pd.DataFrame({"Bacia": p["BACIA"], "Ano": p["ANO"].astype(int)})
    for origem, destino in PREVISAO.items():
        f[destino] = numero_br(p[origem]).values
    medidas = list(PREVISAO.values())
    zeradas = f[medidas].fillna(0).eq(0).all(axis=1)
    log["previsao"] = {"linhas_mar": int(len(f)), "linhas_zeradas_removidas": int(zeradas.sum()),
                       "anos": sorted(f["Ano"].unique().tolist())}
    f = f[~zeradas].copy()
    f.insert(0, "Data", pd.to_datetime(f["Ano"].astype(str) + "-01-01"))
    return f.reset_index(drop=True)
