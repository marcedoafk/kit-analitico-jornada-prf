"""Dicionário de variáveis: tipo, escala, unidade de observação e papel.

Cada variável existe uma única vez aqui. O catálogo, o motor estatístico, o
explorador e o assistente consultam esta tabela para decidir o que é medível,
o que é apenas identificador e qual procedimento faz sentido.

`unidade` indica a entidade em que o valor é constante. `linha` significa que a
coluna varia dentro da mesma ocorrência (uma linha = envolvido × causa × tipo),
e por isso nunca deve ser usada para contar ocorrências como se fosse atributo
único.
"""
from __future__ import annotations

from dataclasses import dataclass

NOMINAL = "nominal"
ORDINAL = "ordinal"
INTERVALAR = "intervalar"
RAZAO = "razao"


@dataclass(frozen=True)
class Variavel:
    nome: str
    rotulo: str
    descricao: str
    tipo: str            # texto | inteiro | real | data | hora
    escala: str          # nominal | ordinal | intervalar | razao
    unidade: str         # ocorrencia | pessoa | veiculo | causa | linha
    papel: str           # chave | dimensao | medida | tempo | local | identificador
    dominio: str = ""
    tratamento: str = ""
    derivada: bool = False
    unidade_medida: str = ""

    @property
    def quantitativa(self) -> bool:
        return self.escala in (INTERVALAR, RAZAO)

    def como_dict(self) -> dict:
        return {
            "variavel": self.nome,
            "rótulo": self.rotulo,
            "descrição": self.descricao,
            "tipo": self.tipo,
            "escala": self.escala,
            "unidade_de_observação": self.unidade,
            "papel": self.papel,
            "domínio": self.dominio,
            "tratamento": self.tratamento,
            "derivada": self.derivada,
        }


def _v(*args, **kwargs) -> Variavel:
    return Variavel(*args, **kwargs)


