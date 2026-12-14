"""
Metadados de reprodutibilidade de uma execução (2026-10-14 — ver DEVELOPMENT.md).

O Exec-ID + JSON de configuração só funcionam como protocolo de
reprodutibilidade se registrarem o que de fato determina o resultado: a base
exata usada no ajuste (hash SHA-256), as versões das bibliotecas e se houve
alguma etapa estocástica. O cache em memória do loader não é versionado — é
o hash que garante que duas execuções usaram a mesma base.
"""
import hashlib
import os
import platform
import subprocess
from typing import List, Optional

import numpy as np
import pandas as pd

from modules.residuals import _SHAPIRO_MAX_N


HASH_VERSAO_ALGORITMO = "2"  # "1" = to_csv do pandas (instável entre versões de pandas/numpy)


def _celula(x) -> str:
    """Texto determinístico de uma célula, sem depender da formatação do pandas/numpy."""
    if isinstance(x, (bool, np.bool_)):
        return str(int(x))
    if isinstance(x, (int, np.integer)):
        return str(int(x))
    t = format(float(x), ".10f")
    return "0.0000000000" if t == "-0.0000000000" else t


def texto_para_hash(df: pd.DataFrame, cols: List[str]) -> str:
    """
    Texto canônico (algoritmo "2") das linhas/colunas usadas no ajuste.

    Ordena por CO_CURSO (a ordem de chegada das páginas do Supabase não é
    garantida), descarta NaN, arredonda a 10 casas e converte cada célula
    manualmente (format(x, ".10f")): a saída não depende de como o pandas ou o
    numpy imprimem floats, que muda entre versões. Separador ",", fim de linha
    "\n", colunas em ordem alfabética.
    """
    cols = sorted(set(cols) | ({"CO_CURSO"} if "CO_CURSO" in df.columns else set()))
    base = df[cols].dropna()
    if "CO_CURSO" in base.columns:
        base = base.sort_values("CO_CURSO")
    base = base.reset_index(drop=True).round(10)
    linhas = [",".join(cols)]
    for tupla in base.itertuples(index=False, name=None):
        linhas.append(",".join(_celula(x) for x in tupla))
    return "\n".join(linhas) + "\n"


def hash_dataframe(df: pd.DataFrame, cols: List[str]) -> str:
    """SHA-256 (UTF-8) do texto canônico de `texto_para_hash`."""
    return hashlib.sha256(texto_para_hash(df, cols).encode("utf-8")).hexdigest()


def commit_codigo() -> str:
    """Versão exata do código: variável de ambiente do deploy, git local, ou "desconhecido"."""
    for var in ("GIT_COMMIT", "RENDER_GIT_COMMIT", "VERCEL_GIT_COMMIT_SHA", "SOURCE_VERSION"):
        v = os.environ.get(var, "").strip()
        if v:
            return v[:12]
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short=12", "HEAD"], cwd=os.path.dirname(os.path.abspath(__file__)),
            capture_output=True, text=True, timeout=5)
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except Exception:
        pass
    return "desconhecido"


def versoes() -> dict:
    import numpy
    import patsy
    import scipy
    import shap
    import statsmodels
    return {
        "python":      platform.python_version(),
        "pandas":      pd.__version__,
        "numpy":       numpy.__version__,
        "statsmodels": statsmodels.__version__,
        "scipy":       scipy.__version__,
        "shap":        shap.__version__,
        "patsy":       patsy.__version__,
        "commit":      commit_codigo(),
    }


def descrever_aleatoriedade(n_obs: int) -> Optional[str]:
    """
    A única etapa estocástica do pipeline é a amostragem do Shapiro-Wilk
    (modules/residuals.py), que só ocorre para n > 5000. Abaixo disso, nenhuma
    semente é usada e declarar uma no relatório seria enganoso.
    """
    if n_obs > _SHAPIRO_MAX_N:
        return f"seed 42 — amostragem de {_SHAPIRO_MAX_N} resíduos para o Shapiro-Wilk (n > {_SHAPIRO_MAX_N})"
    return None
