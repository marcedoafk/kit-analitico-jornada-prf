"""Testes do kit: valores conferidos à mão, grão e denominadores.

Executar de `kit-analitico/`:

    .venv/bin/python -m unittest discover -s tests -v
"""
from __future__ import annotations

import math
import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from base_falsa import criar

_TEMPORARIO = tempfile.mkdtemp(prefix="kit_teste_")
_BASE = criar(Path(_TEMPORARIO) / "base.parquet")
os.environ["KIT_TRATADO"] = str(_BASE)
os.environ["KIT_DEPOSITO"] = str(Path(_TEMPORARIO) / "deposito")
os.environ["KIT_RESULTADOS"] = str(Path(_TEMPORARIO) / "resultados")

from kit import apresentacao, assistente, deepseek, evidencia, graficos, validacao  # noqa: E402
from kit import estatistica as est  # noqa: E402
from kit.dados import Filtro, Sessao  # noqa: E402


class TestGrao(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sessao = Sessao(anos=[2025])

    @classmethod
    def tearDownClass(cls):
        cls.sessao.fechar()

    def test_contagens_por_unidade(self):
        s = self.sessao
        self.assertEqual(s.contar("ocorrencia"), 2)
        self.assertEqual(s.contar("pessoa"), 9)
        self.assertEqual(s.contar("veiculo"), 4)
        self.assertEqual(s.contar("causa"), 3)

    def test_linhas_da_base_e_pessoas_distintas(self):
        s = self.sessao
        self.assertEqual(s.um("SELECT count(*) FROM linhas"), 10)
        self.assertEqual(
            s.um("SELECT count(DISTINCT pesid_num) FROM linhas WHERE mortos = 1"), 3)
        # Somar o indicador nas linhas infla: 4 em vez de 3.
        self.assertEqual(s.um("SELECT sum(mortos) FROM linhas"), 4)
        self.assertEqual(s.um("SELECT sum(mortos_n) FROM ocorrencias"), 3)

    def test_vitimas_por_ocorrencia(self):
        s = self.sessao
        linhas = dict(s.executar(
            "SELECT id_num, mortos_n FROM ocorrencias ORDER BY 1")[1])
        self.assertEqual(linhas, {101: 1, 102: 2})

    def test_tem_moto_e_universo_da_ocorrencia(self):
        s = self.sessao
        self.assertEqual(s.um("SELECT tem_moto FROM ocorrencias WHERE id_num = 101"), 1)
        self.assertEqual(s.um("SELECT tem_moto FROM ocorrencias WHERE id_num = 102"), 0)


class TestEstatistica(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sessao = Sessao(anos=[2025])

    @classmethod
    def tearDownClass(cls):
        cls.sessao.fechar()

    def test_resumo_idade(self):
        r = est.resumo(self.sessao, "idade", "pessoa")
        m = r.dados["medidas"]
        self.assertEqual(r.n, 9)
        self.assertEqual(m["validos"], 8)
        self.assertEqual(m["ausentes"], 1)
        self.assertEqual(m["minimo"], 10)
        self.assertEqual(m["maximo"], 80)
        self.assertAlmostEqual(m["media"], 45.0, places=9)
        self.assertAlmostEqual(m["mediana"], 45.0, places=9)
        self.assertAlmostEqual(m["q1"], 27.5, places=9)
        self.assertAlmostEqual(m["q3"], 62.5, places=9)
        self.assertAlmostEqual(m["iqr"], 35.0, places=9)
        self.assertAlmostEqual(m["var_pop"], 525.0, places=9)
        self.assertAlmostEqual(m["sd_pop"], math.sqrt(525), places=9)
        self.assertAlmostEqual(m["cv"], 100 * math.sqrt(525) / 45, places=9)
        self.assertAlmostEqual(m["assimetria_pop"], 0.0, places=9)
        self.assertEqual(m["outliers"], 0)

    def test_classes_somam_valores_validos(self):
        r = est.classes(self.sessao, "idade", "pessoa")
        self.assertEqual(r.dados["soma_classes"], 8)
        self.assertEqual(sum(linha[4] for linha in r.linhas), 8)
        self.assertEqual(r.dados["k"], 5)
        self.assertEqual(r.linhas[-1][2], 80)
        # última classe fechada à direita
        self.assertTrue(r.linhas[-1][0].endswith("]"))

    def test_frequencia_com_ausente(self):
        r = est.frequencia(self.sessao, "sexo", "pessoa")
        valores = {linha[0]: linha[1] for linha in r.linhas}
        self.assertEqual(valores["Masculino"], 5)
        self.assertEqual(valores["Feminino"], 3)
        self.assertEqual(valores["(ausente)"], 1)
        self.assertEqual(valores["Total"], 9)
        self.assertEqual(r.n, 9)

    def test_cruzamento_denominadores(self):
        r = est.cruzamento(self.sessao, "sexo", "estado_fisico", "pessoa")
        d = r.dados
        self.assertEqual(d["n"], 9)
        self.assertEqual(sum(d["total_linha"].values()), 9)
        self.assertEqual(sum(d["total_coluna"].values()), 9)
        self.assertEqual(d["total_linha"]["Masculino"], 5)
        self.assertEqual(d["total_linha"]["Feminino"], 3)
        self.assertEqual(d["matriz"][d["rotulos_linha"].index("Feminino")]
                         [d["rotulos_coluna"].index("Lesões Leves")], 2)

    def test_filtro_entre_unidades_nao_infla(self):
        # UF de ocorrências que contêm ao menos uma mulher.
        r = est.frequencia(self.sessao, "uf", "ocorrencia",
                           [Filtro("sexo", "=", "Feminino")])
        self.assertEqual(r.n, 2)
        self.assertEqual({linha[0]: linha[1] for linha in r.linhas[:-1]},
                         {"CE": 1, "SP": 1})
        # Pessoas em ocorrências de SP (o filtro é do acidente, não da pessoa).
        r2 = est.frequencia(self.sessao, "sexo", "pessoa", [Filtro("uf", "=", "SP")])
        self.assertEqual(r2.n, 5)

    def test_contagem(self):
        self.assertEqual(est.contagem(self.sessao, "ocorrencia").n, 2)
        self.assertEqual(est.contagem(
            self.sessao, "ocorrencia", [Filtro("mortos_n", ">=", 1)]).n, 2)

    def test_serie_por_mes(self):
        r = est.serie(self.sessao, "mes", "ocorrencia")
        self.assertEqual(r.linhas, [("3", 2)])


class TestAssistente(unittest.TestCase):
    ANOS = [2025]

    def test_idade_media_por_uf(self):
        plano = assistente.planejar(
            "Qual a idade média dos envolvidos no Ceará em 2025?", self.ANOS)
        self.assertEqual(plano.intencao, "resumo")
        self.assertEqual(plano.unidade, "pessoa")
        self.assertEqual(plano.campo, "idade")
        self.assertIn(("uf", "=", "CE"),
                      [(f.campo, f.operador, f.valor) for f in plano.filtros])
        self.assertEqual(plano.anos, [2025])

    def test_causas_mais_frequentes(self):
        plano = assistente.planejar("Quais as causas mais frequentes em 2025?", self.ANOS)
        self.assertEqual(plano.intencao, "frequencia")
        self.assertEqual(plano.unidade, "causa")
        self.assertEqual(plano.campo, "causa_harmonizada")

    def test_cruzamento_com_duas_variaveis(self):
        plano = assistente.planejar("Qual a relação entre sexo e estado físico?", self.ANOS)
        self.assertEqual(plano.intencao, "cruzamento")
        self.assertEqual(plano.campo, "sexo")
        self.assertEqual(plano.campo_secundario, "estado_fisico")
        self.assertFalse(plano.ambiguidades)

    def test_contagem_de_acidentes_fatais(self):
        plano = assistente.planejar("Quantos acidentes fatais no Paraná em 2025?", self.ANOS)
        self.assertEqual(plano.intencao, "contagem")
        self.assertEqual(plano.unidade, "ocorrencia")
        filtros = [(f.campo, f.operador, f.valor) for f in plano.filtros]
        self.assertIn(("uf", "=", "PR"), filtros)
        self.assertIn(("mortos_n", ">=", 1), filtros)

    def test_ano_fora_da_base_vira_ambiguidade(self):
        plano = assistente.planejar("Distribuição da idade por classes em 2024", self.ANOS)
        self.assertEqual(plano.campo, "idade")
        self.assertTrue(any("2024" in a for a in plano.ambiguidades))
        self.assertEqual(plano.anos, [2024])
        with Sessao(self.ANOS) as sessao, self.assertRaisesRegex(ValueError, "O plano pede"):
            assistente.executar(sessao, plano)

    def test_moto_usa_universo_da_ocorrencia(self):
        plano = assistente.planejar(
            "Quantas pessoas morreram em acidentes com motocicleta em 2025?", self.ANOS)
        self.assertEqual(plano.unidade, "pessoa")
        filtros = [(f.campo, f.operador, f.valor) for f in plano.filtros]
        self.assertIn(("tem_moto", "=", 1), filtros)
        self.assertIn(("mortos", "=", 1), filtros)


class TestDeepSeek(unittest.TestCase):
    def test_plano_da_api_usa_o_motor_e_registra_origem(self):
        resposta = {"intencao": "resumo", "unidade": "pessoa", "campo": "idade",
                    "campo_secundario": None, "anos": [2025],
                    "filtros": [{"campo": "uf", "operador": "=", "valor": "CE"}]}
        with patch("kit.deepseek._json", return_value=resposta) as api:
            plano = deepseek.planejar("Qual a média de idade no Ceará em 2025?", [2025], [2025])
        self.assertNotIn("registros", api.call_args.args[1])
        self.assertEqual(plano.sql, "")
        with Sessao([2025]) as sessao:
            resultado = assistente.executar(sessao, plano)
        self.assertEqual(resultado.parametros, ["CE"])
        self.assertEqual(resultado.dados["plano_analise"]["origem"], deepseek.modelo())

    def test_plano_nao_aceita_sql_campo_invalido_ou_ano_trocado(self):
        base = {"intencao": "resumo", "unidade": "pessoa", "campo": "idade",
                "campo_secundario": None, "anos": [2025], "filtros": []}
        for mudanca in ({"sql": "SELECT 1"}, {"campo": "sexo"}, {"anos": [2024]}):
            with self.subTest(mudanca=mudanca), patch("kit.deepseek._json", return_value=base | mudanca):
                with self.assertRaises(deepseek.ErroDeepSeek):
                    deepseek.planejar("Qual a média de idade em 2025?", [2024, 2025], [2025])

    def test_esclarecimento_nao_e_plano_executavel(self):
        with patch("kit.deepseek._json", return_value={"esclarecimento": "Qual população?"}):
            self.assertEqual(deepseek.planejar("Qual é a média?", [2025], [2025]), "Qual população?")


class TestEvidencia(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sessao = Sessao(anos=[2025])

    @classmethod
    def tearDownClass(cls):
        cls.sessao.fechar()

    def test_publicar_e_reproduzir(self):
        resultado = est.resumo(self.sessao, "idade", "pessoa")
        pasta = evidencia.publicar(resultado, self.sessao, grafico=False,
                                   nome="teste-resumo")
        self.assertTrue((pasta / "resultado.csv").exists())
        self.assertTrue((pasta / "consulta.csv").exists())
        verificacao = evidencia.verificar(pasta)
        self.assertTrue(verificacao["ok"], verificacao)
        self.assertIn("modas", verificacao["consultas_verificadas"])
        self.assertTrue((pasta / "modas.csv").exists())
        (pasta / "modas.csv").write_text("x,fi\n100,100", encoding="utf-8")
        self.assertFalse(evidencia.verificar(pasta)["ok"])

    def test_verificacao_detecta_adulteracao(self):
        resultado = est.classes(self.sessao, "idade", "pessoa")
        pasta = evidencia.publicar(resultado, self.sessao, grafico=False, nome="teste-classes")
        with (pasta / "consulta.csv").open("a", encoding="utf-8") as saida:
            saida.write("9,999\n")
        self.assertFalse(evidencia.verificar(pasta)["ok"])


class TestRegressoesAnaliticas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sessao = Sessao([2025])

    @classmethod
    def tearDownClass(cls):
        cls.sessao.fechar()

    def test_horario_em_minutos_e_series_em_outros_graos(self):
        resumo = est.resumo(self.sessao, "horario", "ocorrencia")
        self.assertEqual(resumo.dados["medidas"]["media"], 510.0)
        self.assertIsNone(resumo.dados["medidas"]["cv"])
        for unidade in ("pessoa", "veiculo", "causa"):
            with self.subTest(unidade=unidade):
                serie = est.serie(self.sessao, "mes", unidade)
                self.assertEqual(serie.linhas, [("3", self.sessao.contar(unidade))])

    def test_dispersao_conta_apenas_pares_validos(self):
        resultado = est.dispersao(self.sessao, "idade", "km", amostra=2)
        self.assertEqual(resultado.n, 8)
        self.assertEqual(len(resultado.linhas), 2)
        self.assertEqual(set(resultado.consultas_auxiliares), {"pearson", "spearman"})

    def test_graficos_respeitam_escolha_e_normalizacao(self):
        uf = est.frequencia(self.sessao, "uf")
        self.assertEqual(graficos.figura_para(uf, "mapa").data[0].type, "choropleth")
        self.assertEqual(graficos.figura_para(uf, "barras").data[0].type, "bar")
        cruzamento = est.cruzamento(self.sessao, "sexo", "estado_fisico", normalizacao="coluna")
        figura = graficos.figura_para(cruzamento, "mapa_calor")
        self.assertEqual([tuple(linha) for linha in figura.data[0].z],
                         [linha[1:-1] for linha in cruzamento.linhas[:-1]])
        sexo = est.frequencia(self.sessao, "sexo", "pessoa")
        setores = graficos.figura_para(sexo, "setores").data[0]
        self.assertEqual(sum(setores.values), sexo.n)

    def test_agrupamento_ordena_pela_metrica_apos_as_dimensoes(self):
        resultado = est.agrupar(self.sessao, ["uf", "br"], "pessoa")
        self.assertEqual(resultado.linhas, [("SP", "116", 5), ("CE", "116", 4)])
        self.assertEqual(self.sessao.distintos("municipio", "ocorrencia", busca="Fortaléza"),
                         ["Fortaleza"])

    def test_cobertura_usa_datas_distintas(self):
        achado = next(a for a in validacao.validar_fonte(self.sessao)
                      if a.codigo == "COBERTURA-TEMPORAL")
        self.assertEqual(achado.detalhe["por_ano"][0]["dias"], 2)

    def test_arredondamento_final_abnt(self):
        casos = {1.225: "1.22", 1.235: "1.24", -1.225: "-1.22", 1.2251: "1.23"}
        for valor, esperado in casos.items():
            with self.subTest(valor=valor):
                self.assertEqual(str(apresentacao.arredondar(valor, 2)), esperado)

    def test_classes_parametrizadas_e_histograma_de_larguras_distintas(self):
        fixas = est.classes(self.sessao, "idade", "pessoa", k=7)
        self.assertEqual(len(fixas.linhas), 7)
        resultado = est.classes(self.sessao, "idade", "pessoa", largura=15)
        barras = graficos.figura_para(resultado).data[0]
        self.assertAlmostEqual(sum(altura * base for altura, base in zip(barras.y, barras.width)), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
