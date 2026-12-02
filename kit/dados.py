"""Camada de dados: conexão DuckDB, vistas por unidade e tradução de filtros.

Regras de granularidade (aplicadas em SQL, uma única vez):

- ocorrência = (ano, id_num)
- pessoa     = (ano, pesid_num)
- veículo    = (ano, id_veiculo_num)
- causa      = (ano, id_num, causa_harmonizada, tipo_harmonizado)

A linha do CSV é envolvido × causa × tipo. Por isso somar `mortos` na tabela
bruta multiplica vítimas; nas vistas, contagens de vítimas são feitas sobre
pessoas distintas.

Nenhuma consulta carrega a base inteira: as vistas são preguiçosas e o DuckDB
faz pushdown de colunas e de partições (`ano IN (...)`).
"""
from __future__ import annotations

import re
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import duckdb

from . import dicionario
from .config import Fonte, hash_arquivo, resolver_fonte

UNIDADES = ("ocorrencia", "pessoa", "veiculo", "causa")
VISAO = {"ocorrencia": "ocorrencias", "pessoa": "pessoas",
         "veiculo": "veiculos", "causa": "causas"}
ROTULO_UNIDADE = {
    "ocorrencia": "ocorrência",
    "pessoa": "pessoa",
    "veiculo": "veículo",
    "causa": "ocorrência × causa",
}

# Nome exposto (dicionário) → coluna física nas vistas.
INTERNA = {
    "id": "id_num",
    "pesid": "pesid_num",
    "id_veiculo": "id_veiculo_num",
    "data_inversa": "data",
    "idade": "idade_num",
    "km": "km_num",
    "latitude": "latitude_num",
    "longitude": "longitude_num",
    "municipio": "municipio_limpo",
    "marca": "marca_limpa",
    "ano_fabricacao_veiculo": "ano_fabricacao",
    "tracado_via": "tracado_via_ordenado",
}

TEMPO = ["ano", "mes", "trimestre", "ano_mes", "dia_semana", "horario", "hora"]
LOCAL = ["uf", "br", "municipio", "regional", "delegacia", "uop", "km"]
OCORRENCIA = ["classificacao_acidente", "fase_dia", "sentido_via",
              "condicao_metereologica", "tipo_pista", "tracado_via", "uso_solo", "tem_moto"]
CAUSA = ["causa_harmonizada", "tipo_harmonizado", "causa_principal"]
PESSOA = ["idade", "faixa_etaria", "sexo", "tipo_envolvido", "estado_fisico"]
VEICULO = ["tipo_veiculo", "marca", "ano_fabricacao_veiculo", "idade_veiculo"]
MEDIDAS_PESSOA = ["mortos", "feridos_graves", "feridos_leves", "ilesos"]
MEDIDAS_OCORRENCIA = ["pessoas_n", "mortos_n", "feridos_graves_n",
                      "feridos_leves_n", "veiculos_n"]
COORDENADAS = ["latitude", "longitude"]

# Campos oferecidos por unidade de análise, na ordem em que a interface os mostra.
CAMPOS: dict[str, list[str]] = {
    "ocorrencia": TEMPO + LOCAL + OCORRENCIA + CAUSA + MEDIDAS_OCORRENCIA,
    "pessoa": TEMPO + LOCAL + ["idade", "faixa_etaria", "sexo", "tipo_envolvido",
                               "estado_fisico", "classificacao_acidente",
                               "fase_dia", "condicao_metereologica", "municipio"]
              + CAUSA + MEDIDAS_PESSOA,
    "veiculo": TEMPO + ["uf", "br", "municipio", "regional"] + VEICULO
               + ["classificacao_acidente", "fase_dia", "condicao_metereologica"],
    "causa": TEMPO + LOCAL + ["classificacao_acidente", "fase_dia",
                              "condicao_metereologica"] + CAUSA,
}

# Dono canônico de cada campo. Linhas que variam por causa/tipo pertencem a `causa`.
DONO: dict[str, str] = {}
for unidade in UNIDADES:
    for campo in CAMPOS[unidade]:
        DONO.setdefault(campo, unidade)
for campo in CAUSA + ["causa_acidente", "tipo_acidente", "ordem_tipo_acidente"]:
    DONO[campo] = "causa"
for campo in MEDIDAS_PESSOA + PESSOA:
    DONO[campo] = "pessoa"
for campo in VEICULO:
    DONO[campo] = "veiculo"
