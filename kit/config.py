"""Caminhos, fontes e versões do kit analítico.

Fonte canônica de análise: a base tratada da Jornada (`base_tratada.parquet`),
que já aplica as regras T01–T12. Quando ela não existe, o kit deriva a camada
de análise a partir dos Parquets anuais do depósito local, registrando a
diferença na evidência. A base bruta (texto original) fica disponível para
catálogo e validação.
"""
from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DEPOSITO = Path(os.environ.get("KIT_DEPOSITO", RAIZ / "parquet"))
TRATADO = Path(os.environ.get("KIT_TRATADO", RAIZ.parent / "base_tratada" / "base_tratada.parquet"))
RESULTADOS = Path(os.environ.get("KIT_RESULTADOS", RAIZ / "resultados"))
GEO = Path(os.environ.get("KIT_GEO", RAIZ / "dados" / "geo" / "uf_brasil.geojson"))
CSV_PRF = RAIZ.parent / "dados" / "acidentes_todas_causas_tipos"
CONJUNTO = "todas_causas_tipos"
DICIONARIO_PRF = "https://www.gov.br/prf/pt-br/acesso-a-informacao/dados-abertos/dicionario-acidentes"

VERSAO = "1.0.0"


def _hash_codigo() -> str:
    """Hash do código-fonte do pacote: identifica a versão lógica do kit."""
    digest = hashlib.sha256()
    for arquivo in sorted((RAIZ / "kit").glob("*.py")):
        digest.update(arquivo.name.encode())
        digest.update(arquivo.read_bytes())
    return digest.hexdigest()[:16]


HASH_CODIGO = _hash_codigo()


def hash_arquivo(caminho: Path, bloco: int = 1 << 20) -> str:
    """SHA-256 de um arquivo, sem carregá-lo inteiro na memória."""
    digest = hashlib.sha256()
    with Path(caminho).open("rb") as entrada:
        for pedaco in iter(lambda: entrada.read(bloco), b""):
            digest.update(pedaco)
    return digest.hexdigest()


@dataclass(frozen=True)
class Fonte:
    """Origem de dados resolvida, com anos e arquivos efetivamente usados."""

    nome: str
    anos: tuple[int, ...]
    arquivos: tuple[Path, ...]
    tratada: bool
    avisos: tuple[str, ...] = field(default_factory=tuple)
    hashes: tuple[str, ...] = field(default_factory=tuple)
    versao: str | None = None

    def descricao(self) -> dict:
        return {
            "fonte": self.nome,
            "anos": list(self.anos),
            "arquivos": [a.name for a in self.arquivos],
            "tratada": self.tratada,
            "avisos": list(self.avisos),
            "sha256_parquet": dict(zip((a.name for a in self.arquivos), self.hashes)),
            "versao_importacao": self.versao,
        }


def anos_disponiveis() -> list[int]:
    """Anos com manifesto de importação válido no depósito local."""
    anos = []
    for manifesto in DEPOSITO.glob(f"{CONJUNTO}/ano=*/fonte.json"):
        try:
            anos.append(int(manifesto.parent.name.split("=")[1]))
        except ValueError:
            continue
    return sorted(anos)


def pasta_importacoes() -> Path:
    return RESULTADOS / "importacoes"


def arquivo_tratado(versao: str | None = None) -> Path:
    if versao is None:
        return TRATADO
    if not re.fullmatch(r"\d{8}-\d{6}_[a-f0-9]{8}", versao):
        raise ValueError("Versão de importação inválida.")
    caminho = pasta_importacoes() / versao / "base_tratada.parquet"
    if not caminho.is_file() or not caminho.with_name("manifesto.json").is_file():
        raise ValueError(f"Versão de importação indisponível: {versao}")
    return caminho


def anos_tratados(versao: str | None = None) -> list[int]:
    """Anos presentes na base tratada, se ela existir."""
    caminho = arquivo_tratado(versao)
    if not caminho.exists():
        return []
    import duckdb

    with duckdb.connect(config={"threads": 1}) as db:
        linhas = db.execute(
            "SELECT DISTINCT ano FROM read_parquet(?) ORDER BY ano", [str(caminho)]
        ).fetchall()
    return [int(r[0]) for r in linhas if r[0] is not None]


def resolver_fonte(anos: list[int] | None = None, usar_tratada: bool = True,
                   versao: str | None = None) -> Fonte:
    """Escolhe a camada de análise e valida a cobertura dos anos pedidos."""
    avisos: list[str] = []
    if usar_tratada and arquivo_tratado(versao).exists():
        disponiveis = anos_tratados(versao)
        pedidos = sorted(set(anos)) if anos else disponiveis
        faltam = [a for a in pedidos if a not in disponiveis]
        if faltam:
            raise ValueError(f"Ano(s) sem cobertura na base tratada: {faltam}")
        return Fonte("tratado", tuple(pedidos), (arquivo_tratado(versao),), True,
                     ("Camada tratada da Jornada (regras T01–T12).",), versao=versao)

    disponiveis = anos_disponiveis()
    if not disponiveis:
        raise ValueError("Nenhuma base importada. Rode: python jornada.py importar 2017 ... 2025")
    pedidos = sorted(set(anos)) if anos else disponiveis
    faltam = [a for a in pedidos if a not in disponiveis]
    if faltam:
        raise ValueError(f"Ano(s) sem importação no depósito: {faltam}")
    arquivos = []
    for ano in pedidos:
        pasta = DEPOSITO / CONJUNTO / f"ano={ano}"
        manifesto = pasta / "fonte.json"
        if not manifesto.exists():
            raise ValueError(f"Manifesto ausente em {pasta}")
        import json

        dados = json.loads(manifesto.read_text())
        caminho = pasta / dados["parquet"]
        if not caminho.exists():
            raise ValueError(f"Parquet ausente: {caminho}")
        arquivos.append(caminho)
    if usar_tratada:
        avisos.append("Base tratada ausente: derivação parcial do bruto, sem harmonização T08 "
                      "e sem as correções e sinalizações completas de T01–T12.")
    else:
        avisos.append("Derivação parcial do bruto; as regras T01–T12 da Jornada não são aplicadas integralmente.")
    return Fonte("bruto_derivado", tuple(pedidos), tuple(arquivos), False, tuple(avisos))
