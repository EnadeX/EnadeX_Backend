"""
Resumos por edição, região, UF e IES com o **curso-ano** como unidade (DESIGN_LOG D20).

Cada linha da fato é uma inscrição e repete a média do curso. Uma média sobre as linhas pesa cada curso
pelo número de inscritos: em 2011, o Nordeste aparecia no painel com 34,71, e a média entre os cursos-ano,
a unidade de análise do trabalho, é 33,21. Aqui se confere que os resumos usam a mesma unidade da rota
`descritiva` e do artigo.

1. sem banco: a SQL reduz a fato a curso-ano antes de qualquer média;
2. **dados sintéticos**: peso das inscrições, nota nula, curso em mais de uma edição, ordem do ranking;
3. **aceitação**: valores da Tabela 3 do artigo, igualdade com a `descritiva` e cálculo em Python sobre a
   base publicada e sobre as linhas da fato.

As camadas 2 e 3 são puladas (não falham) sem o Postgres local, como o resto da suíte.
"""

from __future__ import annotations

import csv
import re
import statistics
from collections import defaultdict
from pathlib import Path

import pytest

from enade_time.api.dependencies import FiltrosAnalise
from enade_time.api.repositories import analises_repo

PREFIXO = "/api"
CSV_CURSO_ANO = Path(__file__).parent / "dados" / "curso_ano_api_2026-11-25.csv"
TOL_BASE_PUBLICADA = 2e-4  # ver test_descritiva.py: uma NT_CE difere em 1e-4 por empate de arredondamento
MEIO_CENTESIMO = 0.005 + 1e-9

RESUMOS = {
    "resumo_anual": analises_repo.resumo_anual,
    "resumo_regiao": analises_repo.resumo_regiao,
    "resumo_uf": analises_repo.resumo_uf,
    "resumo_ies": analises_repo.resumo_ies,
}

# Campo do resumo -> nota da `descritiva`
MEDIA_POR_NOTA = {"media_geral_ger": "nt_ger", "media_geral": "nt_fg", "media_geral_ce": "nt_ce"}

# Artigo, Tabela 3: nota geral média por edição e região, com o n de cursos-ano com nota válida.
TABELA_3_REGIAO = {
    (2005, 1): (32.19, 32), (2005, 2): (33.49, 78),
    (2008, 1): (30.12, 46), (2008, 2): (32.00, 119),
    (2011, 1): (30.49, 21), (2011, 2): (33.21, 58),
    (2014, 1): (40.75, 15), (2014, 2): (44.43, 51),
    (2017, 1): (37.42, 18), (2017, 2): (42.16, 54),
    (2021, 1): (31.98, 14), (2021, 2): (37.15, 62),
}


def base_publicada() -> list[dict]:
    """Uma linha por curso-ano, extraída da API em 25/11/2026. Não passa pela SQL testada aqui."""
    def num(texto: str) -> float | None:
        return float(texto) if texto != "" else None

    with CSV_CURSO_ANO.open(encoding="utf-8", newline="") as arq:
        return [
            {"ano": int(r["ano"]), "curso": int(r["curso"]), "inscricoes": int(r["inscricoes"]),
             "regiao": int(r["regiao"]), "uf": int(r["uf"]), "categad": int(r["categad"]),
             "nt_ger": num(r["ger"]), "nt_fg": num(r["fg"]), "nt_ce": num(r["ce"])}
            for r in csv.DictReader(arq)
        ]


def conferir_com_cursos_ano(item: dict, linhas: list[dict], contexto: object, tol: float) -> None:
    """Contagens e médias de um item do resumo contra as linhas (uma por curso-ano) do mesmo recorte."""
    assert item["total_registros"] == sum(l["inscricoes"] for l in linhas), contexto
    assert item["total_cursos"] == len({l["curso"] for l in linhas}), contexto
    assert item["cursos_ano_com_nota"] == sum(l["nt_ger"] is not None for l in linhas), contexto
    for campo, nota in MEDIA_POR_NOTA.items():
        valores = [l[nota] for l in linhas if l[nota] is not None]
        if valores:
            assert item[campo] == pytest.approx(statistics.fmean(valores), abs=tol), (contexto, campo)
        else:
            assert item[campo] is None, (contexto, campo)