for campo in TEMPO + LOCAL + OCORRENCIA + MEDIDAS_OCORRENCIA + COORDENADAS + ["ano"]:
    DONO[campo] = "ocorrencia"
# Chaves e data: aparecem no catálogo e na completude, mas não como variável de
# análise (não têm distribuição interpretável).
for campo, unidade in (("id", "ocorrencia"), ("data_inversa", "ocorrencia"),
                       ("pesid", "pessoa"), ("id_veiculo", "veiculo")):
    DONO[campo] = unidade


def campo_sql(campo: str) -> str:
    """Coluna física correspondente ao nome do dicionário."""
    return INTERNA.get(campo, campo)


def dono(campo: str) -> str:
    try:
        return DONO[campo]
    except KeyError as erro:
        raise ValueError(f"Campo desconhecido: {campo}") from erro


def campos(unidade: str) -> list[str]:
    if unidade not in CAMPOS:
        raise ValueError(f"Unidade inválida: {unidade}")
    return list(CAMPOS[unidade])


CHAVES = {"id": "ocorrencia", "data_inversa": "ocorrencia",
          "pesid": "pessoa", "id_veiculo": "veiculo"}


def projetavel(campo: str, unidade: str) -> bool:
    """O campo existe no grão da unidade: própria, ocorrência 1:1 ou chave."""
    if campo in CHAVES:
        return CHAVES[campo] == unidade
    return unidade in CAMPOS and campo in campos_analisaveis(unidade)


def campos_analisaveis(unidade: str) -> list[str]:
    """Campos realmente projetáveis no grão da unidade.

    A lista de `CAMPOS` é a oferta da interface; aqui ficam apenas os campos cuja
    origem é a própria unidade ou está disponível por junção 1:1. Sem isso, um
    campo de causa apareceria na unidade ocorrência, onde ele se repete e
    multiplicaria a contagem.
    """
    if unidade not in CAMPOS:
        raise ValueError(f"Unidade inválida: {unidade}")
    disponiveis = []
    for campo in CAMPOS[unidade]:
        origem = DONO[campo]
        if origem == unidade:
            disponiveis.append(campo)
        elif origem == "ocorrencia" and unidade in ("pessoa", "veiculo", "causa"):
            disponiveis.append(campo)
        elif origem == "veiculo" and unidade == "pessoa":
            disponiveis.append(campo)
    return disponiveis


def rotulo_campo(campo: str) -> str:
    return dicionario.rotulo(campo)


@dataclass(frozen=True)
class Filtro:
    campo: str
    operador: str
    valor: object = None

    def __post_init__(self):
        if self.campo not in DONO:
            raise ValueError(f"Filtro em campo desconhecido: {self.campo}")
        if self.operador not in OPERADORES:
            raise ValueError(f"Operador inválido: {self.operador}")


OPERADORES = {"=", "!=", "in", "nao_in", ">", ">=", "<", "<=", "entre",
              "nulo", "nao_nulo", "contem", "comeca"}


def _condicao(campo: str, operador: str, valor, expressao: str | None = None) -> tuple[str, list]:
    coluna = expressao or campo_sql(campo)
    if operador == "nulo":
        return f"{coluna} IS NULL", []
    if operador == "nao_nulo":
        return f"{coluna} IS NOT NULL", []
    if operador in ("in", "nao_in"):
        valores = list(valor)
        if not valores:
            return ("false" if operador == "in" else "true"), []
        marcas = ", ".join("?" for _ in valores)
        conector = "IN" if operador == "in" else "NOT IN"
        return f"{coluna} {conector} ({marcas})", valores
    if operador == "entre":
        inicio, fim = valor
        return f"{coluna} BETWEEN ? AND ?", [inicio, fim]
    if operador == "contem":
        return f"lower(CAST({coluna} AS VARCHAR)) LIKE lower(?)", [f"%{valor}%"]
    if operador == "comeca":
        return f"lower(CAST({coluna} AS VARCHAR)) LIKE lower(?)", [f"{valor}%"]
    return f"{coluna} {operador} ?", [valor]


def _pai(unidade: str, filha: str) -> str:
    """Chave que liga uma unidade de análise a uma entidade externa."""
    if filha == "ocorrencia":
        return "id_num"
    if unidade == "pessoa" and filha == "veiculo":
        return "id_veiculo_num"
    if unidade == "veiculo" and filha == "pessoa":
        return "id_veiculo_num"
    return "id_num"


