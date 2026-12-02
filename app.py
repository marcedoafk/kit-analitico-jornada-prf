"""Interface local do kit analítico — Jornada PRF.

Seis abas espelham os componentes solicitados para a Jornada. Toda conta é
feita pelo motor (`kit.estatistica`) em DuckDB; a interface só escolhe o
procedimento, mostra o número e registra a evidência.

A IA é opcional e nunca calcula: o assistente é um interpretador de regras em
português que monta um plano e o executa pelo mesmo caminho validado.
"""
from __future__ import annotations

import io
import csv
import json
import math
import re
import zipfile
from subprocess import CalledProcessError
from datetime import date, time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import streamlit as st  # noqa: E402

from kit import apresentacao, assistente, config, deepseek, dicionario, evidencia, missao  # noqa: E402
from kit import dados as camada  # noqa: E402
from kit import estatistica as est  # noqa: E402
from kit import graficos, relatorios, tema, validacao  # noqa: E402
from kit.dados import Filtro  # noqa: E402

st.set_page_config(page_title="Kit analítico · Jornada PRF", page_icon=":material/analytics:",
                   layout="wide")
st.html(f"<style>:root {{ --kit-acao: {tema.ACAO}; --kit-papel: {tema.PAPEL}; "
        f"--kit-discreto: {tema.TINTA_SUAVE}; --kit-divisoria: {tema.DIVISORIA}; }}</style>")
st.html(Path(__file__).with_name("dados") / "interface.css")

PROCEDIMENTOS = {
    "Resumo (tendência central e dispersão)": "resumo",
    "Distribuição por classes": "classes",
    "Distribuição de frequência": "frequencia",
    "Tabulação cruzada": "cruzamento",
    "Série temporal": "serie",
    "Dispersão e correlação": "dispersao",
    "Contagem simples": "contagem",
}

GRAFICOS = {
    "Automático": None,
    "Barras": "barras",
    "Setores": "setores",
    "Histograma": "histograma",
    "Boxplot": "boxplot",
    "Série": "serie",
    "Dispersão": "dispersao",
    "Mapa de calor": "mapa_calor",
    "Mapa por UF": "mapa",
}


# ---------------------------------------------------------------------------
# Formatação
# ---------------------------------------------------------------------------
def fmt(valor, casas: int = 4) -> str:
    if valor is None:
        return "—"
    if isinstance(valor, bool):
        return "sim" if valor else "não"
    if isinstance(valor, int):
        return f"{valor:,}".replace(",", ".")
    if isinstance(valor, float):
        if not math.isfinite(valor):
            return "—"
        texto = f"{apresentacao.arredondar(valor, casas):,.{casas}f}"
        return texto.replace(",", "X").replace(".", ",").replace("X", ".")
    return str(valor)


def tabela(resultado, limite: int | None = None) -> list[dict]:
    linhas = resultado.linhas if limite is None else resultado.linhas[:limite]
    return [{coluna: fmt(valor) for coluna, valor in zip(resultado.colunas, linha)}
            for linha in linhas]


def bytes_png(resultado, tipo: str | None = None) -> bytes:
    """PNG pelo mesmo desenho Matplotlib usado nos relatórios (sem kaleido)."""
    import tempfile

    with tempfile.TemporaryDirectory() as pasta:
        destino = Path(pasta) / "grafico.png"
        graficos.salvar(resultado, destino, tipo)
        return destino.read_bytes()


# ---------------------------------------------------------------------------
# Fonte e sessão
# ---------------------------------------------------------------------------
@st.cache_data(ttl=600, show_spinner=False)
def anos_disponiveis(versao: str | None = None) -> tuple[list[int], bool]:
    tratados = config.anos_tratados(versao)
    if tratados:
        return tratados, True
    return config.anos_disponiveis(), False


@st.cache_resource(show_spinner="Abrindo a base analítica…")
def abrir_sessao(anos: tuple[int, ...], versao: str | None = None) -> camada.Sessao:
    return camada.Sessao(anos=list(anos), versao=versao)


@st.cache_data(ttl=600, show_spinner=False)
def completude_por_unidade(anos: tuple[int, ...], versao: str | None = None) -> dict[str, dict]:
    """Completude de todas as variáveis, uma consulta por unidade.

    Cada variável é medida no grão em que existe. As chaves entram na unidade
    que identificam; colunas brutas que só existem na linha do CSV (causa
    original, ordem do tipo, número da linha) caem na vista `linhas`.
    """
    saida: dict[str, dict] = {}
    chaves = {"ocorrencia": ["id", "data_inversa"], "pessoa": ["pesid"],
              "veiculo": ["id_veiculo"], "causa": []}
    with camada.Sessao(anos=list(anos), versao=versao) as sessao:
        for unidade in camada.UNIDADES:
            campos = chaves[unidade] + [
                c for c in camada.campos_analisaveis(unidade)
                if camada.DONO.get(c) == unidade]
            expressoes = ", ".join(
                f"count({camada.projecao(c, unidade)}) AS \"{c}\"" for c in campos)
            sql = (f"SELECT count(*) AS total, {expressoes} "
                   f"FROM {camada.de_unidade(unidade)}")
            linha = sessao.executar(sql)[1][0]
            total = linha[0] or 0
            for campo, validos in zip(campos, linha[1:]):
                validos = validos or 0
                saida[campo] = {
                    "total": total, "validos": validos,
                    "ausentes": total - validos,
                    "ausentes_%": 100 * (total - validos) / total if total else None,
                }
        restantes = [c for c in dicionario.VARIAVEIS if c not in saida]
        if restantes:
            expressoes = ", ".join(
                f"count({camada.campo_sql(c)}) AS \"{c}\"" for c in restantes)
            total, *validos = sessao.executar(
                f"SELECT count(*), {expressoes} FROM linhas")[1][0]
            for campo, valor in zip(restantes, validos):
                valor = valor or 0
                saida[campo] = {
                    "total": total, "validos": valor, "ausentes": total - valor,
                    "ausentes_%": 100 * (total - valor) / total if total else None,
                }
    return saida


def anos_escolhidos() -> list[int]:
    return st.session_state.get("anos", [])


def sessao_atual() -> camada.Sessao:
    return abrir_sessao(tuple(anos_escolhidos()), st.session_state.get("versao_fonte"))


@st.cache_data(ttl=600, show_spinner=False)
def volumetria(anos: tuple[int, ...], versao: str | None) -> list[dict]:
    por_ano = {ano: {"ano": ano} for ano in anos}
    with camada.Sessao(list(anos), versao=versao) as sessao:
        vistas = {"Linhas de origem": "linhas", "Ocorrências": "ocorrencias",
                  "Pessoas": "pessoas", "Veículos": "veiculos", "Ocorrência × causa × tipo": "causas"}
        for rotulo, vista in vistas.items():
            totais = dict(sessao.executar(f"SELECT ano, count(*) FROM {vista} GROUP BY ano")[1])
            for ano in anos:
                por_ano[ano][rotulo] = totais.get(ano, 0)
    return list(por_ano.values())