# ---------------------------------------------------------------------------
# 1) Sem banco: a fato é reduzida a curso-ano antes de qualquer média
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("nome", sorted(RESUMOS))
def test_sql_so_agrega_medias_depois_de_reduzir_a_curso_ano(nome):
    executados: list[tuple[str, dict]] = []

    class CursorFalso:
        def execute(self, sql, params):
            executados.append((sql, params))

        def fetchall(self):
            return []

    assert RESUMOS[nome](CursorFalso(), FiltrosAnalise(nu_ano=2011, co_regiao=2)) == []
    ((sql, params),) = executados
    assert "WITH curso_ano AS" in sql
    assert re.search(r"GROUP BY f\.nu_ano, f\.co_curso\b", sql)
    assert "AND f.nu_ano = %(nu_ano)s AND f.co_regiao_curso = %(co_regiao)s" in sql
    assert sql.count("tbl_enade_time_fato") == 1  # uma leitura da fato por consulta
    # média e desvio-padrão nunca saem direto das colunas da fato, que repetem a nota por inscrição
    assert not re.search(r"(AVG|STDDEV(_SAMP)?)\(\s*(f\.)?media_nt_", sql)
    assert params["nu_ano"] == 2011 and params["co_regiao"] == 2


# ---------------------------------------------------------------------------
# 2) Dados sintéticos (tabela temporária que sombreia a fato nesta transação)
# ---------------------------------------------------------------------------

@pytest.fixture()
def fato(cur):
    cur.execute("CREATE TEMP TABLE tbl_enade_time_fato (LIKE tbl_enade_time_fato INCLUDING DEFAULTS)")

    def inserir(ano, curso, nota, inscricoes=1, ies=1, regiao=2, uf=29, categad=1, orgacad=10028):
        """`nota`: um valor para as três notas, ou a tupla (ger, fg, ce)."""
        ger, fg, ce = nota if isinstance(nota, tuple) else (nota, nota, nota)
        for _ in range(inscricoes):
            cur.execute(
                """INSERT INTO tbl_enade_time_fato
                   (nu_ano, co_curso, co_ies, co_categad, co_orgacad, co_grupo, co_modalidade,
                    co_uf_curso, co_regiao_curso, media_nt_ger, media_nt_fg, media_nt_ce)
                   VALUES (%s, %s, %s, %s, %s, 40, 1, %s, %s, %s, %s, %s)""",
                (ano, curso, ies, categad, orgacad, uf, regiao, ger, fg, ce),
            )

    return inserir


@pytest.mark.parametrize("nome", sorted(RESUMOS))
def test_cada_curso_ano_conta_uma_vez_seja_qual_for_o_numero_de_inscricoes(cur, fato, nome):
    # Por inscrição, a NT_GER média seria (50 * 10 + 20) / 51 = 10,2; entre os dois cursos-ano, é 15.
    fato(2005, 1, (10, 30, 50), inscricoes=50)
    fato(2005, 2, (20, 50, 90))
    (item,) = RESUMOS[nome](cur, FiltrosAnalise())
    assert (item["total_registros"], item["total_cursos"], item["cursos_ano_com_nota"]) == (51, 2, 2)
    assert item["media_geral_ger"] == pytest.approx(15)
    assert item["media_geral"] == pytest.approx(40)
    assert item["media_geral_ce"] == pytest.approx(70)
    if nome != "resumo_ies":
        assert item["desvio_padrao"] == pytest.approx(statistics.stdev([30, 50]))
        assert (item["media_min"], item["media_max"]) == (30, 50)
    if nome in ("resumo_regiao", "resumo_uf"):
        assert item["desvio_padrao_fg_curso_ano"] == pytest.approx(item["desvio_padrao"])


