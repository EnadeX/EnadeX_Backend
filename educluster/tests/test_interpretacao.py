"""Testes das descricoes por IA do EduCluster (educluster_interpretacao).

Rodam offline, sem GEMINI_API_KEY e sem Supabase:
    python -m pytest educluster/tests -q
"""
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from educluster import educluster_interpretacao as interp
from educluster.educluster_config import DIR_DESCRICOES

FIXTURES = Path(__file__).parent / "fixtures"
CASOS_REAIS = sorted(FIXTURES.glob("contexto_*.json"))


def _fixture(nome):
    return json.loads((FIXTURES / nome).read_text(encoding="utf-8"))


@pytest.fixture
def sem_chave(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)


@pytest.fixture
def pasta_vazia(monkeypatch, tmp_path):
    monkeypatch.setattr(interp, "DIR_DESCRICOES", tmp_path)
    return tmp_path


def test_ha_fixtures_de_contexto_real():
    assert len(CASOS_REAIS) >= 2


@pytest.mark.parametrize("arquivo", CASOS_REAIS, ids=lambda p: p.stem)
def test_chave_do_cache_nao_muda(arquivo):
    # A chave e o nome do arquivo versionado. Se a serializacao mudar, as descricoes de educluster/descricoes
    # deixam de ser encontradas e a producao (sem GEMINI_API_KEY) passa a mostrar "indisponivel".
    caso = json.loads(arquivo.read_text(encoding="utf-8"))
    assert interp._chave_cache(caso["contexto"], caso["tipo"]) == caso["chave_esperada"]


@pytest.mark.parametrize("arquivo", CASOS_REAIS, ids=lambda p: p.stem)
def test_contexto_real_tem_descricao_versionada(arquivo):
    caso = json.loads(arquivo.read_text(encoding="utf-8"))
    assert (DIR_DESCRICOES / f"{caso['chave_esperada']}.json").exists()


@pytest.mark.parametrize("arquivo", sorted(DIR_DESCRICOES.glob("*.json")), ids=lambda p: p.stem)
def test_descricoes_versionadas_sao_validas(arquivo):
    dados = json.loads(arquivo.read_text(encoding="utf-8"))
    assert re.fullmatch(r"[0-9a-f]{16}", arquivo.stem)
    assert dados["chave_cache"] == arquivo.stem
    assert dados["disponivel"] is True
    assert dados["tipo"] in interp.INSTRUCOES
    assert isinstance(dados["modelo"], str) and dados["modelo"]
    assert isinstance(dados["descricao"], str) and len(dados["descricao"]) > 200
    assert "—" not in dados["descricao"], "regra do prompt: nunca usar travessao"


def test_descricao_versionada_servida_sem_chave(sem_chave):
    caso = _fixture("contexto_cursos_padrao.json")
    resposta = interp.descrever(caso["contexto"], caso["tipo"])
    assert resposta["disponivel"] is True
    assert resposta["origem"] == "cache"
    assert resposta["chave_cache"] == caso["chave_esperada"]


def test_sem_chave_e_sem_cache_fica_indisponivel_sem_chamar_o_modelo(sem_chave, pasta_vazia, monkeypatch):
    def nao_chamar(_api_key):
        raise AssertionError("o cliente do Gemini nao deveria ser criado sem chave")

    monkeypatch.setattr(interp, "_criar_cliente", nao_chamar)
    resposta = interp.descrever({"perfis": [], "metricas": {"k": 2}}, "cursos")
    assert resposta["disponivel"] is False
    assert "GEMINI_API_KEY" in resposta["motivo"]
    assert resposta["prompt_seria"].endswith("...")
    assert list(pasta_vazia.iterdir()) == []


class _ClienteFalso:
    def __init__(self, texto="### Perfil\n\nTexto **gerado**.", versao="gemini-teste-001"):
        self.chamadas = []
        self.models = SimpleNamespace(generate_content=self._gerar)
        self._resposta = SimpleNamespace(text=texto, model_version=versao)

    def _gerar(self, model, contents):
        self.chamadas.append((model, contents))
        return self._resposta


def test_geracao_grava_o_arquivo_e_registra_o_modelo_que_respondeu(pasta_vazia, monkeypatch):
    cliente = _ClienteFalso()
    monkeypatch.setenv("GEMINI_API_KEY", "chave-de-teste")
    monkeypatch.setattr(interp, "_criar_cliente", lambda api_key: cliente)
    contexto = {"perfis": [{"Cluster_ID": 0, "NT_FG": 31.01}], "metricas": {"k": 2}}

    resposta = interp.descrever(contexto, "cursos")

    assert resposta["disponivel"] is True
    assert resposta["origem"] == "geracao"
    assert resposta["modelo"] == "gemini-teste-001"
    assert resposta["gerado_em"]
    modelo_pedido, prompt = cliente.chamadas[0]
    assert modelo_pedido == interp.MODELO_GEMINI
    assert "DADOS:" in prompt and "31.01" in prompt

    arquivos = list(pasta_vazia.iterdir())
    assert [a.name for a in arquivos] == [f"{resposta['chave_cache']}.json"], "sem sobras de arquivo temporario"
    assert json.loads(arquivos[0].read_text(encoding="utf-8")) == resposta

    segunda = interp.descrever(contexto, "cursos")
    assert segunda["origem"] == "cache"
    assert len(cliente.chamadas) == 1


def test_falha_do_modelo_nao_expoe_a_mensagem_da_excecao(pasta_vazia, monkeypatch):
    class _ClienteQuebrado:
        models = SimpleNamespace(
            generate_content=lambda model, contents: (_ for _ in ()).throw(RuntimeError("detalhe-interno /srv/x"))
        )

    monkeypatch.setenv("GEMINI_API_KEY", "chave-de-teste")
    monkeypatch.setattr(interp, "_criar_cliente", lambda api_key: _ClienteQuebrado())

    resposta = interp.descrever({"perfis": [], "metricas": {"k": 3}}, "cursos")

    assert resposta["disponivel"] is False
    assert "RuntimeError" in resposta["motivo"]
    assert "detalhe-interno" not in json.dumps(resposta)
    assert list(pasta_vazia.iterdir()) == []


def test_resposta_vazia_do_modelo_conta_como_falha(pasta_vazia, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "chave-de-teste")
    monkeypatch.setattr(interp, "_criar_cliente", lambda api_key: _ClienteFalso(texto="  "))
    resposta = interp.descrever({"perfis": [], "metricas": {"k": 4}}, "cursos")
    assert resposta["disponivel"] is False
    assert list(pasta_vazia.iterdir()) == []


def test_sdk_instalado_tem_a_interface_usada():
    genai = pytest.importorskip("google.genai")
    from google.genai import types

    assert "http_options" in genai.Client.__init__.__code__.co_varnames
    assert "timeout" in types.HttpOptions.model_fields
    assert "model_version" in types.GenerateContentResponse.model_fields
