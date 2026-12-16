"""
Uma conexão que falha do lado do cliente não pode voltar ao pool.

Incidente de dezembro de 2026: a API de produção passou dias respondendo 500 nas
rotas ("Erro de banco no ENADE-Time") e 503 no health, em poucos milissegundos,
sem nenhuma sessão aberta no Supabase. A rede da VPS até o pooler estava boa; a
mesma conexão quebrada era devolvida ao pool e entregue de novo a cada requisição,
e só o reinício do processo resolveu. Estes testes usam pool e conexão falsos,
sem banco: rodam em qualquer máquina.
"""

from __future__ import annotations

import logging

import psycopg2
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from psycopg2.extensions import TRANSACTION_STATUS_IDLE, TRANSACTION_STATUS_UNKNOWN

from enade_time.api import dependencies
from enade_time.api.routers import health as health_router


class ErroDoServidor(psycopg2.ProgrammingError):
    """Erro com SQLSTATE: o servidor respondeu e a conexão continua boa."""

    pgcode = "42P01"  # undefined_table


class _Info:
    def __init__(self, status=TRANSACTION_STATUS_IDLE):
        self.transaction_status = status


class ConexaoFalsa:
    def __init__(self, erro=None, erro_no_rollback=None, fecha_ao_falhar=False, status=TRANSACTION_STATUS_IDLE):
        self.closed = 0
        self.info = _Info(status)
        self.erro = erro
        self.erro_no_rollback = erro_no_rollback
        self.fecha_ao_falhar = fecha_ao_falhar
        self.rollbacks = 0

    def cursor(self, *args, **kwargs):
        return CursorFalso(self)

    def commit(self):
        pass

    def rollback(self):
        self.rollbacks += 1
        if self.erro_no_rollback is not None:
            raise self.erro_no_rollback


class CursorFalso:
    def __init__(self, conn):
        self.conn = conn
        self.sql = ""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, *args, **kwargs):
        self.sql = sql
        if self.conn.erro is not None:
            if self.conn.fecha_ao_falhar:
                self.conn.closed = 2
            raise self.conn.erro

    def fetchone(self):
        # no health, `to_regclass(...) IS NOT NULL` falso encerra a consulta da publicação
        return (False,) if "to_regclass" in self.sql else (1,)


class PoolFalso:
    def __init__(self, conn):
        self.conn = conn
        self.devolvidas: list[bool] = []

    def getconn(self):
        return self.conn

    def putconn(self, conn, close=False):
        self.devolvidas.append(close)


@pytest.fixture
def falhas(monkeypatch):
    """Isola o estado global do pool real: `registrar_falha` só é contado."""
    chamadas: list[int] = []
    monkeypatch.setattr(dependencies, "registrar_falha", lambda: chamadas.append(1))
    monkeypatch.setattr(health_router, "registrar_falha", lambda: chamadas.append(1))
    return chamadas


def _cliente_rota(monkeypatch, pool) -> TestClient:
    monkeypatch.setattr(dependencies, "get_pool", lambda: pool)
    app = FastAPI()

    @app.get("/consulta")
    def consulta(cur=Depends(dependencies.get_db_cursor)):
        cur.execute("SELECT 1")
        return {"ok": True}

    return TestClient(app)


def _cliente_health(monkeypatch, pool) -> TestClient:
    monkeypatch.setattr(health_router, "get_pool", lambda: pool)
    app = FastAPI()
    app.include_router(health_router.router)
    return TestClient(app)


def test_erro_do_cliente_sem_sqlstate_tira_a_conexao_do_pool(monkeypatch, falhas):
    conn = ConexaoFalsa(erro=psycopg2.DatabaseError("lost synchronization with server"))
    pool = PoolFalso(conn)
    resposta = _cliente_rota(monkeypatch, pool).get("/consulta")
    assert resposta.status_code == 500
    assert resposta.json() == {"detail": dependencies.DETAIL_ERRO_BANCO}
    assert pool.devolvidas == [True]
    assert conn.rollbacks == 0  # não insiste numa conexão suspeita


