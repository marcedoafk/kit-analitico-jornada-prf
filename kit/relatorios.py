"""Gerador de relatórios: resposta por desafio, método, tabela, gráfico e evidência.

O PDF é montado com Matplotlib (sem dependência de LaTeX ou serviço externo) e
usa exatamente os mesmos números das tabelas exportadas em CSV. Cada seção
registra pergunta, procedimento, população, filtros, resultado, limitações e a
consulta SQL que sustenta o número.
"""
from __future__ import annotations

import csv
import json
import shutil
import textwrap
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.image as mpimg  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402

from . import apresentacao, config, evidencia, tema  # noqa: E402
from .modelo import Resultado  # noqa: E402

A4 = (8.27, 11.69)
TINTA = tema.TINTA
CINZA = tema.TINTA_SUAVE


def _f(valor, casas: int = 2) -> str:
    if valor is None:
        return "—"
    if isinstance(valor, bool):
        return "sim" if valor else "não"
    if isinstance(valor, (int,)) and not isinstance(valor, bool):
        return f"{valor:,}".replace(",", ".")
    if isinstance(valor, float):
        if valor != valor:  # NaN
            return "—"
        return f"{apresentacao.arredondar(valor, casas):,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return str(valor)


@dataclass
class Secao:
    titulo: str
    pergunta: str = ""
    resposta: str = ""
    metodologia: str = ""
    conclusao: str = ""
    resultados: list[Resultado] = field(default_factory=list)
    limitacoes: list[str] = field(default_factory=list)
    achados: list[dict] = field(default_factory=list)
    evidencias: list[str] = field(default_factory=list)
    responsavel: str = ""


@dataclass
class Relatorio:
    titulo: str
    pergunta_geral: str = ""
    autor: str = ""
    disciplina: str = "Estatística — Jornada PRF"
    secoes: list[Secao] = field(default_factory=list)
    consideracoes: str = ""
    fonte: dict = field(default_factory=dict)
    criado_em: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    equipe: dict[str, str] = field(default_factory=dict)

    def para_dict(self) -> dict:
        return {
            "titulo": self.titulo,
            "pergunta_geral": self.pergunta_geral,
            "autor": self.autor,
            "disciplina": self.disciplina,
            "criado_em": self.criado_em,
            "fonte": self.fonte,
            "consideracoes": self.consideracoes,
            "equipe": self.equipe,
            "secoes": [
                {
                    "titulo": s.titulo, "pergunta": s.pergunta, "resposta": s.resposta,
                    "metodologia": s.metodologia, "conclusao": s.conclusao,
                    "limitacoes": s.limitacoes, "achados": s.achados,
                    "evidencias": s.evidencias, "responsavel": s.responsavel,
                    "resultados": [r.evidencia() for r in s.resultados],
                }
                for s in self.secoes
            ],
        }


def montar(titulo: str, pergunta: str = "", secoes: list[Secao] | None = None,
           autor: str = "", consideracoes: str = "", fonte: dict | None = None,
           equipe: dict[str, str] | None = None) -> Relatorio:
    return Relatorio(titulo=titulo, pergunta_geral=pergunta, autor=autor,
                     secoes=secoes or [], consideracoes=consideracoes,
                     fonte=fonte or {}, equipe=equipe or {})