def filtros_sql(unidade: str, filtros: list[Filtro]) -> tuple[str, list]:
    """Traduz filtros em SQL, usando EXISTS quando a entidade é 1:N."""
    diretos: list[Filtro] = []
    externos: dict[str, list[Filtro]] = {}
    for filtro in filtros:
        origem = dono(filtro.campo)
        direto = origem == unidade or (
            origem == "ocorrencia" and unidade in ("pessoa", "veiculo", "causa")
        ) or (origem == "veiculo" and unidade == "pessoa")
        if direto:
            diretos.append(filtro)
        else:
            externos.setdefault(origem, []).append(filtro)

    partes: list[str] = []
    parametros: list = []
    for filtro in diretos:
        texto, valores = _condicao(filtro.campo, filtro.operador, filtro.valor,
                                   projecao(filtro.campo, unidade))
        partes.append(texto)
        parametros.extend(valores)
    for origem, grupo in externos.items():
        chave = _pai(unidade, origem)
        internos = []
        for filtro in grupo:
            texto, valores = _condicao(filtro.campo, filtro.operador, filtro.valor,
                                       f"d.{campo_sql(filtro.campo)}")
            internos.append(texto)
            parametros.extend(valores)
        partes.append(
            f"EXISTS (SELECT 1 FROM {VISAO[origem]} d WHERE d.ano = u.ano "
            f"AND d.{chave} = u.{chave} AND {' AND '.join(internos)})"
        )
    return " AND ".join(partes) if partes else "true", parametros


def de_unidade(unidade: str) -> str:
    """FROM lógico (alias u) com os atributos de outras entidades já disponíveis."""
    if unidade == "ocorrencia":
        return "ocorrencias u"
    if unidade == "causa":
        return "causas u LEFT JOIN ocorrencias o ON o.ano = u.ano AND o.id_num = u.id_num"
    if unidade == "veiculo":
        return "veiculos u LEFT JOIN ocorrencias o ON o.ano = u.ano AND o.id_num = u.id_num"
    if unidade == "pessoa":
        return ("pessoas u LEFT JOIN ocorrencias o ON o.ano = u.ano AND o.id_num = u.id_num "
                "LEFT JOIN veiculos v ON v.ano = u.ano AND v.id_veiculo_num = u.id_veiculo_num")
    raise ValueError(f"Unidade inválida: {unidade}")


def projecao(campo: str, unidade: str) -> str:
    """Expressão SQL de um campo, qualificando quando a origem difere da unidade."""
    origem = dono(campo)
    coluna = campo_sql(campo)
    if origem == unidade or origem == "ocorrencia":
        # ocorrência está sempre disponível (join 1:1 ou própria tabela)
        if origem == "ocorrencia" and unidade in ("pessoa", "veiculo", "causa"):
            return f"o.{coluna}"
        return f"u.{coluna}"
    if origem == "veiculo" and unidade == "pessoa":
        return f"v.{coluna}"
    return f"u.{coluna}"


