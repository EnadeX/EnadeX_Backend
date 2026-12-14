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
    "Voce escreve o texto que acompanha um painel publico sobre o ENADE 2021, o Exame Nacional de "
    "Desempenho dos Estudantes, prova aplicada a quem esta terminando a graduacao. Quem le e uma pessoa "
    "leiga, que nao conhece estatistica nem o ENADE e esta olhando um grafico com os grupos descritos nos "
    "dados abaixo. Diga de forma objetiva o que ela esta vendo e o que isso significa: nao e uma aula nem "
    "um relatorio.\n\n"
    "Regras de escrita obrigatorias:\n"
    "- No maximo dois paragrafos curtos de texto corrido, com cerca de 150 palavras no total\n"
    "- Comece direto pelo conteudo: sem saudacao, sem se apresentar, sem anunciar que vai analisar algo e sem titulo\n"
    "- Linguagem simples, frases curtas e diretas, como em uma materia de jornal para o publico geral\n"
    "- Nao use jargao tecnico nem siglas: nada de cluster, clusterizacao, centroide, silhueta, variancia, "
    "componente principal, perfil latente, NT_GER, NT_FG, NT_CE, ODP, OPORT, INFRA ou tx_presenca; diga o que "
    "cada coisa e em palavras comuns\n"
    "- Use poucos numeros, so os que ajudam a entender (quantos cursos ou estudantes ha em um grupo, uma nota "
    "media), no padrao brasileiro: virgula decimal e ponto nos milhares\n"
    "- Para citar um grupo, use o numero com que ele aparece no grafico (por exemplo, 'o grupo 2')\n"
    "- Valores proximos sao parecidos: notas com menos de 3 pontos de diferenca, avaliacoes com menos de 0,2 "
    "ponto e presencas com menos de 5 pontos percentuais. Nesses casos diga que os grupos sao parecidos, em vez "
    "de colocar um acima do outro\n"
    "- So chame um grupo de melhor, pior, mais alto, mais baixo ou intermediario se isso valer para todos os "
    "valores a que a frase se refere; se uma nota for alta e a outra nao, diga isso\n"
    "- Escreva sempre ENADE, em maiusculas\n"
    "- Nunca use o caractere travessao\n"
    "- Nunca diga que uma coisa causa outra: os dados mostram so o que aparece junto\n"
    "- Nao invente numeros nem informacoes que nao estejam nos dados\n"
    "- Se os dados trouxerem o coeficiente de silhueta e ele for menor que 0,5, diga em palavras simples, sem "
    "citar o coeficiente, que os grupos nao tem fronteiras nitidas e que muitos ficam perto da divisa\n"
    "- Sem formatacao: nada de titulos, listas, tabelas, negrito, italico ou links\n"
    # Este prompt esta sem acentos so por convencao do codigo; sem a regra abaixo, modelos mais novos imitam isso no
    # texto publicado.
    "- Escreva com a acentuacao correta do portugues: o texto sera publicado no site\n\n"
)

INSTRUCOES = {
    "cursos": (
        "Cada grupo reune cursos de graduacao parecidos entre si em seis informacoes, todas medias dos "
        "estudantes do curso: NT_FG e a nota na parte da prova com temas gerais, comum a todos os cursos, e "
        "NT_CE, a nota na parte sobre o conteudo do proprio curso, ambas de 0 a 100; tx_presenca e a fracao dos "
        "inscritos que fizeram a prova, de 0 a 1; ODP, OPORT e INFRA sao as notas de 1 a 6 que os proprios "
        "estudantes deram ao curso pela organizacao didatico-pedagogica (disciplinas, metodos de ensino e "
        "professores), pelas oportunidades de ampliacao da formacao (extensao, pesquisa, estagio e intercambio) "
        "e pela infraestrutura (salas, laboratorios, biblioteca e apoio). No painel, cada ponto do mapa e um "
        "curso, colorido conforme o grupo, e cursos parecidos ficam proximos.\n\n"
        "No primeiro paragrafo, diga em uma ou duas frases o que o grafico mostra e quantos grupos ha. No segundo, "
        "diga o que distingue cada grupo em poucas palavras e termine com a principal leitura do conjunto, por "
        "exemplo se notas altas e boa avaliacao dos estudantes aparecem juntas ou nao. Com mais de quatro grupos, "
        "destaque so os contrastes mais marcantes em vez de descrever um por um."
    ),
    "estudantes": (
        "Cada grupo reune estudantes que fizeram a prova do ENADE 2021, de todos os cursos e regioes do pais, "
        "parecidos entre si nas notas, que vao de 0 a 100. NT_GER e a nota geral; NT_FG, a nota na parte com "
        "temas gerais, comum a todos os cursos; NT_CE, a nota na parte sobre o conteudo do proprio curso; "
        "NT_OBJ_FG e NT_OBJ_CE sao as notas das questoes de multipla escolha de cada parte, e NT_DIS_FG e "
        "NT_DIS_CE, as das questoes em que o estudante escreve a resposta. No painel, cada ponto do mapa e um "
        "estudante de uma amostra, colorido conforme o grupo.\n\n"
        "No primeiro paragrafo, diga em uma ou duas frases o que o grafico mostra e quantos grupos ha. No segundo, "
        "diga o que diferencia os grupos e, se houver notas de multipla escolha e de questoes escritas, compare-as. "
        "Se os grupos se diferenciarem so por terem todas as notas mais altas ou mais baixas, diga com clareza que "
        "eles separam niveis de desempenho, e nao tipos diferentes de estudante."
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
