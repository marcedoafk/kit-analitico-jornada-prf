"""Motor estatístico descritivo.

Cálculos determinísticos em SQL, sem arredondamento intermediário. As medidas
de dispersão e forma são identificadas pelo nome correto (populacional ou
amostral); quartis usam interpolação linear (`quantile_cont`); a moda devolve
todos os empates; os outliers seguem as cercas de Tukey (1,5 × IQR) e o limite
extremo (3 × IQR).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from . import dados as camada
from . import dicionario
from .dados import Filtro, Sessao, de_unidade, filtros_sql, projecao
from .modelo import Resultado


def _recorte(sessao: Sessao, unidade: str, filtros: list[Filtro]):
    if unidade not in camada.UNIDADES:
        raise ValueError(f"Unidade inválida: {unidade}")
    onde, parametros = filtros_sql(unidade, list(filtros))
    return de_unidade(unidade), onde, parametros


def _exigir_quantitativa(campo: str) -> dicionario.Variavel:
    variavel = dicionario.variavel(campo)
    if variavel.tipo == "data":
        raise ValueError("Para datas de ocorrência, use uma série temporal.")
    if not variavel.quantitativa:
        raise ValueError(
            f"'{variavel.rotulo}' é {variavel.escala}: medidas de tendência central "
            "e dispersão exigem variável quantitativa (intervalar ou razão)."
        )
    return variavel


def _projecao_numerica(campo: str, unidade: str) -> str:
    coluna = projecao(campo, unidade)
    if dicionario.variavel(campo).tipo == "hora":
        return f"epoch({coluna}) / 60.0"
    return coluna


# ---------------------------------------------------------------------------
# Medidas de posição, dispersão e forma
# ---------------------------------------------------------------------------
MEDIDAS_RESUMO = [
    ("n", "Observações na unidade"),
    ("validos", "Valores válidos"),
    ("ausentes", "Valores ausentes"),
    ("minimo", "Mínimo"),
    ("maximo", "Máximo"),
    ("amplitude", "Amplitude (máx − mín)"),
    ("media", "Média aritmética"),
    ("mediana", "Mediana"),
    ("moda", "Moda (valor mais frequente)"),
    ("q1", "1º quartil (Q1)"),
    ("q3", "3º quartil (Q3)"),
    ("iqr", "Amplitude interquartil (Q3 − Q1)"),
    ("p10", "10º percentil"),
    ("p90", "90º percentil"),
    ("var_pop", "Variância populacional"),
    ("sd_pop", "Desvio-padrão populacional"),
    ("var_amostral", "Variância amostral"),
    ("sd_amostral", "Desvio-padrão amostral"),
    ("cv", "Coeficiente de variação (%)"),
    ("assimetria_pop", "Assimetria populacional"),
    ("assimetria_amostral", "Assimetria amostral (G1)"),
    ("cerca_inferior", "Cerca inferior de Tukey"),
    ("cerca_superior", "Cerca superior de Tukey"),
    ("outliers", "Outliers de Tukey (1,5 × IQR)"),
    ("extremos", "Extremos (3 × IQR)"),
]


def resumo(sessao: Sessao, campo: str, unidade: str = "pessoa",
           filtros: list[Filtro] | None = None) -> Resultado:
    variavel = _exigir_quantitativa(campo)
    filtros = list(filtros or [])
    origem, onde, parametros = _recorte(sessao, unidade, filtros)
    coluna = _projecao_numerica(campo, unidade)
    auxiliares = {}
    cv = "100 * s.sd_pop / nullif(s.media, 0)" if variavel.escala == dicionario.RAZAO else "NULL"

    sql = f"""
    WITH v AS (SELECT {coluna} AS x FROM {origem} WHERE {onde}),
    m AS (
        SELECT count(*) AS n, count(x) AS validos, avg(x) AS media,
               min(x) AS minimo, max(x) AS maximo, median(x) AS mediana,
               quantile_cont(x, 0.25) AS q1, quantile_cont(x, 0.75) AS q3,
               quantile_cont(x, 0.10) AS p10, quantile_cont(x, 0.90) AS p90,
               var_pop(x) AS var_pop, stddev_pop(x) AS sd_pop,
               var_samp(x) AS var_amostral, stddev_samp(x) AS sd_amostral
        FROM v
    ),
    s AS (SELECT *, q3 - q1 AS iqr FROM m)
    SELECT s.n, s.validos, s.n - s.validos AS ausentes, s.minimo, s.maximo,
           s.maximo - s.minimo AS amplitude, s.media, s.mediana, s.q1, s.q3,
           s.iqr, s.p10, s.p90, s.var_pop, s.sd_pop, s.var_amostral, s.sd_amostral,
            {cv} AS cv,
           sum(power(x - s.media, 3)) / nullif(s.validos, 0)
             / nullif(power(sum(power(x - s.media, 2)) / nullif(s.validos, 0), 1.5), 0)
             AS assimetria_pop,
           CASE WHEN s.validos > 2 THEN
               (s.validos / ((s.validos - 1.0) * (s.validos - 2.0)))
               * sum(power((x - s.media) / nullif(s.sd_amostral, 0), 3)) END
             AS assimetria_amostral,
           s.q1 - 1.5 * s.iqr AS cerca_inferior,
           s.q3 + 1.5 * s.iqr AS cerca_superior,
           count(*) FILTER (WHERE x < s.q1 - 1.5 * s.iqr OR x > s.q3 + 1.5 * s.iqr) AS outliers,
           count(*) FILTER (WHERE x < s.q1 - 3.0 * s.iqr OR x > s.q3 + 3.0 * s.iqr) AS extremos,
           count(*) FILTER (WHERE x = 0) AS zeros,
           count(*) FILTER (WHERE x < 0) AS negativos
     FROM s LEFT JOIN v ON true
    GROUP BY s.n, s.validos, s.minimo, s.maximo, s.media, s.mediana, s.q1, s.q3,
             s.iqr, s.p10, s.p90, s.var_pop, s.sd_pop, s.var_amostral, s.sd_amostral
    """
    colunas, linhas = sessao.executar(sql, parametros)
    valores = dict(zip(colunas, linhas[0])) if linhas else {}
    n = valores.get("n") or 0

    modas, frequencia_moda = _modas(sessao, coluna, origem, onde, parametros, auxiliares)
    valores["moda"] = ", ".join(_formatar_moda(m) for m in modas) if modas else None
    valores["moda_valores"] = modas
    valores["moda_frequencia"] = frequencia_moda

    exemplos = _exemplos_extremos(sessao, unidade, campo, coluna, origem, onde,
                                  parametros, valores, auxiliares)
    valores.update(exemplos)

    tabela = [(rotulo, valores.get(chave)) for chave, rotulo in MEDIDAS_RESUMO]
    if valores.get("zeros"):
        tabela.append(("zeros", valores["zeros"]))
    if valores.get("negativos"):
        tabela.append(("negativos", valores["negativos"]))

    limitacoes = [
        "Medidas calculadas apenas sobre valores válidos; ausentes contados à parte.",
        "Quartis por interpolação linear; variância e desvio-populacionais são os "
        "indicadores principais, com as versões amostrais exibidas para conferência.",
    ]
    if valores.get("validos", 0) and valores["validos"] < 30:
        limitacoes.append("Menos de 30 valores válidos: medidas instáveis, interpretar com cautela.")
    if variavel.nome == "idade":
        limitacoes.append("Idade -1 é ausência documentada (T02) e não entra nos cálculos.")
    if variavel.nome == "km":
        limitacoes.append("Km é posição na rodovia, não distância percorrida; km 0 vira ausente (T04).")
    if variavel.tipo == "hora":
        limitacoes.append("Horário em minutos desde meia-noite; medidas lineares dependem desse corte. "
                          "Para recortes próximos da meia-noite, prefira frequência por hora.")
    if variavel.nome == "ano_fabricacao_veiculo":
        limitacoes.append("Ano de fabricação é data, não idade; use a variável derivada idade_veiculo.")

    return Resultado(
        titulo=f"Resumo de {variavel.rotulo} — {camada.ROTULO_UNIDADE[unidade]}",
        tipo="resumo", colunas=["medida", "valor"], linhas=tabela,
        unidade=unidade, anos=list(sessao.fonte.anos), sql=sql.strip(),
        parametros=list(parametros), variavel=campo, n=int(n),
        notas=[f"População: {camada.ROTULO_UNIDADE[unidade]}"] +
              ([f"Filtros: {_texto_filtros(filtros)}"] if filtros else []),
        limitacoes=limitacoes,
        dados={"medidas": valores, "unidade_medida": variavel.unidade_medida},
        fonte=sessao.fonte.descricao(),
        consultas_auxiliares=auxiliares,
    )


def _formatar_moda(valor) -> str:
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor)


def _modas(sessao: Sessao, coluna: str, origem: str, onde: str, parametros: list, auxiliares: dict):
    sql = f"""
    WITH v AS (SELECT {coluna} AS x FROM {origem} WHERE {onde}),
    f AS (SELECT x, count(*) AS fi FROM v WHERE x IS NOT NULL GROUP BY 1)
    SELECT x, fi FROM f WHERE fi = (SELECT max(fi) FROM f) ORDER BY x
    """
    auxiliares["modas"] = (sql.strip(), parametros)
    linhas = sessao.executar(sql, parametros)[1]
    return [linha[0] for linha in linhas], (linhas[0][1] if linhas else 0)


def _exemplos_extremos(sessao, unidade, campo, coluna, origem, onde, parametros, valores, auxiliares):
    chave = {"pessoa": "pesid_num", "ocorrencia": "id_num", "veiculo": "id_veiculo_num",
             "causa": "id_num"}[unidade]
    saida = {"exemplos_inferiores": [], "exemplos_superiores": []}
    if not valores.get("validos") or valores.get("iqr") is None:
        return saida
    for lado, ordem, cerca in (("inferiores", "ASC", "cerca_inferior"),
                               ("superiores", "DESC", "cerca_superior")):
        comparador = "<" if lado == "inferiores" else ">"
        sql = f"""
        WITH v AS (SELECT {coluna} AS x, u.ano, u.{chave} AS chave
                   FROM {origem} WHERE {onde})
        SELECT x, ano, chave FROM v
        WHERE x {comparador} {float(valores[cerca]) if valores[cerca] is not None else 'NULL'}
        ORDER BY x {ordem}, ano, chave LIMIT 5
        """
        nome = f"exemplos_{lado}"
        auxiliares[nome] = (sql.strip(), parametros)
        saida[nome] = sessao.executar(sql, parametros)[1]
    return saida


def _texto_filtros(filtros: list[Filtro]) -> str:
    partes = []
    for filtro in filtros:
        valor = filtro.valor
        if isinstance(valor, (list, tuple)):
            valor = ", ".join(str(v) for v in valor)
        partes.append(f"{dicionario.rotulo(filtro.campo)} {filtro.operador} {valor}")
    return "; ".join(partes)


# ---------------------------------------------------------------------------
# Distribuição de frequência simples
# ---------------------------------------------------------------------------
def frequencia(sessao: Sessao, campo: str, unidade: str = "ocorrencia",
               filtros: list[Filtro] | None = None, ordem: str = "frequencia") -> Resultado:
    variavel = dicionario.variavel(campo)
    filtros = list(filtros or [])
    origem, onde, parametros = _recorte(sessao, unidade, filtros)
    coluna = projecao(campo, unidade)
    sql = f"""
    SELECT CASE WHEN {coluna} IS NULL THEN '(ausente)'
                ELSE CAST({coluna} AS VARCHAR) END AS categoria,
           count(*) AS fi
    FROM {origem} WHERE {onde}
    GROUP BY 1
    """
    colunas, linhas = sessao.executar(sql, parametros)
    total = sum(linha[1] for linha in linhas)
    if ordem == "categoria":
        linhas.sort(key=lambda linha: _chave_ordinal(linha[0]))
    else:
        linhas.sort(key=lambda linha: (-linha[1], _chave_ordinal(linha[0])))

    tabela, acumulado = [], 0
    for categoria, fi in linhas:
        acumulado += fi
        tabela.append((categoria, fi,
                        100 * fi / total if total else None,
                       acumulado,
                        100 * acumulado / total if total else None))
    if tabela:
        tabela.append(("Total", total, 100.0, total, 100.0))

    limitacoes = ["Percentuais calculados sobre o total de unidades da população analisada."]
    if any(linha[0] == "(ausente)" for linha in linhas):
        limitacoes.append("A categoria '(ausente)' reúne valores nulos e não é um grupo substantivo.")
    if variavel.escala in (dicionario.INTERVALAR, dicionario.RAZAO):
        limitacoes.append("Variável quantitativa: a lista de frequências só é adequada com poucos valores distintos; "
                          "para o comportamento geral use distribuição por classes.")

    return Resultado(
        titulo=f"Distribuição de frequência — {variavel.rotulo}",
        tipo="frequencia",
        colunas=["categoria", "fi", "fri_%", "Fi", "Fri_%"], linhas=tabela,
        unidade=unidade, anos=list(sessao.fonte.anos), sql=sql.strip(),
        parametros=list(parametros), variavel=campo, n=total,
        notas=[f"População: {camada.ROTULO_UNIDADE[unidade]}"] +
              ([f"Filtros: {_texto_filtros(filtros)}"] if filtros else []),
        limitacoes=limitacoes,
        dados={"categorias": [linha[0] for linha in linhas],
               "frequencias": [linha[1] for linha in linhas],
               "distintos": len(linhas)},
        fonte=sessao.fonte.descricao(),
    )


def _chave_ordinal(texto: str):
    try:
        return (0, float(texto.replace(",", ".")), texto)
    except (TypeError, ValueError):
        if texto == "(ausente)":
            return (2, 0.0, texto)
        return (1, 0.0, texto)


# ---------------------------------------------------------------------------
# Distribuição de frequência por classes
# ---------------------------------------------------------------------------
def classes(sessao: Sessao, campo: str, unidade: str = "pessoa",
            filtros: list[Filtro] | None = None, k: int | None = None,
            largura: float | None = None, metodo_classes: str = "sturges") -> Resultado:
    variavel = _exigir_quantitativa(campo)
    filtros = list(filtros or [])
    origem, onde, parametros = _recorte(sessao, unidade, filtros)
    coluna = _projecao_numerica(campo, unidade)

    sql_base = (f"SELECT count(*), count(x), min(x), max(x) FROM "
                f"(SELECT {coluna} AS x FROM {origem} WHERE {onde})")
    _, base = sessao.executar(sql_base, parametros)
    n_total, n, minimo, maximo = base[0]

    if not n:
        return Resultado(
            titulo=f"Distribuição por classes — {variavel.rotulo}", tipo="classes",
            colunas=["classe", "fi", "fri_%", "Fi", "Fri_%"], linhas=[], unidade=unidade,
            anos=list(sessao.fonte.anos), variavel=campo, n=0,
            notas=["Nenhum valor válido para agrupar."],
            limitacoes=["Sem valores válidos: não há classes a exibir."],
            fonte=sessao.fonte.descricao(), sql=sql_base, parametros=parametros)

    automatico_aula = metodo_classes == "aula" and k is None and largura is None and minimo != maximo
    if automatico_aula:
        k = round(math.sqrt(n))
        if k > 1000:
            raise ValueError("A regra √n excede 1000 classes. Reduza o recorte ou informe k.")
    cortes, regra = _definir_classes(float(minimo), float(maximo), int(n), k, largura)
    if automatico_aula:
        regra = f"Aula 4, p. 10: k = √{n} arredondado ao inteiro mais próximo ({k}); h = amplitude/k"
    indices = " ".join(
        f"WHEN x < {corte!r} THEN {i}" for i, corte in enumerate(cortes[1:], start=0)
    )
    ultimo = len(cortes) - 2
    sql = f"""
    WITH v AS (SELECT {coluna} AS x FROM {origem} WHERE {onde}),
    b AS (SELECT CASE {indices} ELSE {ultimo} END AS classe, x FROM v WHERE x IS NOT NULL)
    SELECT classe, count(*) AS fi, min(x) AS minimo, max(x) AS maximo
    FROM b GROUP BY 1 ORDER BY 1
    """
    linhas_brutas = sessao.executar(sql, parametros)[1]
    contagem = {int(linha[0]): linha[1] for linha in linhas_brutas}
    tabela, acumulado, soma = [], 0, 0
    for indice in range(len(cortes) - 1):
        li, ls = cortes[indice], cortes[indice + 1]
        fi = int(contagem.get(indice, 0))
        soma += fi
        acumulado += fi
        ponto_medio = (li + ls) / 2
        tabela.append((
            f"[{_num(li)}; {_num(ls)}{')' if indice < len(cortes) - 2 else ']'}",
            li, ls, ponto_medio, fi,
            100 * fi / n if n else None,
            acumulado, 100 * acumulado / n if n else None,
            (fi / n) / (ls - li) if n and ls > li else None,
        ))

    limitacoes = [
        "Classes do tipo [a; b), com a última fechada à direita.",
        f"Regra de construção: {regra}.",
        "A soma das frequências das classes é conferida contra o número de valores válidos.",
    ]
    if soma != n:
        limitacoes.append(f"ATENÇÃO: soma das classes ({soma}) difere de n ({n}).")
    if n < 30:
        limitacoes.append("Menos de 30 valores: classes instáveis.")
    if variavel.tipo == "hora":
        limitacoes.append("Limites das classes em minutos desde meia-noite.")

    return Resultado(
        titulo=f"Distribuição por classes — {variavel.rotulo}",
        tipo="classes",
        colunas=["classe", "limite_inferior", "limite_superior", "ponto_medio",
                 "fi", "fri_%", "Fi", "Fri_%", "densidade"],
        linhas=tabela, unidade=unidade, anos=list(sessao.fonte.anos),
        sql=sql.strip(), parametros=list(parametros), variavel=campo, n=int(n),
        notas=[f"População: {camada.ROTULO_UNIDADE[unidade]}",
               f"Valores válidos: {n} de {n_total} observações"] +
              ([f"Filtros: {_texto_filtros(filtros)}"] if filtros else []),
        limitacoes=limitacoes,
        dados={"k": len(tabela), "largura": cortes[1] - cortes[0], "cortes": cortes,
               "regra": regra, "n_validos": int(n), "soma_classes": int(soma),
               "densidades": [linha[8] for linha in tabela],
               "pontos_medios": [linha[3] for linha in tabela]},
        fonte=sessao.fonte.descricao(),
        consultas_auxiliares={"limites_classes": (sql_base, parametros)},
    )


def _num(valor: float) -> str:
    texto = f"{valor:.6f}".rstrip("0").rstrip(".")
    return texto if texto else "0"


def _definir_classes(minimo: float, maximo: float, n: int,
                     k: int | None, largura: float | None) -> tuple[list[float], str]:
    if maximo == minimo:
        unidade = 0.5 if maximo == 0 else abs(maximo) * 0.05
        return [minimo - unidade, maximo + unidade], "amplitude nula: faixa artificial em torno do valor único"
    if k is not None and not 1 <= k <= 1000:
        raise ValueError("O número de classes deve ficar entre 1 e 1000.")
    if largura is not None and largura <= 0:
        raise ValueError("A largura de classe deve ser positiva")
    if largura is not None and not math.isfinite(largura):
        raise ValueError("Informe uma largura finita.")
    if k is not None and largura is not None:
        raise ValueError("Informe o número de classes ou a largura, não ambos.")
    if k is not None:
        cortes = [minimo + (maximo - minimo) * i / k for i in range(k)] + [maximo]
        return cortes, f"número de classes informado (k = {k})"
    if largura is None:
        k = max(1, min(20, math.ceil(1 + 3.322 * math.log10(max(n, 1)))))
        regra = f"fórmula de Sturges (k = ⌈1 + 3,322·log10 n⌉ = {k})"
        bruta = (maximo - minimo) / k
        escala = 10 ** math.floor(math.log10(bruta))
        for multiplo in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
            if multiplo * escala >= bruta:
                largura = multiplo * escala
                break
        regra += f" com largura arredondada para {_num(largura)}"
    else:
        regra = f"largura informada ({_num(largura)})"
    quantidade = max(1, math.ceil((maximo - minimo) / largura))
    if quantidade > 1000:
        raise ValueError("A largura informada produziria mais de mil classes.")
    cortes = [minimo + i * largura for i in range(quantidade)] + [maximo]
    return cortes, regra


# ---------------------------------------------------------------------------
# Tabulação cruzada
# ---------------------------------------------------------------------------
def cruzamento(sessao: Sessao, linha: str, coluna: str, unidade: str = "pessoa",
               filtros: list[Filtro] | None = None,
               normalizacao: str = "absoluta") -> Resultado:
    filtros = list(filtros or [])
    origem, onde, parametros = _recorte(sessao, unidade, filtros)
    col_a, col_b = projecao(linha, unidade), projecao(coluna, unidade)
    sql = f"""
    SELECT CASE WHEN {col_a} IS NULL THEN '(ausente)' ELSE CAST({col_a} AS VARCHAR) END AS a,
           CASE WHEN {col_b} IS NULL THEN '(ausente)' ELSE CAST({col_b} AS VARCHAR) END AS b,
           count(*) AS fi
    FROM {origem} WHERE {onde}
    GROUP BY 1, 2 ORDER BY 1, 2
    """
    linhas = sessao.executar(sql, parametros)[1]
    n = sum(item[2] for item in linhas)

    rotulos_linha = sorted({item[0] for item in linhas}, key=_chave_ordinal)
    rotulos_coluna = sorted({item[1] for item in linhas}, key=_chave_ordinal)
    mapa = {(a, b): fi for a, b, fi in linhas}
    total_linha = {a: sum(mapa.get((a, b), 0) for b in rotulos_coluna) for a in rotulos_linha}
    total_coluna = {b: sum(mapa.get((a, b), 0) for a in rotulos_linha) for b in rotulos_coluna}

    def celula(a, b):
        valor = mapa.get((a, b), 0)
        if normalizacao == "absoluta":
            return valor
        if normalizacao == "linha":
            return 100 * valor / total_linha[a] if total_linha[a] else None
        if normalizacao == "coluna":
            return 100 * valor / total_coluna[b] if total_coluna[b] else None
        if normalizacao == "total":
            return 100 * valor / n if n else None
        raise ValueError("Normalização inválida: use absoluta, linha, coluna ou total")

    tabela = []
    for a in rotulos_linha:
        tabela.append((a, *[celula(a, b) for b in rotulos_coluna], total_linha[a]))
    tabela.append(("Total", *[total_coluna[b] for b in rotulos_coluna], n))

    limitacoes = [
        "Cada célula conta unidades distintas da população analisada; a margem direita é o "
        "total da linha e a última linha, o total da coluna.",
        f"Normalização apresentada: {normalizacao}. Percentuais de linha e de coluna usam "
        "denominadores diferentes — leia o total correspondente antes de comparar.",
        "Cruzamentos de variáveis nominais não implicam relação causal.",
    ]
    if any(a == "(ausente)" or b == "(ausente)" for a, b in mapa):
        limitacoes.append("A categoria '(ausente)' agrupa valores nulos e não é grupo substantivo.")

    return Resultado(
        titulo=f"Tabulação cruzada — {dicionario.rotulo(linha)} × {dicionario.rotulo(coluna)}",
        tipo="cruzamento",
        colunas=["categoria"] + rotulos_coluna + ["Total"], linhas=tabela,
        unidade=unidade, anos=list(sessao.fonte.anos), sql=sql.strip(),
        parametros=list(parametros), variavel=f"{linha}×{coluna}", n=n,
        notas=[f"População: {camada.ROTULO_UNIDADE[unidade]}",
               f"Normalização: {normalizacao}"] +
              ([f"Filtros: {_texto_filtros(filtros)}"] if filtros else []),
        limitacoes=limitacoes,
        dados={"rotulos_linha": rotulos_linha, "rotulos_coluna": rotulos_coluna,
               "matriz": [[mapa.get((a, b), 0) for b in rotulos_coluna] for a in rotulos_linha],
               "total_linha": total_linha, "total_coluna": total_coluna,
               "normalizacao": normalizacao, "n": n},
        fonte=sessao.fonte.descricao(),
    )


# ---------------------------------------------------------------------------
# Séries temporais e dispersão
# ---------------------------------------------------------------------------
def serie(sessao: Sessao, periodo: str = "ano", unidade: str = "ocorrencia",
          filtros: list[Filtro] | None = None,
          metrica: str = "contagem", campo_medida: str | None = None) -> Resultado:
    filtros = list(filtros or [])
    origem, onde, parametros = _recorte(sessao, unidade, filtros)
    if periodo not in ("ano", "mes", "ano_mes", "trimestre", "data_inversa"):
        raise ValueError("Período deve ser ano, trimestre, mês ou ano_mes")
    coluna = "u.ano" if periodo == "ano" else projecao(periodo, unidade)
    if metrica == "contagem":
        expressao = "count(*)"
        rotulo_metrica = f"{camada.ROTULO_UNIDADE[unidade]} por período"
    elif metrica == "soma":
        if not campo_medida:
            raise ValueError("Informe o campo da soma")
        if camada.dono(campo_medida) != unidade:
            raise ValueError("Escolha uma medida no mesmo grão para evitar duplicar a soma.")
        expressao = f"sum({projecao(campo_medida, unidade)})"
        rotulo_metrica = f"Soma de {dicionario.rotulo(campo_medida)} por período"
    else:
        raise ValueError("Métrica inválida: contagem ou soma")

    sql = (f"SELECT {coluna} AS periodo, {expressao} AS valor FROM {origem} "
           f"WHERE {onde} GROUP BY 1 ORDER BY 1")
    colunas, linhas = sessao.executar(sql, parametros)
    linhas = [(str(p), v) for p, v in linhas]
    return Resultado(
        titulo=f"{rotulo_metrica}",
        tipo="serie", colunas=["periodo", "valor"], linhas=linhas,
        unidade=unidade, anos=list(sessao.fonte.anos), sql=sql.strip(),
        parametros=list(parametros), variavel=periodo, n=len(linhas),
        notas=[f"Granularidade: {periodo}", f"População: {camada.ROTULO_UNIDADE[unidade]}"] +
              ([f"Filtros: {_texto_filtros(filtros)}"] if filtros else []),
        limitacoes=["Série descritiva: sem ajuste sazonal, tendência ou projeção.",
                    "Cada ponto agrega unidades distintas dentro do período."],
        dados={"periodo": periodo, "metrica": metrica},
        fonte=sessao.fonte.descricao(),
    )


def dispersao(sessao: Sessao, x: str, y: str, unidade: str = "pessoa",
              filtros: list[Filtro] | None = None, amostra: int = 4000) -> Resultado:
    for campo in (x, y):
        _exigir_quantitativa(campo)
    filtros = list(filtros or [])
    origem, onde, parametros = _recorte(sessao, unidade, filtros)
    col_x, col_y = _projecao_numerica(x, unidade), _projecao_numerica(y, unidade)
    chave = {"pessoa": "pesid_num", "ocorrencia": "id_num",
             "veiculo": "id_veiculo_num", "causa": "id_num"}[unidade]
    sql_amostra = f"""
    SELECT {col_x} AS x, {col_y} AS y
    FROM {origem}
    WHERE {onde} AND {col_x} IS NOT NULL AND {col_y} IS NOT NULL
    ORDER BY hash(u.ano || ':' || CAST(u.{chave} AS VARCHAR)), u.ano, u.{chave}, x, y
    LIMIT {int(amostra)}
    """
    pontos = sessao.executar(sql_amostra, parametros)[1]

    sql_pop = f"""
    SELECT count(*) AS n, corr({col_x}, {col_y}) AS pearson
    FROM {origem} WHERE {onde} AND {col_x} IS NOT NULL AND {col_y} IS NOT NULL
    """
    n_pop, pearson = sessao.executar(sql_pop, parametros)[1][0]
    sql_spearman = f"""
    WITH pares AS (
        SELECT {col_x} AS x, {col_y} AS y FROM {origem}
        WHERE {onde} AND {col_x} IS NOT NULL AND {col_y} IS NOT NULL),
    ranks AS (
         SELECT rank() OVER (ORDER BY x) + (count(*) OVER (PARTITION BY x) - 1) / 2.0 AS rx,
                rank() OVER (ORDER BY y) + (count(*) OVER (PARTITION BY y) - 1) / 2.0 AS ry
         FROM pares)
    SELECT corr(rx, ry) FROM ranks
    """
    spearman = sessao.um(sql_spearman, parametros)

    return Resultado(
        titulo=f"Dispersão — {dicionario.rotulo(x)} × {dicionario.rotulo(y)}",
        tipo="dispersao", colunas=["x", "y"], linhas=[(float(a), float(b)) for a, b in pontos],
        unidade=unidade, anos=list(sessao.fonte.anos), sql=sql_amostra.strip(),
        parametros=list(parametros), variavel=f"{x}×{y}", n=int(n_pop or 0),
        notas=[f"População: {camada.ROTULO_UNIDADE[unidade]}",
               f"Amostra determinística de {len(pontos)} pontos para desenho"] +
              ([f"Filtros: {_texto_filtros(filtros)}"] if filtros else []),
        limitacoes=[
            "Coeficientes calculados sobre todos os pares válidos; o gráfico mostra uma "
            "amostra determinística (hash da chave), não aleatória.",
            "Correlação mede associação linear; não estabelece causalidade nem testa hipótese.",
        ],
        dados={"pearson": pearson, "spearman": spearman, "n_pares": int(n_pop or 0),
               "x": x, "y": y},
        fonte=sessao.fonte.descricao(),
        consultas_auxiliares={"pearson": (sql_pop.strip(), parametros),
                             "spearman": (sql_spearman.strip(), parametros)},
    )


# ---------------------------------------------------------------------------
# Agrupamento genérico (explorador)
# ---------------------------------------------------------------------------
def agrupar(sessao: Sessao, campos: list[str], unidade: str = "ocorrencia",
            filtros: list[Filtro] | None = None, metrica: str = "contagem",
            campo_medida: str | None = None, limite: int = 200) -> Resultado:
    campos = [c for c in campos if c]
    if not campos:
        raise ValueError("Informe ao menos um campo de agrupamento")
    filtros = list(filtros or [])
    origem, onde, parametros = _recorte(sessao, unidade, filtros)
    projecoes = ", ".join(
        f"CASE WHEN {projecao(c, unidade)} IS NULL THEN '(ausente)' "
        f"ELSE CAST({projecao(c, unidade)} AS VARCHAR) END AS \"{c}\"" for c in campos
    )
    if metrica == "contagem":
        expressao, nome_metrica = "count(*)", "contagem"
    elif metrica == "soma":
        if not campo_medida:
            raise ValueError("Informe o campo da soma")
        if camada.dono(campo_medida) != unidade:
            raise ValueError("Escolha uma medida no mesmo grão para evitar duplicar a soma.")
        expressao = f"sum({projecao(campo_medida, unidade)})"
        nome_metrica = f"soma_{campo_medida}"
    elif metrica == "media":
        if not campo_medida:
            raise ValueError("Informe o campo da média")
        expressao = f"avg({projecao(campo_medida, unidade)})"
        nome_metrica = f"media_{campo_medida}"
    else:
        raise ValueError("Métrica inválida")

    ordem = ", ".join(str(i) for i in range(1, len(campos) + 1))
    sql = (f"SELECT {projecoes}, {expressao} AS \"{nome_metrica}\" FROM {origem} "
           f"WHERE {onde} GROUP BY ALL ORDER BY {len(campos) + 1} DESC, {ordem} "
           f"LIMIT {int(limite)}")
    colunas, linhas = sessao.executar(sql, parametros)
    sql_total = f"SELECT count(*) FROM {origem} WHERE {onde}"
    total = sessao.um(sql_total, parametros)
    return Resultado(
        titulo=" × ".join(dicionario.rotulo(c) for c in campos),
        tipo="tabela", colunas=list(colunas), linhas=linhas,
        unidade=unidade, anos=list(sessao.fonte.anos), sql=sql.strip(),
        parametros=list(parametros), variavel=",".join(campos), n=int(total or 0),
        notas=[f"População: {camada.ROTULO_UNIDADE[unidade]}", f"Métrica: {nome_metrica}"] +
              ([f"Filtros: {_texto_filtros(filtros)}"] if filtros else []),
        limitacoes=["Contagem no grão da unidade: cada ocorrência, pessoa ou veículo conta uma vez."],
        dados={"campos": campos, "metrica": metrica, "total": int(total or 0)},
        fonte=sessao.fonte.descricao(),
        consultas_auxiliares={"total_agrupado": (sql_total, parametros)},
    )


# ---------------------------------------------------------------------------
# Contagem simples (perguntas "quantos ...")
# ---------------------------------------------------------------------------
def contagem(sessao: Sessao, unidade: str = "ocorrencia",
             filtros: list[Filtro] | None = None) -> Resultado:
    filtros = list(filtros or [])
    origem, onde, parametros = _recorte(sessao, unidade, filtros)
    sql = f"SELECT count(*) AS unidades FROM {origem} WHERE {onde}"
    total = int(sessao.um(sql, parametros) or 0)
    return Resultado(
        titulo=f"Contagem de {camada.ROTULO_UNIDADE[unidade]}",
        tipo="contagem", colunas=["unidade", "unidades"],
        linhas=[(camada.ROTULO_UNIDADE[unidade], total)],
        unidade=unidade, anos=list(sessao.fonte.anos), sql=sql.strip(),
        parametros=list(parametros), n=total,
        notas=[f"População: {camada.ROTULO_UNIDADE[unidade]}"] +
              ([f"Filtros: {_texto_filtros(filtros)}"] if filtros else []),
        limitacoes=["Contagem de unidades distintas no grão declarado; linhas do CSV não "
                    "são somadas como unidades."],
        dados={"unidade": unidade}, fonte=sessao.fonte.descricao(),
    )


def executar_template(sessao: Sessao, procedimento: str, unidade: str,
                       campo: str | None, segundo: str | None, filtros: list[Filtro],
                       opcoes: dict) -> Resultado:
    """Executa a mesma configuração na biblioteca e no painel."""
    if procedimento == "contagem":
        return contagem(sessao, unidade, filtros)
    if procedimento == "serie":
        return serie(sessao, opcoes["periodo"], unidade, filtros)
    if not campo:
        raise ValueError("Selecione a variável do template.")
    if procedimento in ("cruzamento", "dispersao"):
        if not segundo or segundo == campo:
            raise ValueError("Selecione duas variáveis distintas.")
        if procedimento == "cruzamento":
            return cruzamento(sessao, campo, segundo, unidade, filtros, **opcoes)
        return dispersao(sessao, campo, segundo, unidade, filtros)
    funcoes = {"resumo": resumo, "classes": classes, "frequencia": frequencia}
    return funcoes[procedimento](sessao, campo, unidade, filtros, **opcoes)


# ---------------------------------------------------------------------------
# Completude (catálogo)
# ---------------------------------------------------------------------------
def completude(sessao: Sessao, campo: str, unidade: str) -> dict:
    origem, onde, parametros = _recorte(sessao, unidade, [])
    coluna = projecao(campo, unidade)
    sql = (f"SELECT count(*) AS total, count({coluna}) AS validos, "
           f"count(DISTINCT {coluna}) AS distintos FROM {origem} WHERE {onde}")
    total, validos, distintos = sessao.executar(sql, parametros)[1][0]
    return {"total": int(total or 0), "validos": int(validos or 0),
            "ausentes": int((total or 0) - (validos or 0)),
            "ausentes_%": round(100 * (total - validos) / total, 4) if total else None,
            "distintos": int(distintos or 0)}