def modulo_importacao() -> None:
    st.header("Importação e tratamento", icon=":material/database:")
    st.write("Reaplique as regras T01–T12 da Missão 3 aos CSVs locais e gere "
             "uma versão com Parquet, regras, sinalizadores e manifesto SHA-256.")
    anos_csv = [a for a in range(2017, 2026)
                if (config.CSV_PRF / f"acidentes{a}_todas_causas_tipos.csv").is_file()]
    st.caption(f"Origem dos CSVs: {config.CSV_PRF}")
    importar = st.multiselect("Anos para tratar", anos_csv, default=anos_csv, key="imp_anos")
    if st.button("Importar e tratar", type="primary", icon=":material/upload_file:",
                 disabled=not importar, key="imp_executar"):
        try:
            with st.spinner("Validando CSVs e aplicando T01–T12…"):
                pasta = missao.reproduzir(importar, config.CSV_PRF, config.pasta_importacoes())
            st.session_state["ultima_importacao"] = pasta.name
            st.rerun()
        except CalledProcessError as erro:
            st.error("A rotina da Missão 3 falhou.")
            st.code(erro.stderr.strip()[-2500:])
        except (OSError, ValueError) as erro:
            st.error(str(erro))
    if ultima := st.session_state.get("ultima_importacao"):
        st.success(f"Versão {ultima} criada. Selecione-a em «Versão da base» para analisar.")
    versao = st.session_state.get("versao_fonte")
    pasta = (config.arquivo_tratado(versao).parent if versao else config.TRATADO.parent)
    regras = pasta / "regras_tratamento.csv"
    if regras.is_file():
        with regras.open(encoding="utf-8-sig", newline="") as arquivo:
            st.dataframe(list(csv.DictReader(arquivo, delimiter=";")), hide_index=True, width="stretch")
    st.caption("Valores extremos estatísticos são sinalizados; correções cadastrais seguem "
               "as regras documentadas. ABNT NBR 5891:2014: arredondamento apenas na apresentação.")
    diagnostico = pasta / "diagnostico.csv"
    if diagnostico.is_file():
        st.subheader("Conferência da importação")
        with diagnostico.open(encoding="utf-8", newline="") as arquivo:
            st.dataframe(list(csv.DictReader(arquivo, delimiter=";")), hide_index=True, width="stretch")
        st.caption("Duplicatas exatas são registradas. As vistas analíticas consolidam as chaves da unidade escolhida.")
    for nome, rotulo in (("manifesto.json", "Baixar manifesto da importação"),
                         ("sinalizadores.csv", "Baixar sinalizadores")):
        if (pasta / nome).is_file():
            st.download_button(rotulo, (pasta / nome).read_bytes(), file_name=nome, key=f"imp_{nome}")


# ---------------------------------------------------------------------------
# Filtros
# ---------------------------------------------------------------------------
def filtros_ui(sessao: camada.Sessao, unidade: str, chave: str) -> list[Filtro]:
    disponiveis = [c for c in dicionario.VARIAVEIS
                   if camada.DONO.get(c) in camada.UNIDADES
                   and c not in ("causa_acidente", "tipo_acidente")]
    rotulos = {f"{dicionario.rotulo(c)} — {c}": c for c in disponiveis}
    escolhidos = st.multiselect("Filtrar por", list(rotulos), key=f"{chave}_campos",
                                help="Filtros de outra entidade entram como condição de "
                                     "existência (EXISTS) e não multiplicam a contagem.")
    filtros: list[Filtro] = []
    for chave_rotulo in escolhidos:
        campo = rotulos[chave_rotulo]
        variavel = dicionario.variavel(campo)
        with st.container(border=True):
            st.caption(f"{variavel.rotulo} · {variavel.escala} · "
                       f"unidade de observação: {variavel.unidade}")
            if variavel.tipo == "data":
                col1, col2 = st.columns(2)
                inicio = col1.date_input("De", value=date(2017, 1, 1), key=f"{chave}_{campo}_de")
                fim = col2.date_input("Até", value=date(2025, 12, 31), key=f"{chave}_{campo}_ate")
                filtros.append(Filtro(campo, "entre", [inicio, fim]))
            elif variavel.tipo == "hora":
                col1, col2 = st.columns(2)
                inicio = col1.time_input("De", value=time(0), key=f"{chave}_{campo}_de")
                fim = col2.time_input("Até", value=time(23, 59, 59), key=f"{chave}_{campo}_ate")
                filtros.append(Filtro(campo, "entre", [inicio, fim]))
            elif variavel.papel == "chave":
                identificador = st.text_input("Identificador exato", key=f"{chave}_{campo}_id").strip()
                if identificador.isdecimal():
                    filtros.append(Filtro(campo, "=", int(identificador)))
                elif identificador:
                    st.warning("Informe um identificador numérico.")
            elif variavel.quantitativa:
                col1, col2 = st.columns(2)
                inicio = col1.number_input("Valor mínimo", value=None, key=f"{chave}_{campo}_min")
                fim = col2.number_input("Valor máximo", value=None, key=f"{chave}_{campo}_max")
                if inicio is not None:
                    filtros.append(Filtro(campo, ">=", inicio))
                if fim is not None:
                    filtros.append(Filtro(campo, "<=", fim))
            else:
                busca = ""
                if campo in ("municipio", "marca", "delegacia", "uop", "tracado_via"):
                    busca = st.text_input("Buscar valores", key=f"{chave}_{campo}_busca").strip()
                valores = sessao.distintos(campo, unidade, limite=301, busca=busca)
                if len(valores) > 300:
                    st.caption("Mostrando 300 resultados; refine a busca para encontrar outro valor.")
                chave_valores = f"{chave}_{campo}_valores"
                anteriores = st.session_state.get(chave_valores, [])
                opcoes = list(dict.fromkeys([*anteriores, *(str(v) for v in valores[:300])]))
                selecionados = st.multiselect("Valores", opcoes, default=anteriores,
                                              key=chave_valores)
                if selecionados:
                    filtros.append(Filtro(campo, "in", selecionados))
                opcao = st.radio("Situação do campo", ["qualquer", "preenchido", "ausente"],
                                 horizontal=True, key=f"{chave}_{campo}_sit")
                if opcao == "preenchido":
                    filtros.append(Filtro(campo, "nao_nulo"))
                elif opcao == "ausente":
                    filtros.append(Filtro(campo, "nulo"))
    return filtros


# ---------------------------------------------------------------------------
# Histórico
# ---------------------------------------------------------------------------
def guardar(resultado, procedimento: str, campo: str | None,
             filtros: list[Filtro], pergunta: str = "", template: dict | None = None) -> None:
    st.session_state.setdefault("historico", [])
    st.session_state["historico"].append({
        "resultado": resultado, "procedimento": procedimento,
        "campo": campo, "filtros": filtros, "pergunta": pergunta, "template": template,
    })


