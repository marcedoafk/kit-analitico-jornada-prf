"""Planejamento local, execução e interpretação determinística das análises."""
from __future__ import annotations

import json
import math
import os
import re
import unicodedata
import urllib.request
from dataclasses import dataclass, field

from . import apresentacao
from . import dados as camada
from . import dicionario
from . import estatistica as est
from .dados import Filtro, Sessao
from .modelo import Resultado

SIGLAS = ["AC", "AL", "AM", "AP", "BA", "CE", "DF", "ES", "GO", "MA", "MG", "MS",
          "MT", "PA", "PB", "PE", "PI", "PR", "RJ", "RN", "RO", "RR", "RS", "SC",
          "SE", "SP", "TO"]
ESTADOS = {
    "acre": "AC", "alagoas": "AL", "amazonas": "AM", "amapa": "AP", "bahia": "BA",
    "ceara": "CE", "distrito federal": "DF", "espirito santo": "ES", "goias": "GO",
    "maranhao": "MA", "minas gerais": "MG", "mato grosso do sul": "MS",
    "mato grosso": "MT", "para": "PA", "paraiba": "PB", "pernambuco": "PE",
    "piaui": "PI", "parana": "PR", "rio de janeiro": "RJ", "rio grande do norte": "RN",
    "rondonia": "RO", "roraima": "RR", "rio grande do sul": "RS", "santa catarina": "SC",
    "sergipe": "SE", "sao paulo": "SP", "tocantins": "TO",
}

ALIASES: list[tuple[str, str]] = [
    ("idade media", "idade"), ("idades", "idade"), ("idade", "idade"),
    ("faixa etaria", "faixa_etaria"), ("faixas etarias", "faixa_etaria"),
    ("estado fisico", "estado_fisico"), ("tipo de envolvido", "tipo_envolvido"),
    ("tipo de veiculo", "tipo_veiculo"), ("tipo de acidente", "tipo_harmonizado"),
    ("tipo do acidente", "tipo_harmonizado"), ("condicao meteorologica", "condicao_metereologica"),
    ("classificacao do acidente", "classificacao_acidente"), ("gravidade", "classificacao_acidente"),
    ("fase do dia", "fase_dia"), ("dia da semana", "dia_semana"), ("sentido da via", "sentido_via"),
    ("uso do solo", "uso_solo"), ("ano de fabricacao", "ano_fabricacao_veiculo"),
    ("idade do veiculo", "idade_veiculo"), ("causa principal", "causa_harmonizada"),
    ("causas", "causa_harmonizada"), ("causa", "causa_harmonizada"),
    ("rodovia", "br"), ("rodovias", "br"), ("quilometro", "km"), ("km", "km"),
    ("municipios", "municipio"), ("municipio", "municipio"),
    ("estados", "uf"), ("estado", "uf"), ("uf", "uf"),
    ("regiao", "regional"), ("regional", "regional"), ("delegacia", "delegacia"),
    ("hora", "hora"), ("horario", "horario"), ("mes", "mes"), ("meses", "mes"),
    ("trimestre", "trimestre"), ("ano", "ano"), ("anos", "ano"),
    ("sexo", "sexo"), ("genero", "sexo"),
    ("idosos", "idade"), ("jovens", "idade"), ("criancas", "idade"),
    ("pedestres", "tipo_envolvido"), ("pedestre", "tipo_envolvido"),
    ("condutores", "tipo_envolvido"), ("condutor", "tipo_envolvido"),
    ("passageiros", "tipo_envolvido"), ("passageiro", "tipo_envolvido"),
    ("motocicletas", "tipo_veiculo"), ("motocicleta", "tipo_veiculo"),
    ("motos", "tipo_veiculo"), ("moto", "tipo_veiculo"),
    ("caminhoes", "tipo_veiculo"), ("caminhao", "tipo_veiculo"),
    ("onibus", "tipo_veiculo"), ("automoveis", "tipo_veiculo"), ("carros", "tipo_veiculo"),
    ("marcas", "marca"), ("marca", "marca"),
    ("obitos", "mortos"), ("obito", "mortos"), ("mortes", "mortos"), ("mortos", "mortos"),
    ("faleceram", "mortos"), ("faleceu", "mortos"), ("morreram", "mortos"), ("morreu", "mortos"),
    ("vitimas fatais", "mortos"), ("fatais", "mortos"),
    ("feridos graves", "feridos_graves"), ("feridos leves", "feridos_leves"),
    ("ilesos", "ilesos"), ("vitimas", "pessoas_n"),
    ("chuva", "condicao_metereologica"), ("clima", "condicao_metereologica"),
    ("pista", "tipo_pista"), ("tracado", "tracado_via"), ("trafego", "uso_solo"),
    ("latitude", "latitude"), ("longitude", "longitude"),
]

