"""
Testes das correções pedidas pela banca (2026-12). Rodam offline.

A  turnos: dicionário INEP ENADE 2021 (CO_TURNO_GRADUACAO) 1=Matutino, 2=Vespertino, 3=Integral, 4=Noturno
E  hash da base independente da formatação do pandas/numpy (algoritmo "2")
F  registro do commit do código
"""
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from config.variable_map import VALUE_LABELS  # noqa: E402
from modules import loader  # noqa: E402
from modules.reprodutibilidade import hash_dataframe, texto_para_hash, versoes  # noqa: E402


class TestTurnoDicionarioInep(unittest.TestCase):
    def test_dummies_seguem_o_dicionario_do_inep(self):
        df = pd.DataFrame({"CO_TURNO": [1, 2, 3, 4]})
        out = loader._enrich(df.copy())
        self.assertEqual(out["CO_TURNO_V"].tolist(), [0, 1, 0, 0])
        self.assertEqual(out["CO_TURNO_I"].tolist(), [0, 0, 1, 0])  # 3 = Integral
        self.assertEqual(out["CO_TURNO_N"].tolist(), [0, 0, 0, 1])  # 4 = Noturno

    def test_rotulos_do_variable_map(self):
        self.assertEqual(VALUE_LABELS["CO_TURNO"],
                         {1: "Matutino", 2: "Vespertino", 3: "Integral", 4: "Noturno"})


class TestHashAlgoritmo2(unittest.TestCase):
    DF = pd.DataFrame({"CO_CURSO": [3, 1, 2], "NT_GER": [50.5, -0.0, 33.333333333333336],
                       "QT_ALUNOS": [10, 20, 30]})
    COLS = ["NT_GER", "QT_ALUNOS"]

    def test_texto_canonico(self):
        self.assertEqual(texto_para_hash(self.DF, self.COLS),
                         "CO_CURSO,NT_GER,QT_ALUNOS\n1,0.0000000000,20\n2,33.3333333333,30\n3,50.5000000000,10\n")

    def test_valor_literal(self):
        # Se uma versão do pandas/numpy mudar este valor, o hash deixou de identificar a base.
        self.assertEqual(hash_dataframe(self.DF, self.COLS),
                         "09110b0233011072fbb0c6267c110b6ad5bcd7200c329e720faadbbf24faf3f8")

    def test_zero_negativo_e_ordem_das_linhas(self):
        d = self.DF.sample(frac=1.0, random_state=3)
        d.loc[d["CO_CURSO"] == 1, "NT_GER"] = np.float64(-1e-15)
        self.assertEqual(hash_dataframe(d, self.COLS), hash_dataframe(self.DF, self.COLS))


class TestCommit(unittest.TestCase):
    def test_commit_presente_e_nao_vazio(self):
        v = versoes()
        self.assertIn("commit", v)
        self.assertTrue(v["commit"])

    def test_variavel_de_ambiente_tem_prioridade(self):
        from unittest import mock
        with mock.patch.dict("os.environ", {"GIT_COMMIT": "abcdef0123456789"}):
            self.assertEqual(versoes()["commit"], "abcdef012345")


class TestInferenciaRobusta(unittest.TestCase):
    """B: o p, o IC e a marcação de significância são sempre os do HC3, na API, no texto e no PDF."""

    @classmethod
    def setUpClass(cls):
        from test_golden import GOLDEN, _cache_offline, _cliente
        cls.GOLDEN, cls.cliente = GOLDEN, _cliente()

    def _post(self, nome):
        from test_golden import _cache_offline as _cache_offline_
        from unittest import mock
        with mock.patch.dict(loader._supabase_cache, _cache_offline_(), clear=True):
            return self.cliente.post("/api/e-xplainenade/hipotese", json=self.GOLDEN[nome]["pedido"]).json()

    def test_12_cenarios_p_e_ic_robustos_consistentes(self):
        from modules.interpretation import p_fmt
        for nome in self.GOLDEN:
            with self.subTest(cenario=nome):
                j = self._post(nome)
                tab = pd.DataFrame(j["coef_table"])
                for col in ("ic_inf_95_robusto", "ic_sup_95_robusto", "p_valor_robusto"):
                    self.assertIn(col, tab.columns)
                self.assertTrue(((tab["ic_inf_95_robusto"] < tab["coeficiente"])
                                 & (tab["coeficiente"] < tab["ic_sup_95_robusto"])).all())
                # o IC robusto é consistente com o p robusto (HC3 usa a mesma distribuição t)
                sig_ic = (tab["ic_inf_95_robusto"] > 0) | (tab["ic_sup_95_robusto"] < 0)
                self.assertTrue((sig_ic == (tab["p_valor_robusto"] < 0.05)).all())
                # o texto automático cita só p robusto e a lista de significativos é a do p robusto
                texto = j["interpretacao_modelo"]
                for _, r in tab[tab["variavel"] != "Intercept"].iterrows():
                    if ":" in r["variavel"]:
                        continue
                    if r["p_valor_robusto"] < 0.05:
                        self.assertIn(f"p {p_fmt(r['p_valor_robusto'])}", texto)
                self.assertIn("HC3", texto)

    def test_pdf_usa_o_mesmo_p_da_tela(self):
        from modules.report import generate_report  # noqa: F401  (a tabela do PDF lê as mesmas colunas)
        import inspect
        import modules.report as rep
        fonte = inspect.getsource(rep.generate_report)
        self.assertIn('row["p_valor_robusto"] if robusto', fonte)
        self.assertIn('row["ic_inf_95_robusto"] if robusto', fonte)

    def test_interpretacao_usa_p_robusto_quando_difere_do_classico(self):
        from modules.interpretation import interpretar_modelo
        tab = pd.DataFrame([{"variavel": "QE_RENDA", "coeficiente": 2.0, "p_valor": 0.01, "p_valor_robusto": 0.20}])
        txt = interpretar_modelo(tab, {"r2": .3, "r2_adj": .3, "n_obs": 100, "f_pvalue": 0.0}, "Nota Geral")
        self.assertNotIn("estatisticamente distinguível de zero (β", txt)
        self.assertIn("Sem evidência", txt)