def historico() -> list[dict]:
    return st.session_state.setdefault("historico", [])


def rotulos_historico() -> dict[int, str]:
    return {i: f"{i + 1}. {item['resultado'].titulo}" for i, item in enumerate(historico())}


def mostrar_resultado(item: dict, chave: str) -> None:
    resultado = item["resultado"]
    st.subheader(resultado.titulo)
    st.caption(f"Anos: {', '.join(map(str, resultado.anos))} · "
               f"n = {fmt(resultado.n)} · {'; '.join(resultado.notas)}")
    colunas = st.columns([1.1, 1])
    with colunas[0]:
        st.dataframe(tabela(resultado), width="stretch", height=360)
    with colunas[1]:
        try:
            figura = graficos.figura_para(resultado)
            st.plotly_chart(figura, theme=None, width="stretch", key=f"{chave}_grafico")
        except Exception as erro:
            st.info(f"Gráfico indisponível para este resultado: {erro}")
    st.info(assistente.interpretar(resultado))

    achados = validacao.validar_analise(
        sessao_atual(), resultado, item.get("campo") or "", item["procedimento"])
    if achados:
        with st.expander(f"Validação ({len(achados)} verificações)", expanded=False):
            for achado in achados:
                if achado.nivel == validacao.BLOQUEIO:
                    st.error(f"**{achado.codigo}** — {achado.mensagem}")
                elif achado.nivel == validacao.ATENCAO:
                    st.warning(f"**{achado.codigo}** — {achado.mensagem}")
                else:
                    st.success(f"**{achado.codigo}** — {achado.mensagem}")
    with st.expander("SQL, parâmetros e limitações"):
        st.code(resultado.sql, language="sql")
        st.write("Parâmetros:", resultado.parametros)
        for limitacao in resultado.limitacoes:
            st.write(f"• {limitacao}")

    col1, col2, col3 = st.columns(3)
    col1.download_button("CSV", data=resultado_para_csv(resultado),
                         file_name=f"{evidencia.slug(resultado.titulo)}.csv",
                         mime="text/csv", key=f"{chave}_csv")
    try:
        col2.download_button("PNG", data=bytes_png(resultado),
                             file_name=f"{evidencia.slug(resultado.titulo)}.png",
                             mime="image/png", key=f"{chave}_png")
    except Exception:
        pass
    if col3.button("Publicar evidência", icon=":material/save:", key=f"{chave}_publicar"):
        try:
            pasta = evidencia.publicar(resultado, sessao_atual())
            st.success(f"Evidência publicada em `{pasta}`")
        except (OSError, ValueError) as erro:
            st.error(f"Não foi possível publicar a evidência: {erro}")


def resultado_para_csv(resultado) -> bytes:
    buffer = io.StringIO()
    import csv

    escritor = csv.writer(buffer)
    escritor.writerow(resultado.colunas)
    escritor.writerows(resultado.linhas)
    return buffer.getvalue().encode("utf-8")


# ---------------------------------------------------------------------------
# Cabeçalho e fonte
# ---------------------------------------------------------------------------
@st.dialog("Documentação do Kit", width="large")
def abrir_documentacao() -> None:
    documentos = {
        "Entenda cada parte do Kit": "conceitos.md",
        "Manual completo": "kit-analitico.md",
        "Dicionário de dados": "dicionario-de-dados.md",
        "Linguagem visual": "visual-language.md",
    }
    documento = st.selectbox("Documento", list(documentos), key="doc_documento")
    nome = documentos[documento]
    texto = (config.RAIZ / "docs" / nome).read_text(encoding="utf-8")
    st.download_button("Baixar Markdown", texto, file_name=nome, mime="text/markdown",
                       icon=":material/download:", on_click="ignore")
    if documento in ("Entenda cada parte do Kit", "Manual completo"):
        partes = re.split(r"(?m)(?=^## )", texto)
        secoes = {parte.splitlines()[0].removeprefix("## "): parte for parte in partes[1:]}
        secao = st.selectbox("Seção do documento", ["Visão geral", *secoes], key=f"doc_secao_{nome}")
        texto = partes[0] if secao == "Visão geral" else secoes[secao]
    # Links relativos são úteis nos arquivos Markdown, mas não resolvem dentro do aplicativo.
    texto = re.sub(r"\[([^\]\n]+)\]\((?!https?://)([^)\n]+)\)", r"\1", texto)
    st.markdown(texto)


with st.container(key="cabecalho_kit", gap="small"):
    st.html('<p class="kit-identificador">Jornada PRF</p>')
    st.title("Kit analítico", anchor=False)
    st.markdown("Sinistros rodoviários · 2017–2025")

versoes = sorted((p.name for p in config.pasta_importacoes().glob("*")
                  if not p.name.startswith(".") and (p / "manifesto.json").is_file()), reverse=True)
with st.sidebar:
    st.header("Recorte dos dados", anchor=False)
    versao_fonte = st.selectbox("Versão da base", [None, *versoes], key="versao_fonte",
                                format_func=lambda versao: versao or "Base original da Jornada")
anos, tratada = anos_disponiveis(versao_fonte)
if not anos:
    with st.sidebar:
        if st.button("Documentação", icon=":material/menu_book:", key="abrir_documentacao", type="tertiary"):
            abrir_documentacao()
    st.info("Nenhuma base ativa. Importe os CSVs para começar.")
    modulo_importacao()
    st.stop()

with st.sidebar:
    st.session_state["anos"] = st.multiselect(
        "Anos na análise", anos, default=anos,
        key=f"recorte_{versao_fonte or 'original'}",
        help="Cada ano é uma partição; só as selecionadas são lidas.")
    st.caption(("Camada tratada (regras T01–T12)." if tratada else
                "Camada derivada do bruto (tratamento mínimo)."))
    if anos_escolhidos():
        try:
            volumes = volumetria(tuple(anos_escolhidos()), versao_fonte)
            with st.expander("Volumes no recorte"):
                st.table([{"Unidade": unidade, "Total": fmt(sum(linha[unidade] for linha in volumes))}
                          for unidade in volumes[0] if unidade != "ano"])
        except Exception as erro:
            st.error(str(erro))
            st.stop()
    st.divider()
    if st.button("Documentação", icon=":material/menu_book:", key="abrir_documentacao", type="tertiary"):
        abrir_documentacao()
    st.caption(f"Versão {config.VERSAO} · {config.HASH_CODIGO}")
    if historico():
        st.caption(f"{len(historico())} análise(s) na sessão")

if not anos_escolhidos():
    st.warning("Selecione ao menos um ano na barra lateral.")
    st.stop()