def test_erro_do_servidor_faz_rollback_e_mantem_a_conexao(monkeypatch, falhas):
    conn = ConexaoFalsa(erro=ErroDoServidor('relation "x" does not exist'))
    pool = PoolFalso(conn)
    resposta = _cliente_rota(monkeypatch, pool).get("/consulta")
    assert resposta.status_code == 500
    assert pool.devolvidas == [False]
    assert conn.rollbacks == 1


def test_rollback_que_falha_tambem_descarta_e_a_resposta_segue_500(monkeypatch, falhas):
    conn = ConexaoFalsa(erro=ErroDoServidor("x"), erro_no_rollback=psycopg2.InterfaceError("connection already closed"))
    pool = PoolFalso(conn)
    resposta = _cliente_rota(monkeypatch, pool).get("/consulta")
    assert resposta.status_code == 500
    assert pool.devolvidas == [True]


def test_estado_desconhecido_da_libpq_descarta(monkeypatch, falhas):
    conn = ConexaoFalsa(erro=ErroDoServidor("x"), status=TRANSACTION_STATUS_UNKNOWN)
    pool = PoolFalso(conn)
    assert _cliente_rota(monkeypatch, pool).get("/consulta").status_code == 500
    assert pool.devolvidas == [True]


def test_conexao_fechada_pelo_servidor_vira_503_e_reinicia_o_pool(monkeypatch, falhas):
    conn = ConexaoFalsa(erro=psycopg2.OperationalError("server closed the connection unexpectedly"), fecha_ao_falhar=True)
    pool = PoolFalso(conn)
    resposta = _cliente_rota(monkeypatch, pool).get("/consulta")
    assert resposta.status_code == 503
    assert falhas == [1]
    assert pool.devolvidas == [True]


def test_timeout_de_consulta_com_sqlstate_mantem_a_conexao(monkeypatch, falhas):
    class Cancelada(psycopg2.extensions.QueryCanceledError):
        pgcode = "57014"  # query_canceled: statement_timeout do papel leitor

    conn = ConexaoFalsa(erro=Cancelada("canceling statement due to statement timeout"))
    pool = PoolFalso(conn)
    assert _cliente_rota(monkeypatch, pool).get("/consulta").status_code == 503
    assert pool.devolvidas == [False]
    assert conn.rollbacks == 1
    assert falhas == []


def test_sucesso_devolve_a_conexao_sem_fechar(monkeypatch, falhas):
    pool = PoolFalso(ConexaoFalsa())
    assert _cliente_rota(monkeypatch, pool).get("/consulta").status_code == 200
    assert pool.devolvidas == [False]


def test_health_descarta_conexao_com_erro_do_cliente(monkeypatch, falhas):
    pool = PoolFalso(ConexaoFalsa(erro=psycopg2.DatabaseError("lost synchronization with server")))
    resposta = _cliente_health(monkeypatch, pool).get("/health")
    assert resposta.status_code == 503
    assert resposta.json()["detail"]["database"] == "unreachable"
    assert pool.devolvidas == [True]


def test_health_ok_devolve_a_conexao_sem_fechar(monkeypatch, falhas):
    pool = PoolFalso(ConexaoFalsa())
    resposta = _cliente_health(monkeypatch, pool).get("/health")
    assert resposta.status_code == 200
    assert resposta.json()["database"] == "ok"
    assert pool.devolvidas == [False]


def test_a_causa_vai_para_o_log_e_nao_para_a_resposta(monkeypatch, falhas, caplog):
    erro = psycopg2.DatabaseError('lost synchronization with server: got message type "Z"')
    pool = PoolFalso(ConexaoFalsa(erro=erro))
    with caplog.at_level(logging.WARNING, logger="uvicorn.error"):
        resposta = _cliente_rota(monkeypatch, pool).get("/consulta")
    assert "lost synchronization" in caplog.text and "DatabaseError" in caplog.text
    assert "lost synchronization" not in resposta.text