class TestTextoPorTipoDeVariavel(unittest.TestCase):
    """C: frase conforme o tipo da variável."""

    def _txt(self, var, coef=3.0):
        from modules.interpretation import interpretar_modelo
        tab = pd.DataFrame([{"variavel": var, "coeficiente": coef, "p_valor": 0.001, "p_valor_robusto": 0.001}])
        return interpretar_modelo(tab, {"r2": .3, "r2_adj": .3, "n_obs": 100, "f_pvalue": 0.0}, "Nota Geral")

    def test_ordinal(self):
        self.assertIn("Um nível a mais na média do curso", self._txt("QE_RENDA"))

    def test_proporcao_sem_nivel_adicional(self):
        for v in ("QE_ACAO_AFIRM_BIN", "QE_TIPO_EM_BIN", "TP_SEXO", "QE_FAM_SUPERIOR",
                  "CO_TURNO_V", "CO_TURNO_N", "CO_TURNO_I"):
            t = self._txt(v)
            self.assertNotIn("nível adicional", t, v)
            self.assertNotIn("nível a mais", t, v)
            self.assertIn("100%", t)
            self.assertIn("0.30 ponto para cada 10 pontos percentuais", t)  # 3,00 pontos → 0,30 por 10 p.p.

    def test_binaria_de_curso(self):
        for v in ("CURSO_SI", "TP_CATEGAD_BIN"):
            self.assertNotIn("nível adicional", self._txt(v))
        self.assertIn("os dados não permitem separar", self._txt("CURSO_SI"))


class TestMagnitude(unittest.TestCase):
    """D: robustez só se sinal, significância e magnitude concordam."""

    @staticmethod
    def _tabela(wls, ols):
        from modules.modeling import LIMIAR_MAGNITUDE
        maior = max(abs(wls), abs(ols))
        d = abs(wls - ols) / maior
        return pd.DataFrame([{
            "variavel": "QE_HORAS_ESTUDO", "coef_wls": wls, "coef_ols": ols,
            "p_wls": .001, "p_wls_robust": .001, "p_ols": .001, "p_ols_robust": .001,
            "sinal_diverge": False, "signif_diverge": False,
            "dif_rel": d, "magnitude_diverge": d > LIMIAR_MAGNITUDE,
        }])

    def test_magnitude_49_por_cento_maior_nao_e_robusto(self):
        from modules.interpretation import interpretar_sensibilidade
        t = self._tabela(8.90, 5.99)  # cenário 01: WLS 49% maior que o OLS
        self.assertTrue(bool(t.loc[0, "magnitude_diverge"]))
        txt = interpretar_sensibilidade(t)
        self.assertNotIn("robustos à ponderação", txt)
        self.assertIn("Sinal e significância se mantêm", txt)
        self.assertIn("lado a lado", txt)
        self.assertNotIn("faixa", txt)

    def test_magnitude_proxima_e_robusto(self):
        from modules.interpretation import interpretar_sensibilidade
        self.assertIn("robustos à ponderação", interpretar_sensibilidade(self._tabela(5.0, 4.8)))

    def test_get_comparison_table_traz_as_colunas(self):
        from test_golden import GOLDEN, _cache_offline, _cliente
        from unittest import mock
        with mock.patch.dict(loader._supabase_cache, _cache_offline(), clear=True):
            j = _cliente().post("/api/e-xplainenade/hipotese", json=GOLDEN["01_principal"]["pedido"]).json()
        tab = pd.DataFrame(j["comparison_table"])
        self.assertIn("magnitude_diverge", tab.columns)
        h = tab[tab["variavel"] == "QE_HORAS_ESTUDO"].iloc[0]
        self.assertAlmostEqual(h["dif_rel"], abs(h["coef_wls"] - h["coef_ols"]) / max(abs(h["coef_wls"]), abs(h["coef_ols"])))
        if h["magnitude_diverge"] and not (h["sinal_diverge"] or h["signif_diverge"]):
            self.assertNotIn("robustos à ponderação", j["interpretacao_sensibilidade"])