VARIAVEIS: dict[str, Variavel] = {v.nome: v for v in [
    # ---- identificadores e chaves -------------------------------------------------
    _v("id", "ID da ocorrência", "Identificador do acidente dentro do ano.", "texto",
       NOMINAL, "ocorrencia", "chave", "3–7 dígitos", "Convertido em id_num (T09)."),
    _v("pesid", "ID da pessoa", "Identificador do envolvido dentro do ano.", "texto",
       NOMINAL, "pessoa", "chave", "numérico", "Pessoa = (ano, pesid). NA não cria pessoa."),
    _v("id_veiculo", "ID do veículo", "Identificador do veículo dentro do ano.", "texto",
       NOMINAL, "veiculo", "chave", "numérico", "Veículo = (ano, id_veiculo)."),
    _v("ano", "Ano", "Ano da partição da base.", "inteiro", ORDINAL, "ocorrencia",
       "tempo", "2017–2025", "Partição física do Parquet."),
    _v("linha", "Linha original", "Número da linha de dados no CSV do ano (1 = primeira após o cabeçalho).",
       "inteiro", ORDINAL, "linha", "identificador", "≥ 1",
       "Rastreabilidade: permite voltar ao CSV original.", derivada=True),

    # ---- localização e tempo ------------------------------------------------------
    _v("data_inversa", "Data", "Data do acidente (data_inversa no CSV original).",
       "data", INTERVALAR, "ocorrencia", "tempo", "2017-01-01 a 2025-12-31",
       "CSV observado em ISO (o dicionário PRF descreve dd/mm/aaaa); convertido em DATE."),
    _v("dia_semana", "Dia da semana", "Dia da semana do acidente.", "texto",
       NOMINAL, "ocorrencia", "tempo", "7 categorias"),
    _v("horario", "Horário", "Hora e minuto do acidente.", "hora",
       INTERVALAR, "ocorrencia", "tempo", "00:00–23:59", "Convertido em TIME.",
       unidade_medida="minutos desde meia-noite"),
    _v("uf", "UF", "Unidade da Federação do acidente.", "texto",
       NOMINAL, "ocorrencia", "local", "27 siglas"),
    _v("br", "Rodovia (BR)", "Número da rodovia federal (BR-xxx).", "inteiro",
       NOMINAL, "ocorrencia", "local", "1–n", "Identificador nominal: não é medida."),
    _v("km", "Quilômetro", "Posição do acidente na rodovia, em km.", "real",
       RAZAO, "ocorrencia", "medida", "≥ 0,1", "Vírgula decimal convertida; km 0 → NULL (T04).",
       unidade_medida="km"),
    _v("municipio", "Município", "Município do acidente.", "texto",
       NOMINAL, "ocorrencia", "local", "≈ 2.000 valores", "Espaços repetidos colapsados (T11)."),
    _v("latitude", "Latitude", "Latitude do acidente.", "real",
       RAZAO, "ocorrencia", "local", "caixa do Brasil", "Vírgula→ponto; anomalias corrigidas ou nulas (T05).",
       unidade_medida="graus"),
    _v("longitude", "Longitude", "Longitude do acidente.", "real",
       RAZAO, "ocorrencia", "local", "caixa do Brasil", "Vírgula→ponto; anomalias corrigidas ou nulas (T05).",
       unidade_medida="graus"),
    _v("regional", "Regional (SPRF)", "Superintendência regional responsável.", "texto",
       NOMINAL, "ocorrencia", "local", "29 valores"),
    _v("delegacia", "Delegacia", "Delegacia da PRF responsável.", "texto",
       NOMINAL, "ocorrencia", "local", "≈ 100 valores"),
    _v("uop", "Unidade operacional", "Unidade operacional que atendeu a ocorrência.", "texto",
       NOMINAL, "ocorrencia", "local", "≈ 400 valores"),

    # ---- caracterização da ocorrência --------------------------------------------
    _v("classificacao_acidente", "Classificação do acidente",
       "Gravidade declarada da ocorrência.", "texto", ORDINAL, "ocorrencia", "dimensao",
       "Sem Vítimas | Com Vítimas Feridas | Com Vítimas Fatais",
       "Ordem de gravidade documentada; 7 linhas nulas em 2025."),
    _v("fase_dia", "Fase do dia", "Período do dia declarado.", "texto", ORDINAL,
       "ocorrencia", "dimensao", "Pleno dia | Amanhecer | Anoitecer | Plena Noite",
       "Derivada de horário no CSV; janelas aproximadas."),
    _v("sentido_via", "Sentido da via", "Sentido de circulação no trecho.", "texto",
       NOMINAL, "ocorrencia", "dimensao", "Crescente | Decrescente | Não Informado"),
    _v("condicao_metereologica", "Condição meteorológica", "Clima no momento do acidente.",
       "texto", NOMINAL, "ocorrencia", "dimensao", "9 categorias", "'Não Informado'/'Ignorado' → ausente (T01)."),
    _v("tipo_pista", "Tipo de pista", "Configuração da pista.", "texto", NOMINAL,
       "ocorrencia", "dimensao", "Simples | Dupla | Múltipla"),
    _v("tracado_via", "Traçado da via", "Traçado e declive do trecho.", "texto",
       NOMINAL, "ocorrencia", "dimensao", "≈ 600 combinações", "Termos ordenados (T11)."),
    _v("uso_solo", "Uso do solo", "Se o trecho está em área urbana/uso do solo.", "texto",
       NOMINAL, "ocorrencia", "dimensao", "Sim | Não"),

    # ---- causa e tipo (variam na linha) ------------------------------------------
    _v("causa_principal", "Causa principal?", "Indica se a causa da linha é a principal da ocorrência.",
       "texto", NOMINAL, "linha", "dimensao", "Sim | Não",
       "Só 'Sim' isola a causa principal; as demais linhas repetem a ocorrência."),
    _v("causa_acidente", "Causa do acidente", "Causa registrada na linha.", "texto",
       NOMINAL, "causa", "dimensao", "≈ 40 categorias", "Equivalências 1:1/N:1 em causa_harmonizada (T08)."),
    _v("causa_harmonizada", "Causa harmonizada", "Causa após harmonização documentada (T08).",
       "texto", NOMINAL, "causa", "dimensao", "≈ 30 categorias",
       "Equivalências 1:N não são fundidas.", derivada=True),
    _v("ordem_tipo_acidente", "Ordem do tipo", "Ordem do tipo de acidente na ocorrência.",
       "inteiro", ORDINAL, "causa", "dimensao", "1–15 nos CSVs locais",
       "A vista de causas retém a menor ordem por ocorrência, causa e tipo harmonizados."),
    _v("tipo_acidente", "Tipo de acidente", "Tipo de acidente registrado na linha.", "texto",
       NOMINAL, "linha", "dimensao", "17 categorias"),
    _v("tipo_harmonizado", "Tipo harmonizado", "Tipo após harmonização documentada (T08).",
       "texto", NOMINAL, "causa", "dimensao", "17 categorias", derivada=True),

    # ---- pessoas ------------------------------------------------------------------
    _v("tipo_envolvido", "Tipo de envolvido", "Papel da pessoa no acidente.", "texto",
       NOMINAL, "pessoa", "dimensao", "Condutor | Passageiro | Pedestre | Testemunha | Cavaleiro"),
    _v("estado_fisico", "Estado físico", "Condição física da pessoa.", "texto",
       ORDINAL, "pessoa", "dimensao", "Ileso | Lesões Leves | Lesões Graves | Óbito",
       "Escala de gravidade da vítima."),
    _v("idade", "Idade", "Idade da pessoa em anos completos.", "inteiro", RAZAO,
       "pessoa", "medida", "0–110", "-1 é ausência documentada; >110 e negativas → NULL (T02).",
       unidade_medida="anos"),
    _v("sexo", "Sexo", "Sexo registrado da pessoa.", "texto", NOMINAL, "pessoa",
       "dimensao", "Masculino | Feminino | Não Informado"),
    _v("mortos", "Óbito (indicador)", "1 se a pessoa foi a óbito, 0 caso contrário.", "inteiro",
       RAZAO, "pessoa", "medida", "0 | 1", "Indicador por pessoa: somar linhas infla o total.", unidade_medida="pessoas"),
    _v("feridos_graves", "Ferido grave (indicador)", "1 se a pessoa sofreu lesão grave.", "inteiro",
       RAZAO, "pessoa", "medida", "0 | 1", "Indicador por pessoa.", unidade_medida="pessoas"),
    _v("feridos_leves", "Ferido leve (indicador)", "1 se a pessoa sofreu lesão leve.", "inteiro",
       RAZAO, "pessoa", "medida", "0 | 1", "Indicador por pessoa.", unidade_medida="pessoas"),
    _v("ilesos", "Ileso (indicador)", "1 se a pessoa saiu ilesa.", "inteiro",
       RAZAO, "pessoa", "medida", "0 | 1", "Indicador por pessoa.", unidade_medida="pessoas"),

    # ---- veículos -----------------------------------------------------------------
    _v("tipo_veiculo", "Tipo de veículo", "Categoria do veículo.", "texto", NOMINAL,
       "veiculo", "dimensao", "25 categorias", "Camioneta e Caminhonete não são fundidas (T12)."),
    _v("marca", "Marca", "Marca do veículo.", "texto", NOMINAL, "veiculo", "dimensao",
       "≈ 200 valores", "Modelo duplicado removido (T10)."),
    _v("ano_fabricacao_veiculo", "Ano de fabricação", "Ano de fabricação do veículo.", "inteiro",
       INTERVALAR, "veiculo", "medida", "1950–ano do acidente",
       "0, <1950 e futuro → NULL com flag (T03).", unidade_medida="anos"),

    # ---- derivadas de tempo e de contagem ----------------------------------------
    _v("mes", "Mês", "Mês do acidente (1–12).", "inteiro", ORDINAL, "ocorrencia",
       "tempo", "1–12", derivada=True),
    _v("trimestre", "Trimestre", "Trimestre do acidente (1–4).", "inteiro", ORDINAL,
       "ocorrencia", "tempo", "1–4", derivada=True),
    _v("hora", "Hora cheia", "Hora do acidente (0–23).", "inteiro", ORDINAL,
       "ocorrencia", "tempo", "0–23", derivada=True),
    _v("ano_mes", "Ano-mês", "Chave AAAAMM para séries mensais.", "texto", ORDINAL,
       "ocorrencia", "tempo", "201701–202512", derivada=True),
    _v("faixa_etaria", "Faixa etária", "Faixas de idade em anos.", "texto", ORDINAL,
       "pessoa", "dimensao", "0–17 | 18–24 | 25–34 | 35–44 | 45–54 | 55–64 | 65+",
       "Faixas do kit, não do dicionário da PRF.", derivada=True),
    _v("pessoas_n", "Pessoas na ocorrência", "Pessoas distintas envolvidas.", "inteiro",
       RAZAO, "ocorrencia", "medida", "≥ 0", "Contagem distinta por pesid.", derivada=True,
       unidade_medida="pessoas"),
    _v("mortos_n", "Pessoas mortas na ocorrência", "Pessoas distintas com óbito.", "inteiro",
       RAZAO, "ocorrencia", "medida", "≥ 0", "Soma de indicador por pessoa distinta.",
       derivada=True, unidade_medida="pessoas"),
    _v("feridos_graves_n", "Feridos graves na ocorrência", "Pessoas distintas com lesão grave.",
       "inteiro", RAZAO, "ocorrencia", "medida", "≥ 0", derivada=True, unidade_medida="pessoas"),
    _v("feridos_leves_n", "Feridos leves na ocorrência", "Pessoas distintas com lesão leve.",
       "inteiro", RAZAO, "ocorrencia", "medida", "≥ 0", derivada=True, unidade_medida="pessoas"),
    _v("veiculos_n", "Veículos na ocorrência", "Veículos distintos envolvidos.", "inteiro",
       RAZAO, "ocorrencia", "medida", "≥ 0", derivada=True, unidade_medida="veículos"),
    _v("tem_moto", "Envolve motocicleta", "1 se algum veículo da ocorrência é motocicleta.",
       "inteiro", NOMINAL, "ocorrencia", "dimensao", "0 | 1",
       "Universo da ocorrência: inclui vítimas que não são motociclistas.", derivada=True),
    _v("idade_veiculo", "Idade do veículo", "Ano do acidente menos ano de fabricação.",
       "inteiro", RAZAO, "veiculo", "medida", "≥ 0", derivada=True, unidade_medida="anos"),
]}


# Nome no arquivo tratado, quando difere do CSV original.
COLUNA_TRATADA = {
    "id": "id_num",
    "pesid": "pesid_num",
    "id_veiculo": "id_veiculo_num",
    "data_inversa": "data",
    "km": "km_num",
    "latitude": "latitude_num",
    "longitude": "longitude_num",
    "municipio": "municipio_limpo",
    "marca": "marca_limpa",
    "ano_fabricacao_veiculo": "ano_fabricacao",
    "tracado_via": "tracado_via_ordenado",
}


def variavel(nome: str) -> Variavel:
    if nome not in VARIAVEIS:
        raise KeyError(f"Variável desconhecida: {nome}")
    return VARIAVEIS[nome]


def rotulo(nome: str) -> str:
    try:
        return VARIAVEIS[nome].rotulo
    except KeyError:
        return nome


def por_unidade(unidade: str) -> list[Variavel]:
    return [v for v in VARIAVEIS.values() if v.unidade == unidade]


def nomes_por_papel(papel: str) -> list[str]:
    return [v.nome for v in VARIAVEIS.values() if v.papel == papel]


def escala(nome: str) -> str:
    return variavel(nome).escala
