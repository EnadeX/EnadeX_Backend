import math

from fastapi import APIRouter, Depends, Query
from psycopg2.extensions import cursor as PgCursor

from enade_time.api.dependencies import (
    FiltrosAnalise,
    PaginationParams,
    filtros_analise,
    get_db_cursor,
    pagination_params,
)
from enade_time.api.repositories import analises_repo
from enade_time.api.schemas.analises import (
    DescritivaAnual,
    PaginatedResponse,
    Registro,
    ResumoAnual,
    ResumoIES,
    ResumoRegiao,
    ResumoUF,
)

router = APIRouter(prefix="/analises", tags=["analises"])


@router.get("/resumo-anual", response_model=list[ResumoAnual], summary="Resumo por edição (unidade: curso-ano)")
def resumo_anual(
    filtros: FiltrosAnalise = Depends(filtros_analise),
    cursor: PgCursor = Depends(get_db_cursor),
) -> list[dict]:
    """Um item por `nu_ano`. As médias são simples entre os **cursos-ano**: cada curso conta uma vez,
    seja qual for o número de inscrições (`total_registros`). `cursos_ano_com_nota` é o n da média.
    Para quartis, variância e coeficiente de variação, use `descritiva`.
    """
    return analises_repo.resumo_anual(cursor, filtros)


@router.get(
    "/descritiva",
    response_model=list[DescritivaAnual],
    summary="Estatística descritiva por edição (unidade: curso-ano)",
)
def descritiva(
    filtros: FiltrosAnalise = Depends(filtros_analise),
    cursor: PgCursor = Depends(get_db_cursor),
) -> list[dict]:
    """Um item por `nu_ano` com as medidas descritivas de NT_GER, NT_FG e NT_CE.

    **A unidade de análise é o curso-ano** (par `nu_ano`, `co_curso`), não a inscrição: a tabela
    fato repete a média do curso em cada linha de aluno, então primeiro ela é reduzida a uma
    observação por curso-ano e só depois agregada por edição. Em cada nota: `n` (curso-ano com
    nota válida), `media`, `desvio_padrao` e `variancia` (amostrais, n-1), `coef_variacao` (%),
    `minimo`, `q1`, `mediana`, `q3` (interpolação linear) e `maximo`. Medidas indefinidas (por
    exemplo, desvio-padrão com n < 2) voltam `null`. Aceita os mesmos filtros de `resumo-anual`.

    As edições não são diretamente comparáveis entre si (o INEP não garante comparabilidade; 2005
    e 2008 ainda misturam ingressantes): por isso a rota não agrega entre edições.
    """
    return analises_repo.descritiva(cursor, filtros)


@router.get("/resumo-regiao", response_model=list[ResumoRegiao], summary="Resumo por região (unidade: curso-ano)")
def resumo_regiao(
    filtros: FiltrosAnalise = Depends(filtros_analise),
    cursor: PgCursor = Depends(get_db_cursor),
) -> list[dict]:
    """Um item por região, com médias simples e desvios-padrão amostrais entre os **cursos-ano**.

    Sem o filtro `nu_ano`, o item reúne edições diferentes, e o INEP não garante que elas sejam
    comparáveis: para comparar regiões, filtre a edição.
    """
    return analises_repo.resumo_regiao(cursor, filtros)


@router.get("/resumo-uf", response_model=list[ResumoUF], summary="Resumo por UF (unidade: curso-ano)")
def resumo_uf(
    filtros: FiltrosAnalise = Depends(filtros_analise),
    cursor: PgCursor = Depends(get_db_cursor),
) -> list[dict]:
    """Um item por UF, na mesma convenção de `resumo-regiao`. Muitas UFs têm poucos cursos por
    edição: leia a média junto de `cursos_ano_com_nota`.
    """
    return analises_repo.resumo_uf(cursor, filtros)


@router.get("/resumo-ies", response_model=list[ResumoIES], summary="Ranking de IES (unidade: curso-ano)")
def resumo_ies(
    limit: int = Query(20, ge=1, le=1000),
    min_cursos: int = Query(1, ge=1),
    filtros: FiltrosAnalise = Depends(filtros_analise),
    cursor: PgCursor = Depends(get_db_cursor),
) -> list[dict]:
    """As `limit` instituições com maior NT_GER média entre os seus **cursos-ano**. `min_cursos`
    exige um número mínimo de cursos distintos. Sem o filtro `nu_ano`, a média reúne edições que o
    INEP não garante serem comparáveis.
    """
    return analises_repo.resumo_ies(cursor, filtros, limit=limit, min_cursos=min_cursos)


@router.get("/registros", response_model=PaginatedResponse[Registro])
def registros(
    filtros: FiltrosAnalise = Depends(filtros_analise),
    pag: PaginationParams = Depends(pagination_params),
    cursor: PgCursor = Depends(get_db_cursor),
) -> dict:
    total = analises_repo.contar_registros(cursor, filtros)
    items = analises_repo.listar_registros(cursor, filtros, pag.limit, pag.offset)
    total_pages = math.ceil(total / pag.page_size) if pag.page_size else 0
    return {
        "page": pag.page,
        "page_size": pag.page_size,
        "total": total,
        "total_pages": total_pages,
        "items": items,
    }