INTENCOES = [
    ("cruzamento", ("relacao entre", "relacao", "associacao", "associad", "correlacao",
                    "tabela cruzada", "cruzamento", "cruzar", "combinacao entre")),
    ("classes", ("por classes", "por classe", "faixas", "intervalos", "histograma",
                 "distribuicao de frequencia por classe")),
    ("resumo", ("media", "mediana", "moda", "desvio", "variancia", "quartil", "assimetria",
                "coeficiente de variacao", "amplitude", "outlier", "dispersao", "tendencia central")),
    ("serie", ("evolucao", "ao longo", "tendencia", "serie", "por ano", "por mes",
               "historico", "crescimento", "aumento", "reducao")),
    ("mapa", ("mapa", "onde", "distribuicao geografica", "territorial", "por estado")),
    ("frequencia", ("distribuicao", "frequencia", "quantos", "quantas", "contagem",
                    "ranking", "mais frequente", "percentual", "proporcao", "participacao")),
]


def normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", sem_acento.lower()).strip()


@dataclass
class Plano:
    pergunta: str
    intencao: str
    unidade: str
    campo: str | None = None
    campo_secundario: str | None = None
    filtros: list[Filtro] = field(default_factory=list)
    anos: list[int] | None = None
    grafico: str = ""
    justificativa: str = ""
    confianca: float = 0.0
    ambiguidades: list[str] = field(default_factory=list)
    sql: str = ""
    resultado: Resultado | None = None
    origem: str = "local"

    def para_dict(self) -> dict:
        return {
            "pergunta": self.pergunta, "intencao": self.intencao,
            "unidade": self.unidade, "campo": self.campo,
            "campo_secundario": self.campo_secundario,
            "filtros": [(f.campo, f.operador, f.valor) for f in self.filtros],
            "anos": self.anos, "grafico": self.grafico,
            "justificativa": self.justificativa, "confianca": self.confianca,
            "ambiguidades": self.ambiguidades, "sql": self.sql, "origem": self.origem,
        }


def _detectar_todos(texto: str) -> list[str]:
    """Campos citados, na ordem em que aparecem no texto."""
    achados: list[tuple[int, str]] = []
    for alias, campo in sorted(ALIASES, key=lambda par: -len(par[0])):
        for encontrado in re.finditer(rf"\b{re.escape(alias)}\b", texto):
            achados.append((encontrado.start(), campo))
    achados.sort()
    vistos, saida = set(), []
    for _, campo in achados:
        if campo not in vistos:
            vistos.add(campo)
            saida.append(campo)
    return saida


def _detectar_unidade(texto: str) -> str:
    if re.search(r"\b(pessoas?|vitimas?|envolvidos?|idade|sexo|condutor|passageiro|pedestre|faixa etaria)\b", texto):
        return "pessoa"
    if re.search(r"\bveiculos?\b", texto):
        return "veiculo"
    if re.search(r"\bcausas?\b", texto) and not re.search(r"\bacidentes?\b", texto):
        return "causa"
    return "ocorrencia"


