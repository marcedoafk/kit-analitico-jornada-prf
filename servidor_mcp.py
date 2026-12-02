"""Servidor MCP local do Kit Analítico. Execute com o Python do Kit."""
from __future__ import annotations

import math
from typing import Annotated, Any, Literal

import duckdb
from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, model_validator

from kit import aulas, config, dados, dicionario, estatistica, validacao

mcp = MCPServer(
    "jornada-prf",
    instructions="Consulte o catálogo antes da análise. Informe o período e a unidade dos resultados. "
                 "Os dados descrevem registros da PRF; contagens não são taxas de risco.",
)
LEITURA = ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                          idempotentHint=True, openWorldHint=False)
Unidade = Literal["ocorrencia", "pessoa", "veiculo", "causa"]
Procedimento = Literal["contagem", "resumo", "frequencia", "classes", "cruzamento", "serie", "dispersao"]
Escalar = bool | int | float | Annotated[str, Field(max_length=160)]
Anos = Annotated[list[Annotated[int, Field(ge=2017, le=2025)]], Field(min_length=1, max_length=9)]
CAMPOS_FILTRO = set(dados.DONO) - {"id", "pesid", "id_veiculo", "causa_acidente", "tipo_acidente"}


class FiltroMCP(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    campo: str = Field(max_length=60)
    operador: Literal["=", "!=", ">=", "<=", ">", "<", "in", "nao_in",
                      "entre", "nulo", "nao_nulo", "contem", "comeca"]
    valor: Escalar | Annotated[list[Escalar], Field(min_length=1, max_length=30)] | None = None

    @model_validator(mode="after")
    def validar_valor(self) -> FiltroMCP:
        if self.campo not in CAMPOS_FILTRO:
            raise ValueError("Campo indisponível para filtro; consulte prf_catalogo.")
        if self.operador in ("nulo", "nao_nulo"):
            if self.valor is not None:
                raise ValueError("Filtro de ausência não recebe valor.")
        elif self.operador == "entre":
            if not isinstance(self.valor, list) or len(self.valor) != 2:
                raise ValueError("O operador entre exige [início, fim].")
        elif self.operador in ("in", "nao_in"):
            if not isinstance(self.valor, list):
                raise ValueError("O operador exige uma lista de valores.")
        elif self.valor is None or isinstance(self.valor, list):
            raise ValueError("O operador exige um valor simples.")
        return self


@mcp.resource("jornada://documentacao/conceitos", mime_type="text/markdown")
def conceitos() -> str:
    """Guia de conceitos, procedimentos e interpretação do Kit."""
    return (config.RAIZ / "docs" / "conceitos.md").read_text(encoding="utf-8")


@mcp.tool(annotations=LEITURA, structured_output=True)
def prf_aulas(aula: str | None = None, pagina: Annotated[int, Field(ge=1)] | None = None,
              busca: Annotated[str, Field(max_length=160)] | None = None) -> dict[str, Any]:
    """Lista aulas, busca termos ou lê uma página. Cite o PDF e a página. Para fórmulas em imagem,
    consulte o recurso PDF original; não reconstrua símbolos ausentes por suposição."""
    return aulas.consultar(aula, pagina, busca)


@mcp.resource("jornada://aulas/{aula}/pdf", mime_type="application/pdf")
def pdf_aula(aula: str) -> bytes:
    """PDF original com tabelas, figuras e fórmulas da aula."""
    arquivo = aulas.arquivos().get(aula)
    if not arquivo:
        raise ValueError("Aula indisponível.")
    return arquivo.read_bytes()


@mcp.resource("jornada://documentacao/metodos", mime_type="text/markdown")
def metodos() -> str:
    """Comparação dos procedimentos do Kit com as seis aulas e seus exemplos."""
    return (config.RAIZ / "docs" / "metodos-das-aulas.md").read_text(encoding="utf-8")


@mcp.tool(annotations=LEITURA, structured_output=True)
def prf_fontes() -> dict[str, Any]:
    """Lista os anos da base ativa e as versões de importação disponíveis no Kit."""
    tratados = config.anos_tratados()
    versoes = sorted(p.name for p in config.pasta_importacoes().glob("*")
                     if not p.name.startswith(".") and (p / "manifesto.json").is_file())
    return {"anos_padrao": tratados or config.anos_disponiveis(),
            "camada_padrao": "tratada" if tratados else "derivada",
            "versoes_importacao": versoes}


@mcp.tool(annotations=LEITURA, structured_output=True)
def prf_catalogo(unidade: Unidade = "ocorrencia", campo: str | None = None) -> dict[str, Any]:
    """Retorna campos dos templates para a unidade ou detalhes de uma variável do dicionário."""
    analisaveis = dados.campos_analisaveis(unidade)
    if campo is not None:
        if campo not in dicionario.VARIAVEIS:
            raise ValueError("Variável desconhecida; consulte o catálogo sem informar campo.")
        campos = [campo]
    else:
        campos = analisaveis
    return {"unidade": unidade, "campos_filtro": sorted(CAMPOS_FILTRO),
            "variaveis": [{**dicionario.variavel(c).como_dict(), "analisavel": c in analisaveis}
                          for c in campos]}


@mcp.tool(annotations=LEITURA, structured_output=True)
def prf_analisar(
    procedimento: Procedimento,
    anos: Anos,
    unidade: Unidade = "ocorrencia",
    campo: str | None = None,
    segundo: str | None = None,
    filtros: Annotated[list[FiltroMCP], Field(max_length=12)] | None = None,
    versao: Annotated[str, Field(max_length=24)] | None = None,
    normalizacao: Literal["absoluta", "linha", "coluna", "total"] = "absoluta",
    periodo: Literal["ano", "trimestre", "mes", "ano_mes"] = "ano_mes",
    k: Annotated[int, Field(ge=1, le=100)] | None = None,
    largura: Annotated[float, Field(gt=0, allow_inf_nan=False)] | None = None,
    metodo_classes: Literal["aula", "sturges"] = "aula",
    limite: Annotated[int, Field(ge=1, le=100)] = 30,
) -> dict[str, Any]:
    """Executa um template do Kit sobre a base local e devolve agregados, recorte e limitações.

    Use campo para resumo, frequência ou classes; use campo e segundo para cruzamento
    ou dispersão. Para contagem, informe somente a unidade, os anos e os filtros.
    Série usa periodo; classes aceita k ou largura. Dispersão devolve as correlações,
    sem pontos individuais. A tabela pode ser truncada; o total do recorte não muda.
    """
    campos = dados.campos_analisaveis(unidade)
    if procedimento not in ("contagem", "serie") and campo not in campos:
        raise ValueError("Selecione um campo analisável na unidade escolhida; consulte prf_catalogo.")
    if procedimento in ("cruzamento", "dispersao") and (segundo not in campos or segundo == campo):
        raise ValueError("Selecione duas variáveis distintas disponíveis na unidade.")
    if procedimento == "cruzamento" and any(dicionario.variavel(c).quantitativa for c in (campo, segundo)):
        raise ValueError("Use duas variáveis categóricas no cruzamento ou use dispersão.")
    if procedimento in ("contagem", "serie") and campo is not None:
        raise ValueError("O procedimento usa a unidade e o recorte; para série informe periodo.")
    if procedimento not in ("cruzamento", "dispersao") and segundo is not None:
        raise ValueError("O procedimento escolhido não usa segunda variável.")

    recorte = [dados.Filtro(f.campo, f.operador, f.valor) for f in filtros or []]
    opcoes = {"periodo": periodo} if procedimento == "serie" else {}
    if procedimento == "classes":
        opcoes = {"k": k, "largura": largura, "metodo_classes": metodo_classes}
    elif procedimento == "cruzamento":
        opcoes = {"normalizacao": normalizacao}
    try:
        with dados.Sessao(anos, versao=versao) as sessao:
            if procedimento == "cruzamento":
                for categoria in (campo, segundo):
                    if len(sessao.distintos(categoria, unidade, limite=41)) > 40:
                        raise ValueError("O cruzamento aceita variáveis de até 40 categorias "
                                         "na fonte e período selecionados.")
            resultado = estatistica.executar_template(sessao, procedimento, unidade, campo,
                                                       segundo, recorte, opcoes)
            achados = validacao.validar_analise(sessao, resultado, campo or "", procedimento)
    except duckdb.Error:
        raise ValueError("Não foi possível calcular. Confira os tipos dos filtros e o formato da base.") from None

    linhas = [] if procedimento == "dispersao" else resultado.linhas[:limite]
    retorno = {"titulo": resultado.titulo, "tipo": resultado.tipo, "unidade": resultado.unidade,
               "anos": resultado.anos, "n": resultado.n, "fonte": resultado.fonte,
               "filtros": [f.model_dump() for f in filtros or []], "notas": resultado.notas,
               "limitacoes": resultado.limitacoes, "colunas": resultado.colunas if linhas else [],
               "linhas": [list(map(_celula, linha)) for linha in linhas],
               "linhas_totais": len(resultado.linhas) if procedimento != "dispersao" else 0,
               "tabela_truncada": procedimento != "dispersao" and len(resultado.linhas) > limite,
               "validacao": [{"codigo": a.codigo, "nivel": a.nivel, "mensagem": a.mensagem}
                             for a in achados]}
    if procedimento == "dispersao":
        retorno["correlacoes"] = {nome: _celula(resultado.dados[nome]) for nome in ("pearson", "spearman")}
    retorno["referencia_didatica"] = {
        "classes": "Aula 4, pp. 10–11: regra √n e tabela. Se k ou largura foram informados, ou Sturges escolhido, consulte a regra efetivamente usada nas limitações.",
        "resumo": "Aula 6, pp. 2–12; Aula 7, pp. 6–14. O Kit usa Tukey para outliers, diferente do exemplo média ± 3σ da Aula 7, p. 19.",
        "contagem": "Aula 3, pp. 27 e 31–33: análise de dados secundários e interpretação. As unidades de contagem são definidas pelo Kit.",
        "frequencia": "Aula 4, pp. 4–6: fi, percentual e acumuladas. Observe a ordem da tabela e a inclusão dos ausentes.",
        "cruzamento": "Aula 5, pp. 2–9: tabulação cruzada. Identifique o denominador conforme a normalização escolhida.",
        "serie": "Aula 5, p. 12: série temporal. Variação relativa e pontos percentuais: UA4, pp. 15–17.",
        "dispersao": "Aula 5, pp. 22–24: diagrama de dispersão e correlação. Pearson e Spearman são saídas do Kit.",
    }[procedimento]
    return retorno


def _celula(valor):
    if isinstance(valor, float) and not math.isfinite(valor):
        return None
    if isinstance(valor, str) and len(valor) > 500:
        return valor[:497] + "..."
    return valor


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--http", action="store_true", help="Servir /mcp em 127.0.0.1:8000.")
    args = parser.parse_args()
    if args.http:
        mcp.run(transport="streamable-http", host="127.0.0.1", port=8000, stateless_http=True)
    else:
        mcp.run(transport="stdio")
