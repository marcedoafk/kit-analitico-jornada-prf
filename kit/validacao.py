"""Validador estatístico: verifica grão, chaves, denominadores e limitações.

Cada verificação devolve um `Achado` com código estável, nível e detalhe
numérico. Nível `bloqueio` impede a interpretação; `atencao` exige ressalva;
`info` documenta a decisão. Nada aqui corrige dados silenciosamente.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import dados as camada
from . import dicionario
from .dados import Filtro, Sessao
from .modelo import Resultado

INFO, ATENCAO, BLOQUEIO = "info", "atencao", "bloqueio"


@dataclass
class Achado:
    codigo: str
    nivel: str
    mensagem: str
    detalhe: dict = field(default_factory=dict)

    def como_dict(self) -> dict:
        return {"codigo": self.codigo, "nivel": self.nivel,
                "mensagem": self.mensagem, "detalhe": self.detalhe}


# ---------------------------------------------------------------------------
# Estrutura da fonte
# ---------------------------------------------------------------------------
def validar_fonte(sessao: Sessao, anos: list[int] | None = None) -> list[Achado]:
    anos = sorted(anos or sessao.fonte.anos)
    achados: list[Achado] = []

    for ano in anos:
        linhas = sessao.um("SELECT count(*) FROM linhas WHERE ano = ?", [ano]) or 0
        ocorrencias = sessao.um("SELECT count(*) FROM ocorrencias WHERE ano = ?", [ano]) or 0
        pessoas = sessao.um("SELECT count(*) FROM pessoas WHERE ano = ?", [ano]) or 0
        veiculos = sessao.um("SELECT count(*) FROM veiculos WHERE ano = ?", [ano]) or 0
        sem_id = sessao.um(
            "SELECT count(*) FROM linhas WHERE ano = ? AND id_num IS NULL", [ano]) or 0
        sem_pesid = sessao.um(
            "SELECT count(*) FROM linhas WHERE ano = ? AND pesid_num IS NULL", [ano]) or 0
        achados.append(Achado(
            f"GRAO-{ano}", INFO,
            f"{ano}: {linhas:,} linhas → {ocorrencias:,} ocorrências, {pessoas:,} pessoas, "
            f"{veiculos:,} veículos.",
            {"linhas": linhas, "ocorrencias": ocorrencias, "pessoas": pessoas,
             "veiculos": veiculos,
             "linhas_por_ocorrencia": round(linhas / ocorrencias, 3) if ocorrencias else None,
             "linhas_sem_id": sem_id, "linhas_sem_pesid": sem_pesid},
        ))

    orfas = sessao.um("""
        SELECT count(*) FROM pessoas p
        LEFT JOIN ocorrencias o ON o.ano = p.ano AND o.id_num = p.id_num
        WHERE o.id_num IS NULL
    """) or 0
    achados.append(Achado(
        "ORFAOS-PESSOA", BLOQUEIO if orfas else INFO,
        f"{orfas:,} pessoas sem ocorrência correspondente." if orfas else
        "Toda pessoa está ligada a uma ocorrência existente.",
        {"pessoas_orfas": int(orfas)},
    ))

    duplicadas = sessao.um("""
        SELECT count(*) FROM (
            SELECT ano, pesid_num FROM pessoas GROUP BY 1, 2 HAVING count(*) > 1)
    """) or 0
    achados.append(Achado(
        "DUPLICIDADE-PESSOA", BLOQUEIO if duplicadas else INFO,
        "Chave (ano, pesid) única na vista de pessoas." if not duplicadas else
        f"{duplicadas:,} chaves de pessoa duplicadas na vista.",
        {"chaves_duplicadas": int(duplicadas)},
    ))

    inflacao = sessao.executar("""
        SELECT sum(CASE WHEN mortos = 1 THEN 1 ELSE 0 END) AS soma_linhas,
               count(DISTINCT (ano, pesid_num)) FILTER (WHERE mortos = 1) AS pessoas
        FROM linhas
    """)[1][0]
    soma_linhas, pessoas_mortas = (inflacao or (0, 0))
    fator = (soma_linhas / pessoas_mortas) if pessoas_mortas else None
    if soma_linhas and pessoas_mortas and soma_linhas != pessoas_mortas:
        achados.append(Achado(
            "INFLACAO-VITIMAS", ATENCAO,
            f"Somar o indicador `mortos` nas linhas daria {soma_linhas:,}; há "
            f"{pessoas_mortas:,} pessoas distintas com óbito (fator {fator:.2f}×). "
            "Use contagem distinta por pessoa.",
            {"soma_linhas": int(soma_linhas), "pessoas": int(pessoas_mortas),
             "fator": round(fator, 3) if fator else None},
        ))

    idade = sessao.executar("""
        SELECT count(*) FILTER (WHERE idade_num IS NULL) AS nulos,
               count(*) FILTER (WHERE idade_num = 0) AS zero,
               count(*) FILTER (WHERE idade_num > 110) AS acima,
               min(idade_num) AS minimo, max(idade_num) AS maximo
        FROM linhas
    """)[1][0]
    nulos, zero, acima, minimo, maximo = idade
    achados.append(Achado(
        "IDADE-DOMINIO", INFO,
        f"Idade: {nulos:,} ausentes, {zero:,} zeros, {acima:,} acima de 110; "
        f"faixa válida {minimo}–{maximo}.",
        {"ausentes": int(nulos), "zeros": int(zero), "acima_110": int(acima),
         "minimo": minimo, "maximo": maximo},
    ))

    sem_morte = sessao.um("""
        SELECT count(*) FROM (
            SELECT ano, id_num,
                   max(CASE WHEN classificacao_acidente = 'Com Vítimas Fatais' THEN 1 ELSE 0 END) AS declara,
                   max(coalesce(mortos, 0)) AS tem_obito
            FROM linhas WHERE id_num IS NOT NULL GROUP BY 1, 2)
        WHERE declara <> tem_obito
    """) or 0
    if sem_morte:
        achados.append(Achado(
            "GRAVIDADE-DIVERGENTE", ATENCAO,
            f"{sem_morte:,} ocorrências em que a classificação declarada não coincide com "
            "a presença de óbito nas pessoas. A classificação é declarada; o óbito é contado.",
            {"ocorrencias": int(sem_morte)},
        ))

    cobertura = sessao.executar("""
        SELECT ano, min(data) AS inicio, max(data) AS fim, count(DISTINCT data) AS dias
        FROM ocorrencias GROUP BY 1 ORDER BY 1
    """)[1]
    achados.append(Achado(
        "COBERTURA-TEMPORAL", INFO,
        "Cobertura por ano: datas distintas com pelo menos uma ocorrência registrada.",
        {"por_ano": [{"ano": a, "inicio": str(i), "fim": str(f), "dias": d}
                     for a, i, f, d in cobertura]},
    ))
    return achados


def conflitos_atributo(sessao: Sessao, unidade: str, campos: list[str],
                       limite: int = 5) -> Achado:
    """Atributos com mais de um valor conhecido para a mesma entidade."""
    chaves = {"ocorrencia": "id_num", "pessoa": "pesid_num",
              "veiculo": "id_veiculo_num", "causa": "id_num"}[unidade]
    vista = camada.VISAO[unidade]
    condicoes = " OR ".join(
        f"count(DISTINCT {camada.campo_sql(c)}) > 1" for c in campos if c != chaves
    ) or "false"
    total = sessao.um(
        f"SELECT count(*) FROM (SELECT ano, {chaves} FROM {vista} GROUP BY 1, 2 "
        f"HAVING {condicoes})") or 0
    amostra = sessao.executar(f"""
        SELECT ano, {chaves} FROM {vista} GROUP BY 1, 2 HAVING {condicoes}
        ORDER BY 1, 2 LIMIT {int(limite)}""")[1]
    nivel = ATENCAO if total else INFO
    return Achado(
        "CONFLITO-ATRIBUTO", nivel,
        f"{total:,} entidades com valores conflitantes em {', '.join(campos)}."
        if total else "Nenhum conflito de atributo nos campos verificados.",
        {"entidades": int(total), "exemplos": amostra, "campos": campos},
    )


# ---------------------------------------------------------------------------
# Procedimento e resultado
# ---------------------------------------------------------------------------
PROCEDIMENTOS = {
    "resumo": ("medidas de tendência central, dispersão e forma",
               (dicionario.RAZAO, dicionario.INTERVALAR)),
    "classes": ("distribuição de frequência por classes",
                (dicionario.RAZAO, dicionario.INTERVALAR)),
    "frequencia": ("distribuição de frequência simples",
                   (dicionario.NOMINAL, dicionario.ORDINAL)),
    "cruzamento": ("tabulação cruzada", None),
    "serie": ("série temporal descritiva", None),
    "dispersao": ("diagrama de dispersão e coeficientes de correlação", None),
}


def validar_procedimento(campo: str, procedimento: str) -> list[Achado]:
    achados: list[Achado] = []
    if campo not in dicionario.VARIAVEIS:
        return [Achado("CAMPO-DESCONHECIDO", BLOQUEIO, f"Variável desconhecida: {campo}")]
    variavel = dicionario.variavel(campo)
    if procedimento == "resumo" and not variavel.quantitativa:
        achados.append(Achado(
            "PROCEDIMENTO-ESCALA", BLOQUEIO,
            f"Média, mediana e desvio-padrão exigem variável quantitativa; "
            f"'{variavel.rotulo}' é {variavel.escala}. Use distribuição de frequência.",
            {"variavel": campo, "escala": variavel.escala},
        ))
    if procedimento == "frequencia" and variavel.quantitativa:
        achados.append(Achado(
            "PROCEDIMENTO-QUANTITATIVA", ATENCAO,
            f"'{variavel.rotulo}' é quantitativa: a lista de frequências só é adequada "
            "com poucos valores distintos; prefira distribuição por classes.",
            {"variavel": campo, "escala": variavel.escala},
        ))
    if variavel.papel == "identificador":
        achados.append(Achado(
            "PROCEDIMENTO-IDENTIFICADOR", BLOQUEIO,
            f"'{variavel.rotulo}' é identificador: não tem distribuição interpretável.",
            {"variavel": campo},
        ))
    if variavel.nome == "br":
        achados.append(Achado(
            "PROCEDIMENTO-IDENTIFICADOR-NOMINAL", ATENCAO,
            "BR é identificador nominal da rodovia; contar acidentes por BR é válido, "
            "calcular média de BR não é.",
            {"variavel": campo},
        ))
    if variavel.nome == "km":
        achados.append(Achado(
            "KM-POSICAO", ATENCAO,
            "Km é posição na rodovia, não distância percorrida; médias de km descrevem "
            "onde os acidentes ocorrem na malha, não intensidade de tráfego.",
            {"variavel": campo},
        ))
    return achados


def validar_resultado(resultado: Resultado) -> list[Achado]:
    achados: list[Achado] = []
    if resultado.n == 0 and resultado.tipo != "tabela":
        achados.append(Achado(
            "RESULTADO-VAZIO", BLOQUEIO,
            "Nenhuma unidade atende aos filtros; percentuais e medidas ficam indefinidos.",
            {"n": 0},
        ))
    if resultado.tipo == "classes":
        soma = resultado.dados.get("soma_classes")
        if soma is not None and soma != resultado.n:
            achados.append(Achado(
                "CLASSES-SOMA", BLOQUEIO,
                f"A soma das classes ({soma}) difere do total válido ({resultado.n}).",
                {"soma": soma, "n": resultado.n},
            ))
        else:
            achados.append(Achado(
                "CLASSES-SOMA", INFO,
                f"Soma das classes confere com os {resultado.n:,} valores válidos.",
                {"soma": soma, "n": resultado.n},
            ))
    if resultado.tipo == "resumo":
        m = resultado.dados.get("medidas", {})
        if m.get("validos") and m.get("validos") < 30:
            achados.append(Achado(
                "AMOSTRA-PEQUENA", ATENCAO,
                f"Apenas {m['validos']} valores válidos: medidas instáveis.",
                {"validos": m["validos"]},
            ))
        if m.get("assimetria_pop") is not None and abs(m["assimetria_pop"]) > 1:
            achados.append(Achado(
                "ASSIMETRIA", INFO,
                f"Assimetria {m['assimetria_pop']:.2f}: distribuição assimétrica; "
                "média e mediana tendem a divergir.",
                {"assimetria": m["assimetria_pop"]},
            ))
        if m.get("outliers"):
            achados.append(Achado(
                "OUTLIERS", INFO,
                f"{m['outliers']:,} valores fora das cercas de Tukey. Extremo estatístico "
                "não é erro cadastral: conferir a origem antes de excluir.",
                {"outliers": m["outliers"], "extremos": m.get("extremos")},
            ))
    if resultado.tipo == "cruzamento":
        d = resultado.dados
        total = sum(d.get("total_linha", {}).values())
        if total != d.get("n"):
            achados.append(Achado(
                "CRUZAMENTO-DENOMINADOR", BLOQUEIO,
                f"Soma das linhas ({total}) não fecha com o total ({d.get('n')}).",
                {"soma_linhas": total, "n": d.get("n")},
            ))
        else:
            achados.append(Achado(
                "CRUZAMENTO-DENOMINADOR", INFO,
                f"Margens fecham: {total:,} unidades; percentuais de linha e coluna "
                "usam denominadores distintos.",
                {"n": total, "normalizacao": d.get("normalizacao")},
            ))
    if resultado.tipo == "frequencia":
        soma = sum(linha[1] for linha in resultado.linhas[:-1]) if resultado.linhas else 0
        achados.append(Achado(
            "FREQUENCIA-TOTAL", INFO if soma == resultado.n else BLOQUEIO,
            f"Soma das frequências ({soma:,}) {'confere' if soma == resultado.n else 'difere'} "
            f"do total ({resultado.n:,}).",
            {"soma": soma, "n": resultado.n},
        ))
    return achados


def validar_analise(sessao: Sessao, resultado: Resultado, campo: str,
                    procedimento: str) -> list[Achado]:
    # Contagem e série podem usar apenas a unidade de observação e o período.
    procedimento_achados = ([] if procedimento in ("contagem", "serie") and not campo
                            else validar_procedimento(campo, procedimento))
    return (procedimento_achados
            + validar_resultado(resultado)
            + limitacoes_de_filtro(resultado))


def limitacoes_de_filtro(resultado: Resultado) -> list[Achado]:
    """Filtro em entidade 1:N muda o universo: a unidade analisada passa a ser
    aquela que *contém* a condição (existe), não a entidade filtrada."""
    achados = []
    if any("EXISTS" in nota for nota in resultado.notas):
        achados.append(Achado(
            "FILTRO-EXISTE", ATENCAO,
            "Filtro aplicado como condição de existência: a unidade entra se ao menos "
            "uma entidade relacionada satisfaz o critério.",
            {},
        ))
    return achados


def resumo_validacao(sessao: Sessao, anos: list[int] | None = None) -> dict:
    achados = validar_fonte(sessao, anos)
    return {
        "fonte": sessao.fonte.descricao(),
        "achados": [a.como_dict() for a in achados],
        "bloqueios": [a.codigo for a in achados if a.nivel == BLOQUEIO],
        "atencao": [a.codigo for a in achados if a.nivel == ATENCAO],
    }


def limitacoes_padrao(procedimento: str) -> list[str]:
    comuns = ["Análise descritiva: não testa hipóteses nem estima causalidade.",
              "Contagens no grão declarado; unidades sem chave completa ficam fora."]
    extras = {
        "resumo": ["Variância e desvio-padrão populacionais; versões amostrais exibidas à parte."],
        "frequencia": ["Percentuais sobre o total da população analisada, incluindo ausentes."],
        "classes": ["Cortes e largura de classe registrados na evidência."],
        "cruzamento": ["Percentuais de linha, coluna e total têm denominadores distintos."],
        "serie": ["Sem ajuste sazonal ou projeção."],
        "dispersao": ["Correlação mede associação linear; não implica causalidade."],
    }
    return comuns + extras.get(procedimento, [])


def resumo_achados(achados: list[Achado]) -> dict:
    return {
        "bloqueios": [a.como_dict() for a in achados if a.nivel == BLOQUEIO],
        "atencao": [a.como_dict() for a in achados if a.nivel == ATENCAO],
        "informativos": [a.como_dict() for a in achados if a.nivel == INFO],
    }