def _filtros(pergunta: str, texto: str, unidade: str,
             ambiguidades: list[str]) -> list[Filtro]:
    filtros: list[Filtro] = []
    achou_uf = False
    # Siglas só em maiúsculas na pergunta original (evita "se", "to", "pa" do texto comum).
    for sigla in SIGLAS:
        if re.search(rf"\b{sigla}\b", pergunta):
            filtros.append(Filtro("uf", "=", sigla))
            achou_uf = True
            break
    if not achou_uf:
        for nome, sigla in sorted(ESTADOS.items(), key=lambda par: -len(par[0])):
            if re.search(rf"\b{re.escape(nome)}\b", texto):
                filtros.append(Filtro("uf", "=", sigla))
                achou_uf = True
                break

    rodovia = re.search(r"\bbr[-\s]?(\d{2,3})\b", texto)
    if rodovia:
        filtros.append(Filtro("br", "=", int(rodovia.group(1))))

    if re.search(r"\b(moto|motos|motocicleta|motocicletas|motociclistas?)\b", texto):
        # "Motociclista" é atributo do próprio veículo; "acidente com moto" é o
        # universo da ocorrência (inclui pedestres e passageiros atingidos).
        if unidade == "veiculo" or re.search(r"\bmotociclistas?\b", texto):
            filtros.append(Filtro("tipo_veiculo", "=", "Motocicleta"))
        else:
            filtros.append(Filtro("tem_moto", "=", 1))
    if re.search(r"\bcaminho(es|ao)\b", texto):
        filtros.append(Filtro("tipo_veiculo", "=", "Caminhão"))
    if re.search(r"\bonibus\b", texto):
        filtros.append(Filtro("tipo_veiculo", "=", "Ônibus"))
    if re.search(r"\bpedestres?\b", texto):
        filtros.append(Filtro("tipo_envolvido", "=", "Pedestre"))
    if re.search(r"\bcondutores?\b", texto):
        filtros.append(Filtro("tipo_envolvido", "=", "Condutor"))
    if re.search(r"\bpassageiros?\b", texto):
        filtros.append(Filtro("tipo_envolvido", "=", "Passageiro"))
    if re.search(r"\bidosos?\b", texto):
        filtros.append(Filtro("idade", ">=", 60))
    if re.search(r"\bjovens?\b", texto):
        filtros += [Filtro("idade", ">=", 18), Filtro("idade", "<=", 24)]
    if re.search(r"\bcriancas?\b", texto):
        filtros.append(Filtro("idade", "<", 18))
    if re.search(r"\bfim de semana\b", texto):
        filtros.append(Filtro("dia_semana", "in", ["sábado", "domingo"]))
    if re.search(r"\bnoite\b", texto):
        filtros.append(Filtro("fase_dia", "=", "Plena Noite"))
    if re.search(r"\bchuva\b", texto):
        filtros.append(Filtro("condicao_metereologica", "=", "Chuva"))

    if re.search(r"\bacidentes? (com morte|com vitimas fatais|fatais|mortais)\b", texto):
        if unidade == "ocorrencia":
            filtros.append(Filtro("mortos_n", ">=", 1))
        else:
            filtros.append(Filtro("mortos", "=", 1))
    elif re.search(r"\b(pessoas? mortas?|obitos?|vitimas fatais|morreram|morreu|faleceram)\b", texto) \
            and unidade == "pessoa":
        filtros.append(Filtro("mortos", "=", 1))

    if re.search(r"\bnao informad|ignorad", texto):
        ambiguidades.append("A base já trata 'Não Informado'/'Ignorado' como ausente (T01).")
    return filtros


