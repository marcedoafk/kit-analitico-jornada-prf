"""CLI do kit analítico da Jornada PRF.

    python jornada.py importar 2017 2018 … 2025
    python jornada.py catalogo --anos 2025
    python jornada.py resumo idade --unidade pessoa --anos 2025
    python jornada.py classes idade --unidade pessoa --anos 2025 --k 8
    python jornada.py frequencia uf --unidade ocorrencia --anos 2025
    python jornada.py cruzamento sexo estado_fisico --unidade pessoa --anos 2025
    python jornada.py serie mes --unidade ocorrencia --anos 2025
    python jornada.py contagem --unidade ocorrencia --filtro uf:=:CE --anos 2025
    python jornada.py validar --anos 2025
    python jornada.py assistente "Qual a idade média no Ceará em 2025?"
    python jornada.py relatorio --config relatorio.json
    python jornada.py verificar resultados/20260101-120000_titulo

Toda análise sai com a consulta SQL, os parâmetros e as limitações. Com
`--publicar`, o resultado vira uma pasta de evidência reexecutável.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path

import duckdb

from kit import assistente, config, deepseek, dicionario, evidencia, relatorios, validacao
from kit import dados as camada
from kit import estatistica as est
from kit.dados import Filtro

RAIZ = Path(__file__).resolve().parent
DADOS = RAIZ.parent / "dados/acidentes_todas_causas_tipos"
OBRIGATORIAS = {"id", "pesid", "data_inversa", "uf", "br", "municipio",
                "classificacao_acidente", "idade", "sexo", "estado_fisico",
                "tipo_envolvido", "causa_acidente", "tipo_acidente"}


# ---------------------------------------------------------------------------
# Importação
# ---------------------------------------------------------------------------
def importar(ano: int, origem: Path, deposito: Path) -> None:
    """Converte o CSV anual em Parquet com manifesto de origem (hash + motor)."""
    arquivo = Path(origem) / f"acidentes{ano}_todas_causas_tipos.csv"
    pasta = Path(deposito) / config.CONJUNTO / f"ano={ano}"
    pasta.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    with tempfile.TemporaryDirectory(dir=pasta) as temp, duckdb.connect() as db:
        texto = Path(temp) / "dados.csv"
        with arquivo.open("rb") as entrada, texto.open("wb") as saida:
            for bloco in iter(lambda: entrada.read(1 << 20), b""):
                digest.update(bloco)
                # CSV da PRF é latin-1; o Parquet é gravado em UTF-8.
                saida.write(bloco.decode("latin1").encode())
        try:
            import polars as pl
        except ModuleNotFoundError:
            pl = None
        if pl is None:
            bruto = db.read_csv(str(texto), delimiter=";", header=True, all_varchar=True,
                                na_values=["NA", ""], sample_size=-1)
            colunas = bruto.columns
            motor = f"DuckDB {duckdb.__version__}"
        else:
            bruto = pl.scan_csv(texto, separator=";", infer_schema=False, null_values=["NA", ""])
            colunas = bruto.collect_schema().names()
            motor = f"Polars {pl.__version__}"
        faltam = OBRIGATORIAS.difference(colunas)
        if faltam:
            raise ValueError(f"Colunas ausentes em {arquivo.name}: {sorted(faltam)}")
        destino = pasta / (digest.hexdigest() + ".parquet")
        if pl is None:
            bruto.write_parquet(str(Path(temp) / "dados.parquet"), compression="zstd")
        else:
            bruto.sink_parquet(Path(temp) / "dados.parquet", compression="zstd")
        os.replace(Path(temp) / "dados.parquet", destino)
        novo = Path(temp) / "fonte.json"
        novo.write_text(json.dumps({"arquivo": arquivo.name, "parquet": destino.name,
                                    "etl": motor, "sha256": digest.hexdigest()}))
        os.replace(novo, pasta / "fonte.json")
        print(f"{ano}: {destino.name}")


# ---------------------------------------------------------------------------
# Utilidades de linha de comando
# ---------------------------------------------------------------------------
def _valor(texto: str):
    try:
        return int(texto)
    except ValueError:
        pass
    try:
        return float(texto.replace(",", "."))
    except ValueError:
        return texto


def _filtro(texto: str) -> Filtro:
    partes = texto.split(":", 2)
    if len(partes) == 2:
        campo, operador, valor = partes[0], "=", partes[1]
    elif len(partes) == 3:
        campo, operador, valor = partes
    else:
        raise ValueError(f"Filtro inválido: {texto!r} (use campo:operador:valor)")
    if operador in ("in", "nao_in"):
        return Filtro(campo, operador, [v.strip() for v in valor.split("|")])
    if operador == "entre":
        inicio, fim = valor.split("..")
        return Filtro(campo, operador, [_valor(inicio), _valor(fim)])
    if operador in ("nulo", "nao_nulo"):
        return Filtro(campo, operador)
    return Filtro(campo, operador, _valor(valor))


def _imprimir(resultado) -> None:
    print(f"\n{resultado.titulo}")
    print(f"n = {resultado.n:,} · {'; '.join(resultado.notas)}")
    larguras = [max(len(str(coluna)), *(len(str(linha[i])) for linha in resultado.linhas))
                if resultado.linhas else len(str(coluna))
                for i, coluna in enumerate(resultado.colunas)]
    print(" | ".join(str(c).ljust(l) for c, l in zip(resultado.colunas, larguras)))
    print("-+-".join("-" * l for l in larguras))
    for linha in resultado.linhas:
        print(" | ".join(str(v).ljust(l) for v, l in zip(linha, larguras)))
    print(f"\n{assistente.interpretar(resultado)}")
    for limitacao in resultado.limitacoes:
        print(f"  • {limitacao}")
    print(f"\nSQL: {resultado.sql}")
    print(f"Parâmetros: {resultado.parametros}")


def _finalizar(resultado, args) -> None:
    _imprimir(resultado)
    if getattr(args, "saida", None):
        destino = Path(args.saida)
        resultado.para_csv(destino / "resultado.csv")
        print(f"\nCSV: {destino / 'resultado.csv'}")
    if getattr(args, "publicar", False):
        with camada.Sessao(anos=args.anos) as sessao:
            pasta = evidencia.publicar(resultado, sessao)
        print(f"Evidência: {pasta}")


# ---------------------------------------------------------------------------
# Ações
# ---------------------------------------------------------------------------
def acao_catalogo(args) -> None:
    with camada.Sessao(anos=args.anos) as sessao:
        print(f"Fonte: {sessao.fonte.descricao()}\n")
        for unidade in camada.UNIDADES:
            print(f"{camada.ROTULO_UNIDADE[unidade]:>18}: {sessao.contar(unidade):>12,}")
        print()
        for nome, variavel in dicionario.VARIAVEIS.items():
            if variavel.unidade in camada.UNIDADES and camada.projetavel(
                    nome, variavel.unidade):
                info = est.completude(sessao, nome, variavel.unidade)
            else:
                # Atributo que só existe na linha do CSV (causa original, ordem do
                # tipo, número da linha): completude no grão físico.
                total, validos = sessao.executar(
                    f"SELECT count(*), count({camada.campo_sql(nome)}) FROM linhas")[1][0]
                info = {"total": total, "validos": validos,
                        "ausentes": (total or 0) - (validos or 0),
                        "ausentes_%": round(100 * (total - validos) / total, 4)}
            ausentes = f"{info['ausentes_%']:6.2f}%" if info else "   —  "
            print(f"{nome:<26} {variavel.escala:<10} {variavel.unidade:<11} "
                  f"ausentes {ausentes}  {variavel.rotulo}")


def _resultado(args) -> object:
    with camada.Sessao(anos=args.anos) as sessao:
        filtros = list(args.filtro or [])
        if args.acao == "resumo":
            return est.resumo(sessao, args.campo, args.unidade, filtros)
        if args.acao == "classes":
            return est.classes(sessao, args.campo, args.unidade, filtros,
                               k=args.k, largura=args.largura)
        if args.acao == "frequencia":
            return est.frequencia(sessao, args.campo, args.unidade, filtros)
        if args.acao == "cruzamento":
            return est.cruzamento(sessao, args.campo, args.segundo, args.unidade, filtros,
                                  normalizacao=args.normalizacao)
        if args.acao == "serie":
            return est.serie(sessao, args.periodo, args.unidade, filtros)
        if args.acao == "dispersao":
            return est.dispersao(sessao, args.campo, args.segundo, args.unidade, filtros)
        if args.acao == "contagem":
            return est.contagem(sessao, args.unidade, filtros)
        raise ValueError(f"Ação desconhecida: {args.acao}")


def acao_calcular(args) -> None:
    _finalizar(_resultado(args), args)


def acao_analisar(args) -> None:
    """Compatibilidade com o comando antigo: `analisar ANO UNIDADE CAMPO`."""
    if args.estatistica:
        args.acao = "resumo"
    elif args.classes:
        args.acao = "classes"
        args.k = args.largura = None
    else:
        args.acao = "frequencia"
    resultado = _resultado(args)
    _finalizar(resultado, args)
    if args.saida:
        from kit import graficos

        destino = Path(args.saida)
        for extensao in ("png", "pdf"):
            caminho = graficos.salvar(resultado, destino / f"grafico.{extensao}")
            print(f"gráfico: {caminho}")


def acao_validar(args) -> None:
    with camada.Sessao(anos=args.anos) as sessao:
        resumo = validacao.resumo_validacao(sessao, args.anos)
    print(f"Fonte: {resumo['fonte']}\n")
    for achado in resumo["achados"]:
        print(f"[{achado['nivel'].upper():<8}] {achado['codigo']}: {achado['mensagem']}")
    if resumo["bloqueios"]:
        print(f"\nBLOQUEIOS: {', '.join(resumo['bloqueios'])}")
        raise SystemExit(1)


def acao_assistente(args) -> None:
    disponiveis = config.anos_tratados() or config.anos_disponiveis()
    if args.deepseek:
        try:
            proposta = deepseek.planejar(args.pergunta, disponiveis, args.anos or disponiveis)
        except deepseek.ErroDeepSeek as erro:
            raise SystemExit(f"{erro} Para continuar no modo local, retire --deepseek.") from None
        if isinstance(proposta, str):
            print(f"DeepSeek pede esclarecimento: {proposta}")
        else:
            print(json.dumps(proposta.para_dict(), ensure_ascii=False, indent=2))
            print("Plano para revisão; nenhum cálculo executado. Execute o recorte nas abas do Kit.")
        return
    plano = assistente.planejar(args.pergunta, disponiveis)
    print(f"Intenção: {plano.intencao} · unidade: {camada.ROTULO_UNIDADE[plano.unidade]} · "
          f"variável: {plano.campo or '—'} · confiança: {plano.confianca:.0%}")
    if plano.filtros:
        print("Filtros: " + "; ".join(f"{f.campo} {f.operador} {f.valor}"
                                      for f in plano.filtros))
    for ambiguidade in plano.ambiguidades:
        print(f"AMBIGUIDADE: {ambiguidade}")
    print(f"Justificativa: {plano.justificativa}\n")
    with camada.Sessao(anos=plano.anos or args.anos) as sessao:
        resultado = assistente.executar(sessao, plano)
        _imprimir(resultado)
        if args.publicar:
            print(f"Evidência: {evidencia.publicar(resultado, sessao)}")


def _secao_por_spec(sessao, spec: dict) -> relatorios.Secao:
    filtros = [_filtro(f) if isinstance(f, str) else Filtro(*f)
               for f in spec.get("filtros", [])]
    procedimento = spec.get("procedimento", "frequencia")
    if procedimento == "resumo":
        resultado = est.resumo(sessao, spec["campo"], spec.get("unidade", "pessoa"), filtros)
    elif procedimento == "classes":
        resultado = est.classes(sessao, spec["campo"], spec.get("unidade", "pessoa"), filtros)
    elif procedimento == "frequencia":
        resultado = est.frequencia(sessao, spec["campo"], spec.get("unidade", "ocorrencia"),
                                   filtros)
    elif procedimento == "cruzamento":
        resultado = est.cruzamento(sessao, spec["campo"], spec["segundo"],
                                   spec.get("unidade", "pessoa"), filtros)
    elif procedimento == "serie":
        resultado = est.serie(sessao, spec.get("periodo", "ano"),
                              spec.get("unidade", "ocorrencia"), filtros)
    elif procedimento == "dispersao":
        resultado = est.dispersao(sessao, spec["campo"], spec["segundo"],
                                  spec.get("unidade", "pessoa"), filtros)
    elif procedimento == "contagem":
        resultado = est.contagem(sessao, spec.get("unidade", "ocorrencia"), filtros)
    else:
        raise ValueError(f"Procedimento inválido: {procedimento}")
    return relatorios.Secao(
        titulo=spec.get("titulo") or resultado.titulo,
        pergunta=spec.get("pergunta", ""),
        resposta=spec.get("resposta") or assistente.interpretar(resultado),
        metodologia=spec.get("metodologia") or assistente.justificar(
            procedimento, spec.get("campo"), resultado.unidade),
        conclusao=spec.get("conclusao", ""),
        resultados=[resultado],
        limitacoes=resultado.limitacoes,
        achados=[a.como_dict() for a in validacao.validar_analise(
            sessao, resultado, spec.get("campo") or "", procedimento)],
    )


def acao_relatorio(args) -> None:
    spec = json.loads(Path(args.config).read_text(encoding="utf-8"))
    anos = spec.get("anos") or args.anos
    with camada.Sessao(anos=anos) as sessao:
        secoes = [_secao_por_spec(sessao, item) for item in spec.get("secoes", [])]
        relatorio = relatorios.montar(
            spec.get("titulo", "Relatório de análise"),
            spec.get("pergunta", ""), secoes,
            autor=spec.get("autor", ""),
            consideracoes=spec.get("consideracoes", ""),
            fonte=sessao.fonte.descricao())
        pasta = relatorios.publicar(relatorio, args.saida)
    print(f"Relatório: {pasta}")
    for arquivo in sorted(pasta.rglob("*")):
        if arquivo.is_file():
            print(f"  {arquivo.relative_to(pasta)}")


def acao_verificar(args) -> None:
    resultado = evidencia.verificar(Path(args.pasta))
    print(json.dumps(resultado, ensure_ascii=False, indent=2))
    if not resultado["ok"]:
        raise SystemExit(1)


def acao_listar(args) -> None:
    for item in evidencia.listar():
        print(f"{item['criado_em']}  n={item['n']:>9,}  {item['titulo']}  ({item['pasta']})")


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------
def _comum(parser: argparse.ArgumentParser, anos_obrigatorio: bool = False) -> None:
    parser.add_argument("--anos", type=int, nargs="+", required=anos_obrigatorio,
                        help="Anos (partições) da análise; padrão: todos.")
    parser.add_argument("--unidade", choices=camada.UNIDADES, default="ocorrencia")
    parser.add_argument("--filtro", action="append", default=[], metavar="CAMPO[:OP]:VALOR",
                        help="Ex.: uf:=:CE, idade:>=:18, tipo_veiculo:in:Moto|Caminhão")
    parser.add_argument("--saida", type=Path)
    parser.add_argument("--publicar", action="store_true")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="acao", required=True)

    imp = sub.add_parser("importar", help="converter CSV anual em Parquet")
    imp.add_argument("anos", type=int, nargs="+")
    imp.add_argument("--origem", type=Path, default=DADOS)
    imp.add_argument("--deposito", type=Path, default=config.DEPOSITO)

    cat = sub.add_parser("catalogo", help="dicionário, contagens e completude")
    cat.add_argument("--anos", type=int, nargs="+")

    for nome, ajuda in (("resumo", "medidas de tendência central e dispersão"),
                        ("classes", "distribuição de frequência por classes")):
        p = sub.add_parser(nome, help=ajuda)
        p.add_argument("campo")
        _comum(p)
        if nome == "classes":
            p.add_argument("--k", type=int)
            p.add_argument("--largura", type=float)

    freq = sub.add_parser("frequencia", help="distribuição de frequência simples")
    freq.add_argument("campo")
    _comum(freq)

    cruz = sub.add_parser("cruzamento", help="tabulação cruzada")
    cruz.add_argument("campo")
    cruz.add_argument("segundo")
    cruz.add_argument("--normalizacao", choices=["absoluta", "linha", "coluna", "total"],
                      default="absoluta")
    _comum(cruz)

    serie = sub.add_parser("serie", help="série temporal")
    serie.add_argument("--periodo", choices=["ano", "trimestre", "mes", "ano_mes"],
                       default="ano")
    _comum(serie)

    disp = sub.add_parser("dispersao", help="dispersão e correlação")
    disp.add_argument("campo")
    disp.add_argument("segundo")
    _comum(disp)

    cont = sub.add_parser("contagem", help="contagem de unidades")
    _comum(cont)

    anal = sub.add_parser("analisar", help="comando legado: ANO UNIDADE CAMPO")
    anal.add_argument("ano", type=int)
    anal.add_argument("unidade", choices=camada.UNIDADES)
    anal.add_argument("campo")
    anal.add_argument("--filtro", action="append", default=[])
    anal.add_argument("--estatistica", action="store_true")
    anal.add_argument("--classes", action="store_true")
    anal.add_argument("--saida", type=Path)
    anal.add_argument("--publicar", action="store_true")

    val = sub.add_parser("validar", help="validador estatístico da fonte")
    val.add_argument("--anos", type=int, nargs="+")

    ia = sub.add_parser("assistente", help="pergunta em português → plano + execução")
    ia.add_argument("pergunta")
    ia.add_argument("--anos", type=int, nargs="+")
    ia.add_argument("--publicar", action="store_true")
    ia.add_argument("--deepseek", action="store_true", help="Propõe um plano pela API para revisão")

    rep = sub.add_parser("relatorio", help="gerar relatório a partir de um JSON")
    rep.add_argument("--config", type=Path, required=True)
    rep.add_argument("--anos", type=int, nargs="+", default=[2025])
    rep.add_argument("--saida", type=Path)

    ver = sub.add_parser("verificar", help="reexecutar a evidência publicada")
    ver.add_argument("pasta")

    lst = sub.add_parser("listar", help="listar evidências publicadas")
    lst.set_defaults()

    args = parser.parse_args(argv)
    if args.acao == "importar":
        for ano in args.anos:
            importar(ano, args.origem, args.deposito)
    elif args.acao == "catalogo":
        acao_catalogo(args)
    elif args.acao in ("resumo", "classes", "frequencia", "cruzamento", "serie",
                       "dispersao", "contagem"):
        args.filtro = [_filtro(f) for f in args.filtro]
        acao_calcular(args)
    elif args.acao == "analisar":
        args.filtro = [_filtro(f) for f in args.filtro]
        if not getattr(args, "anos", None):
            args.anos = [args.ano]
        acao_analisar(args)
    elif args.acao == "validar":
        acao_validar(args)
    elif args.acao == "assistente":
        acao_assistente(args)
    elif args.acao == "relatorio":
        acao_relatorio(args)
    elif args.acao == "verificar":
        acao_verificar(args)
    elif args.acao == "listar":
        acao_listar(args)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit(130)
    except (ValueError, KeyError) as erro:
        mensagem = erro.args[0] if erro.args else erro
        raise SystemExit(f"erro: {mensagem}")