@pytest.mark.parametrize("nome", sorted(RESUMOS))
def test_curso_sem_nota_conta_como_curso_mas_nao_entra_no_n_da_media(cur, fato, nome):
    fato(2021, 1, 30, inscricoes=4)
    fato(2021, 2, None, inscricoes=9)
    (item,) = RESUMOS[nome](cur, FiltrosAnalise())
    assert (item["total_registros"], item["total_cursos"], item["cursos_ano_com_nota"]) == (13, 2, 1)
    assert item["media_geral_ger"] == pytest.approx(30)


@pytest.mark.parametrize("nome", ["resumo_regiao", "resumo_uf", "resumo_ies"])
def test_curso_em_duas_edicoes_e_um_curso_e_dois_cursos_ano(cur, fato, nome):
    fato(2017, 7, 40, inscricoes=3)
    fato(2021, 7, 50, inscricoes=1)
    (item,) = RESUMOS[nome](cur, FiltrosAnalise())
    assert (item["total_cursos"], item["cursos_ano_com_nota"]) == (1, 2)
    assert item["media_geral_ger"] == pytest.approx(45)


def test_ranking_de_ies_segue_a_media_entre_cursos_ano_e_desempata_sempre_igual(cur, fato):
    # Por inscrição, a IES 10 (um curso grande com nota alta) ficaria à frente da IES 20.
    fato(2021, 1, 60, inscricoes=90, ies=10)
    fato(2021, 2, 20, inscricoes=10, ies=10)   # por inscrição 56,0; entre cursos-ano 40
    fato(2021, 3, 50, inscricoes=5, ies=20)    # 50 nos dois casos
    fato(2021, 4, 45, inscricoes=2, ies=32)    # mesma média e mesmas inscrições que a IES 31:
    fato(2021, 5, 45, inscricoes=2, ies=31)    # desempate pelo código
    fato(2021, 6, 45, inscricoes=3, ies=40)    # mesma média, mais inscrições
    fato(2021, 7, None, inscricoes=99, ies=50)  # sem nota vai para o fim
    linhas = analises_repo.resumo_ies(cur, FiltrosAnalise())
    assert [l["co_ies"] for l in linhas] == [20, 40, 31, 32, 10, 50]
    assert linhas[4]["media_geral_ger"] == pytest.approx(40)
    assert [l["co_ies"] for l in analises_repo.resumo_ies(cur, FiltrosAnalise(), min_cursos=2)] == [10]
    assert [l["co_ies"] for l in analises_repo.resumo_ies(cur, FiltrosAnalise(), limit=2)] == [20, 40]


# ---------------------------------------------------------------------------
# 3) Aceitação: artigo, rota `descritiva` e cálculo independente
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("regiao", [1, 2])
def test_resumo_anual_por_regiao_reproduz_a_tabela_3_do_artigo(client, regiao):
    """É a consulta da página Comparar: uma série por região, uma linha por edição."""
    serie = client.get(PREFIXO + "/analises/resumo-anual", params={"co_regiao": regiao}).json()
    assert [i["nu_ano"] for i in serie] == [2005, 2008, 2011, 2014, 2017, 2021]
    for item in serie:
        media, n = TABELA_3_REGIAO[(item["nu_ano"], regiao)]
        assert item["cursos_ano_com_nota"] == n, item["nu_ano"]
        assert item["media_geral_ger"] == pytest.approx(media, abs=MEIO_CENTESIMO), item["nu_ano"]


@pytest.mark.parametrize("ano", [2005, 2008, 2011, 2014, 2017, 2021])
def test_resumo_regiao_por_edicao_reproduz_a_tabela_3_do_artigo(client, ano):
    for item in client.get(PREFIXO + "/analises/resumo-regiao", params={"nu_ano": ano}).json():
        media, n = TABELA_3_REGIAO[(ano, item["co_regiao"])]
        assert (item["cursos_ano_com_nota"], round(item["media_geral_ger"], 2)) == (n, media)


