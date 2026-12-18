"""
Transforma os CSVs de produção no mar da ANP num modelo estrela para o Power BI.

Entrada: data/raw/producao_mar/*.csv (baixados por src/download.py)
Saída:   data/processed/*.parquet

    fProducao     poço x campo x mês, volumes produzidos
    fInjecao      poço x campo x mês, volumes injetados
    dPoco         poço, bacia, estado
    dCampo        campo, bacia, campo agrupado, tipo de área
    dInstalacao   instalação, tipo
    dCalendario   uma linha por dia

Uso:
    python src/transform.py

Rastreabilidade: cada execução grava data/processed/log_transformacao.json,
com a data e hora da execução, os arquivos de entrada (linhas e hash SHA-256),
as colunas ausentes em cada arquivo, as linhas de cada tabela gerada e os
totais de conferência.
"""

import hashlib
import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parents[1]
PASTA_ENTRADA = RAIZ / "data" / "raw" / "producao_mar"
PASTA_SAIDA = RAIZ / "data" / "processed"

# Nome na ANP -> nome curto usado no modelo
COLUNAS = {
    "Ano": "Ano",
    "Mês/Ano": "MesAno",
    "Estado": "Estado",
    "Bacia": "Bacia",
    "Campo": "Campo",
    "Poço": "Poco",
    "Ambiente": "Ambiente",
    "Instalação": "Instalacao",
    "Produção de Óleo (m³)": "Oleo_m3",
    "Produção de Condensado (m³)": "Condensado_m3",
    "Produção de Gás Associado (Mm³)": "GasAssoc_mil_m3",
    "Produção de Gás Não Associado (Mm³)": "GasNaoAssoc_mil_m3",
    "Produção de Água (m³)": "Agua_m3",
    "Injeção de Gás (Mm³)": "InjGas_mil_m3",
    "Injeção de Água para Recuperação Secundária (m³)": "InjAguaRecuperacao_m3",
    "Injeção de Água para Descarte (m³)": "InjAguaDescarte_m3",
    "Injeção de Gás Carbônico (Mm³)": "InjCO2_mil_m3",
    "Injeção de Nitrogênio (Mm³)": "InjNitrogenio_mil_m3",
    "Injeção de Vapor de Água (t)": "InjVapor_t",
    "Injeção de Polímeros (m³)": "InjPolimeros_m3",
    "Injeção de Outros Fluidos (m³)": "InjOutros_m3",
}
CHAVES = ["Data", "Poco", "Campo", "Instalacao"]
PRODUCAO = ["Oleo_m3", "Condensado_m3", "GasAssoc_mil_m3", "GasNaoAssoc_mil_m3", "Agua_m3"]
INJECAO = [
    "InjGas_mil_m3", "InjAguaRecuperacao_m3", "InjAguaDescarte_m3", "InjCO2_mil_m3",
    "InjNitrogenio_mil_m3", "InjVapor_t", "InjPolimeros_m3", "InjOutros_m3",
]
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"]


def desembrulhar_linhas(texto: str) -> tuple[str, int]:
    """Nos arquivos de 2019 a 2021, as linhas com números decimais vêm inteiras
    entre aspas, com as aspas internas duplicadas:
        "2019,01/2019,...,0,""624,251"",0,..."
    Essas linhas são convertidas para o formato CSV normal:
        2019,01/2019,...,0,"624,251",0,...
    Devolve o texto corrigido e quantas linhas foram convertidas."""
    linhas = texto.splitlines()
    convertidas = 0
    for i, linha in enumerate(linhas):
        if len(linha) > 1 and linha.startswith('"') and linha.endswith('"') and "," in linha:
            interno = linha[1:-1]
            # só desembrulha se, sem as aspas externas, a linha tiver vários campos
            if interno.count(",") > 3:
                linhas[i] = interno.replace('""', '"')
                convertidas += 1
    return "\n".join(linhas), convertidas


def ler_csv_anp(caminho: Path) -> tuple[pd.DataFrame, int]:
    """Lê um CSV da ANP. Os arquivos não seguem um padrão único:
    - o separador varia (';' ou ','), então a função olha a primeira linha;
    - a codificação varia (UTF-8 nos anos recentes, Latin-1 nos antigos);
    - em alguns anos, linhas inteiras vêm entre aspas (ver desembrulhar_linhas);
    - os números vêm no formato brasileiro ("3.127,441" ou "624,251").
    Devolve a tabela e quantas linhas precisaram ser desembrulhadas."""
    bruto = caminho.read_bytes()
    for encoding in ("utf-8-sig", "latin-1"):
        try:
            texto = bruto.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    texto, convertidas = desembrulhar_linhas(texto)
    cabecalho = texto.split("\n", 1)[0]
    separador = ";" if cabecalho.count(";") > cabecalho.count(",") else ","
    df = pd.read_csv(io.StringIO(texto), sep=separador, decimal=",", thousands=".",
                     low_memory=False)
    df.columns = [c.strip().strip("[]").strip() for c in df.columns]
    return df, convertidas


def sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def ano_do_arquivo(nome: str) -> int:
    anos = [int(a) for a in re.findall(r"(19\d{2}|20\d{2})", nome)]
    return max(anos) if anos else 0


def unificar_grafia(base: pd.DataFrame, coluna: str) -> tuple[pd.Series, dict]:
    """Agrupa os valores que só diferem em maiúsculas/minúsculas ou em espaços
    repetidos e troca todos pela grafia do registro mais recente.
    Devolve a coluna corrigida e um dicionário {grafia final: [grafias trocadas]}."""
    valores = base[coluna].astype("string").str.replace(r"\s+", " ", regex=True).str.strip()
    chave = valores.str.upper()
    ordem = base["Data"].sort_values(kind="stable").index
    grafia_final = valores.loc[ordem].groupby(chave.loc[ordem]).last()
    corrigida = chave.map(grafia_final).astype("string")
    trocas = {}
    for final, original in zip(corrigida, valores):
        if pd.notna(original) and original != final:
            trocas.setdefault(final, set()).add(original)
    return corrigida, {k: sorted(v) for k, v in sorted(trocas.items())}


def carregar(log: dict) -> pd.DataFrame:
    arquivos = sorted(PASTA_ENTRADA.glob("*.csv"))
    if not arquivos:
        raise SystemExit(f"Nenhum CSV em {PASTA_ENTRADA}. Rode antes: python src/download.py")
    partes = []
    for arq in arquivos:
        df, convertidas = ler_csv_anp(arq)
        faltando = [c for c in COLUNAS if c not in df.columns]
        if faltando:
            print(f"  aviso: {arq.name} não tem as colunas {faltando}")
        df = df.rename(columns=COLUNAS)
        df["ArquivoOrigem"] = arq.name
        partes.append(df)
        log["entradas"].append({
            "arquivo": f"producao_mar/{arq.name}", "linhas": len(df),
            "sha256": sha256(arq), "colunas_ausentes": faltando,
            "linhas_desembrulhadas": convertidas,
        })
        extra = f" ({convertidas:,} desembrulhadas)" if convertidas else ""
        print(f"  {arq.name}: {len(df):,} linhas{extra}")
    base = pd.concat(partes, ignore_index=True)

    # Se o mesmo mês aparecer em mais de um arquivo, fica a versão do arquivo
    # mais recente (maior ano no nome) e as demais são descartadas, para não
    # contar a produção duas vezes.
    base["_ano_arquivo"] = base["ArquivoOrigem"].map(ano_do_arquivo)
    base = base.sort_values("_ano_arquivo", kind="stable")
    chaves_origem = ["MesAno", "Poco", "Campo", "Instalacao"]
    duplicadas = int(base.duplicated(chaves_origem, keep="last").sum())
    base = base.drop_duplicates(chaves_origem, keep="last").drop(columns="_ano_arquivo")
    log["linhas_duplicadas_entre_arquivos_removidas"] = duplicadas
    if duplicadas:
        print(f"  aviso: {duplicadas:,} linhas repetidas entre arquivos removidas")

    for c in ["Estado", "Bacia", "Campo", "Poco", "Instalacao"]:
        base[c] = base[c].astype("string").str.strip()
    base["Data"] = pd.to_datetime("01/" + base["MesAno"].astype(str), format="%d/%m/%Y",
                                  errors="coerce")
    sem_data = int(base["Data"].isna().sum())
    if sem_data:
        raise SystemExit(f"Erro: {sem_data:,} linhas com Mês/Ano inválido. Confira o formato dos arquivos.")

    # O Power BI compara textos sem diferenciar maiúsculas de minúsculas, e a ANP
    # mudou a grafia de alguns nomes ao longo dos anos ("PETROBRAS 25" e
    # "Petrobras 25"). Para as chaves das dimensões serem únicas também no Power BI,
    # cada nome passa a usar a grafia do registro mais recente.
    log["grafias_unificadas"] = {}
    for coluna in ["Poco", "Campo", "Instalacao", "Bacia", "Estado"]:
        base[coluna], unificadas = unificar_grafia(base, coluna)
        log["grafias_unificadas"][coluna] = unificadas
        if unificadas:
            print(f"  {coluna}: {len(unificadas)} nome(s) com grafias diferentes unificados")
    return base


def fato(base: pd.DataFrame, medidas: list[str]) -> pd.DataFrame:
    colunas = [c for c in medidas if c in base.columns]
    linhas = base[base[colunas].notna().any(axis=1)]
    f = linhas[CHAVES + colunas].copy()
    f[colunas] = f[colunas].fillna(0.0)
    # Garante uma linha por poço x campo x instalação x mês (as repetições entre
    # arquivos já foram removidas em carregar()).
    return f.groupby(CHAVES, as_index=False, dropna=False)[colunas].sum()