def publicar(relatorio: Relatorio, destino: Path | None = None) -> Path:
    base = Path(destino) if destino else config.RESULTADOS / "relatorios"
    pasta = base / f"{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}_{evidencia.slug(relatorio.titulo)}"
    pasta.mkdir(parents=True)
    (pasta / "relatorio.json").write_text(
        json.dumps(relatorio.para_dict(), ensure_ascii=False, indent=2, default=str),
        encoding="utf-8")

    pasta_csv = pasta / "csv"
    pasta_png = pasta / "png"
    pasta_csv.mkdir(exist_ok=True)
    pasta_png.mkdir(exist_ok=True)
    consolidado = []
    for i, secao in enumerate(relatorio.secoes, start=1):
        for nome in secao.evidencias:
            if Path(nome).name != nome:
                raise ValueError("Nome de evidência inválido")
            origem = config.RESULTADOS / nome
            copia = pasta / "evidencias" / nome
            if not copia.exists():
                shutil.copytree(origem, copia)
        for j, resultado in enumerate(secao.resultados, start=1):
            nome = f"s{i:02d}_{j:02d}_{evidencia.slug(resultado.titulo, 40)}"
            resultado.para_csv(pasta_csv / f"{nome}.csv")
            try:
                _grafico_png(resultado, pasta_png / f"{nome}.png")
            except Exception:
                pass
            for linha in resultado.dicts():
                consolidado.append({"secao": secao.titulo, "analise": resultado.titulo,
                                    "tipo": resultado.tipo,
                                    **{k: v for k, v in linha.items()}})
    if consolidado:
        campos = list(dict.fromkeys(chave for linha in consolidado for chave in linha))
        with (pasta / "resultados_consolidados.csv").open("w", newline="",
                                                          encoding="utf-8") as saida:
            escritor = csv.DictWriter(saida, fieldnames=campos)
            escritor.writeheader()
            escritor.writerows(consolidado)

    _pdf(relatorio, pasta / "relatorio.pdf")
    protocolo = ["# Protocolo de apresentação · 10 minutos", "", "## Equipe", ""]
    protocolo.extend(f"- {papel}: {relatorio.equipe.get(papel) or 'a definir'}" for papel in apresentacao.PAPEIS)
    protocolo += ["", "## Roteiro", ""]
    protocolo.extend(f"- **{tempo} · {etapa}** — {descricao}" for tempo, etapa, descricao in apresentacao.PITCH)
    (pasta / "protocolo_apresentacao.md").write_text("\n".join(protocolo) + "\n", encoding="utf-8")
    return pasta


# ---------------------------------------------------------------------------
# Renderização
# ---------------------------------------------------------------------------
def _pagina():
    fig = plt.figure(figsize=A4)
    fig.patch.set_facecolor(tema.PAPEL)
    return fig


def _texto(fig, x, y, texto, tamanho=11, cor=TINTA, peso="normal", largura=95):
    fig.text(x, y, textwrap.fill(texto, largura), fontsize=tamanho, color=cor,
             weight=peso, va="top", ha="left", family="DejaVu Sans")


def _grafico_png(resultado: Resultado, destino: Path) -> Path:
    from . import graficos

    return graficos.salvar(resultado, destino)


def _pdf(relatorio: Relatorio, destino: Path) -> Path:
    from matplotlib.backends.backend_pdf import PdfPages

    with PdfPages(destino) as pdf:
        pdf.savefig(_capa(relatorio))
        for numero, secao in enumerate(relatorio.secoes, start=1):
            pdf.savefig(_capa_secao(secao, numero))
            for resultado in secao.resultados:
                for pagina in _paginas_resultado(resultado):
                    pdf.savefig(pagina)
                    plt.close(pagina)
            if secao.limitacoes or secao.achados:
                pdf.savefig(_pagina_ressalvas(secao))
        pdf.savefig(_pagina_evidencia(relatorio))
    return destino


def _capa(relatorio: Relatorio) -> plt.Figure:
    fig = _pagina()
    fig.add_artist(plt.Rectangle((0, 0.82), 1, 0.18, color=tema.SUPERFICIE,
                                 transform=fig.transFigure))
    fig.text(0.08, 0.93, "JORNADA PRF · ESTATÍSTICA", color=tema.ACAO, fontsize=10,
              family="DejaVu Sans", weight="bold")
    fig.text(0.08, 0.87, relatorio.disciplina, color=CINZA, fontsize=9,
             family="DejaVu Sans")
    y = 0.74
    _texto(fig, 0.08, y, relatorio.titulo, tamanho=24, peso="bold", largura=40)
    y -= 0.032 * len(textwrap.wrap(relatorio.titulo, 40)) + 0.03
    if relatorio.pergunta_geral:
        _texto(fig, 0.08, y, "Pergunta central", tamanho=9, cor=CINZA, peso="bold")
        _texto(fig, 0.08, y - 0.03, relatorio.pergunta_geral, tamanho=12, largura=78)
        y -= 0.03 + 0.03 * len(textwrap.wrap(relatorio.pergunta_geral, 78)) + 0.03
    if relatorio.consideracoes:
        _texto(fig, 0.08, y, "Considerações", tamanho=9, cor=CINZA, peso="bold")
        _texto(fig, 0.08, y - 0.03, relatorio.consideracoes, tamanho=9.5, largura=90)

    fonte = relatorio.fonte or {}
    autor = f"Autor: {relatorio.autor} · " if relatorio.autor else ""
    _texto(fig, 0.08, 0.17,
           f"{autor}Fonte: {fonte.get('fonte', 'base tratada da Jornada')} · "
           f"Anos: {', '.join(str(a) for a in fonte.get('anos', [])) or '—'} · "
           f"Seções: {len(relatorio.secoes)}", tamanho=9, cor=CINZA, largura=95)
    _texto(fig, 0.08, 0.135,
           f"Emitido em: {relatorio.criado_em[:19].replace('T', ' ')} · "
           f"Kit analítico v{config.VERSAO} · código {config.HASH_CODIGO}",
           tamanho=8.5, cor=CINZA, largura=95)
    fig.text(0.08, 0.04, "Documento gerado localmente: números, consultas e limitações "
                         "são rastreáveis.", fontsize=8, color=CINZA)
    return fig


