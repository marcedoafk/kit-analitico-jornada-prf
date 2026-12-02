"""Objeto de resultado: o que toda análise devolve, com rastro de execução.

Nenhum número é arredondado aqui. O arredondamento acontece só na apresentação
(tabelas, gráficos, relatório), para que a mesma evidência sustente qualquer
formato de saída.
"""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Resultado:
    titulo: str
    tipo: str                      # frequencia | classes | resumo | cruzamento | serie | tabela | dispersao
    colunas: list[str]
    linhas: list[tuple]
    unidade: str
    anos: list[int]
    sql: str = ""
    parametros: list = field(default_factory=list)
    variavel: str | None = None
    n: int = 0
    notas: list[str] = field(default_factory=list)
    limitacoes: list[str] = field(default_factory=list)
    dados: dict = field(default_factory=dict)
    fonte: dict = field(default_factory=dict)
    consultas_auxiliares: dict[str, tuple[str, list]] = field(default_factory=dict)

    # -- conversões --------------------------------------------------------------
    def dicts(self) -> list[dict]:
        return [dict(zip(self.colunas, linha)) for linha in self.linhas]

    def totais(self, coluna: str):
        return [linha[self.colunas.index(coluna)] for linha in self.linhas]

    def para_csv(self, destino: Path) -> Path:
        destino = Path(destino)
        destino.parent.mkdir(parents=True, exist_ok=True)
        with destino.open("w", newline="", encoding="utf-8") as saida:
            escritor = csv.writer(saida)
            escritor.writerow(self.colunas)
            escritor.writerows(self.linhas)
        return destino

    def evidencia(self) -> dict:
        return {
            "titulo": self.titulo,
            "tipo": self.tipo,
            "unidade": self.unidade,
            "variavel": self.variavel,
            "anos": self.anos,
            "n": self.n,
            "fonte": self.fonte,
            "sql": self.sql,
            "parametros": self.parametros,
            "consultas_auxiliares": self.consultas_auxiliares,
            "notas": self.notas,
            "limitacoes": self.limitacoes,
            "dados": self.dados,
            "resultado": self.dicts(),
        }

    def evidencia_json(self) -> str:
        return json.dumps(self.evidencia(), ensure_ascii=False, indent=2, default=str)


def rotulo_periodo(valor) -> str:
    texto = str(valor)
    if len(texto) == 6 and texto.isdigit():
        return f"{texto[4:6]}/{texto[:4]}"
    return texto
