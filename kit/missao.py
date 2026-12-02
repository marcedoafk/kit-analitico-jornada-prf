"""Executa a rotina original de tratamento em uma versão isolada."""
from __future__ import annotations

import csv
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import duckdb


def reproduzir(anos: list[int], origem: Path, destino: Path) -> Path:
    from kit import config

    origem = origem.resolve()
    atividade = config.RAIZ.parent / "atividade2"
    if not (atividade / "preparacao.py").is_file():
        raise ValueError("O código original da Missão 3 não foi encontrado em atividade2.")
    anos = sorted(set(anos))
    if not anos or not set(anos) <= set(range(2017, 2026)):
        raise ValueError("Selecione anos da PRF entre 2017 e 2025.")
    fontes = {f"acidentes{ano}_todas_causas_tipos.csv" for ano in anos}
    hashes = {nome: config.hash_arquivo(origem / nome) for nome in sorted(fontes)}
    arquivos_codigo = [atividade / "preparacao.py", *sorted((atividade / "prf").glob("*.py")),
                      atividade / "referencias" / "dnit_snv_por_br_uf.csv", Path(__file__)]
    codigo = {str(p.relative_to(config.RAIZ.parent)): config.hash_arquivo(p) for p in arquivos_codigo}
    destino = destino.resolve()
    destino.mkdir(parents=True, exist_ok=True)
    agora = datetime.now(timezone.utc)
    versao = destino / f"{agora:%Y%m%d-%H%M%S}_{uuid4().hex[:8]}"
    with TemporaryDirectory(dir=destino, prefix=".tratamento-") as pasta:
        trabalho = Path(pasta)
        produtos = trabalho / "versao"
        produtos.mkdir()
        subprocess.run([sys.executable, str(Path(__file__).resolve()), str(atividade),
                        str(origem), str(trabalho), *map(str, anos)], check=True,
                       capture_output=True, text=True)
        if any(config.hash_arquivo(origem / nome) != esperado for nome, esperado in hashes.items()):
            raise ValueError("Os CSVs mudaram durante o processamento; repita a importação.")
        manifesto = {
            "anos": anos, "csv_sha256": hashes, "rotina_sha256": codigo,
            "duckdb": duckdb.__version__, "gerado_em": agora.isoformat(),
            "produtos_sha256": {p.name: config.hash_arquivo(p) for p in sorted(produtos.iterdir())},
        }
        (produtos / "manifesto.json").write_text(json.dumps(manifesto, indent=2), encoding="utf-8")
        produtos.rename(versao)
    return versao


def _gerar(atividade: Path, origem: Path, trabalho: Path, anos: tuple[int, ...]) -> None:
    sys.path.insert(0, str(atividade))
    import preparacao
    from prf import config, consistencia, tratamento, vistas

    config.DIR_DADOS = origem
    config.ANOS = anos
    versao = trabalho / "versao"
    with duckdb.connect(str(trabalho / "processamento.duckdb"), config={"threads": 2}) as con:
        con.execute("SET memory_limit = '3GB'")
        preparacao.carregar(con)
        vistas.criar(con)
        consistencia.avaliar(con)
        tratamento.criar(con, str(atividade / "referencias" / "dnit_snv_por_br_uf.csv"))
        con.execute("COPY (SELECT * FROM tratado ORDER BY ano, linha) TO ? (FORMAT PARQUET, COMPRESSION zstd)",
                    [str(versao / "base_tratada.parquet")])
        con.execute("""COPY (SELECT regra, unidade, ano, chave, linha, natureza, ressalva
                             FROM avaliacao WHERE inconsistente ORDER BY ano, regra, chave, linha)
                       TO ? (FORMAT CSV, DELIMITER ';', HEADER)""", [str(versao / "sinalizadores.csv")])
        con.execute("""COPY (
            WITH repeticoes AS (
                SELECT * EXCLUDE (linha), count(*) AS n FROM bruto GROUP BY ALL HAVING count(*) > 1
            ), duplicadas AS (
                SELECT ano, sum(n - 1) AS duplicadas_exatas FROM repeticoes GROUP BY ano
            ), inconsistencias AS (
                SELECT ano, count(*) AS sinalizadores FROM avaliacao WHERE inconsistente GROUP BY ano
            ), volumes AS (
                SELECT ano, count(*) AS linhas FROM bruto GROUP BY ano
            )
            SELECT volumes.ano, linhas, coalesce(duplicadas_exatas, 0) AS duplicadas_exatas,
                   coalesce(sinalizadores, 0) AS sinalizadores
            FROM volumes LEFT JOIN duplicadas USING (ano) LEFT JOIN inconsistencias USING (ano)
            ORDER BY volumes.ano
        ) TO ? (FORMAT CSV, DELIMITER ';', HEADER)""", [str(versao / "diagnostico.csv")])
    with (versao / "regras_tratamento.csv").open("w", encoding="utf-8", newline="") as arquivo:
        escritor = csv.writer(arquivo, delimiter=";")
        escritor.writerow(("regra", "acao", "justificativa"))
        escritor.writerows(tratamento.REGRAS_TRATAMENTO)


if __name__ == "__main__":
    _gerar(*(Path(p) for p in sys.argv[1:4]), tuple(map(int, sys.argv[4:])))