def planejar(pergunta: str, anos_disponiveis: list[int] | None = None) -> Plano:
    texto = normalizar(pergunta)
    ambiguidades: list[str] = []
    unidade = _detectar_unidade(texto)

    intencao = "frequencia"
    for nome, chaves in INTENCOES:
        if any(chave in texto for chave in chaves):
            intencao = nome
            break

    detectados = _detectar_todos(texto)
    campo = detectados[0] if detectados else None
    secundario = None
    if intencao == "cruzamento":
        secundario = next((c for c in detectados[1:] if c != campo), None)
        if not secundario:
            ambiguidades.append("Cruzamento pedido sem a segunda variável: informe, por exemplo, "
                                "'sexo e estado físico'.")

    # "Quantos ..." sem "por" é contagem, não distribuição.
    if intencao == "frequencia" and re.search(r"\bquant(os|as)\b", texto) \
            and not re.search(r"\bpor\b", texto):
        intencao = "contagem"

    # Variáveis de pessoa mudam a unidade de análise.
    if campo in ("idade", "faixa_etaria", "sexo", "tipo_envolvido", "estado_fisico"):
        unidade = "pessoa" if intencao in ("resumo", "classes") else unidade or "pessoa"
    if campo in ("tipo_veiculo", "marca", "ano_fabricacao_veiculo", "idade_veiculo"):
        unidade = "veiculo" if intencao in ("resumo", "classes") else unidade
    if campo in ("causa_harmonizada", "tipo_harmonizado") and intencao in ("frequencia", "classes"):
        unidade = "causa"

    # "Acidentes com motocicleta/caminhão" é recorte, não variável de análise.
    if campo in ("tipo_veiculo", "marca", "ano_fabricacao_veiculo", "idade_veiculo") \
            and re.search(r"\bacidentes? (com|envolvendo)\b", texto):
        restantes = [c for c in detectados[1:] if c not in
                     ("tipo_veiculo", "marca", "ano_fabricacao_veiculo", "idade_veiculo")]
        campo = restantes[0] if restantes else None
        if campo is None and intencao == "frequencia":
            intencao = "contagem"

    if intencao == "resumo" and campo not in ("idade", "km", "idade_veiculo",
                                              "ano_fabricacao_veiculo", "mortos",
                                              "feridos_graves", "pessoas_n", "mortos_n"):
        ambiguidades.append("Medida de tendência central exige variável quantitativa; "
                            "a pergunta não indicou uma (ex.: idade).")
    if intencao in ("resumo", "classes") and not campo:
        ambiguidades.append("Nenhuma variável quantitativa identificada.")

    anos = sorted(set(int(a) for a in re.findall(r"\b(?:19|20)\d{2}\b", texto)))
    if anos and anos_disponiveis:
        fora = [a for a in anos if a not in anos_disponiveis]
        if fora:
            ambiguidades.append(f"Ano(s) sem dados: {fora}")

    filtros = _filtros(pergunta, texto, unidade, ambiguidades)
    if campo is None and intencao == "frequencia" and not filtros:
        intencao = "contagem"
    elif campo is None and intencao == "frequencia":
        intencao = "contagem"

    if campo == "mortos" and intencao in ("frequencia", "contagem"):
        intencao = "contagem"
        assunto_acidentes = (re.search(r"\bacidentes?\b", texto)
                             and not re.search(r"\b(pessoas?|vitimas?|envolvidos?)\b", texto))
        if assunto_acidentes:
            unidade = "ocorrencia"
            campo = None
        else:
            unidade = "pessoa"
            if not any(f.campo == "mortos" for f in filtros):
                filtros.append(Filtro("mortos", "=", 1))

    variavel = dicionario.VARIAVEIS.get(campo) if campo else None
    grafico = "barras"
    if intencao == "resumo":
        grafico = "histograma"
    elif intencao == "classes":
        grafico = "histograma"
    elif intencao == "cruzamento":
        grafico = "mapa_calor"
    elif intencao == "serie":
        grafico = "serie"
    elif intencao == "mapa" or campo == "uf":
        grafico = "mapa"
    if variavel and variavel.quantitativa and intencao == "frequencia":
        grafico = "histograma"

    resolvido = bool(campo) or intencao == "contagem"
    confianca = 0.9 if resolvido and not ambiguidades else (0.6 if resolvido else 0.25)
    return Plano(
        pergunta=pergunta, intencao=intencao, unidade=unidade, campo=campo,
        campo_secundario=secundario, filtros=filtros, anos=anos or None,
        grafico=grafico, confianca=confianca, ambiguidades=ambiguidades,
        justificativa=justificar(intencao, campo, unidade),
    )


def justificar(intencao: str, campo: str | None, unidade: str) -> str:
    rotulo = dicionario.rotulo(campo) if campo else "a variável indicada"
    populacao = camada.ROTULO_UNIDADE.get(unidade, unidade)
    base = {
        "resumo": f"Para {rotulo}, a escala é quantitativa: média, mediana, quartis e "
                  f"desvio-padrão descrevem centro e dispersão; a assimetria indica se a média "
                  f"representa bem o conjunto. A unidade de análise é {populacao}.",
        "classes": f"Variável quantitativa ({rotulo}) pede distribuição por classes, com cortes "
                   f"explícitos, para mostrar forma e concentração sem perder os extremos.",
        "frequencia": f"Variável categórica ({rotulo}) é descrita por frequências absolutas e "
                      f"relativas, na unidade {populacao}.",
        "cruzamento": f"Duas variáveis categóricas pedem tabulação cruzada com percentuais de "
                      f"linha, coluna e total — cada um com seu denominador.",
        "contagem": f"Contagem de unidades distintas no grão da {populacao}: cada acidente, "
                    f"pessoa ou veículo conta uma vez, mesmo que apareça em várias linhas do CSV.",
        "dispersao": "Duas variáveis quantitativas pedem diagrama de dispersão e coeficientes "
                     "de correlação; associação não implica causalidade.",
        "serie": "A ordem temporal importa: a série descreve nível e variação entre períodos, "
                 "sem ajuste sazonal ou projeção.",
        "mapa": "A variável é territorial: o mapa compara UFs e evita que o ranking sugira risco "
                "sem denominador de exposição.",
    }
    return base.get(intencao, base["frequencia"])