def campo_agrupado(campo: str) -> str:
    """'AnC_TUPI' -> 'TUPI', 'BÚZIOS_ECO' -> 'BÚZIOS', 'AnC_Jubarte_Nordeste' -> 'JUBARTE'."""
    nome = campo[4:] if campo.startswith("AnC_") else campo
    return nome.split("_")[0].strip().upper()


def dimensoes(base: pd.DataFrame) -> dict[str, pd.DataFrame]:
    # Último valor conhecido de bacia e estado por poço
    ordenada = base.sort_values("Data")
    d_poco = ordenada.groupby("Poco", as_index=False)[["Bacia", "Estado"]].last()

    d_campo = ordenada.groupby("Campo", as_index=False)[["Bacia"]].last()
    d_campo["CampoAgrupado"] = d_campo["Campo"].map(campo_agrupado)
    d_campo["TipoArea"] = d_campo["Campo"].str.startswith("AnC_").map(
        {True: "Área não contratada", False: "Campo"})

    d_inst = pd.DataFrame({"Instalacao": sorted(base["Instalacao"].dropna().unique())})
    d_inst["TipoInstalacao"] = d_inst["Instalacao"].str.upper().str.contains("FPSO").map(
        {True: "FPSO", False: "Outra"})

    inicio = base["Data"].min().replace(month=1, day=1)
    fim = base["Data"].max() + pd.offsets.MonthEnd(0)
    datas = pd.date_range(inicio, fim, freq="D")
    d_cal = pd.DataFrame({"Data": datas})
    d_cal["Ano"] = d_cal["Data"].dt.year
    d_cal["MesNum"] = d_cal["Data"].dt.month
    d_cal["Mes"] = d_cal["MesNum"].map(lambda m: MESES[m - 1].capitalize())
    d_cal["MesAbrev"] = d_cal["Mes"].str[:3]
    d_cal["AnoMes"] = d_cal["Data"].dt.strftime("%Y-%m")
    d_cal["Trimestre"] = "T" + d_cal["Data"].dt.quarter.astype(str)

    return {"dPoco": d_poco, "dCampo": d_campo, "dInstalacao": d_inst, "dCalendario": d_cal}


def conferir(f_prod: pd.DataFrame, f_inj: pd.DataFrame) -> dict:
    oleo = float(f_prod["Oleo_m3"].sum())
    agua = float(f_prod["Agua_m3"].sum())
    por_ano = f_prod.groupby(f_prod["Data"].dt.year)["Oleo_m3"].sum()
    totais = {
        "periodo": f"{f_prod['Data'].min():%m/%Y} a {f_prod['Data'].max():%m/%Y}",
        "oleo_total_m3": round(oleo, 3),
        "bsw_medio_pct": round(100 * agua / (agua + oleo), 2),
        # mesma regra da medida "Poços Produtores Ativos" (óleo > 0)
        "pocos_produtores_oleo": int(f_prod.loc[f_prod["Oleo_m3"] > 0, "Poco"].nunique()),
        "pocos_na_tabela_producao": int(f_prod["Poco"].nunique()),
        "pocos_injetores": int(f_inj["Poco"].nunique()),
        "oleo_m3_por_ano": {int(a): round(float(v), 3) for a, v in por_ano.items()},
    }
    print("\nConferência (use para validar o Power BI):")
    print(f"  período: {totais['periodo']}")
    print(f"  óleo total: {oleo:,.0f} m³")
    print(f"  BSW médio: {totais['bsw_medio_pct']:.1f}%")
    print(f"  poços produtores de óleo (óleo > 0): {totais['pocos_produtores_oleo']:,}")
    print(f"  poços na tabela de produção (inclui só gás e produção zerada): {totais['pocos_na_tabela_producao']:,}")
    print(f"  poços injetores: {totais['pocos_injetores']:,}")
    for ano, valor in por_ano.items():
        print(f"  {ano}: {valor:,.0f} m³ de óleo")
    return totais


def main() -> None:
    log = {
        "executado_em_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        "script": "src/transform.py",
        "entradas": [],
        "saidas": {},
    }
    print("Lendo arquivos de produção:")
    base = carregar(log)
    tabelas = {"fProducao": fato(base, PRODUCAO), "fInjecao": fato(base, INJECAO)}
    tabelas.update(dimensoes(base))

    PASTA_SAIDA.mkdir(parents=True, exist_ok=True)
    print("\nGravando:")
    for nome, df in tabelas.items():
        if "Data" in df.columns:
            df = df.assign(Data=df["Data"].dt.date)  # grava como data, sem hora
        df.to_parquet(PASTA_SAIDA / f"{nome}.parquet", index=False)
        log["saidas"][f"{nome}.parquet"] = {"linhas": len(df), "colunas": list(df.columns)}
        print(f"  {nome}.parquet: {len(df):,} linhas")

    log["conferencia"] = conferir(tabelas["fProducao"], tabelas["fInjecao"])
    caminho_log = PASTA_SAIDA / "log_transformacao.json"
    caminho_log.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nLog gravado em: {caminho_log.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()