def _capa_secao(secao: Secao, numero: int) -> plt.Figure:
    fig = _pagina()
    responsavel = f" · {secao.responsavel}" if secao.responsavel else ""
    fig.text(0.08, 0.9, f"SEÇÃO {numero}{responsavel}", fontsize=9, color=tema.ACAO, weight="bold")
    _texto(fig, 0.08, 0.86, secao.titulo, tamanho=20, peso="bold", largura=38)
    y = 0.74
    if secao.pergunta:
        _texto(fig, 0.08, y, "Pergunta", tamanho=9, cor=CINZA, peso="bold")
        _texto(fig, 0.08, y - 0.03, secao.pergunta, tamanho=12, largura=78)
        y -= 0.03 + 0.028 * max(1, len(textwrap.wrap(secao.pergunta, 78)) // 2)
    if secao.metodologia:
        _texto(fig, 0.08, y - 0.03, "Procedimento e justificativa", tamanho=9,
               cor=CINZA, peso="bold")
        _texto(fig, 0.08, y - 0.06, secao.metodologia, tamanho=9.5, largura=92)
        y -= 0.06 + 0.021 * len(textwrap.wrap(secao.metodologia, 92))
    if secao.resposta:
        _texto(fig, 0.08, max(y - 0.04, 0.2), "Resposta", tamanho=9, cor=CINZA, peso="bold")
        _texto(fig, 0.08, max(y - 0.07, 0.17), secao.resposta, tamanho=10.5, largura=86)
    if secao.conclusao:
        _texto(fig, 0.08, 0.12, secao.conclusao, tamanho=9, cor=CINZA, largura=95)
    return fig


def _paginas_resultado(resultado: Resultado) -> list[plt.Figure]:
    paginas = []
    fig = _pagina()
    _texto(fig, 0.08, 0.94, resultado.titulo, tamanho=14, peso="bold", largura=60)
    subtitulo = (f"{resultado.n:,} unidades · {'; '.join(resultado.notas)}"
                 if resultado.notas else f"{resultado.n:,} unidades")
    _texto(fig, 0.08, 0.89, subtitulo, tamanho=8, cor=CINZA, largura=110)
    _tabela(fig, resultado, y=0.84)
    paginas.append(fig)

    imagem = _figura_grafico(resultado)
    if imagem is not None:
        paginas.append(imagem)
    return paginas


def _tabela(fig, resultado: Resultado, y: float = 0.84, maximo: int = 22) -> None:
    linhas = resultado.linhas[:maximo]
    colunas = resultado.colunas
    if not linhas:
        _texto(fig, 0.08, y - 0.02, "Sem linhas para exibir.", tamanho=10, cor=CINZA)
        return
    dados = [[_f(valor) for valor in linha] for linha in linhas]
    altura = 0.028 * len(dados) + 0.02
    eixo = fig.add_axes((0.08, max(y - altura, 0.06), 0.84, altura))
    eixo.axis("off")
    tabela = eixo.table(cellText=dados, colLabels=colunas, loc="upper left",
                        cellLoc="right", colLoc="right")
    tabela.auto_set_font_size(False)
    tabela.set_fontsize(7.5)
    tabela.scale(1, 1.15)
    for (linha, coluna), celula in tabela.get_celld().items():
        celula.set_edgecolor(tema.DIVISORIA)
        if linha == 0:
            celula.set_facecolor(tema.SUPERFICIE)
            celula.set_text_props(color=tema.TINTA, weight="bold")
        elif linha % 2 == 0:
            celula.set_facecolor(tema.SUPERFICIE)
        if coluna == 0:
            celula.set_text_props(ha="left")
    if len(resultado.linhas) > maximo:
        _texto(fig, 0.08, max(y - altura - 0.02, 0.03),
               f"Exibindo {maximo} de {len(resultado.linhas)} linhas; o CSV traz a tabela completa.",
               tamanho=7.5, cor=CINZA)


def _figura_grafico(resultado: Resultado) -> plt.Figure | None:
    """Embute o gráfico Matplotlib do kit (mesmo desenho do PNG exportado)."""
    import uuid

    png = Path(f"/tmp/kit_grafico_{uuid.uuid4().hex}.png")
    try:
        _grafico_png(resultado, png)
        imagem = mpimg.imread(png)
    except Exception:
        return None
    finally:
        png.unlink(missing_ok=True)
    fig = _pagina()
    fig.text(0.08, 0.95, "Gráfico", fontsize=9, color=CINZA, weight="bold")
    eixo = fig.add_axes((0.07, 0.58, 0.86, 0.33))
    eixo.imshow(imagem)
    eixo.axis("off")
    return fig


def _pagina_ressalvas(secao: Secao) -> plt.Figure:
    fig = _pagina()
    fig.text(0.08, 0.93, "VALIDAÇÃO E LIMITAÇÕES", fontsize=9, color=CINZA, weight="bold")
    _texto(fig, 0.08, 0.89, secao.titulo, tamanho=16, peso="bold", largura=50)
    y = 0.8
    if secao.limitacoes:
        _texto(fig, 0.08, y, "Limitações declaradas", tamanho=9, cor=CINZA, peso="bold")
        y -= 0.03
        for item in secao.limitacoes:
            _texto(fig, 0.09, y, f"• {item}", tamanho=9, largura=100)
            y -= 0.024 * max(1, len(textwrap.wrap(item, 100)) // 2)
    if secao.achados:
        _texto(fig, 0.08, y - 0.02, "Achados do validador", tamanho=9, cor=CINZA, peso="bold")
        y -= 0.05
        for achado in secao.achados[:14]:
            texto = f"[{achado.get('nivel', '').upper()}] {achado.get('mensagem', '')}"
            _texto(fig, 0.09, y, texto, tamanho=8.5, largura=104)
            y -= 0.022 * max(1, len(textwrap.wrap(texto, 104)) // 2)
    return fig


def _pagina_evidencia(relatorio: Relatorio) -> plt.Figure:
    fig = _pagina()
    fig.text(0.08, 0.94, "APÊNDICE · REPRODUTIBILIDADE", fontsize=9, color=CINZA,
             weight="bold")
    _texto(fig, 0.08, 0.9,
            "O relatorio.json traz as consultas completas, inclusive as auxiliares, "
            "os parâmetros e os hashes do Parquet por análise. "
           "As vistas ocorrencias/pessoas/veiculos/causas são criadas pelo kit; a chave "
           "de cada unidade inclui o ano.", tamanho=9, largura=100)
    y = 0.84
    for secao in relatorio.secoes:
        for resultado in secao.resultados:
            if y < 0.08:
                break
            cabecalho = f"{secao.titulo} · {resultado.titulo}"
            _texto(fig, 0.08, y, cabecalho, tamanho=7.5, peso="bold", largura=120)
            y -= 0.018
            sql = " ".join(resultado.sql.split())
            linhas_sql = textwrap.wrap(sql, 128)
            recorte = linhas_sql[:5]
            _texto(fig, 0.08, y, "\n".join(recorte), tamanho=6.2, cor=CINZA, largura=140)
            y -= 0.011 * (len(recorte) + 1)
            _texto(fig, 0.08, y, f"Parâmetros: {resultado.parametros}"
                   + ("  ·  SQL completo em relatorio.json" if len(linhas_sql) > 5 else ""),
                   tamanho=6.2, cor=CINZA, largura=140)
            y -= 0.03
    return fig