@pytest.mark.parametrize("filtro", [
    FiltrosAnalise(), FiltrosAnalise(co_regiao=1), FiltrosAnalise(co_regiao=2), FiltrosAnalise(co_uf=23),
    FiltrosAnalise(co_categad=1), FiltrosAnalise(co_grupo=4004, co_modalidade=1), FiltrosAnalise(nu_ano=2021),
], ids=str)
def test_resumo_anual_coincide_com_a_descritiva(cur, filtro):
    resumo = {r["nu_ano"]: r for r in analises_repo.resumo_anual(cur, filtro)}
    descritiva = {d["nu_ano"]: d for d in analises_repo.descritiva(cur, filtro)}
    assert resumo and resumo.keys() == descritiva.keys()
    for ano, item in resumo.items():
        ref = descritiva[ano]
        assert item["total_cursos"] == ref["cursos"]
        assert item["cursos_ano_com_nota"] == ref["nt_ger"]["n"] == ref["nt_fg"]["n"] == ref["nt_ce"]["n"]
        for campo, nota in MEDIA_POR_NOTA.items():
            assert item[campo] == pytest.approx(ref[nota]["media"], rel=1e-12)
        assert item["media_min"] == pytest.approx(ref["nt_fg"]["minimo"])
        assert item["media_max"] == pytest.approx(ref["nt_fg"]["maximo"])
        assert item["desvio_padrao"] == pytest.approx(ref["nt_fg"]["desvio_padrao"], rel=1e-12)


def test_uf_por_edicao_confere_com_a_base_publicada(cur):
    grupos: dict[tuple[int, int], list[dict]] = defaultdict(list)
    for linha in base_publicada():
        grupos[(linha["ano"], linha["uf"])].append(linha)
    conferidos = 0
    for ano in sorted({a for a, _ in grupos}):
        for item in analises_repo.resumo_uf(cur, FiltrosAnalise(nu_ano=ano)):
            conferir_com_cursos_ano(item, grupos[(ano, item["co_uf"])], (ano, item["sigla"]), TOL_BASE_PUBLICADA)
            conferidos += 1
    assert conferidos == len(grupos)


def test_ranking_de_ies_confere_com_as_linhas_da_fato_reduzidas_em_python(cur):
    cur.execute("""SELECT nu_ano, co_curso, co_ies, media_nt_ger::float AS nt_ger, media_nt_fg::float AS nt_fg,
                          media_nt_ce::float AS nt_ce FROM tbl_enade_time_fato""")
    por_curso_ano: dict[tuple[int, int, int], dict] = {}
    for r in cur.fetchall():
        linha = por_curso_ano.setdefault((r["co_ies"], r["nu_ano"], r["co_curso"]), {
            "curso": r["co_curso"], "inscricoes": 0, "nt_ger": r["nt_ger"], "nt_fg": r["nt_fg"], "nt_ce": r["nt_ce"]})
        linha["inscricoes"] += 1
    por_ies: dict[int, list[dict]] = defaultdict(list)
    for (ies, _, _), linha in por_curso_ano.items():
        por_ies[ies].append(linha)

    ranking = analises_repo.resumo_ies(cur, FiltrosAnalise(), limit=1000)
    assert {r["co_ies"] for r in ranking} == set(por_ies)
    for item in ranking:
        conferir_com_cursos_ano(item, por_ies[item["co_ies"]], item["co_ies"], 1e-9)
    medias = [r["media_geral_ger"] for r in ranking if r["media_geral_ger"] is not None]
    assert medias == sorted(medias, reverse=True)
    assert all(r["media_geral_ger"] is None for r in ranking[len(medias):])


def test_documentacao_da_api_diz_que_a_unidade_e_o_curso_ano(client):
    doc = client.get("/openapi.json").json()
    for rota in ("resumo-anual", "resumo-regiao", "resumo-uf", "resumo-ies"):
        assert "(unidade: curso-ano)" in doc["paths"][f"{PREFIXO}/analises/{rota}"]["get"]["summary"], rota
    for esquema in ("ResumoAnual", "ResumoRegiao", "ResumoUF", "ResumoIES"):
        campos = doc["components"]["schemas"][esquema]["properties"]
        assert "cursos-ano" in campos["media_geral_ger"]["description"], esquema
        assert "LEGADO" not in str(campos), esquema
