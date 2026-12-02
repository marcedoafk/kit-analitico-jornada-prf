"""Convenções de apresentação da Jornada, sem alterar os valores calculados."""
import json
import os
from decimal import Decimal, ROUND_HALF_EVEN
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4


def arredondar(valor: float | Decimal, casas: int) -> Decimal:
    return Decimal(str(valor)).quantize(Decimal(1).scaleb(-casas), rounding=ROUND_HALF_EVEN)


CHECKLIST = (
    "Procedimento adequado ao tipo de variável",
    "Unidade de observação correta",
    "Ausentes e valores extremos tratados",
    "Ausência de duplicação indevida de registros",
    "Cálculos e denominadores verificados",
    "Arredondamento realizado somente no resultado final",
    "Conclusões sustentadas pelos dados e limitações reconhecidas",
)

PITCH = (
    ("1 min", "Abertura", "Apresente a pergunta e por que ela importa."),
    ("2 min", "Dados e método", "Explique unidade, recorte, tratamento e procedimento."),
    ("4 min", "Resultados", "Mostre os gráficos e sustente as respostas com evidências."),
    ("2 min", "Limitações", "Delimite o alcance da análise e explique os cuidados."),
    ("1 min", "Fechamento", "Retome a conclusão e indique onde conferir a evidência."),
)

PAPEIS = ("Coordenação e tempo", "Dados e tratamento", "Análise e validação", "Painel e apresentação")


def cadastrar(pasta: Path, dados: dict, identificador: str | None = None) -> str:
    identificador = identificador or uuid4().hex
    if len(identificador) != 32 or any(c not in "0123456789abcdef" for c in identificador):
        raise ValueError("Identificador de desafio inválido.")
    salvar(pasta / f"{identificador}.json", {**dados, "id": identificador})
    return identificador


def salvar(destino: Path, dados: dict) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=destino.parent, mode="w", encoding="utf-8", delete=False) as arquivo:
        temporario = Path(arquivo.name)
        try:
            json.dump(dados, arquivo, ensure_ascii=False, indent=2)
            arquivo.flush()
            os.replace(temporario, destino)
        finally:
            temporario.unlink(missing_ok=True)


def listar_desafios(pasta: Path) -> dict[str, dict]:
    itens = [json.loads(arquivo.read_text(encoding="utf-8")) for arquivo in sorted(pasta.glob("*.json"))]
    return {item["id"]: item for item in sorted(itens, key=lambda d: d["titulo"].casefold())}