def _views_sql(anos: list[int], fonte: Fonte) -> list[str]:
    """SQL das vistas. Usa a camada tratada quando disponível."""
    lista_anos = ", ".join(str(a) for a in anos)
    if fonte.tratada:
        caminho = str(fonte.arquivos[0]).replace("'", "''")
        linhas = (f"SELECT * FROM read_parquet('{caminho}') "
                  f"WHERE ano IN ({lista_anos})")
    else:
        arquivos = ", ".join(
            f"'{str(a).replace(chr(39), chr(39) * 2)}'" for a in fonte.arquivos
        )
        linhas = f"""
        WITH bruto AS (
            SELECT *, file_row_number + 1 AS linha
            FROM read_parquet([{arquivos}], file_row_number = true,
                              hive_partitioning = true)
            WHERE ano IN ({lista_anos})
        )
        SELECT
            ano, linha,
            try_cast(id AS BIGINT) AS id_num,
            try_cast(pesid AS BIGINT) AS pesid_num,
            try_cast(id_veiculo AS BIGINT) AS id_veiculo_num,
            try_cast(data_inversa AS DATE) AS data,
            dia_semana,
            try_cast(horario AS TIME) AS horario,
            uf,
            try_cast(br AS INTEGER) AS br,
            nullif(try_cast(replace(km, ',', '.') AS DOUBLE), 0) AS km_num,
            nullif(trim(municipio), '') AS municipio_limpo,
            causa_principal, causa_acidente,
            causa_acidente AS causa_harmonizada,
            try_cast(ordem_tipo_acidente AS INTEGER) AS ordem_tipo_acidente,
            tipo_acidente, tipo_acidente AS tipo_harmonizado,
            classificacao_acidente, fase_dia, sentido_via,
            condicao_metereologica, tipo_pista, tracado_via AS tracado_via_ordenado,
            uso_solo, tipo_veiculo,
            nullif(trim(marca), '') AS marca_limpa,
            nullif(trim(marca), '') AS fabricante_padrao,
            try_cast(ano_fabricacao_veiculo AS INTEGER) AS ano_fabricacao,
            tipo_envolvido, estado_fisico,
            CASE WHEN try_cast(idade AS INTEGER) BETWEEN 0 AND 110
                 THEN try_cast(idade AS INTEGER) END AS idade_num,
            sexo, try_cast(ilesos AS INTEGER) AS ilesos,
            try_cast(feridos_leves AS INTEGER) AS feridos_leves,
            try_cast(feridos_graves AS INTEGER) AS feridos_graves,
            try_cast(mortos AS INTEGER) AS mortos,
            CASE WHEN try_cast(replace(latitude, ',', '.') AS DOUBLE)
                      BETWEEN -34 AND 6
                  AND try_cast(replace(longitude, ',', '.') AS DOUBLE)
                      BETWEEN -74 AND -34
                 THEN try_cast(replace(latitude, ',', '.') AS DOUBLE) END AS latitude_num,
            CASE WHEN try_cast(replace(latitude, ',', '.') AS DOUBLE)
                      BETWEEN -34 AND 6
                  AND try_cast(replace(longitude, ',', '.') AS DOUBLE)
                      BETWEEN -74 AND -34
                 THEN try_cast(replace(longitude, ',', '.') AS DOUBLE) END AS longitude_num,
            regional, delegacia, uop,
            false AS f_idade_invalida, false AS f_ano_fab_invalido,
            false AS f_km_zero, false AS f_km_acima_snv,
            false AS f_coord_anomala, false AS f_coord_grau_inteiro,
            false AS f_condutor_menor_14, false AS f_marca_modelo_duplicado
        FROM bruto
        """

    return [
        f"CREATE OR REPLACE VIEW linhas AS {linhas}",
        # Uma linha por ocorrência; atributos da menor linha; vítimas por pessoa distinta.
        """
        CREATE OR REPLACE VIEW ocorrencias AS
        WITH base AS (SELECT * FROM linhas WHERE id_num IS NOT NULL),
        prim AS (
            SELECT ano, id_num, data, dia_semana, horario, uf, br, km_num,
                   municipio_limpo, classificacao_acidente, fase_dia, sentido_via,
                   condicao_metereologica, tipo_pista, tracado_via_ordenado, uso_solo,
                   latitude_num, longitude_num, regional, delegacia, uop
            FROM base
            QUALIFY row_number() OVER (
                PARTITION BY ano, id_num ORDER BY linha ASC NULLS LAST) = 1
        ),
        vitimas AS (
            SELECT ano, id_num,
                   count(DISTINCT pesid_num) AS pessoas_n,
                   count(DISTINCT pesid_num) FILTER (WHERE coalesce(mortos, 0) = 1) AS mortos_n,
                   count(DISTINCT pesid_num) FILTER (WHERE coalesce(feridos_graves, 0) = 1) AS feridos_graves_n,
                   count(DISTINCT pesid_num) FILTER (WHERE coalesce(feridos_leves, 0) = 1) AS feridos_leves_n
            FROM base GROUP BY 1, 2
        ),
        veiculos AS (
            SELECT ano, id_num, count(DISTINCT id_veiculo_num) AS veiculos_n
            FROM base WHERE id_veiculo_num IS NOT NULL GROUP BY 1, 2
        ),
        tipos AS (
            SELECT ano, id_num,
                   max(CASE WHEN tipo_veiculo = 'Motocicleta' THEN 1 ELSE 0 END) AS tem_moto
            FROM base GROUP BY 1, 2
        )
        SELECT p.*,
               coalesce(v.pessoas_n, 0) AS pessoas_n,
               coalesce(v.mortos_n, 0) AS mortos_n,
               coalesce(v.feridos_graves_n, 0) AS feridos_graves_n,
               coalesce(v.feridos_leves_n, 0) AS feridos_leves_n,
               coalesce(c.veiculos_n, 0) AS veiculos_n,
               coalesce(t.tem_moto, 0) AS tem_moto,
               CAST(EXTRACT(month FROM p.data) AS INTEGER) AS mes,
               CAST(EXTRACT(quarter FROM p.data) AS INTEGER) AS trimestre,
               CAST(EXTRACT(hour FROM p.horario) AS INTEGER) AS hora,
               strftime(p.data, '%Y%m') AS ano_mes
        FROM prim p
        LEFT JOIN vitimas v ON v.ano = p.ano AND v.id_num = p.id_num
        LEFT JOIN veiculos c ON c.ano = p.ano AND c.id_num = p.id_num
        LEFT JOIN tipos t ON t.ano = p.ano AND t.id_num = p.id_num
        """,
        # Uma linha por pessoa.
        """
        CREATE OR REPLACE VIEW pessoas AS
        WITH base AS (SELECT * FROM linhas WHERE pesid_num IS NOT NULL),
        prim AS (
            SELECT ano, pesid_num, id_num, id_veiculo_num, idade_num, sexo,
                   tipo_envolvido, estado_fisico, mortos, feridos_graves,
                   feridos_leves, ilesos, f_idade_invalida
            FROM base
            QUALIFY row_number() OVER (
                PARTITION BY ano, pesid_num ORDER BY linha ASC NULLS LAST) = 1
        )
        SELECT p.ano, p.pesid_num, p.id_num, p.id_veiculo_num, p.idade_num, p.sexo,
               p.tipo_envolvido, p.estado_fisico,
               coalesce(max(p.mortos), 0) AS mortos,
               coalesce(max(p.feridos_graves), 0) AS feridos_graves,
               coalesce(max(p.feridos_leves), 0) AS feridos_leves,
               coalesce(max(p.ilesos), 0) AS ilesos,
               p.f_idade_invalida,
               CASE WHEN p.idade_num IS NULL THEN NULL
                    WHEN p.idade_num < 18 THEN '0–17'
                    WHEN p.idade_num < 25 THEN '18–24'
                    WHEN p.idade_num < 35 THEN '25–34'
                    WHEN p.idade_num < 45 THEN '35–44'
                    WHEN p.idade_num < 55 THEN '45–54'
                    WHEN p.idade_num < 65 THEN '55–64'
                    ELSE '65+' END AS faixa_etaria
        FROM prim p
        GROUP BY ALL
        """,
        # Uma linha por veículo.
        """
        CREATE OR REPLACE VIEW veiculos AS
        WITH base AS (SELECT * FROM linhas WHERE id_veiculo_num IS NOT NULL),
        prim AS (
            SELECT ano, id_veiculo_num, id_num, tipo_veiculo, marca_limpa,
                   fabricante_padrao, ano_fabricacao
            FROM base
            QUALIFY row_number() OVER (
                PARTITION BY ano, id_veiculo_num
                ORDER BY linha ASC NULLS LAST) = 1
        )
        SELECT p.*,
               CASE WHEN p.ano_fabricacao IS NULL THEN NULL
                    ELSE p.ano - p.ano_fabricacao END AS idade_veiculo
        FROM prim p
        """,
        # Uma linha por ocorrência × causa harmonizada × tipo harmonizado.
        """
        CREATE OR REPLACE VIEW causas AS
        WITH base AS (SELECT * FROM linhas WHERE id_num IS NOT NULL)
        SELECT ano, id_num, causa_harmonizada, tipo_harmonizado,
               min(try_cast(ordem_tipo_acidente AS INTEGER)) AS ordem_tipo_acidente,
               max(CASE WHEN causa_principal = 'Sim' THEN 1 ELSE 0 END) = 1
                   AS causa_principal
        FROM base
        GROUP BY 1, 2, 3, 4
        """,
    ]


