"""Evidência e reprodutibilidade.

Cada análise publicada vira uma pasta com consulta SQL, parâmetros, resultado
CSV, gráfico PNG e um JSON com fonte, hashes, versões, notas e limitações.
`verificar` reexecuta a consulta registrada e compara o resultado com o CSV,
provando que o número pode ser reproduzido.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

import duckdb

from . import config
from .dados import Sessao, _views_sql, validar_sql_livre
from .modelo import Resultado


def slug(texto: str, limite: int = 48) -> str:
    normalizado = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    normalizado = re.sub(r"[^a-zA-Z0-9]+", "-", normalizado).strip("-").lower()
    return (normalizado or "analise")[:limite]


def metadados(sessao: Sessao) -> dict:
    return {
        "kit": config.VERSAO,
        "codigo_hash": config.HASH_CODIGO,
        "duckdb": duckdb.__version__,
        "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "fonte": sessao.fonte.descricao(),
    }


def publicar(resultado: Resultado, sessao: Sessao | None = None,
             destino: Path | None = None, grafico: bool = True,
             nome: str | None = None) -> Path:
    if sessao is not None:
        fonte = resultado.fonte
        atual = sessao.fonte.descricao()
        chaves = ("anos", "tratada", "arquivos", "sha256_parquet", "versao_importacao")
        if any(fonte.get(chave) != atual.get(chave) for chave in chaves):
            camada = "tratado" if fonte.get("tratada") else "bruto"
            with Sessao(anos=resultado.anos, fonte=camada,
                        versao=fonte.get("versao_importacao")) as original:
                if any(fonte.get(chave) != original.fonte.descricao().get(chave) for chave in chaves):
                    raise ValueError("A base da análise mudou. Recalcule antes de publicar.")
                return publicar(resultado, original, destino, grafico, nome)
        problema = _conferir_arquivos(fonte, sessao.fonte.arquivos)
        if problema:
            raise ValueError(problema)

    base = Path(destino) if destino else config.RESULTADOS
    carimbo = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    pasta = base / f"{carimbo}_{slug(nome or resultado.titulo)}"
    pasta.mkdir(parents=True)

    resultado.para_csv(pasta / "resultado.csv")
    (pasta / "consulta.sql").write_text(resultado.sql + "\n", encoding="utf-8")
    (pasta / "parametros.json").write_text(
        json.dumps(resultado.parametros, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8")
    meta = dict(resultado.evidencia())
    arquivos = [pasta / "resultado.csv", pasta / "consulta.sql", pasta / "parametros.json"]
    if sessao is not None:
        consultas = {"consulta": (resultado.sql, resultado.parametros), **resultado.consultas_auxiliares}
        for chave, (sql, parametros) in consultas.items():
            arquivo = pasta / f"{chave}.csv"
            colunas, linhas = sessao.executar(sql, parametros)
            with arquivo.open("w", newline="", encoding="utf-8") as saida:
                escritor = csv.writer(saida)
                escritor.writerow(colunas)
                escritor.writerows(linhas)
            arquivos.append(arquivo)
        meta["execucao"] = metadados(sessao)
    meta["sha256_artefatos"] = {arquivo.name: config.hash_arquivo(arquivo) for arquivo in arquivos}
    (pasta / "evidencia.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    if grafico:
        try:
            from . import graficos

            graficos.salvar(resultado, pasta / "grafico.png")
        except Exception as erro:  # gráfico é opcional; a evidência não depende dele
            (pasta / "grafico.log").write_text(f"gráfico não gerado: {erro}\n", encoding="utf-8")

    _registrar_indice(pasta, resultado, base)
    return pasta


def _registrar_indice(pasta: Path, resultado: Resultado, base: Path) -> None:
    indice = base / "indice.jsonl"
    indice.parent.mkdir(parents=True, exist_ok=True)
    linha = {
        "pasta": pasta.name,
        "titulo": resultado.titulo,
        "tipo": resultado.tipo,
        "unidade": resultado.unidade,
        "variavel": resultado.variavel,
        "n": resultado.n,
        "criado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    with indice.open("a", encoding="utf-8") as saida:
        saida.write(json.dumps(linha, ensure_ascii=False) + "\n")


def listar(base: Path | None = None, incluir_removidas: bool = False) -> list[dict]:
    """Índice das evidências publicadas; por padrão, só as que ainda existem."""
    base = Path(base or config.RESULTADOS)
    indice = base / "indice.jsonl"
    itens: list[dict] = []
    if indice.exists():
        for linha in indice.read_text(encoding="utf-8").splitlines():
            try:
                item = json.loads(linha)
            except json.JSONDecodeError:
                continue
            item["existe"] = (base / str(item.get("pasta", ""))).is_dir()
            itens.append(item)
    if not incluir_removidas:
        itens = [item for item in itens if item["existe"]]
    return itens


def ler(pasta: Path) -> dict:
    pasta = Path(pasta)
    evidencias = json.loads((pasta / "evidencia.json").read_text(encoding="utf-8"))
    evidencias["_pasta"] = str(pasta)
    evidencias["_consulta"] = (pasta / "consulta.sql").read_text(encoding="utf-8")
    evidencias["_parametros"] = json.loads((pasta / "parametros.json").read_text())
    return evidencias


def resultado_publicado(pasta: Path) -> Resultado:
    dados = ler(pasta)
    with (pasta / "resultado.csv").open(encoding="utf-8", newline="") as arquivo:
        colunas = next(csv.reader(arquivo), [])
    linhas = [tuple(linha.get(coluna) for coluna in colunas) for linha in dados["resultado"]]
    return Resultado(titulo=dados["titulo"], tipo=dados["tipo"], colunas=colunas, linhas=linhas,
                     unidade=dados["unidade"], anos=dados["anos"], sql=dados["_consulta"],
                     parametros=dados["_parametros"], variavel=dados.get("variavel"), n=dados["n"],
                     notas=dados["notas"], limitacoes=dados["limitacoes"], dados=dados["dados"],
                     fonte=dados["fonte"], consultas_auxiliares=dados.get("consultas_auxiliares", {}))


def verificar(pasta: Path) -> dict:
    """Reexecuta as consultas registradas e confere os artefatos publicados."""
    pasta = Path(pasta)
    if not (pasta / "consulta.csv").exists():
        return {"ok": False, "motivo": "evidência publicada sem consulta.csv"}
    evidencia = json.loads((pasta / "evidencia.json").read_text(encoding="utf-8"))
    for nome, digest in evidencia.get("sha256_artefatos", {}).items():
        arquivo = pasta / Path(nome).name
        if not arquivo.is_file() or config.hash_arquivo(arquivo) != digest:
            return {"ok": False, "motivo": f"Artefato ausente ou alterado: {nome}"}
    sql = (pasta / "consulta.sql").read_text(encoding="utf-8").strip()
    parametros = json.loads((pasta / "parametros.json").read_text())
    consultas = {"consulta": (sql, parametros), **evidencia.get("consultas_auxiliares", {})}

    with duckdb.connect(config={"threads": 2}) as db:
        problema = _abrir_fonte(db, evidencia)
        if problema is not None:
            return {"ok": False, "motivo": problema}
        divergencias = []
        for nome, (texto, valores) in consultas.items():
            resultado = db.execute(validar_sql_livre(texto), valores)
            colunas = [d[0] for d in resultado.description]
            linhas = resultado.fetchall()
            arquivo = pasta / f"{Path(nome).name}.csv"
            divergencias.extend(f"{nome}: {d}" for d in _comparar_csv(arquivo, colunas, linhas))
            if nome == "consulta":
                principal = (colunas, linhas)
    colunas, linhas = principal
    return {
        "ok": not divergencias,
        "linhas": len(linhas),
        "colunas": colunas,
        "consultas_verificadas": list(consultas),
        "divergencias": divergencias[:5],
        "hash_resultado": _hash_registros(colunas, linhas),
        "hash_csv": _hash_arquivo(pasta / "consulta.csv"),
    }


def _comparar_csv(arquivo: Path, colunas: list[str], linhas: list[tuple]) -> list[str]:
    if not arquivo.is_file():
        return ["CSV de consulta ausente"]
    with arquivo.open(encoding="utf-8", newline="") as entrada:
        leitor = csv.reader(entrada)
        cabecalho = next(leitor, [])
        registros = list(leitor)

    divergencias = []
    if colunas != cabecalho:
        divergencias.append(f"colunas: {colunas} ≠ {cabecalho}")
    for i, (nova, salva) in enumerate(zip(linhas, registros)):
        if len(nova) != len(salva) or not all(_valor_confere(v, s) for v, s in zip(nova, salva)):
            divergencias.append(f"linha {i + 1}: {nova} ≠ {salva}")
            if len(divergencias) > 3:
                break
    if len(linhas) != len(registros):
        divergencias.append(f"{len(linhas)} linhas novas vs {len(registros)} salvas")

    return divergencias


def _valor_confere(valor, salvo: str) -> bool:
    if ("" if valor is None else str(valor)) == salvo:
        return True
    if not isinstance(valor, float):
        return False
    try:
        return math.isclose(valor, float(salvo), rel_tol=1e-12, abs_tol=1e-12)
    except ValueError:
        return False


def _conferir_arquivos(fonte: dict, arquivos: tuple[Path, ...]) -> str | None:
    if fonte.get("arquivos") != [arquivo.name for arquivo in arquivos]:
        return "Arquivos locais diferentes dos registrados na evidência."
    hashes = fonte.get("sha256_parquet", {})
    for arquivo in arquivos:
        esperado = hashes.get(arquivo.name)
        if esperado and config.hash_arquivo(arquivo) != esperado:
            return f"Parquet alterado desde a análise: {arquivo.name}"
    return None


def _abrir_fonte(db, evidencia: dict):
    """Reconstrói as vistas necessárias para reexecutar a consulta registrada."""
    fonte = evidencia.get("fonte", {})
    if not fonte:
        return "evidência sem referência de fonte"
    anos = fonte.get("anos") or []
    tratada = fonte.get("tratada", True)
    try:
        from .config import resolver_fonte

        resolvida = resolver_fonte(anos, usar_tratada=tratada, versao=fonte.get("versao_importacao"))
    except Exception as erro:  # fonte removida: não é possível reproduzir
        return f"fonte indisponível: {erro}"
    problema = _conferir_arquivos(fonte, resolvida.arquivos)
    if problema:
        return problema
    for sql in _views_sql(list(resolvida.anos), resolvida):
        db.execute(sql)
    return None


def _hash_registros(colunas: list[str], linhas: list[tuple]) -> str:
    digest = hashlib.sha256()
    digest.update("|".join(colunas).encode())
    for linha in linhas:
        digest.update("|".join("" if v is None else str(v) for v in linha).encode())
    return digest.hexdigest()[:16]


def _hash_arquivo(caminho: Path) -> str:
    digest = hashlib.sha256()
    with caminho.open("rb") as entrada:
        for bloco in iter(lambda: entrada.read(1 << 20), b""):
            digest.update(bloco)
    return digest.hexdigest()[:16]
