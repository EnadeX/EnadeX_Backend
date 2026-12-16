"""Trocas de propósito no `tools/diff_golden.py` (D19 e D20): só o valor, e só nos campos e rotas previstos."""

from __future__ import annotations

import pytest

from enade_time.tools import diff_golden

ANUAL = "/api/analises/resumo-anual?co_regiao=1"
GRUPOS = "/api/dim/grupos"


def diferencas(golden, atual) -> list[str]:
    out: list[str] = []
    diff_golden.diff(golden, atual, "body", False, out)
    return out


@pytest.mark.parametrize("campo", diff_golden.MEDIAS_D20)
def test_troca_de_valor_das_medias_e_esperada_so_nos_resumos(campo):
    (dif,) = diferencas([{campo: 34.7057}], [{campo: 33.2068}])
    assert diff_golden.troca_esperada(ANUAL, dif)
    assert diff_golden.troca_esperada("/api/analises/resumo-uf?nu_ano=2017&co_regiao=2", dif)
    assert not diff_golden.troca_esperada("/api/analises/registros?page=1&page_size=5", dif)


def test_troca_do_nome_do_grupo_e_esperada_so_na_dimensao():
    (dif,) = diferencas([{"nome": "Ciência da Computação (código 2011+)"}], [{"nome": "Computação, bacharelado"}])
    assert diff_golden.troca_esperada(GRUPOS, dif)
    assert not diff_golden.troca_esperada("/api/dim/regioes", dif)
    assert not diff_golden.troca_esperada(ANUAL, dif)


@pytest.mark.parametrize("rota,golden,atual", [
    (ANUAL, {"total_registros": 1828}, {"total_registros": 60}),
    (ANUAL, {"media_min": 10.0}, {"media_min": 11.0}),
    (ANUAL, {"media_geral_ger": 34.7057}, {}),
    (ANUAL, {"media_geral_ger": 34.7057}, {"media_geral_ger": None}),
    (ANUAL, {"media_geral_ger": None}, {"media_geral_ger": 33.2068}),
    (GRUPOS, {"co_grupo": 40}, {"co_grupo": 4004}),
    (GRUPOS, {"nome": "Computação"}, {}),
])
def test_qualquer_outra_diferenca_continua_sendo_regressao(rota, golden, atual):
    (dif,) = diferencas([golden], [atual])
    assert not diff_golden.troca_esperada(rota, dif)