abas = st.tabs([":material/menu_book: Catálogo de dados",
                ":material/database: Importação e tratamento",
                ":material/functions: Biblioteca estatística",
                ":material/bar_chart: Painel de visualização",
                ":material/fact_check: Validador estatístico",
                ":material/assignment: Relatório e apresentação"],
               key="navegacao_kit")

# ---------------------------------------------------------------------------
# 1. Catálogo
# ---------------------------------------------------------------------------
with abas[0]:
    st.header("Catálogo de dados", anchor=False)

    fonte = sessao_atual().fonte
    periodo = str(fonte.anos[0]) if len(fonte.anos) == 1 else f"{fonte.anos[0]}–{fonte.anos[-1]}"
    camada_rotulo = "Base tratada" if fonte.tratada else "Base derivada"
    st.caption(f"{periodo} · {len(fonte.anos)} ano(s) selecionado(s) · {camada_rotulo}")

    st.subheader("Volumetria por ano")
    st.dataframe(volumes, hide_index=True, width="stretch")
    st.subheader("Variáveis e completude")
    completude = completude_por_unidade(tuple(anos_escolhidos()), versao_fonte)
    linhas_catalogo = []
    for nome, variavel in dicionario.VARIAVEIS.items():
        info = completude.get(nome)
        ausentes = info["ausentes_%"] if info else None
        linhas_catalogo.append({
            "variável": nome,
            "rótulo": variavel.rotulo,
            "tipo": variavel.tipo,
            "escala": variavel.escala,
            "unidade de observação": variavel.unidade,
            "papel": variavel.papel,
            "domínio": variavel.dominio,
            "preenchido %": fmt(100 - ausentes, 2) if ausentes is not None else "—",
            "ausentes %": fmt(ausentes, 2) if ausentes is not None else "—",
            "ausentes": info["ausentes"] if info else None,
            "n": fmt(info["total"]) if info else "—",
            "tratamento": variavel.tratamento,
        })
    st.dataframe(linhas_catalogo, width="stretch", height=520, hide_index=True)

    st.subheader("Granularidade")
    st.markdown(
        "- **ocorrência** = `(ano, id)` — um acidente.\n"
        "- **pessoa** = `(ano, pesid)` — um envolvido.\n"
        "- **veículo** = `(ano, id_veiculo)` — um veículo.\n"
        "- **ocorrência × causa × tipo** = `(ano, id, causa harmonizada, tipo harmonizado)`.\n"
        "- **Linha do CSV** = envolvido × causa × tipo, sujeita a repetição de pessoas e ocorrências."
    )
    st.warning("Somar `mortos` na tabela de linhas infla o total de vítimas. O kit conta "
               "pessoas distintas na vista `pessoas` e ocorrências com óbito em `ocorrencias`.")

    with st.expander("Fonte, dicionário e regras de tratamento"):
        for aviso in fonte.avisos:
            st.caption(aviso)
        st.markdown(f"[Dicionários oficiais da PRF]({config.DICIONARIO_PRF})")
        st.json({nome: v.como_dict() for nome, v in dicionario.VARIAVEIS.items()})

# ---------------------------------------------------------------------------
# 2. Explorador
# ---------------------------------------------------------------------------
with abas[1]:
    modulo_importacao()

def modulo_explorador():
    st.header("Explorador de dados")
    unidade = st.selectbox("Unidade de análise", list(camada.UNIDADES),
                           format_func=lambda u: camada.ROTULO_UNIDADE[u], key="exp_unidade")
    disponiveis = camada.campos_analisaveis(unidade)
    rotulos = {f"{dicionario.rotulo(c)} — {c}": c for c in disponiveis}
    padrao = [r for r, c in rotulos.items()
              if c in ("uf", "data_inversa", "classificacao_acidente", "idade", "sexo")][:4]
    escolhidos = st.multiselect("Colunas", list(rotulos), default=padrao, key="exp_colunas")
    filtros = filtros_ui(sessao_atual(), unidade, "exp")
    agrupar = st.checkbox("Agrupar pelas colunas selecionadas")
    metrica, medida = "contagem", None
    if agrupar:
        rotulos_metricas = {"Contagem": "contagem", "Soma": "soma", "Média": "media"}
        metrica = rotulos_metricas[st.selectbox("Métrica", list(rotulos_metricas))]
        if metrica != "contagem":
            medidas = [c for c in disponiveis if dicionario.variavel(c).tipo in ("inteiro", "real")
                       and dicionario.variavel(c).quantitativa and camada.dono(c) == unidade]
            medida = st.selectbox("Medida no grão escolhido", medidas,
                                   format_func=dicionario.rotulo)
    limite = st.slider("Máximo de linhas exibidas", 20, 500, 100, step=20)

    if st.button("Consultar", type="primary", icon=":material/search:", key="exp_botao"):
        if not escolhidos:
            st.warning("Selecione ao menos uma coluna.")
        else:
            campos = [rotulos[r] for r in escolhidos]
            try:
                if agrupar:
                    agrupado = est.agrupar(sessao_atual(), campos, unidade, filtros,
                                           metrica=metrica, campo_medida=medida, limite=limite)
                    colunas, linhas = agrupado.colunas, agrupado.linhas
                    sql, parametros = agrupado.sql, agrupado.parametros
                else:
                    colunas, linhas, sql, parametros = sessao_atual().tabela(
                        unidade, campos, filtros, limite=limite)
                st.caption(f"{len(linhas)} linha(s) · grão: {camada.ROTULO_UNIDADE[unidade]}")
                st.dataframe([{c: fmt(v) for c, v in zip(colunas, l)} for l in linhas],
                             width="stretch", hide_index=True)
                st.download_button(
                    "Baixar CSV",
                    data=resultado_para_csv(type("R", (), {
                        "colunas": colunas, "linhas": linhas})()),
                    file_name=f"amostra_{unidade}.csv", mime="text/csv")
                with st.expander("SQL executado"):
                    st.code(sql, language="sql")
                    st.write("Parâmetros:", parametros)
            except Exception as erro:
                st.error(f"Falha na consulta: {erro}")

    with st.expander("Consulta SQL livre (somente leitura)", icon=":material/code:"):
        st.caption("Aceita SELECT/WITH sobre as vistas `ocorrencias`, `pessoas`, "
                   "`veiculos`, `causas` e `linhas`.")
        sql_livre = st.text_area("SQL", "SELECT * FROM ocorrencias LIMIT 20", height=120)
        if st.button("Executar SQL", key="exp_sql"):
            try:
                consulta = camada.validar_sql_livre(sql_livre)
                colunas, linhas = sessao_atual().executar(consulta, max_linhas=limite + 1)
                st.dataframe([{c: fmt(v) for c, v in zip(colunas, l)} for l in linhas[:limite]],
                             width="stretch", hide_index=True)
                st.caption(f"{min(limite, len(linhas))} linha(s) exibida(s)"
                           + (" · consulte com filtros para reduzir a saída" if len(linhas) > limite else ""))
            except Exception as erro:
                st.error(f"Consulta recusada ou inválida: {erro}")

