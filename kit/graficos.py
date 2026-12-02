"""Visualização: gráficos Plotly para a interface e exportação Matplotlib.

A escolha do gráfico segue a escala da variável, não o gosto: nominal → barras,
quantitativa → histograma/boxplot, tempo → série, duas quantitativas →
dispersão, cruzamento → mapa de calor, UF → mapa coroplético offline.

Todas as funções recebem um `Resultado` (ou dados equivalentes) e não recalculam
nada: o número do gráfico é o mesmo da tabela.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import plotly.graph_objects as go  # noqa: E402
from matplotlib.patches import Polygon as MplPolygon  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

from . import apresentacao, dicionario, tema  # noqa: E402
from .config import GEO  # noqa: E402
from .modelo import Resultado, rotulo_periodo  # noqa: E402

COR = tema.ACAO
COR_CLARA = tema.DESTAQUE_CLARO
COR_ALERTA = tema.ALERTA
ESCALA = list(tema.ESCALA_SEQUENCIAL)
MAPA_CORES = LinearSegmentedColormap.from_list("jornada_prf", ESCALA)
LARGURA_MAXIMA_CATEGORIAS = 12


def _layout(fig: go.Figure, titulo: str, subtitulo: str | None = None,
            altura: int = 420) -> go.Figure:
    texto = titulo if not subtitulo else f"{titulo}<br><sup>{subtitulo}</sup>"
    fig.update_layout(
        title=dict(text=texto, font=dict(size=16), x=0, xref="paper"),
        template="plotly_white",
        height=altura,
        margin=dict(l=36, r=16, t=76 if subtitulo else 56, b=48),
        paper_bgcolor=tema.PAPEL,
        plot_bgcolor=tema.PAPEL,
        colorway=[COR, COR_CLARA, tema.TINTA_SUAVE],
        font=dict(family="system-ui, sans-serif", size=12, color=tema.TINTA),
        hoverlabel=dict(font_size=12),
    )
    fig.update_xaxes(automargin=True, gridcolor=tema.DIVISORIA)
    fig.update_yaxes(automargin=True, gridcolor=tema.DIVISORIA)
    return fig


# ---------------------------------------------------------------------------
# Barras / frequência
# ---------------------------------------------------------------------------
def barras(resultado: Resultado, top: int = LARGURA_MAXIMA_CATEGORIAS,
           horizontal: bool = True) -> go.Figure:
    dados = resultado.dados
    categorias = dados.get("categorias") or [linha[0] for linha in resultado.linhas]
    valores = dados.get("frequencias") or [linha[1] for linha in resultado.linhas]
    total = sum(valores) or 1
    pares = list(zip(categorias, valores))[:top]
    if horizontal:
        pares = pares[::-1]
    rotulos = [str(c) for c, _ in pares]
    numeros = [v for _, v in pares]
    percentuais = [100 * v / total for v in numeros]
    fig = go.Figure(go.Bar(
        x=numeros if horizontal else rotulos,
        y=rotulos if horizontal else numeros,
        orientation="h" if horizontal else "v",
        marker_color=[COR_ALERTA if r == "(ausente)" else COR for r in rotulos],
        customdata=percentuais,
        hovertemplate=("%{y}<br>%{x:,.0f} unidades (%{customdata:.2f}%)<extra></extra>"
                       if horizontal else
                       "%{x}<br>%{y:,.0f} unidades (%{customdata:.2f}%)<extra></extra>"),
        text=[f"{p:.1f}%" for p in percentuais] if len(pares) <= 12 else None,
        textposition="auto",
    ))
    _layout(fig, resultado.titulo,
            f"{total:,.0f} unidades · {min(top, len(categorias))} de {len(categorias)} categorias")
    if horizontal:
        fig.update_xaxes(title="Unidades")
        fig.update_yaxes(title="", type="category")
    else:
        fig.update_yaxes(title="Unidades")
    return fig


def _barras_histograma(resultado: Resultado) -> tuple[list, list, list, str]:
    pontos = [linha[3] for linha in resultado.linhas]
    larguras = [linha[2] - linha[1] for linha in resultado.linhas]
    if larguras and not all(math.isclose(w, larguras[0]) for w in larguras):
        return pontos, larguras, [linha[8] for linha in resultado.linhas], "Densidade de frequência relativa"
    return pontos, larguras, [linha[4] for linha in resultado.linhas], "Frequência absoluta (fi)"


def histograma(resultado: Resultado) -> go.Figure:
    pontos, larguras, alturas, rotulo = _barras_histograma(resultado)
    fig = go.Figure(go.Bar(
        x=pontos, y=alturas, width=larguras,
        marker_color=COR, marker_line_color="white", marker_line_width=0.6,
        hovertemplate="Classe %{customdata[0]}<br>%{customdata[1]:,.0f} unidades<extra></extra>",
        customdata=[[linha[0], linha[4]] for linha in resultado.linhas],
    ))
    _layout(fig, resultado.titulo,
            f"{resultado.n:,.0f} valores válidos · {resultado.dados.get('regra', '')}")
    fig.update_xaxes(title=dicionario.rotulo(resultado.variavel or ""))
    fig.update_yaxes(title=rotulo)
    return fig


def boxplot(resultado: Resultado) -> go.Figure:
    m = resultado.dados["medidas"]
    valores = [m.get("minimo"), m.get("q1"), m.get("mediana"), m.get("q3"), m.get("maximo")]
    rotulo = dicionario.rotulo(resultado.variavel or "")
    fig = go.Figure()
    if None not in valores:
        fig.add_trace(go.Box(
            q1=[m["q1"]], median=[m["mediana"]], q3=[m["q3"]],
            lowerfence=[max(m["minimo"], m["cerca_inferior"] or m["minimo"])],
            upperfence=[min(m["maximo"], m["cerca_superior"] or m["maximo"])],
            mean=[m.get("media")], name=rotulo, marker_color=COR, boxpoints=False,
            hovertemplate=("Q1 %{q1:,.2f}<br>Mediana %{median:,.2f}<br>Q3 %{q3:,.2f}"
                           "<extra></extra>"),
        ))
    _layout(fig, f"Boxplot — {rotulo}",
            f"n = {m.get('validos', 0):,} · cercas de Tukey: "
            f"{_f(m.get('cerca_inferior'))} a {_f(m.get('cerca_superior'))}")
    fig.update_yaxes(title=f"{rotulo} ({resultado.dados.get('unidade_medida', '')})".strip())
    fig.update_xaxes(showticklabels=False)
    return fig


def serie(resultado: Resultado) -> go.Figure:
    periodos = [rotulo_periodo(p) for p, _ in resultado.linhas]
    valores = [v for _, v in resultado.linhas]
    fig = go.Figure(go.Scatter(x=periodos, y=valores, mode="lines+markers",
                               line=dict(color=COR, width=2.4), marker=dict(size=6),
                               hovertemplate="%{x}: %{y:,.0f}<extra></extra>"))
    _layout(fig, resultado.titulo)
    fig.update_xaxes(title="Período")
    fig.update_yaxes(title="Valor")
    return fig


def dispersao(resultado: Resultado) -> go.Figure:
    x = [p[0] for p in resultado.linhas]
    y = [p[1] for p in resultado.linhas]
    d = resultado.dados
    fig = go.Figure(go.Scattergl(x=x, y=y, mode="markers",
                                 marker=dict(size=5, color=COR, opacity=0.45,
                                             line=dict(width=0)),
                                 hovertemplate="x %{x:,.2f}<br>y %{y:,.2f}<extra></extra>"))
    _layout(fig, resultado.titulo,
            f"n = {resultado.n:,} pares · Pearson {_f(d.get('pearson'), 3)} · "
            f"Spearman {_f(d.get('spearman'), 3)}")
    fig.update_xaxes(title=dicionario.rotulo(d.get("x", "")))
    fig.update_yaxes(title=dicionario.rotulo(d.get("y", "")))
    return fig


def _matriz_calor(resultado: Resultado) -> tuple[list, str]:
    normalizacao = resultado.dados["normalizacao"]
    sufixo = {"absoluta": "unidades", "linha": "% da linha",
              "coluna": "% da coluna", "total": "% do total"}[normalizacao]
    return [list(linha[1:-1]) for linha in resultado.linhas[:-1]], sufixo


def mapa_calor(resultado: Resultado) -> go.Figure:
    d = resultado.dados
    linhas, colunas = d["rotulos_linha"], d["rotulos_coluna"]
    z, sufixo = _matriz_calor(resultado)
    fig = go.Figure(go.Heatmap(
        z=z, x=colunas, y=linhas, colorscale=ESCALA,
        hovertemplate="%{y} × %{x}<br>%{z:,.2f} " + sufixo + "<extra></extra>",
        showscale=True,
    ))
    _layout(fig, resultado.titulo,
            f"{d.get('n', 0):,} unidades · normalização: {d.get('normalizacao')}",
            altura=max(380, 30 * len(linhas) + 180))
    fig.update_xaxes(side="bottom")
    return fig


# ---------------------------------------------------------------------------
# Mapa
# ---------------------------------------------------------------------------
_GEO: dict | None = None


def geojson() -> dict | None:
    global _GEO
    if _GEO is None:
        if not GEO.exists():
            return None
        _GEO = json.loads(GEO.read_text())
    return _GEO


def mapa_uf(resultado: Resultado) -> go.Figure:
    dados = dict(zip(resultado.dados.get("categorias", [linha[0] for linha in resultado.linhas]),
                     resultado.dados.get("frequencias", [linha[1] for linha in resultado.linhas])))
    mapa = geojson()
    if mapa is None:
        return _grade_uf(dados, resultado.titulo)
    nomes = [f["properties"]["sigla"] for f in mapa["features"]]
    valores = [dados.get(uf, 0) for uf in nomes]
    fig = go.Figure(go.Choropleth(
        geojson=mapa, locations=nomes, z=valores, featureidkey="properties.sigla",
        colorscale=ESCALA, marker_line_color="white", marker_line_width=1,
        colorbar=dict(title="Unidades"),
        hovertemplate="%{location}: %{z:,.0f} unidades<extra></extra>",
    ))
    _layout(fig, resultado.titulo, f"{resultado.n:,} unidades distribuídas por UF")
    fig.update_geos(fitbounds="locations", visible=False, projection_type="mercator")
    fig.update_layout(height=620)
    return fig


_POSICOES_UF = {
    "AC": (1, 3), "AM": (1, 4), "RO": (2, 4), "RR": (0, 5), "AP": (2, 6), "PA": (3, 6),
    "MA": (5, 7), "PI": (6, 7), "CE": (7, 7), "RN": (8, 8), "PB": (8, 7), "PE": (8, 6),
    "AL": (8, 5), "SE": (8, 4), "BA": (7, 5), "TO": (5, 5), "MT": (4, 4), "GO": (5, 3),
    "DF": (6, 3), "MS": (4, 3), "MG": (6, 2), "ES": (7, 2), "RJ": (7, 1), "SP": (6, 1),
    "PR": (5, 0), "SC": (5, -1), "RS": (4, -2),
}


def _grade_uf(dados: dict, titulo: str) -> go.Figure:
    """Alternativa offline ao coroplético: grade de UF (sem basemap)."""
    maior = max(dados.values()) if dados else 1
    xs, ys, textos, cores, hover = [], [], [], [], []
    for uf, (x, y) in _POSICOES_UF.items():
        valor = dados.get(uf, 0)
        xs.append(x); ys.append(y); textos.append(str(valor))
        cores.append(valor / maior if maior else 0)
        hover.append(f"{uf}: {valor:,.0f}")
    fig = go.Figure(go.Scatter(
        x=xs, y=ys, mode="markers+text", text=textos, textposition="middle center",
        marker=dict(size=48, color=cores, colorscale=ESCALA, showscale=True,
                    colorbar=dict(title="Unidades"), line=dict(color="white", width=2)),
        hovertext=hover, hoverinfo="text",
    ))
    _layout(fig, titulo, "Distribuição por UF (grade, sem dependência de tiles)")
    fig.update_xaxes(visible=False); fig.update_yaxes(visible=False, scaleanchor="x")
    fig.update_layout(height=520)
    return fig


def recomendacao(campo: str, graficos_disponiveis: list[str], n_distintos: int = 0,
                 cruzamento: bool = False) -> dict:
    """Sugere o gráfico adequado à escala da variável, com justificativa."""
    variavel = dicionario.variavel(campo) if campo else None
    escala = variavel.escala if variavel else None
    if cruzamento:
        return {"grafico": "mapa_calor",
                "justificativa": "Cruzamento de duas variáveis: o mapa de calor "
                                 "destaca concentrações nas células sem sugerir relação causal."}
    if campo in ("uf",):
        return {"grafico": "mapa", "justificativa": "Variável espacial nominal: o mapa "
                "mostra a distribuição territorial, com a UF como unidade de referência."}
    if campo in ("ano", "mes", "ano_mes", "trimestre", "data_inversa"):
        return {"grafico": "serie", "justificativa": "Variável temporal: a série preserva a "
                "ordem dos períodos e evidencia tendência e sazonalidade descritivas."}
    if escala in (dicionario.RAZAO, dicionario.INTERVALAR):
        return {"grafico": "histograma", "justificativa": "Variável quantitativa: histograma de "
                "classes e boxplot mostram forma, centro, dispersão e extremos."}
    if escala == dicionario.ORDINAL:
        return {"grafico": "barras", "justificativa": "Variável ordinal: barras na ordem da "
                "escala preservam a hierarquia das categorias."}
    if n_distintos > LARGURA_MAXIMA_CATEGORIAS:
        return {"grafico": "barras", "justificativa": "Muitas categorias nominais: barras "
                "horizontais ordenadas por frequência são mais legíveis que pizza."}
    return {"grafico": "barras", "justificativa": "Variável nominal: barras comparam "
            "frequências entre categorias sem sugerir ordem inexistente."}


def tipos_para(resultado: Resultado) -> tuple[str, ...]:
    if resultado.tipo == "frequencia":
        if resultado.variavel == "uf":
            return ("barras", "mapa")
        categorias = resultado.dados.get("categorias", [])
        if 2 <= len(categorias) <= 6 and dicionario.escala(resultado.variavel) == dicionario.NOMINAL:
            return ("barras", "setores")
    return {
        "classes": ("histograma",), "resumo": ("boxplot",), "serie": ("serie",),
        "dispersao": ("dispersao",), "cruzamento": ("mapa_calor",),
    }.get(resultado.tipo, ("barras",))


def _tipo_grafico(resultado: Resultado, tipo: str | None) -> str:
    tipos = tipos_para(resultado)
    if tipo is None or tipo == resultado.tipo:
        return tipos[0]
    if tipo not in tipos:
        raise ValueError(f"Gráfico {tipo!r} incompatível com {resultado.tipo!r}.")
    return tipo


def figura_para(resultado: Resultado, tipo: str | None = None) -> go.Figure:
    funcoes = {"barras": barras, "histograma": histograma, "boxplot": boxplot,
               "serie": serie, "dispersao": dispersao, "mapa_calor": mapa_calor,
               "mapa": mapa_uf, "setores": setores}
    return funcoes[_tipo_grafico(resultado, tipo)](resultado)


# ---------------------------------------------------------------------------
# Exportação Matplotlib (PNG/PDF sem dependências externas)
# ---------------------------------------------------------------------------
def _f(valor, casas: int = 2) -> str:
    if valor is None:
        return "—"
    if isinstance(valor, float) and not math.isfinite(valor):
        return "—"
    return f"{apresentacao.arredondar(valor, casas):,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def salvar(resultado: Resultado, destino: Path, tipo: str | None = None) -> Path:
    tipo = _tipo_grafico(resultado, tipo)
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    funcoes = {"barras": _salvar_barras, "histograma": _salvar_histograma,
               "boxplot": _salvar_boxplot, "serie": _salvar_serie,
               "dispersao": _salvar_dispersao, "mapa_calor": _salvar_mapa_calor,
               "mapa": _salvar_mapa, "setores": _salvar_setores}
    funcoes[tipo](resultado, destino)
    return destino


def _figura(titulo: str, subtitulo: str = ""):
    fig, eixo = plt.subplots(figsize=(9, 5.2), layout="constrained")
    fig.set_facecolor(tema.PAPEL)
    eixo.set_facecolor(tema.PAPEL)
    eixo.set_title(titulo + (f"\n{subtitulo}" if subtitulo else ""),
                   fontsize=11, loc="left", color=tema.TINTA, fontweight="bold")
    eixo.tick_params(colors=tema.TINTA_SUAVE)
    eixo.xaxis.label.set_color(tema.TINTA)
    eixo.yaxis.label.set_color(tema.TINTA)
    eixo.spines[["top", "right"]].set_visible(False)
    eixo.spines[["left", "bottom"]].set_color(tema.DIVISORIA)
    return fig, eixo


def setores(resultado: Resultado) -> go.Figure:
    fig = go.Figure(go.Pie(labels=resultado.dados["categorias"],
                           values=resultado.dados["frequencias"], sort=False,
                           textinfo="percent", marker=dict(colors=_CORES_SETORES)))
    return _layout(fig, resultado.titulo, f"Total: {resultado.n:,} unidades")


_CORES_SETORES = [tema.ACAO, tema.DESTAQUE_CLARO, tema.ALERTA,
                 *tema.ESCALA_SEQUENCIAL[2:3], tema.DIVISORIA, tema.TINTA]


def _salvar_setores(resultado: Resultado, destino: Path) -> None:
    fig, eixo = _figura(resultado.titulo, f"Total: {resultado.n:,} unidades")
    fatias, _ = eixo.pie(resultado.dados["frequencias"], colors=_CORES_SETORES,
                         wedgeprops={"edgecolor": tema.PAPEL})
    eixo.legend(fatias, resultado.dados["categorias"], loc="center left", bbox_to_anchor=(1, 0.5))
    fig.savefig(destino, dpi=200)
    plt.close(fig)


def _salvar_barras(resultado: Resultado, destino: Path) -> None:
    categorias = resultado.dados.get("categorias", [linha[0] for linha in resultado.linhas])[:12]
    valores = resultado.dados.get("frequencias", [linha[1] for linha in resultado.linhas])[:12]
    pares = list(zip(categorias, valores))[::-1]
    fig, eixo = _figura(resultado.titulo,
                        f"{resultado.n:,} unidades · {len(pares)} categorias mais frequentes")
    eixo.barh(range(len(pares)), [v for _, v in pares],
              color=[COR_ALERTA if c == "(ausente)" else COR for c, _ in pares])
    eixo.set_yticks(range(len(pares)), [str(c) for c, _ in pares], fontsize=8)
    eixo.set_xlabel("Unidades")
    eixo.tick_params(labelsize=8)
    fig.savefig(destino, dpi=200)
    plt.close(fig)


def _salvar_histograma(resultado: Resultado, destino: Path) -> None:
    pontos, larguras, alturas, rotulo = _barras_histograma(resultado)
    fig, eixo = _figura(resultado.titulo,
                        f"n = {resultado.n:,} · {resultado.dados.get('regra', '')}")
    eixo.bar(pontos, alturas, width=larguras,
             color=COR, edgecolor="white", linewidth=0.5)
    eixo.set_xlabel(dicionario.rotulo(resultado.variavel or ""))
    eixo.set_ylabel(rotulo)
    fig.savefig(destino, dpi=200)
    plt.close(fig)


def _salvar_boxplot(resultado: Resultado, destino: Path) -> None:
    m = resultado.dados["medidas"]
    fig, eixo = _figura(resultado.titulo,
                        f"n = {m.get('validos', 0):,} · "
                        f"cercas {_f(m.get('cerca_inferior'))} a {_f(m.get('cerca_superior'))}")
    estatisticas = [{
        "label": "distribuição", "med": m.get("mediana"), "q1": m.get("q1"),
        "q3": m.get("q3"), "whislo": max(m.get("minimo"), m.get("cerca_inferior") or m.get("minimo")),
        "whishi": min(m.get("maximo"), m.get("cerca_superior") or m.get("maximo")),
        "fliers": [],
    }]
    eixo.bxp(estatisticas, showfliers=False, patch_artist=True,
             boxprops=dict(facecolor=COR_CLARA, edgecolor=COR),
             medianprops=dict(color=COR_ALERTA, linewidth=2))
    eixo.set_ylabel(dicionario.rotulo(resultado.variavel or ""))
    fig.savefig(destino, dpi=200)
    plt.close(fig)


def _salvar_serie(resultado: Resultado, destino: Path) -> None:
    periodos = [rotulo_periodo(p) for p, _ in resultado.linhas]
    valores = [v for _, v in resultado.linhas]
    fig, eixo = _figura(resultado.titulo, f"{len(valores)} pontos")
    eixo.plot(periodos, valores, color=COR, marker="o", markersize=4)
    eixo.set_ylabel("Valor")
    eixo.tick_params(axis="x", rotation=45, labelsize=7)
    fig.savefig(destino, dpi=200)
    plt.close(fig)


def _salvar_dispersao(resultado: Resultado, destino: Path) -> None:
    x = [p[0] for p in resultado.linhas]
    y = [p[1] for p in resultado.linhas]
    fig, eixo = _figura(resultado.titulo,
                        f"n = {resultado.n:,} · Pearson {_f(resultado.dados.get('pearson'), 3)}")
    eixo.scatter(x, y, s=6, color=COR, alpha=0.35, linewidths=0)
    eixo.set_xlabel(dicionario.rotulo(resultado.dados.get("x", "")))
    eixo.set_ylabel(dicionario.rotulo(resultado.dados.get("y", "")))
    fig.savefig(destino, dpi=200)
    plt.close(fig)


def _salvar_mapa_calor(resultado: Resultado, destino: Path) -> None:
    d = resultado.dados
    linhas, colunas = d["rotulos_linha"], d["rotulos_coluna"]
    normalizacao = d.get("normalizacao")
    z, rotulo_barra = _matriz_calor(resultado)
    fig, eixo = _figura(resultado.titulo, f"normalização: {normalizacao}")
    imagem = eixo.imshow(z, aspect="auto", cmap=MAPA_CORES)
    eixo.set_xticks(range(len(colunas)), colunas, rotation=35, ha="right", fontsize=7)
    eixo.set_yticks(range(len(linhas)), linhas, fontsize=7)
    barra = fig.colorbar(imagem, ax=eixo, shrink=0.85)
    barra.set_label(rotulo_barra)
    fig.savefig(destino, dpi=200)
    plt.close(fig)


def _salvar_mapa(resultado: Resultado, destino: Path) -> None:
    dados = dict(zip(resultado.dados.get("categorias", []),
                     resultado.dados.get("frequencias", [])))
    mapa = geojson()
    if mapa is None:
        _salvar_barras(resultado, destino)
        return
    valores = [dados.get(f["properties"]["sigla"], 0) for f in mapa["features"]]
    maior = max(valores) if valores else 1
    figura, eixo = plt.subplots(figsize=(8, 8), layout="constrained")
    figura.set_facecolor(tema.PAPEL)
    eixo.set_title(resultado.titulo + "\nUnidades por UF", fontsize=11, loc="left",
                   color=tema.TINTA, fontweight="bold")
    for feature, valor in zip(mapa["features"], valores):
        cor = MAPA_CORES(valor / maior if maior else 0)
        geometria = feature["geometry"]
        poligonos = (geometria["coordinates"] if geometria["type"] == "MultiPolygon"
                     else [geometria["coordinates"]])
        for poligono in poligonos:
            anel = poligono[0]
            eixo.add_patch(MplPolygon(anel, closed=True, facecolor=cor,
                                      edgecolor="white", linewidth=0.7))
        xs = [p[0] for p in poligonos[0][0]]
        ys = [p[1] for p in poligonos[0][0]]
        eixo.text(sum(xs) / len(xs), sum(ys) / len(ys), feature["properties"]["sigla"],
                  fontsize=6, ha="center", va="center")
    eixo.set_xlim(-75, -32); eixo.set_ylim(-35, 6)
    eixo.set_axis_off()
    figura.savefig(destino, dpi=180)
    plt.close(figura)
