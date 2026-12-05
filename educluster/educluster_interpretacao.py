import hashlib
import json
import logging
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from educluster.educluster_config import DIR_DESCRICOES, MODELO_GEMINI, RAIZ_PROJETO, TIMEOUT_GEMINI_S

load_dotenv(RAIZ_PROJETO / ".env")

logger = logging.getLogger(__name__)

CONTEXTO_BASE = (
    "Voce e um pesquisador em avaliacao da educacao superior brasileira, escrevendo para "
    "gestores de curso e para uma banca de TCC. Analise os resultados abaixo, obtidos por "
    "clusterizacao nao supervisionada sobre os microdados do ENADE 2021.\n\n"
    "Regras de escrita obrigatorias:\n"
    "- Portugues do Brasil, tom academico e direto\n"
    "- Nunca use o caractere travessao\n"
    "- Nunca afirme causalidade, os dados sao observacionais\n"
    "- Nao invente numeros que nao estejam nos dados fornecidos\n"
    "- Se as metricas indicarem separacao fraca, diga isso explicitamente\n"
    "- Formate apenas com paragrafos, titulos iniciados por ###, listas com - e **negrito**; "
    "nao use tabelas, listas numeradas, italico nem links\n"
    # Este prompt esta sem acentos so por convencao do codigo; sem a regra abaixo, modelos mais novos imitam isso no
    # texto publicado. A abertura repete a das descricoes versionadas, para todas ficarem no mesmo tom.
    "- Escreva com a acentuacao correta do portugues: o texto sera publicado no site\n"
    "- Comece com a saudacao 'Prezados gestores de curso e membros da banca de TCC,' em uma linha propria\n\n"
)

INSTRUCOES = {
    "cursos": (
        "Cada cluster reune cursos de graduacao. As notas vao de 0 a 100. As dimensoes ODP "
        "(Organizacao Didatico Pedagogica), OPORT (Oportunidades de Ampliacao da Formacao) e "
        "INFRA (Infraestrutura) vao de 1 a 6 e medem a percepcao dos proprios estudantes.\n\n"
        "Para cada cluster, escreva um paragrafo de ate 3 linhas com: um nome curto e descritivo "
        "para o perfil, o que caracteriza esses cursos, e o que o resultado sugere para um gestor. "
        "Ao final, escreva um paragrafo sobre a relacao entre desempenho medido e qualidade percebida."
    ),
    "estudantes": (
        "Cada cluster reune estudantes concluintes de todo o Brasil, sem recorte de curso ou regiao. "
        "As notas vao de 0 a 100.\n\n"
        "Para cada cluster, escreva um paragrafo de ate 3 linhas com um nome curto para o perfil e o "
        "que o diferencia. Compare desempenho objetivo e discursivo quando disponivel."
    ),
}


class GeracaoIndisponivel(Exception):
    """Sem GEMINI_API_KEY ou sem o pacote google-genai: o motivo pode ir para o cliente."""


def _chave_cache(contexto: dict, tipo: str) -> str:
    # A chave nao inclui o prompt nem o modelo: mudar qualquer um dos dois nao invalida as descricoes
    # versionadas em educluster/descricoes. So muda quando o contexto (os resultados) muda.
    conteudo = json.dumps({"tipo": tipo, "contexto": contexto}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(conteudo.encode("utf-8")).hexdigest()[:16]


def montar_prompt(contexto: dict, tipo: str) -> str:
    instrucao = INSTRUCOES.get(tipo, INSTRUCOES["cursos"])
    return (
        CONTEXTO_BASE
        + instrucao
        + "\n\nDADOS:\n"
        + json.dumps(contexto, indent=2, ensure_ascii=False)
    )


def _criar_cliente(api_key: str):
    # SDK google-genai. O google-generativeai foi descontinuado pelo Google em 30/11/2025.
    from google import genai
    from google.genai import types

    return genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=TIMEOUT_GEMINI_S * 1000))


def gerar_texto(prompt: str, modelo: str = MODELO_GEMINI) -> tuple:
    """Gera o texto no Gemini e devolve (texto, modelo que de fato respondeu).

    O modelo vem da resposta (model_version) porque o Google redireciona modelos desligados para outros: o
    gemini-2.5-flash, por exemplo, passou a responder com o gemini-3.5-flash-lite a partir de 01/12/2026.
    """
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise GeracaoIndisponivel("GEMINI_API_KEY nao configurada no ambiente do backend")
    try:
        cliente = _criar_cliente(api_key)
    except ImportError as erro:
        raise GeracaoIndisponivel("pacote google-genai nao instalado no backend") from erro

    resposta = cliente.models.generate_content(model=modelo, contents=prompt)
    texto = (resposta.text or "").strip()
    if not texto:
        raise ValueError("o modelo devolveu uma resposta vazia")
    return texto, (getattr(resposta, "model_version", None) or modelo)


def _ler_cache(chave: str):
    arquivo = DIR_DESCRICOES / f"{chave}.json"
    if not arquivo.exists():
        return None
    try:
        return json.loads(arquivo.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.warning("descricao %s ilegivel; tratada como ausente", chave)
        return None


def _gravar_cache(chave: str, payload: dict):
    # Escrita atomica: um processo interrompido nunca deixa um JSON pela metade na pasta versionada.
    DIR_DESCRICOES.mkdir(parents=True, exist_ok=True)
    descritor, temporario = tempfile.mkstemp(dir=DIR_DESCRICOES, prefix=f".{chave}.", suffix=".tmp")
    try:
        with os.fdopen(descritor, "w", encoding="utf-8") as arquivo:
            json.dump(payload, arquivo, ensure_ascii=False, indent=2)
        os.replace(temporario, DIR_DESCRICOES / f"{chave}.json")
    except BaseException:
        Path(temporario).unlink(missing_ok=True)
        raise


def descrever(contexto: dict, tipo: str = "cursos", forcar: bool = False) -> dict:
    chave = _chave_cache(contexto, tipo)

    if not forcar:
        guardado = _ler_cache(chave)
        if guardado:
            guardado["origem"] = "cache"
            return guardado

    prompt = montar_prompt(contexto, tipo)
    try:
        texto, modelo = gerar_texto(prompt)
    except GeracaoIndisponivel as motivo:
        resposta = {"disponivel": False, "motivo": str(motivo), "chave_cache": chave}
        if not os.environ.get("GEMINI_API_KEY"):
            resposta["prompt_seria"] = prompt[:400] + "..."
        return resposta
    except Exception as erro:
        # O detalhe fica so no log do servidor: a mensagem da excecao pode trazer dados internos.
        logger.exception("falha ao gerar a descricao %s", chave)
        return {
            "disponivel": False,
            "motivo": f"falha na chamada ao modelo ({type(erro).__name__})",
            "chave_cache": chave,
        }

    payload = {
        "disponivel": True,
        "tipo": tipo,
        "modelo": modelo,
        "descricao": texto,
        "chave_cache": chave,
        "origem": "geracao",
        "gerado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    try:
        _gravar_cache(chave, payload)
    except OSError:
        logger.exception("descricao %s gerada, mas nao gravada em %s", chave, DIR_DESCRICOES)
    return payload