# ---------------------------------------------------------------------------
# 3. Estatística
# ---------------------------------------------------------------------------
with abas[2]:
    st.header("Biblioteca estatística")
    unidade = st.selectbox("Unidade de análise", list(camada.UNIDADES),
                           format_func=lambda u: camada.ROTULO_UNIDADE[u], key="est_unidade")
    procedimento_rotulo = st.selectbox("Procedimento", list(PROCEDIMENTOS), key="est_proc")
    procedimento = PROCEDIMENTOS[procedimento_rotulo]
    campos = camada.campos_analisaveis(unidade)
    quantitativas = [c for c in campos if dicionario.variavel(c).quantitativa]
    categoricas = [c for c in campos if not dicionario.variavel(c).quantitativa]

    rotulos_q = {f"{dicionario.rotulo(c)} — {c}": c for c in quantitativas}
    rotulos_c = {f"{dicionario.rotulo(c)} — {c}": c for c in categoricas}
    campo = None
    segundo = None
    parametros_extra: dict = {}
    if procedimento in ("resumo", "classes"):
        if not quantitativas:
            st.warning("Esta unidade não tem variável quantitativa para este procedimento.")
            campo = None
        else:
            campo = rotulos_q[st.selectbox("Variável quantitativa", list(rotulos_q),
                                           key="est_campo_q")]
        if procedimento == "classes":
            metodo = st.selectbox("Regra quando número e largura estão vazios", ["aula", "sturges"],
                                  format_func=lambda m: "Aula 4 · raiz de n" if m == "aula" else "Sturges")
            col1, col2 = st.columns(2)
            k = col1.number_input("Número de classes (opcional)", min_value=1,
                                  max_value=40, value=None, key="est_k")
            largura = col2.number_input("Largura da classe (vazio = automática)",
                                        min_value=0.0, value=None, key="est_largura")
            parametros_extra = {"metodo_classes": metodo, "k": int(k) if k else None,
                                "largura": float(largura) if largura else None}
    elif procedimento in ("frequencia",):
        rotulos_freq = rotulos_c | rotulos_q
        campo = rotulos_freq[st.selectbox("Variável", list(rotulos_freq), key="est_campo_c")] \
            if rotulos_freq else None
    elif procedimento == "cruzamento":
        col1, col2 = st.columns(2)
        campo = rotulos_c[col1.selectbox("Linhas", list(rotulos_c), key="est_linha")] \
            if rotulos_c else None
        segundo = rotulos_c[col2.selectbox("Colunas", list(rotulos_c), index=min(1, len(rotulos_c) - 1),
                                          key="est_coluna")] \
            if rotulos_c else None
        parametros_extra = {"normalizacao": st.selectbox(
            "Normalização", ["absoluta", "linha", "coluna", "total"], key="est_norm")}
    elif procedimento == "serie":
        periodo = st.selectbox("Período", ["ano", "trimestre", "mes", "ano_mes"],
                               key="est_periodo")
        parametros_extra = {"periodo": periodo}
    elif procedimento == "dispersao":
        col1, col2 = st.columns(2)
        campo = rotulos_q[col1.selectbox("Eixo X", list(rotulos_q), key="est_x")] \
            if rotulos_q else None
        segundo = rotulos_q[col2.selectbox("Eixo Y", list(rotulos_q), key="est_y")] \
            if rotulos_q else None

    filtros = filtros_ui(sessao_atual(), unidade, "est")
    grupos = []
    if dimensao := st.selectbox("Separar por grupo", [None, *categoricas], key="est_grupo",
                               format_func=lambda c: dicionario.rotulo(c) if c else "Sem agrupamento"):
        valores = sessao_atual().distintos(dimensao, unidade, limite=301)
        if len(valores) > 300:
            st.caption("Mostrando os primeiros 300 grupos. Para um recorte específico, use os filtros.")
        grupos = st.multiselect("Grupos a comparar (até 8)", valores[:300], max_selections=8,
                               key=f"est_grupos_{dimensao}")

    if st.button("Calcular", type="primary", icon=":material/calculate:", key="est_calcular"):
        try:
            if dimensao and not grupos:
                raise ValueError("Selecione os grupos que deseja comparar.")
            template = {"procedimento": procedimento, "unidade": unidade, "campo": campo,
                        "segundo": segundo, "opcoes": parametros_extra}
            calculos = []
            for grupo in grupos or [None]:
                recorte = [*filtros, Filtro(dimensao, "=", grupo)] if dimensao else filtros
                resultado = est.executar_template(sessao_atual(), filtros=recorte, **template)
                if dimensao:
                    resultado.titulo += f" · {dicionario.rotulo(dimensao)}: {fmt(grupo)}"
                calculos.append((resultado, recorte))
            for resultado, recorte in calculos:
                guardar(resultado, procedimento, campo, recorte, template=template)
            st.session_state["ultimo"] = len(historico()) - len(calculos)
        except Exception as erro:
            st.error(f"Não foi possível calcular: {erro}")

    if historico():
        rotulos_resultados = rotulos_historico()
        indice = st.selectbox("Resultado calculado", list(rotulos_resultados),
                              index=st.session_state.get("ultimo", len(historico()) - 1),
                              format_func=rotulos_resultados.__getitem__, key="est_resultado")
        mostrar_resultado(historico()[indice], f"est_{indice}")

with abas[2], st.expander("Complemento · Explorador de dados e SQL", icon=":material/search:"):
    modulo_explorador()

