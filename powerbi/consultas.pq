// Consultas Power Query (M) que carregam o modelo gerado por src/transform.py.
//
// Como usar no Power BI Desktop:
// 1. Página Inicial > Transformar dados > Gerenciar Parâmetros > Novo parâmetro
//    Nome: PastaDados | Tipo: Texto
//    Valor: caminho completo da pasta data\processed, terminando em "\"
//    Ex.: C:\Users\Lucas\Projetos\anp-producao-offshore\data\processed\
// 2. Para cada tabela abaixo: Nova fonte > Consulta nula > Editor avançado,
//    cole o bloco da tabela e renomeie a consulta com o nome indicado.
// Os tipos já vêm do Parquet (datas como data, volumes como número decimal).

// ===== Consulta: fProducao =====
let
    Fonte = Parquet.Document(File.Contents(PastaDados & "fProducao.parquet"))
in
    Fonte

// ===== Consulta: fInjecao =====
let
    Fonte = Parquet.Document(File.Contents(PastaDados & "fInjecao.parquet"))
in
    Fonte

// ===== Consulta: dPoco =====
let
    Fonte = Parquet.Document(File.Contents(PastaDados & "dPoco.parquet"))
in
    Fonte

// ===== Consulta: dCampo =====
let
    Fonte = Parquet.Document(File.Contents(PastaDados & "dCampo.parquet"))
in
    Fonte

// ===== Consulta: dInstalacao =====
let
    Fonte = Parquet.Document(File.Contents(PastaDados & "dInstalacao.parquet"))
in
    Fonte

// ===== Consulta: dCalendario =====
let
    Fonte = Parquet.Document(File.Contents(PastaDados & "dCalendario.parquet"))
in
    Fonte

// ===== Consulta: dEmpresa (versão 1.6) =====
let
    Fonte = Parquet.Document(File.Contents(PastaDados & "dEmpresa.parquet"))
in
    Fonte

// ===== Consulta: fParticipacao (versão 1.6) =====
let
    Fonte = Parquet.Document(File.Contents(PastaDados & "fParticipacao.parquet"))
in
    Fonte

// ===== Consulta: dCampoPadrao (versão 1.7) =====
let
    Fonte = Parquet.Document(File.Contents(PastaDados & "dCampoPadrao.parquet"))
in
    Fonte

// ===== Consulta: fPrevisao (versão 1.6) =====
let
    Fonte = Parquet.Document(File.Contents(PastaDados & "fPrevisao.parquet"))
in
    Fonte

// ===== Consulta: dBacia (versão 1.6) =====
let
    Fonte = Parquet.Document(File.Contents(PastaDados & "dBacia.parquet"))
in
    Fonte

// Relacionamentos (Exibição de modelo), todos 1 para muitos, filtro em direção única:
//   dCalendario[Data]        -> fProducao[Data]     e  fInjecao[Data]
//   dPoco[Poco]              -> fProducao[Poco]     e  fInjecao[Poco]
//   dCampo[Campo]            -> fProducao[Campo]    e  fInjecao[Campo]
//   dInstalacao[Instalacao]  -> fProducao[Instalacao] e fInjecao[Instalacao]
//   (1.6) dCalendario[Data]  -> fPrevisao[Data]     (a previsão usa o dia 01/01 de cada ano)
//   (1.6) dBacia[Bacia]      -> fPrevisao[Bacia]    e  dCampo[Bacia]
//   (1.6) dEmpresa[CNPJ]     -> fParticipacao[CNPJ]
//   (1.7) dCampoPadrao[CampoPadrao] -> dCampo[CampoPadrao]         (direção única)
//   (1.7) dCampoPadrao[CampoPadrao] -> fParticipacao[CampoPadrao]  (direção: AMBAS)
// dCampoPadrao é a ponte entre empresas e produção: o CampoPadrao se repete em dCampo
// (ex.: LULA e TUPI), por isso fParticipacao não se liga direto a dCampo. Com a direção
// "Ambas" nessa relação, um filtro de dEmpresa chega a fProducao:
//   dEmpresa -> fParticipacao -> dCampoPadrao -> dCampo -> fProducao
// Com uma empresa filtrada, [Óleo (m³)] soma a produção TOTAL dos campos em que ela tem
// participação. A parte da empresa é [Óleo Participação Empresa (m³)] (pasta 09. Empresas).
// Depois: marque dCalendario como tabela de datas (coluna Data) e ordene a coluna
// Mes pela coluna MesNum.