def executar(sessao: Sessao, plano: Plano) -> Resultado:
    if plano.anos and set(plano.anos) != set(sessao.fonte.anos):
        raise ValueError(f"O plano pede {plano.anos}; a sessão cobre {list(sessao.fonte.anos)}.")
    filtros = list(plano.filtros)
    if plano.intencao != "contagem" and not plano.campo:
        raise ValueError("Plano sem variável: " + " ".join(plano.ambiguidades))
    campo = plano.campo
    if campo and plano.intencao in ("resumo", "classes", "frequencia", "cruzamento",
                                    "dispersao"):
        if campo not in camada.campos_analisaveis(plano.unidade):
            raise ValueError(
                f"'{dicionario.rotulo(campo)}' não é observável na unidade "
                f"{camada.ROTULO_UNIDADE[plano.unidade]}; escolha outra unidade de análise.")
    if plano.intencao == "contagem":
        resultado = est.contagem(sessao, plano.unidade, filtros)
    elif plano.intencao == "resumo":
        resultado = est.resumo(sessao, campo, plano.unidade, filtros)
    elif plano.intencao == "classes":
        resultado = est.classes(sessao, campo, plano.unidade, filtros)
    elif plano.intencao == "cruzamento":
        if not plano.campo_secundario:
            raise ValueError("Cruzamento sem segunda variável")
        resultado = est.cruzamento(sessao, campo, plano.campo_secundario,
                                   plano.unidade, filtros)
    elif plano.intencao == "serie":
        periodo = campo if campo in ("ano", "mes", "ano_mes", "trimestre") else "ano_mes"
        # No modo local, "por mês" descreve evolução mês a mês, preservando o ano.
        if plano.origem == "local" and periodo == "mes":
            periodo = "ano_mes"
        resultado = est.serie(sessao, periodo, plano.unidade, filtros)
    elif plano.intencao == "dispersao":
        if not plano.campo_secundario:
            raise ValueError("Dispersão sem segunda variável")
        resultado = est.dispersao(sessao, campo, plano.campo_secundario, plano.unidade, filtros)
    else:
        resultado = est.frequencia(sessao, campo, plano.unidade, filtros)
    plano.sql = resultado.sql
    plano.resultado = resultado
    resultado.dados["plano_analise"] = plano.para_dict()
    return resultado


