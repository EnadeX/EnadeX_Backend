import logging
from dataclasses import dataclass
from typing import Iterator

import psycopg2
from fastapi import HTTPException, Query
from psycopg2.extensions import TRANSACTION_STATUS_UNKNOWN
from psycopg2.extensions import cursor as PgCursor
from psycopg2.extras import RealDictCursor
from psycopg2.pool import PoolError

from enade_time.api.database import _MSG_COOLDOWN, get_pool, registrar_falha

DETAIL_BANCO_INDISPONIVEL = "Banco do ENADE-Time indisponível"
DETAIL_ERRO_BANCO = "Erro de banco no ENADE-Time"

# Falhas de conexão/rede: o banco está fora ou a conexão do pool morreu.
_ERROS_DE_CONEXAO = (psycopg2.OperationalError, psycopg2.InterfaceError)

# O logger do uvicorn já tem saída configurada no contêiner; sem isto a causa de uma
# falha de banco não aparece em lugar nenhum (só o status no log de acesso).
_log = logging.getLogger("uvicorn.error")


def registrar_erro_banco(onde: str, exc: Exception) -> None:
    """Escreve no log a classe, o SQLSTATE e a 1ª linha da mensagem do erro de banco.

    A mensagem do psycopg2 pode trazer host e usuário do banco (nunca a senha); por
    isso ela vai só para o log do servidor, e não para a resposta HTTP. O erro do
    cooldown é esperado e não é registrado a cada requisição.
    """
    mensagem = (str(exc).strip().splitlines() or [""])[0][:300]
    if mensagem == _MSG_COOLDOWN:
        return
    _log.warning("ENADE-Time: erro de banco em %s (%s, SQLSTATE=%s): %s",
                 onde, type(exc).__name__, getattr(exc, "pgcode", None), mensagem)


def conexao_suspeita(conn, exc: psycopg2.Error) -> bool:
    """A conexão não pode voltar ao pool quando está fechada, quando a libpq não sabe
    o estado dela ou quando o erro nasceu no cliente, sem SQLSTATE do servidor.

    Nesses casos o psycopg2 pode não marcar a conexão como fechada, e o pool a
    entregaria de novo a cada requisição, falhando sempre do mesmo jeito: foi o que
    deixou a produção dias com 500 nas rotas e 503 no health, até o reinício
    (dezembro de 2026). Erro com SQLSTATE (tabela inexistente, permissão, timeout)
    veio do servidor; a conexão segue boa e só precisa de rollback.
    """
    if conn.closed:
        return True
    try:
        if conn.info.transaction_status == TRANSACTION_STATUS_UNKNOWN:
            return True
    except Exception:  # noqa: BLE001 — sem estado legível, a conexão não é confiável
        return True
    return getattr(exc, "pgcode", None) is None


def descartar_apos_erro(conn, exc: psycopg2.Error) -> bool:
    """Depois de um erro do psycopg2: True se a conexão deve sair do pool; senão
    faz o rollback e devolve False (descarta também se nem o rollback funcionar)."""
    return conexao_suspeita(conn, exc) or not _desfazer(conn)


def get_db_cursor() -> Iterator[PgCursor]:
    """Entrega um cursor do pool e traduz falhas de banco em respostas HTTP.

    Falha de conexão vira 503 e demais erros do psycopg2 viram 500, sempre como
    `HTTPException`: assim passam pelo CORS e o navegador enxerga o status, em
    vez de um 500 sem cabeçalhos que parece erro de rede. Conexão suspeita depois
    de um erro sai do pool (`conexao_suspeita`), e a causa vai para o log.
    """
    try:
        pool = get_pool()
        conn = pool.getconn()
    except _ERROS_DE_CONEXAO as exc:
        registrar_erro_banco("conexão", exc)
        registrar_falha()
        raise HTTPException(status_code=503, detail=DETAIL_BANCO_INDISPONIVEL) from exc
    except PoolError as exc:  # pool esgotado: sobrecarga momentânea, não queda do banco
        registrar_erro_banco("pool", exc)
        raise HTTPException(status_code=503, detail=DETAIL_BANCO_INDISPONIVEL) from exc
    descartar = False
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            yield cur
        conn.commit()
    except _ERROS_DE_CONEXAO as exc:
        registrar_erro_banco("consulta", exc)
        if conn.closed:
            registrar_falha()
        descartar = descartar_apos_erro(conn, exc)
        raise HTTPException(status_code=503, detail=DETAIL_BANCO_INDISPONIVEL) from exc
    except psycopg2.Error as exc:
        registrar_erro_banco("consulta", exc)
        descartar = descartar_apos_erro(conn, exc)
        raise HTTPException(status_code=500, detail=DETAIL_ERRO_BANCO) from exc
    except Exception:
        descartar = not _desfazer(conn)
        raise
    finally:
        devolver_conexao(pool, conn, descartar=descartar)


def devolver_conexao(pool, conn, descartar: bool = False) -> None:
    """Devolve a conexão ao pool; conexão morta ou suspeita é fechada e descartada.
    Se o pool já foi fechado por `registrar_falha`, não há mais nada a devolver."""
    try:
        pool.putconn(conn, close=descartar or bool(conn.closed))
    except PoolError:
        pass


def _desfazer(conn) -> bool:
    """Rollback da transação; False se a conexão está fechada ou nem o rollback funciona."""
    if conn.closed:
        return False
    try:
        conn.rollback()
    except psycopg2.Error:
        return False
    return True


@dataclass
class PaginationParams:
    page: int
    page_size: int

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size

    @property
    def limit(self) -> int:
        return self.page_size


def pagination_params(
    page: int = Query(1, ge=1, description="Página (>=1)"),
    page_size: int = Query(100, ge=1, le=1000, description="Itens por página (1-1000)"),
) -> PaginationParams:
    return PaginationParams(page=page, page_size=page_size)


_FILTRO_COLUNAS = {
    "nu_ano": "nu_ano",
    "co_regiao": "co_regiao_curso",
    "co_uf": "co_uf_curso",
    "co_ies": "co_ies",
    "co_grupo": "co_grupo",
    "co_modalidade": "co_modalidade",
    "co_categad": "co_categad",
    "co_orgacad": "co_orgacad",
}


@dataclass
class FiltrosAnalise:
    nu_ano: int | None = None
    co_regiao: int | None = None
    co_uf: int | None = None
    co_ies: int | None = None
    co_grupo: int | None = None
    co_modalidade: int | None = None
    co_categad: int | None = None
    co_orgacad: int | None = None

    def to_where(self, alias: str | None = None) -> tuple[str, dict]:
        prefix = f"{alias}." if alias else ""
        fragments: list[str] = []
        params: dict = {}
        for key, col in _FILTRO_COLUNAS.items():
            value = getattr(self, key)
            if value is not None:
                fragments.append(f"AND {prefix}{col} = %({key})s")
                params[key] = value
        return (" ".join(fragments), params)


def filtros_analise(
    nu_ano: int | None = Query(None),
    co_regiao: int | None = Query(None),
    co_uf: int | None = Query(None),
    co_ies: int | None = Query(None),
    co_grupo: int | None = Query(None),
    co_modalidade: int | None = Query(None),
    co_categad: int | None = Query(None),
    co_orgacad: int | None = Query(None),
) -> FiltrosAnalise:
    return FiltrosAnalise(
        nu_ano=nu_ano,
        co_regiao=co_regiao,
        co_uf=co_uf,
        co_ies=co_ies,
        co_grupo=co_grupo,
        co_modalidade=co_modalidade,
        co_categad=co_categad,
        co_orgacad=co_orgacad,
    )