# ---------------------------------------------------------------------------
# 4. Visualização
# ---------------------------------------------------------------------------
with abas[3]:
    st.header("Painel de visualização")
    if not historico():
        st.info("Calcule uma análise na Biblioteca estatística para visualizá-la aqui.")
    else:
        opcoes = {f"{i + 1}. {item['resultado'].titulo}": i
                  for i, item in enumerate(historico())}
        escolha = st.selectbox("Análise", list(opcoes), key="vis_analise")
        item = historico()[opcoes[escolha]]
        resultado = item["resultado"]
        with st.expander("Aplicar outro recorte a este template"):
            template = item.get("template")
            if not template:
                st.caption("Use a Biblioteca estatística para refazer esta configuração.")
            else:
                filtros_painel = filtros_ui(sessao_atual(), resultado.unidade, "vis_recorte")
                st.caption("Os novos filtros se somam aos da análise. Os anos vêm da barra lateral.")
                if st.button("Atualizar recorte", icon=":material/tune:", key="vis_refazer"):
                    try:
                        recorte = [*item["filtros"], *filtros_painel]
                        novo = est.executar_template(sessao_atual(), filtros=recorte, **template)
                        novo.titulo += " · novo recorte"
                        guardar(novo, item["procedimento"], item["campo"], recorte, template=template)
                        st.session_state["vis_resultado_novo"] = (escolha, novo)
                    except Exception as erro:
                        st.error(f"Não foi possível atualizar o recorte: {erro}")
                novo = st.session_state.get("vis_resultado_novo")
                if novo and novo[0] == escolha:
                    resultado = novo[1]
        st.caption(f"Anos: {', '.join(map(str, resultado.anos))} · {'; '.join(resultado.notas)}")

        sugestao = graficos.recomendacao(
            item.get("campo") or "", [], n_distintos=len(resultado.dados.get("categorias", [])),
            cruzamento=resultado.tipo == "cruzamento")
        disponiveis = graficos.tipos_para(resultado)
        if sugestao["grafico"] in disponiveis:
            st.caption(f"Recomendação: **{sugestao['grafico']}** — {sugestao['justificativa']}")
        elif resultado.tipo == "resumo":
            st.caption("Recomendação: boxplot — mostra mediana, quartis e dispersão do resumo.")

        tipos = [rotulo for rotulo, grafico in GRAFICOS.items()
                 if grafico is None or grafico in disponiveis]
        tipo_rotulo = st.radio("Gráfico", tipos, horizontal=True, key="vis_tipo")
        try:
            figura = graficos.figura_para(resultado, GRAFICOS[tipo_rotulo])
            st.plotly_chart(figura, theme=None, width="stretch", key="vis_grafico")
        except Exception as erro:
            st.error(f"Gráfico indisponível: {erro}")

        st.dataframe(tabela(resultado), width="stretch", hide_index=True)
        try:
            st.download_button("Baixar PNG", data=bytes_png(resultado, GRAFICOS[tipo_rotulo]),
                               file_name=f"{evidencia.slug(resultado.titulo)}.png",
                               mime="image/png", icon=":material/download:")
        except Exception as erro:
            st.caption(f"Exportação PNG indisponível: {erro}")

        with st.expander("Por que este gráfico"):
            variavel = dicionario.VARIAVEIS.get(item.get("campo") or "")
            if variavel:
                st.write(f"Escala de **{variavel.rotulo}**: `{variavel.escala}`. "
                         f"Unidade de observação: **{variavel.unidade}**. "
                         f"A escala define o gráfico; não é preferência visual.")

# ---------------------------------------------------------------------------
# 5. Validador
# ---------------------------------------------------------------------------
with abas[4]:
    st.header("Validador estatístico")
    if historico():
        rotulos_resultados = rotulos_historico()
        indice = st.selectbox("Análise para verificar", list(rotulos_resultados),
                              format_func=rotulos_resultados.__getitem__,
                              key="val_analise")
        item_val = historico()[indice]
        res_val = item_val["resultado"]
        st.caption(f"Unidade: {camada.ROTULO_UNIDADE[res_val.unidade]} · "
                   f"Anos: {', '.join(map(str, res_val.anos))} · n = {fmt(res_val.n)}")
        checados = res_val.dados.get("checklist", [])
        progresso = st.empty()
        feitos = [criterio for i, criterio in enumerate(apresentacao.CHECKLIST)
                  if st.checkbox(criterio, value=criterio in checados,
                                 key=f"checklist_{indice}_{i}")]
        progresso.progress(len(feitos) / len(apresentacao.CHECKLIST),
                           text=f"{len(feitos)}/7 verificações concluídas")
        res_val.dados["checklist"] = feitos
        with st.expander("Checagens automáticas desta análise"):
            for achado in validacao.validar_analise(
                    sessao_atual(), res_val, item_val["campo"] or "", item_val["procedimento"]):
                st.write(f"**{achado.nivel}** — {achado.mensagem}")
    else:
        st.caption("0/7 verificações concluídas · calcule uma análise para aplicar o checklist.")
        for criterio in apresentacao.CHECKLIST:
            st.checkbox(criterio, disabled=True, key=f"checklist_inicial_{criterio}")

    st.write("Verificações estruturais e de procedimento. `bloqueio` impede a "
             "interpretação; `atenção` exige ressalva; `info` documenta a decisão.")
    if st.button("Executar validação da fonte", type="primary", icon=":material/fact_check:",
                 key="val_rodar"):
        try:
            achados = validacao.validar_fonte(sessao_atual(), anos_escolhidos())
            st.session_state["achados_fonte"] = [a.como_dict() for a in achados]
        except Exception as erro:
            st.error(f"Falha na validação: {erro}")

    achados = st.session_state.get("achados_fonte", [])
    if achados:
        ordem = {validacao.BLOQUEIO: 0, validacao.ATENCAO: 1, validacao.INFO: 2}
        for achado in sorted(achados, key=lambda a: ordem.get(a["nivel"], 3)):
            texto = f"**{achado['codigo']}** — {achado['mensagem']}"
            if achado["nivel"] == validacao.BLOQUEIO:
                st.error(texto)
            elif achado["nivel"] == validacao.ATENCAO:
                st.warning(texto)
            else:
                st.success(texto)
            with st.expander(f"Detalhe de {achado['codigo']}"):
                st.json(achado["detalhe"])

    st.subheader("Verificações de procedimento")
    st.markdown(
        "- Média, mediana e desvio-padrão só são aceitos para variáveis quantitativas.\n"
        "- Frequência simples não é indicada para variáveis quantitativas com muitos valores.\n"
        "- Identificadores não têm distribuição interpretável.\n"
        "- Km é posição na rodovia, não exposição ao risco.\n"
        "- A soma das classes é conferida contra o número de valores válidos."
    )
    rotulos_validacao = {f"{dicionario.rotulo(c)} — {c}": c
                         for c in dicionario.VARIAVEIS}
    campo = rotulos_validacao[st.selectbox(
        "Variável para inspecionar", list(rotulos_validacao),
        index=list(rotulos_validacao.values()).index("idade"),
        key="val_campo")]
    procedimento = PROCEDIMENTOS[st.selectbox(
        "Procedimento pretendido", list(PROCEDIMENTOS), key="val_proc")]
    for achado in validacao.validar_procedimento(campo, procedimento):
        texto = f"**{achado.codigo}** — {achado.mensagem}"
        if achado.nivel == validacao.BLOQUEIO:
            st.error(texto)
        elif achado.nivel == validacao.ATENCAO:
            st.warning(texto)
        else:
            st.success(texto)