class TestRegraMagnitudeComSignificancia(unittest.TestCase):
    """D (2ª versão): magnitude só é sinalizada se dif_rel > 0,25 E p HC3 < 0,05 em WLS ou OLS."""

    @staticmethod
    def _variantes(coef_wls, coef_ols, p_wls_rob, p_ols_rob):
        from types import SimpleNamespace as NS
        idx = ["Intercept", "X"]

        def res(c, p):
            return NS(params=pd.Series([0.0, c], index=idx), bse=pd.Series([1.0, 1.0], index=idx),
                      pvalues=pd.Series([1.0, p], index=idx))
        # p clássico propositalmente "significativo" (0,001) para provar que não é usado
        return {"wls": res(coef_wls, 0.001), "wls_robust": res(coef_wls, p_wls_rob),
                "ols": res(coef_ols, 0.001), "ols_robust": res(coef_ols, p_ols_rob)}

    def _linha(self, *args):
        from modules.modeling import get_comparison_table
        t = get_comparison_table(self._variantes(*args))
        return t[t["variavel"] == "X"].iloc[0]

    def test_perto_de_zero_e_nao_significativo_nao_sinaliza(self):
        r = self._linha(-0.001, -0.34, 0.90, 0.40)  # dif_rel ≈ 99,7%, nenhum p HC3 < 0,05
        self.assertGreater(r["dif_rel"], 0.99)       # a coluna continua calculada
        self.assertFalse(r["magnitude_diverge"])

    def test_significativo_com_dif_rel_acima_do_limiar_sinaliza(self):
        r = self._linha(8.90, 5.99, 0.001, 0.001)
        self.assertTrue(r["magnitude_diverge"])
        # basta um dos dois ajustes ser significativo (HC3)
        self.assertTrue(self._linha(8.90, 5.99, 0.001, 0.40)["magnitude_diverge"])
        self.assertTrue(self._linha(8.90, 5.99, 0.40, 0.001)["magnitude_diverge"])

    def test_fronteira_dif_rel_exatamente_025_nao_sinaliza(self):
        r = self._linha(4.0, 3.0, 0.001, 0.001)
        self.assertEqual(r["dif_rel"], 0.25)
        self.assertFalse(r["magnitude_diverge"])

    def test_fronteira_p_hc3_exatamente_005_nao_e_significativo(self):
        self.assertFalse(self._linha(8.90, 5.99, 0.05, 0.05)["magnitude_diverge"])
        self.assertTrue(self._linha(8.90, 5.99, 0.0499999, 0.05)["magnitude_diverge"])

    def test_texto_fala_em_triagem_e_so_significativos(self):
        from modules.interpretation import interpretar_sensibilidade
        from modules.modeling import get_comparison_table
        txt = interpretar_sensibilidade(get_comparison_table(self._variantes(8.90, 5.99, 0.001, 0.001)))
        self.assertIn("regra de triagem", txt)
        self.assertIn("significativos", txt)
        ok = interpretar_sensibilidade(get_comparison_table(self._variantes(-0.001, -0.34, 0.9, 0.4)))
        self.assertIn("robustos à ponderação", ok)

    def test_api_expoe_o_limiar(self):
        from test_golden import GOLDEN, _cache_offline, _cliente
        from unittest import mock
        with mock.patch.dict(loader._supabase_cache, _cache_offline(), clear=True):
            j = _cliente().post("/api/e-xplainenade/hipotese", json=GOLDEN["11_completo_com_curso"]["pedido"]).json()
        self.assertEqual(j["limiar_magnitude"], 0.25)
        tab = pd.DataFrame(j["comparison_table"])
        self.assertTrue(tab["dif_rel"].notna().all())
        # nenhum termo sinalizado sem p HC3 < 0,05 em algum ajuste
        sinal = tab[tab["magnitude_diverge"]]
        self.assertTrue(((sinal[["p_wls_robust", "p_ols_robust"]] < 0.05).any(axis=1)).all())
        self.assertLess(int(tab["magnitude_diverge"].sum()), int((tab["dif_rel"] > 0.25).sum()))


if __name__ == "__main__":
    unittest.main()