# ---------------------------------------------------------------------------
# Interpretação do resultado já calculado
# ---------------------------------------------------------------------------
def _n(valor, casas: int = 2) -> str:
    if valor is None:
        return "—"
    if isinstance(valor, int):
        return f"{valor:,}".replace(",", ".")
    if not math.isfinite(valor):
        return "—"
    return f"{apresentacao.arredondar(valor, casas):,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def interpretar(resultado: Resultado) -> str:
    if resultado.n == 0:
        return "Não há unidades que atendam aos filtros; nenhuma conclusão é possível."
    if resultado.tipo == "contagem":
        unidade = camada.ROTULO_UNIDADE.get(resultado.unidade, resultado.unidade)
        filtros = next((n for n in resultado.notas if n.startswith("Filtros:")), "")
        return (f"Há {_n(resultado.n)} {unidade}(s) que atendem ao recorte"
                + (f" ({filtros[9:].strip()})" if filtros else "")
                + ". A contagem é de unidades distintas no grão declarado, não de linhas do CSV.")
    if resultado.tipo == "resumo":
        m = resultado.dados["medidas"]
        if not m.get("validos"):
            return "Há observações no recorte, mas nenhum valor válido para calcular o resumo."
        cv = f" ({_n(m['cv'], 1)}% da média)" if m.get("cv") is not None else ""
        texto = (f"Entre {_n(m.get('validos'))} valores válidos, a média é {_n(m.get('media'))} "
                 f"e a mediana {_n(m.get('mediana'))}, com desvio-padrão populacional de "
                 f"{_n(m.get('sd_pop'))}{cv}. "
                 f"Metade dos casos está entre {_n(m.get('q1'))} e {_n(m.get('q3'))}, e a "
                 f"amplitude total é {_n(m.get('amplitude'))}.")
        if m.get("assimetria_pop") is not None:
            lado = "à direita" if m["assimetria_pop"] > 0 else "à esquerda"
            texto += (f" A assimetria ({_n(m['assimetria_pop'])}) indica cauda {lado}"
                      + ("; a média é puxada pelos valores altos, por isso a mediana é "
                         "referência mais estável." if abs(m["assimetria_pop"]) > 0.5 else "."))
        if m.get("outliers"):
            texto += (f" Há {_n(m['outliers'])} valores fora das cercas de Tukey — extremos "
                      "estatísticos, que não devem ser confundidos com erro.")
        return texto
    if resultado.tipo == "classes":
        validos = [linha for linha in resultado.linhas if linha[4]]
        if not validos:
            return "Nenhuma classe com frequência positiva."
        moda = max(validos, key=lambda linha: linha[4])
        texto = (f"As classes vão de {_n(resultado.dados['cortes'][0])} a "
                 f"{_n(resultado.dados['cortes'][-1])}, com largura de "
                 f"{_n(resultado.dados['largura'])}. A classe mais frequente é {moda[0]}, com "
                 f"{_n(int(moda[4]))} casos ({_n(moda[5], 1)}% dos válidos).")
        ultimas = sorted(validos, key=lambda linha: linha[4])[:2]
        texto += (" As menores frequências estão em " +
                  " e ".join(f"{linha[0]} ({_n(int(linha[4]))})" for linha in ultimas) + ".")
        return texto
    if resultado.tipo == "frequencia":
        linhas = [linha for linha in resultado.linhas if linha[0] != "Total"]
        if not linhas:
            return "Sem categorias para descrever."
        total = sum(linha[1] for linha in linhas) or 1
        primeira = linhas[0]
        texto = (f"A categoria mais frequente é {primeira[0]}, com {_n(primeira[1])} unidades "
                 f"({_n(100 * primeira[1] / total, 1)}% do total de {_n(total)}).")
        if len(linhas) > 1:
            segunda = linhas[1]
            texto += (f" Em seguida vem {segunda[0]}, com {_n(segunda[1])} "
                      f"({_n(100 * segunda[1] / total, 1)}%).")
        ausentes = [linha for linha in linhas if linha[0] == "(ausente)"]
        if ausentes:
            texto += (f" A ausência de informação afeta {_n(ausentes[0][1])} unidades "
                      f"({_n(100 * ausentes[0][1] / total, 1)}%).")
        return texto
    if resultado.tipo == "cruzamento":
        d = resultado.dados
        melhor, valor = None, -1
        for ignorar_ausentes in (True, False):
            for i, linha in enumerate(d["rotulos_linha"]):
                total = d["total_linha"][linha]
                if ignorar_ausentes and linha == "(ausente)":
                    continue
                for j, coluna in enumerate(d["rotulos_coluna"]):
                    if ignorar_ausentes and coluna == "(ausente)":
                        continue
                    if total:
                        proporcao = d["matriz"][i][j] / total
                        if proporcao > valor:
                            melhor, valor = (linha, coluna), proporcao
            if melhor is not None:
                break
        if melhor is None:
            return "Cruzamento sem células preenchidas."
        texto = (f"A célula com maior participação na própria linha é {melhor[0]} × {melhor[1]}, "
                 f"com {_n(100 * valor, 1)}% dos casos da linha. O total analisado é "
                 f"{_n(d['n'])} unidades.")
        texto += (" Percentuais de linha e de coluna usam denominadores diferentes: "
                  "compare sempre com o total correspondente.")
        return texto
    if resultado.tipo == "serie":
        valores = [v for _, v in resultado.linhas]
        if len(valores) < 2:
            return f"A série tem apenas {len(valores)} período(s)."
        primeiro, ultimo = valores[0], valores[-1]
        variacao = (100 * (ultimo - primeiro) / primeiro) if primeiro else None
        texto = (f"A série cobre {len(valores)} períodos. O primeiro valor é {_n(primeiro)} e o "
                 f"último {_n(ultimo)}")
        if variacao is not None:
            texto += f" (variação de {_n(variacao, 1)}% no período)"
        texto += ". Máximo e mínimo observados: " \
                 f"{_n(max(valores))} e {_n(min(valores))}. Sem ajuste sazonal, a comparação é descritiva."
        return texto
    if resultado.tipo == "dispersao":
        d = resultado.dados
        pearson = d.get("pearson")
        if pearson is None:
            return "Pares insuficientes para calcular correlação."
        forca = ("fraca" if abs(pearson) < 0.3 else
                 "moderada" if abs(pearson) < 0.6 else "forte")
        sentido = "positiva" if pearson > 0 else "negativa"
        return (f"Correlação de Pearson {_n(pearson, 3)} (Spearman {_n(d.get('spearman'), 3)}) "
                f"entre {dicionario.rotulo(d.get('x', ''))} e {dicionario.rotulo(d.get('y', ''))}: "
                f"associação {sentido} {forca}, sobre {_n(d.get('n_pares'))} pares. "
                "Associação não implica causalidade.")
    return f"Resultado com {_n(resultado.n)} unidades; consulte a tabela."