# ---------------------------------------------------------------------------
# 6. Relatórios
# ---------------------------------------------------------------------------
def cadastrar_desafio(desafios: dict, publicados: dict) -> None:
    opcoes = [None, *desafios]
    atual = st.selectbox("Desafio para editar", opcoes, key="desafio_edicao",
                         format_func=lambda chave: desafios[chave]["titulo"] if chave else "Novo desafio")
    dados_desafio = desafios.get(atual, {})
    with st.form(f"cadastro_{atual or 'novo'}"):
        titulo_desafio = st.text_input("Título do desafio", dados_desafio.get("titulo", ""))
        enunciado = st.text_area("Enunciado", dados_desafio.get("pergunta", ""))
        responsavel = st.text_input("Responsável", dados_desafio.get("responsavel", ""))
        resposta = st.text_area("Resposta sintética", dados_desafio.get("resposta", ""))
        metodo = st.text_area("Justificativa estatística", dados_desafio.get("metodologia", ""))
        conclusao = st.text_area("Conclusão", dados_desafio.get("conclusao", ""))
        restricoes = st.text_area("Limitações (uma por linha)", "\n".join(dados_desafio.get("limitacoes", [])))
        provas = st.multiselect("Evidências publicadas", list(publicados),
                                default=[p for p in dados_desafio.get("evidencias", []) if p in publicados],
                                format_func=lambda p: f"{publicados[p]['titulo']} · {p}")
        if st.form_submit_button("Salvar desafio"):
            if not titulo_desafio.strip() or not enunciado.strip():
                st.warning("Informe o título e o enunciado do desafio.")
            else:
                dados = {"titulo": titulo_desafio.strip(), "pergunta": enunciado.strip(),
                         "responsavel": responsavel.strip(), "resposta": resposta.strip(),
                         "metodologia": metodo.strip(), "conclusao": conclusao.strip(),
                         "limitacoes": [linha.strip() for linha in restricoes.splitlines() if linha.strip()],
                         "evidencias": provas}
                apresentacao.cadastrar(config.RESULTADOS / "desafios", dados, atual)
                st.session_state["desafio_salvo"] = titulo_desafio.strip()
                st.rerun()


def secao_desafio(desafio: dict) -> relatorios.Secao:
    resultados = []
    achados = []
    for nome in desafio["evidencias"]:
        pasta = config.RESULTADOS / nome
        resultado = evidencia.resultado_publicado(pasta)
        resultados.append(resultado)
        verificacao = evidencia.verificar(pasta)
        nivel = validacao.INFO if verificacao["ok"] else validacao.BLOQUEIO
        achados.append(validacao.Achado("EVIDENCIA", nivel,
                                       f"{nome}: {'reproduzida' if verificacao['ok'] else 'divergente'}").como_dict())
        feitos = resultado.dados.get("checklist", [])
        achados.append(validacao.Achado("CHECKLIST", validacao.INFO if len(feitos) == 7 else validacao.ATENCAO,
                                       f"{len(feitos)}/7 itens do checklist registrados na evidência.").como_dict())
    return relatorios.Secao(
        titulo=desafio["titulo"], pergunta=desafio["pergunta"], responsavel=desafio["responsavel"],
        resposta=desafio["resposta"], metodologia=desafio["metodologia"], conclusao=desafio["conclusao"],
        resultados=resultados, limitacoes=list(dict.fromkeys(
            [*desafio["limitacoes"], *(l for r in resultados for l in r.limitacoes)])),
        achados=achados, evidencias=desafio["evidencias"],
    )


with abas[5]:
    st.header("Relatório e apresentação")
    desafios = apresentacao.listar_desafios(config.RESULTADOS / "desafios")
    publicados = {i["pasta"]: i for i in evidencia.listar()}
    if titulo_salvo := st.session_state.pop("desafio_salvo", None):
        st.success(f"Desafio salvo: {titulo_salvo}")
    with st.expander("Cadastrar e editar desafios", icon=":material/edit_note:"):
        cadastrar_desafio(desafios, publicados)
    with st.expander("Protocolo do pitch · 10 minutos", icon=":material/timer:"):
        st.dataframe([{"Duração": tempo, "Bloco": etapa, "O que apresentar": texto}
                      for tempo, etapa, texto in apresentacao.PITCH], hide_index=True, width="stretch")
        arquivo_equipe = config.RESULTADOS / "equipe.json"
        salvos = json.loads(arquivo_equipe.read_text(encoding="utf-8")) if arquivo_equipe.is_file() else {}
        for i, papel in enumerate(apresentacao.PAPEIS):
            st.session_state.setdefault(f"papel_{i}", salvos.get(papel, ""))
        equipe = {papel: st.text_input(papel, key=f"papel_{i}") for i, papel in enumerate(apresentacao.PAPEIS)}
        if st.button("Salvar divisão de papéis", key="salvar_equipe"):
            apresentacao.salvar(arquivo_equipe, equipe)
            st.success("Divisão de papéis salva.")
    if not historico() and not desafios:
        st.info("Cadastre um desafio ou calcule uma análise para montar o relatório-resposta.")
    else:
        with st.form("form_relatorio"):
            titulo = st.text_input("Título", "Análise descritiva dos acidentes da PRF")
            pergunta = st.text_area("Pergunta central",
                                    "Como se distribuem os acidentes e as vítimas na base da PRF?")
            autor = st.text_input("Autor", "")
            consideracoes = st.text_area("Considerações iniciais", "")
            ids_desafios = st.multiselect("Desafios incluídos", list(desafios), default=list(desafios),
                                         format_func=lambda chave: desafios[chave]["titulo"])
            escolhas = st.multiselect(
                "Análises incluídas",
                [f"{i + 1}. {item['resultado'].titulo}" for i, item in enumerate(historico())],
                default=[] if desafios else [f"{i + 1}. {item['resultado'].titulo}"
                                             for i, item in enumerate(historico())])
            gerar = st.form_submit_button("Gerar PDF + CSV + PNG", type="primary")

        if gerar and not (escolhas or ids_desafios):
            st.warning("Selecione ao menos um desafio ou uma análise para gerar o relatório.")
        elif gerar:
            indices = [int(e.split(".")[0]) - 1 for e in escolhas]
            secoes = []
            for chave in ids_desafios:
                try:
                    secoes.append(secao_desafio(desafios[chave]))
                except (OSError, ValueError, KeyError) as erro:
                    st.error(f"Não foi possível abrir a evidência do desafio «{desafios[chave]['titulo']}»: {erro}")
            for indice in indices:
                item = historico()[indice]
                resultado = item["resultado"]
                achados = [a.como_dict() for a in validacao.validar_analise(
                    sessao_atual(), resultado, item.get("campo") or "",
                    item["procedimento"])]
                feitos = resultado.dados.get("checklist", [])
                achados.append(validacao.Achado("CHECKLIST", validacao.INFO if len(feitos) == 7 else validacao.ATENCAO,
                                               f"{len(feitos)}/7 verificações concluídas.").como_dict())
                secoes.append(relatorios.Secao(
                    titulo=resultado.titulo,
                    pergunta=item.get("pergunta") or resultado.titulo,
                    resposta=assistente.interpretar(resultado),
                    metodologia=assistente.justificar(
                        item["procedimento"], item.get("campo"), resultado.unidade),
                    conclusao=", ".join(resultado.notas),
                    resultados=[resultado], limitacoes=resultado.limitacoes,
                    achados=achados))
            if len(secoes) == len(ids_desafios) + len(indices):
                fontes = [r.fonte for secao in secoes for r in secao.resultados]
                fonte = fontes[0] if fontes and all(f == fontes[0] for f in fontes) else {
                    "fonte": "fontes por análise (ver relatorio.json)" if fontes else "sem evidência vinculada",
                    "anos": sorted({ano for f in fontes for ano in f["anos"]}),
                }
                relatorio = relatorios.montar(titulo, pergunta, secoes, autor=autor,
                                              consideracoes=consideracoes, fonte=fonte, equipe=equipe)
                pasta = relatorios.publicar(relatorio)
                st.success(f"Relatório gerado em `{pasta}`")
                st.session_state["pasta_relatorio"] = str(pasta)

        pasta = st.session_state.get("pasta_relatorio")
        if pasta and Path(pasta).exists():
            pasta = Path(pasta)
            pdf = pasta / "relatorio.pdf"
            if pdf.exists():
                st.download_button("Baixar PDF", data=pdf.read_bytes(),
                                    file_name=pdf.name, mime="application/pdf", icon=":material/download:")
            csv = pasta / "resultados_consolidados.csv"
            if csv.exists():
                st.download_button("Baixar CSV consolidado", data=csv.read_bytes(),
                                    file_name=csv.name, mime="text/csv", icon=":material/download:")
            arquivos = sorted(p.relative_to(pasta) for p in pasta.rglob("*") if p.is_file())
            st.write("Arquivos gerados:")
            st.dataframe([{"arquivo": str(a)} for a in arquivos], hide_index=True,
                         width="stretch")
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as pacote:
                for arquivo in arquivos:
                    pacote.write(pasta / arquivo, arquivo)
            st.download_button("Baixar pacote (.zip)", data=buffer.getvalue(),
                               file_name=f"{pasta.name}.zip", mime="application/zip", icon=":material/download:")

