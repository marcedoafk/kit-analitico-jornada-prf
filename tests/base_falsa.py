"""Base sintética mínima para os testes do kit.

Reproduz o esquema que as vistas consomem, com valores escolhidos à mão para
que média, mediana, quartis, desvio-padrão e somas de classes tenham resultado
conhecido. Também replica uma pessoa em duas linhas (causas diferentes) para
provar que a contagem por pessoa não infla.
"""
from __future__ import annotations

from pathlib import Path

import duckdb

# ano, linha, id, pesid, idade, sexo, estado_fisico, tipo_envolvido, mortos,
# feridos_graves, feridos_leves, ilesos, id_veiculo, tipo_veiculo, causa
LINHAS = [
    (2025, 1, 101, 1, 10, "Masculino", "Ileso", "Condutor", 0, 0, 0, 1, 1001, "Automóvel", "A"),
    (2025, 2, 101, 2, 20, "Feminino", "Lesões Leves", "Passageiro", 0, 0, 1, 0, 1002, "Motocicleta", "A"),
    (2025, 3, 101, 3, 30, "Masculino", "Lesões Graves", "Pedestre", 0, 1, 0, 0, None, None, "A"),
    (2025, 4, 101, 4, 40, "Feminino", "Óbito", "Passageiro", 1, 0, 0, 0, 1002, "Motocicleta", "A"),
    # mesma pessoa 4, outra causa: linha do CSV duplicada, pessoa não.
    (2025, 5, 101, 4, 40, "Feminino", "Óbito", "Passageiro", 1, 0, 0, 0, 1002, "Motocicleta", "B"),
    (2025, 6, 102, 5, 50, "Masculino", "Ileso", "Condutor", 0, 0, 0, 1, 1003, "Caminhão", "A"),
    (2025, 7, 102, 6, 60, "Feminino", "Lesões Leves", "Passageiro", 0, 0, 1, 0, 1003, "Caminhão", "A"),
    (2025, 8, 102, 7, 70, "Masculino", "Óbito", "Condutor", 1, 0, 0, 0, 1004, "Automóvel", "A"),
    (2025, 9, 102, 8, 80, None, "Óbito", "Pedestre", 1, 0, 0, 0, None, None, "A"),
    (2025, 10, 102, 9, None, "Masculino", "Ileso", "Testemunha", 0, 0, 0, 1, None, None, "A"),
]


def criar(destino: Path) -> Path:
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect() as db:
        db.execute("""
            CREATE TABLE p (
                ano INTEGER, linha INTEGER, id INTEGER, pesid INTEGER, idade INTEGER,
                sexo VARCHAR, estado VARCHAR, envolvido VARCHAR, morto INTEGER,
                fg INTEGER, fl INTEGER, ileso INTEGER, idv INTEGER, tipov VARCHAR,
                causa VARCHAR)
        """)
        db.executemany("INSERT INTO p VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       LINHAS)
        db.execute(f"""
            COPY (
                SELECT ano,
                       linha AS linha,
                       CAST(id AS BIGINT) AS id_num,
                       CAST(pesid AS BIGINT) AS pesid_num,
                       CAST(idv AS BIGINT) AS id_veiculo_num,
                       DATE '2025-03-10' + (id - 101) AS data,
                       'Segunda-feira' AS dia_semana,
                       TIME '08:30:00' AS horario,
                       CASE WHEN id = 101 THEN 'CE' ELSE 'SP' END AS uf,
                       116 AS br,
                       12.5 AS km_num,
                       'Fortaleza' AS municipio_limpo,
                       CASE WHEN id = 101 THEN 'Com Vítimas Feridas'
                            ELSE 'Com Vítimas Fatais' END AS classificacao_acidente,
                       'Pleno dia' AS fase_dia,
                       'Crescente' AS sentido_via,
                       'Céu claro' AS condicao_metereologica,
                       'Simples' AS tipo_pista,
                       'Reta' AS tracado_via_ordenado,
                       'Não' AS uso_solo,
                       -3.7 AS latitude_num,
                       -38.5 AS longitude_num,
                       'CE' AS regional,
                       'Fortaleza' AS delegacia,
                       'Fortaleza' AS uop,
                       CASE WHEN causa = 'A' THEN 'Sim' ELSE 'Não' END AS causa_principal,
                       causa AS causa_acidente,
                       causa AS causa_harmonizada,
                       1 AS ordem_tipo_acidente,
                       'Colisão' AS tipo_acidente,
                       'Colisão' AS tipo_harmonizado,
                       tipov AS tipo_veiculo,
                       'VW' AS marca_limpa,
                       'VW' AS fabricante_padrao,
                       2015 AS ano_fabricacao,
                       envolvido AS tipo_envolvido,
                       estado AS estado_fisico,
                       idade AS idade_num,
                       sexo,
                       ileso AS ilesos,
                       fl AS feridos_leves,
                       fg AS feridos_graves,
                       morto AS mortos,
                       false AS f_idade_invalida,
                       false AS f_ano_fab_invalido,
                       false AS f_km_zero,
                       false AS f_km_acima_snv,
                       false AS f_coord_anomala,
                       false AS f_coord_grau_inteiro,
                       false AS f_condutor_menor_14,
                       false AS f_marca_modelo_duplicado
                FROM p
            ) TO '{destino}' (FORMAT PARQUET)
        """)
    return destino