def roteiro(plano: Plano) -> list[str]:
    """O fluxo de 7 passos da Jornada, preenchido para este plano."""
    filtros = "; ".join(f"{dicionario.rotulo(f.campo)} {f.operador} {f.valor}"
                        for f in plano.filtros) or "sem filtros adicionais"
    return [
        f"1. Pergunta recebida: {plano.pergunta}",
        f"2. Variável e procedimento: {dicionario.rotulo(plano.campo or '—')} · "
        f"{plano.intencao} · unidade {camada.ROTULO_UNIDADE[plano.unidade]}",
        f"3. Filtros e consulta: {filtros}; {plano.sql[:160] + '…' if plano.sql else 'SQL gerado ao executar'}",
        "4. Indicadores e visualização: tabela calculada pelo motor e gráfico "
        f"sugerido ({plano.grafico}).",
        "5. Validação: verificar grão, denominador, ausentes e outliers antes de interpretar.",
        "6. Resposta com justificativa técnica: usar a leitura gerada a partir dos números.",
        "7. Relatório: publicar seção com método, tabela, gráfico e evidência.",
    ]


EXEMPLOS = [
    "Qual a idade média dos envolvidos no Ceará em 2025?",
    "Como se distribuem os acidentes por UF em 2025?",
    "Distribuição da idade por classes em 2024",
    "Qual a relação entre sexo e estado físico?",
    "Evolução dos acidentes por mês em 2025",
    "Quantas pessoas morreram em acidentes com motocicleta em 2025?",
    "Quais as causas mais frequentes em 2025?",
]


# ---------------------------------------------------------------------------
# Provedor de linguagem opcional (nunca calcula)
# ---------------------------------------------------------------------------
def provedor_configurado() -> bool:
    return bool(os.environ.get("KIT_IA_URL") and os.environ.get("KIT_IA_CHAVE"))


def reformular(texto: str, pergunta: str) -> tuple[str, bool]:
    """Reescreve um texto já calculado. Sem provedor, devolve o original.

    A resposta do modelo é descartada se contiver dígitos que não estejam no
    texto original — proteção simples contra números inventados.
    """
    if not provedor_configurado():
        return texto, False
    corpo = json.dumps({
        "model": os.environ.get("KIT_IA_MODELO", "gpt-4o-mini"),
        "temperature": 0,
        "messages": [
            {"role": "system", "content": "Reescreva em português técnico, sem alterar "
                                          "números, sem acrescentar dados e sem opinar."},
            {"role": "user", "content": f"Pergunta: {pergunta}\nTexto: {texto}"},
        ],
    }).encode()
    pedido = urllib.request.Request(
        os.environ["KIT_IA_URL"], data=corpo,
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {os.environ['KIT_IA_CHAVE']}"})
    try:
        with urllib.request.urlopen(pedido, timeout=20) as resposta:
            dados = json.loads(resposta.read())
        novo = dados["choices"][0]["message"]["content"].strip()
    except Exception:
        return texto, False
    numeros_originais = set(re.findall(r"\d+", texto))
    if set(re.findall(r"\d+", novo)) - numeros_originais:
        return texto, False
    return novo, True