# ---------------------------------------------------------------------------
# 7. Assistente
# ---------------------------------------------------------------------------
with abas[2], st.expander("Complemento · Assistente de análise", icon=":material/lightbulb:"):
    st.header("Assistente de análise")
    st.caption("Revise o plano antes de executar. Os números e as evidências vêm do DuckDB.")
    usar_api = False
    if deepseek.configurado():
        usar_api = st.radio("Planejamento", ("Local", "DeepSeek"), index=1,
                            horizontal=True, key="ia_modo") == "DeepSeek"
        if usar_api:
            st.caption("O enunciado e o catálogo vão ao DeepSeek. Os registros da PRF ficam no Kit.")
    else:
        st.caption("Modo local ativo. Configure DEEPSEEK_API_KEY para habilitar o DeepSeek.")

    exemplo = st.selectbox("Exemplos", ["(escrever pergunta)"] + assistente.EXEMPLOS,
                           key="ia_exemplo")
    pergunta = st.text_input("Pergunta",
                             "" if exemplo.startswith("(") else exemplo, key="ia_pergunta")

    plano = None
    if pergunta.strip() and usar_api:
        chave_plano = (pergunta, tuple(anos), tuple(anos_escolhidos()), deepseek.modelo())
        if st.button("Propor plano com DeepSeek", key="ia_propor"):
            st.session_state.pop("ia_proposta", None)
            try:
                with st.spinner("Consultando DeepSeek…"):
                    proposta = deepseek.planejar(pergunta, anos, anos_escolhidos())
                st.session_state["ia_proposta"] = (chave_plano, proposta)
            except deepseek.ErroDeepSeek as erro:
                st.warning(f"{erro} Use o planejamento local para continuar.")
        salvo = st.session_state.get("ia_proposta")
        if salvo and salvo[0] == chave_plano:
            if isinstance(salvo[1], str):
                st.info(salvo[1])
                st.caption("Complete o enunciado e solicite outro plano.")
            else:
                plano = salvo[1]
    elif pergunta.strip():
        plano = assistente.planejar(pergunta, anos)

    if plano:
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Intenção", plano.intencao)
        col2.metric("Unidade", camada.ROTULO_UNIDADE[plano.unidade])
        col3.metric("Variável", dicionario.rotulo(plano.campo) if plano.campo else "—")
        col4.metric("Planejamento", "Local" if plano.origem == "local" else "DeepSeek")

        if plano.filtros:
            st.write("**Filtros:** " + "; ".join(
                f"{dicionario.rotulo(f.campo)} {f.operador} {f.valor}" for f in plano.filtros))
        st.caption(f"Anos da consulta: {', '.join(map(str, plano.anos or anos_escolhidos()))}")
        if plano.ambiguidades:
            for ambiguidade in plano.ambiguidades:
                st.warning(ambiguidade)
        st.info(plano.justificativa)
        with st.expander("Detalhes do plano"):
            st.json(plano.para_dict())

        if st.button("Executar plano", type="primary", key="ia_executar"):
            try:
                anos_plano = tuple(plano.anos or anos_escolhidos())
                resultado = assistente.executar(abrir_sessao(anos_plano, versao_fonte), plano)
                guardar(resultado, plano.intencao, plano.campo, plano.filtros, pergunta)
                st.session_state["ultimo"] = len(historico()) - 1
                st.rerun()
            except Exception as erro:
                st.error(f"Plano não executável: {erro}")

    if historico() and st.session_state.get("ultimo") is not None:
        indice = st.session_state["ultimo"]
        if indice < len(historico()):
            with st.expander("Última análise executada", expanded=False):
                item = historico()[indice]
                mostrar_resultado(item, f"ia_{indice}")
                if usar_api and item.get("pergunta"):
                    st.caption("O comentário usa a conclusão local e as limitações, sem enviar registros.")
                    chave_comentario = f"ia_comentario_{indice}"
                    if st.button("Pedir comentário ao DeepSeek", key=f"{chave_comentario}_botao"):
                        try:
                            with st.spinner("Preparando comentário…"):
                                st.session_state[chave_comentario] = deepseek.comentar(
                                    item["resultado"], item["pergunta"])
                        except deepseek.ErroDeepSeek as erro:
                            st.warning(str(erro))
                    if comentario := st.session_state.get(chave_comentario):
                        st.caption("Comentário qualitativo do DeepSeek · confira com a evidência")
                        st.text(comentario)

    with st.expander("Como o assistente decide"):
        st.markdown(
            "1. O modo local usa regras em português; o DeepSeek propõe um plano ou pede esclarecimento.\n"
            "2. Revise o procedimento, a unidade, os anos e os filtros.\n"
            "3. Ao executar, o motor estatístico gera o SQL e calcula em DuckDB.\n"
            "4. Confira tabela, validação e limitações antes de publicar a evidência."
        )
