from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")

# Os resumos têm o curso-ano como unidade (D20), como `GET /analises/descritiva` e o artigo: cada
# curso conta uma vez por edição, seja qual for o número de inscrições. Só `total_registros` conta
# inscrições. Os nomes `media_geral`, `media_min`, `media_max` e `desvio_padrao` são da primeira
# versão da API, que só tinha a NT_FG: continuam valendo para essa nota.
_TOTAL_REGISTROS = "Inscrições no grupo (linhas da tabela fato). Não é o n das médias."
_TOTAL_CURSOS = "Cursos distintos (`co_curso`) no grupo, tenham ou não nota."
_CURSOS_ANO_COM_NOTA = (
    "Cursos-ano com NT_GER válida: é o n de `media_geral_ger`. Na base v1.1, o das outras duas "
    "notas é o mesmo."
)
_MEDIA = "Média simples da {nota} entre os cursos-ano do grupo, sem ponderar por inscrições."
_MEDIA_FG = _MEDIA.format(nota="NT_FG (formação geral)")
_MEDIA_GER = _MEDIA.format(nota="NT_GER (nota geral)")
_MEDIA_CE = _MEDIA.format(nota="NT_CE (componente específico)")
_MIN_FG = "Menor NT_FG entre os cursos-ano do grupo."
_MAX_FG = "Maior NT_FG entre os cursos-ano do grupo."
_DP_FG = "Desvio-padrão amostral (n-1) da NT_FG entre os cursos-ano do grupo; nulo com n < 2."
_DP_CURSO_ANO = "Desvio-padrão amostral (n-1) entre as médias de curso do grupo; unidade: curso-ano."


class EstatisticaNota(BaseModel):
    """Medidas descritivas de uma nota sobre as médias de curso (uma observação por curso-ano)."""

    model_config = ConfigDict(from_attributes=True)

    n: int = Field(description="Curso-ano com a nota válida (não nula) no recorte.")
    media: float | None = Field(None, description="Média simples das médias de curso (sem ponderar por inscrições).")
    desvio_padrao: float | None = Field(None, description="Desvio-padrão amostral (n-1); nulo com n < 2.")
    variancia: float | None = Field(None, description="Variância amostral (n-1); nula com n < 2.")
    coef_variacao: float | None = Field(None, description="Coeficiente de variação em %: 100 * desvio_padrao / media.")
    minimo: float | None = None
    q1: float | None = Field(None, description="Primeiro quartil (percentil 25, interpolação linear).")
    mediana: float | None = Field(None, description="Mediana (percentil 50, interpolação linear).")
    q3: float | None = Field(None, description="Terceiro quartil (percentil 75, interpolação linear).")
    maximo: float | None = None


class DescritivaAnual(BaseModel):
    """Estatística descritiva de uma edição do ENADE, com o curso-ano como unidade de análise."""

    model_config = ConfigDict(from_attributes=True)

    nu_ano: int
    cursos: int = Field(description="Pares curso-ano (nu_ano, co_curso) no recorte, tenham ou não nota.")
    nt_ger: EstatisticaNota
    nt_fg: EstatisticaNota
    nt_ce: EstatisticaNota


class ResumoAnual(BaseModel):
    """Uma edição do ENADE no recorte, com o curso-ano como unidade das médias."""

    model_config = ConfigDict(from_attributes=True)

    nu_ano: int
    total_registros: int = Field(description=_TOTAL_REGISTROS)
    total_cursos: int = Field(description=_TOTAL_CURSOS)
    cursos_ano_com_nota: int = Field(description=_CURSOS_ANO_COM_NOTA)
    media_geral: float | None = Field(None, description=_MEDIA_FG)
    media_min: float | None = Field(None, description=_MIN_FG)
    media_max: float | None = Field(None, description=_MAX_FG)
    desvio_padrao: float | None = Field(None, description=_DP_FG)
    media_geral_ger: float | None = Field(None, description=_MEDIA_GER)
    media_geral_ce: float | None = Field(None, description=_MEDIA_CE)


class ResumoRegiao(BaseModel):
    """Uma região no recorte, com o curso-ano como unidade das médias."""

    model_config = ConfigDict(from_attributes=True)

    co_regiao: int
    nome: str
    total_registros: int = Field(description=_TOTAL_REGISTROS)
    total_cursos: int = Field(description=_TOTAL_CURSOS)
    cursos_ano_com_nota: int = Field(description=_CURSOS_ANO_COM_NOTA)
    media_geral: float | None = Field(None, description=_MEDIA_FG)
    media_min: float | None = Field(None, description=_MIN_FG)
    media_max: float | None = Field(None, description=_MAX_FG)
    desvio_padrao: float | None = Field(None, description=_DP_FG)
    media_geral_ger: float | None = Field(None, description=_MEDIA_GER)
    media_geral_ce: float | None = Field(None, description=_MEDIA_CE)
    desvio_padrao_ger_curso_ano: float | None = Field(None, description=_DP_CURSO_ANO)
    desvio_padrao_fg_curso_ano: float | None = Field(None, description=_DP_CURSO_ANO)
    desvio_padrao_ce_curso_ano: float | None = Field(None, description=_DP_CURSO_ANO)


class ResumoUF(BaseModel):
    """Uma UF no recorte, com o curso-ano como unidade das médias."""

    model_config = ConfigDict(from_attributes=True)

    co_uf: int
    sigla: str
    nome: str
    co_regiao: int
    total_registros: int = Field(description=_TOTAL_REGISTROS)
    total_cursos: int = Field(description=_TOTAL_CURSOS)
    cursos_ano_com_nota: int = Field(description=_CURSOS_ANO_COM_NOTA)
    media_geral: float | None = Field(None, description=_MEDIA_FG)
    media_min: float | None = Field(None, description=_MIN_FG)
    media_max: float | None = Field(None, description=_MAX_FG)
    desvio_padrao: float | None = Field(None, description=_DP_FG)
    media_geral_ger: float | None = Field(None, description=_MEDIA_GER)
    media_geral_ce: float | None = Field(None, description=_MEDIA_CE)
    desvio_padrao_ger_curso_ano: float | None = Field(None, description=_DP_CURSO_ANO)
    desvio_padrao_fg_curso_ano: float | None = Field(None, description=_DP_CURSO_ANO)
    desvio_padrao_ce_curso_ano: float | None = Field(None, description=_DP_CURSO_ANO)


class ResumoIES(BaseModel):
    """Uma instituição no recorte, com o curso-ano como unidade das médias."""

    model_config = ConfigDict(from_attributes=True)

    co_ies: int
    co_categad: int
    co_orgacad: int
    co_uf_curso: int
    total_registros: int = Field(description=_TOTAL_REGISTROS)
    total_cursos: int = Field(description=_TOTAL_CURSOS)
    cursos_ano_com_nota: int = Field(description=_CURSOS_ANO_COM_NOTA)
    media_geral: float | None = Field(None, description=_MEDIA_FG)
    media_geral_ger: float | None = Field(None, description=_MEDIA_GER)
    media_geral_ce: float | None = Field(None, description=_MEDIA_CE)


class Registro(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nu_ano: int
    co_curso: int
    co_ies: int
    co_categad: int
    co_orgacad: int
    co_grupo: int
    co_modalidade: int | None = None
    co_munic_curso: int | None = None
    co_uf_curso: int
    co_regiao_curso: int
    media_nt_fg: float | None = None
    media_nt_ger: float | None = None
    media_nt_ce: float | None = None


class PaginatedResponse(BaseModel, Generic[T]):
    page: int
    page_size: int
    total: int
    total_pages: int
    items: list[T]