class Sessao:
    """Conexão DuckDB com as vistas do kit. Uso: `with Sessao() as s: ...`."""

    def __init__(self, anos: list[int] | None = None, fonte: str = "tratado",
                 threads: int = 2, versao: str | None = None):
        self.fonte = resolver_fonte(anos, usar_tratada=(fonte == "tratado"), versao=versao)
        self.fonte = Fonte(
            self.fonte.nome, self.fonte.anos, self.fonte.arquivos,
            self.fonte.tratada, self.fonte.avisos,
            tuple(hash_arquivo(arquivo) for arquivo in self.fonte.arquivos),
            self.fonte.versao,
        )
        self.con = duckdb.connect(config={"threads": threads})
        self.con.execute("SET memory_limit = '3GB'")
        self._criar_vistas()

    # -- ciclo de vida -----------------------------------------------------------
    def _criar_vistas(self) -> None:
        for sql in _views_sql(list(self.fonte.anos), self.fonte):
            self.con.execute(sql)

    def fechar(self) -> None:
        self.con.close()

    def __enter__(self) -> "Sessao":
        return self

    def __exit__(self, *_) -> None:
        self.fechar()

    # -- execução ----------------------------------------------------------------
    def executar(self, sql: str, parametros: list | None = None, *, max_linhas: int | None = None):
        resultado = self.con.execute(sql, parametros or [])
        colunas = [d[0] for d in resultado.description]
        linhas = resultado.fetchall() if max_linhas is None else resultado.fetchmany(max_linhas)
        return colunas, linhas

    def um(self, sql: str, parametros: list | None = None):
        linha = self.con.execute(sql, parametros or []).fetchone()
        return linha[0] if linha else None

    def contar(self, tabela: str, filtros: list[Filtro] | None = None) -> int:
        if tabela not in UNIDADES:
            raise ValueError(f"Unidade inválida: {tabela}")
        onde, params = filtros_sql(tabela, filtros or [])
        return int(self.um(f"SELECT count(*) FROM {VISAO[tabela]} u WHERE {onde}", params))

    def colunas(self, unidade: str) -> list[tuple[str, str]]:
        return self.con.execute(f"DESCRIBE {VISAO[unidade]}").fetchall()

    def distintos(self, campo: str, unidade: str, limite: int = 500,
                  busca: str = "") -> list:
        origem = dono(campo)
        if origem != unidade and not (
            origem == "ocorrencia" and unidade in ("pessoa", "veiculo", "causa")
        ):
            unidade = origem
        coluna = projecao(campo, unidade)
        valores = self.con.execute(
            f"SELECT DISTINCT {coluna} AS v FROM {de_unidade(unidade)} "
            f"WHERE {coluna} IS NOT NULL AND contains("
            f"strip_accents(lower(CAST({coluna} AS VARCHAR))), strip_accents(lower(?))) "
            f"ORDER BY 1 LIMIT {int(limite)}", [busca]
        ).fetchall()
        return [v[0] for v in valores]

    def tabela(self, unidade: str, campos: list[str], filtros: list[Filtro] | None = None,
               limite: int = 200) -> tuple[list[str], list[tuple], str, list]:
        """Amostra de linhas no grão da unidade (explorador de dados)."""
        if unidade not in UNIDADES:
            raise ValueError(f"Unidade inválida: {unidade}")
        colunas = [c for c in campos if c in DONO]
        if not colunas:
            raise ValueError("Selecione ao menos um campo")
        sql_colunas = ", ".join(f"{projecao(c, unidade)} AS \"{c}\"" for c in colunas)
        onde, params = filtros_sql(unidade, filtros or [])
        sql = (f"SELECT {sql_colunas} FROM {de_unidade(unidade)} "
               f"WHERE {onde} ORDER BY u.ano, {projecao(colunas[0], unidade)} "
               f"LIMIT {int(limite)}")
        resultado = self.con.execute(sql, params)
        return ([d[0] for d in resultado.description], resultado.fetchall(), sql, params)


def validar_sql_livre(sql: str) -> str:
    """Aceita apenas uma consulta de leitura (SELECT/WITH), sem comandos de escrita."""
    texto = sql.strip().rstrip(";")
    if not texto:
        raise ValueError("Consulta vazia")
    if re.search(r";", texto):
        raise ValueError("Envie apenas uma consulta por vez")
    proibidos = r"\b(insert|update|delete|create|drop|alter|attach|detach|copy|install|load|pragma|export|import)\b"
    if re.search(proibidos, texto, re.IGNORECASE):
        raise ValueError("A consulta livre aceita apenas leitura (SELECT/WITH)")
    if not re.match(r"^\s*(select|with|describe|summarize)\b", texto, re.IGNORECASE):
        raise ValueError("A consulta deve começar com SELECT ou WITH")
    return texto


@contextmanager
def abrir(anos=None, fonte="tratado"):
    sessao = Sessao(anos=anos, fonte=fonte)
    try:
        yield sessao
    finally:
        sessao.fechar()


def fonte_local(anos=None) -> Fonte:
    """Atalho para inspeção da fonte sem abrir conexão analítica."""
    return resolver_fonte(anos)
