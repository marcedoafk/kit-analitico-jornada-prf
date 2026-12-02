"""Paleta compartilhada entre a interface e as exportações."""
import tomllib

from .config import RAIZ

with (RAIZ / ".streamlit" / "config.toml").open("rb") as arquivo:
    _tema = tomllib.load(arquivo)["theme"]

ACAO = _tema["primaryColor"]
PAPEL = _tema["backgroundColor"]
SUPERFICIE = _tema["secondaryBackgroundColor"]
TINTA = _tema["textColor"]
DIVISORIA = _tema["dataframeBorderColor"]
TINTA_SUAVE = "#4E635D"
DESTAQUE_CLARO = "#A9CDC2"
ALERTA = "#A23F3B"
ESCALA_SEQUENCIAL = (SUPERFICIE, DESTAQUE_CLARO, "#578A7B", ACAO, "#153E36")
