"""Consulta local, por página física do PDF. Não requer embeddings nem API."""
import os
import subprocess
import unicodedata
from functools import lru_cache
from pathlib import Path

from .config import RAIZ


def normalizar(texto):
    return "".join(c for c in unicodedata.normalize("NFKD", texto.casefold())
                   if not unicodedata.combining(c))


def arquivos():
    padrao = RAIZ / "acervo" if (RAIZ / "acervo").is_dir() else RAIZ.parent.parent
    pasta = Path(os.environ.get("KIT_AULAS", padrao))
    encontrados = {}
    for unidade, prefixo, identificador in (
        (3, "Aula 3.", "aula3"), (4, "Unidade 4", "ua4"),
        *((5, f"Aula {i}.", f"aula{i}") for i in range(4, 8)),
    ):
        candidatos = sorted(pasta.glob(f"UA{unidade}*/{prefixo}*.pdf"))
        if len(candidatos) == 1:
            encontrados[identificador] = candidatos[0]
    return encontrados


@lru_cache(maxsize=6)
def paginas(arquivo, modificacao):
    try:
        texto = subprocess.check_output(["pdftotext", "-layout", "-enc", "UTF-8", str(arquivo), "-"],
                                       timeout=60).decode("utf-8")
    except (OSError, subprocess.SubprocessError) as erro:
        raise ValueError("Não foi possível extrair a aula com pdftotext (Poppler).") from erro
    return texto.removesuffix("\f").split("\f")


def consultar(aula, pagina, busca):
    fontes = arquivos()
    if not fontes:
        raise ValueError("Acervo não instalado. Configure KIT_AULAS com a pasta que contém UA3, UA4 e UA5.")
    if aula is not None and aula not in fontes:
        raise ValueError("Aula não encontrada. Consulte sem parâmetros para listar os identificadores.")
    if pagina is not None and (not aula or busca):
        raise ValueError("Para ler uma página, informe aula e página, sem busca.")
    termos = normalizar(busca or "").split()
    resultados = []
    for chave, arquivo in fontes.items():
        if aula and chave != aula:
            continue
        textos = paginas(arquivo, arquivo.stat().st_mtime_ns)
        ref = {"aula": chave, "pdf": arquivo.name, "total_paginas": len(textos)}
        if pagina is not None:
            if not 1 <= pagina <= len(textos):
                raise ValueError(f"Página fora do intervalo 1–{len(textos)}.")
            return {**ref, "pagina": pagina, "texto": textos[pagina-1].strip(),
                    "original": f"jornada://aulas/{chave}/pdf"}
        if not termos:
            resultados.append(ref)
            continue
        for numero, texto in enumerate(textos, 1):
            limpo = " ".join(texto.split())
            indice = normalizar(limpo)
            if all(t in indice for t in termos):
                inicio = max(0, indice.find(termos[0]) - 60)
                resultados.append({**ref, "pagina": numero, "trecho": limpo[inicio:inicio+340],
                                   "pontuacao": sum(indice.count(t) for t in termos)})
    if termos:
        resultados.sort(key=lambda r: -r["pontuacao"])
    return {"total": len(resultados), "resultados": resultados[:15]}
