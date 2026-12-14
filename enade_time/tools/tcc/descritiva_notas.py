# -*- coding: utf-8 -*-
"""Estatística descritiva das notas do ENADE-Time (seção 4.2 do artigo), por edição.

Duas fontes, sem nenhum número digitado à mão:

  A) curso-ano: API pública do ENADE-Time (/analises/registros, paginada) reduzida a um registro por par
     edição-curso. As notas da base são médias de curso (NT_GER, NT_FG, NT_CE) repetidas em cada inscrição; a unidade
     analítica é o curso-ano, sem ponderação por inscritos. Medidas por edição: n, média, desvio-padrão e variância
     amostrais (divisor n-1), coeficiente de variação, mínimo, Q1, mediana, Q3, máximo, IQR e valores atípicos pela
     regra de 1,5 x IQR. Quartis por interpolação linear (statistics.quantiles, method="inclusive").
  B) individual: microdados brutos do INEP (somente leitura), com o mesmo recorte do ETL (CO_REGIAO_CURSO em {1, 2} e
     CO_GRUPO em {40, 4004} no arq1; notas do arq3 dos cursos retidos). A lógica de leitura (localização dos
     arquivos, codificação, separador, vírgula decimal, nota válida) é a de auditar_tipo_inscricao.py.
     Em 2005 e 2008 separa concluintes (TP_INSCRICAO 0) e ingressantes (1). Reproduz a Tabela 5 do artigo.

Conferências registradas no JSON (e a execução termina com código 1 se alguma falhar): contagens da Tabela 1 e da
Tabela 5, concordância entre as médias de curso dos microdados e as da API, e (opcional) concordância com a prévia.

Saídas: descritiva_<data>.json e descritiva_<data>.md em --saida-dir, e curso_ano_api_<data>.csv (insumo da Figura 4).
Determinístico: sem aleatoriedade e sem data/hora de execução nas saídas.

Uso (em ambiente isolado, com -I):
  python -I descritiva_notas.py --raiz <pasta dos microdados do INEP> --saida-dir <pasta de saída> \\
         --data 2026-11-25 [--registros-cache registros.json] [--sem-bruto] [--previa-csv ...] [--previa-txt ...]
Só biblioteca padrão (Python 3.12 ou superior, por causa de statistics.correlation(method="ranked")).
"""
import argparse
import csv
import glob
import hashlib
import io
import json
import os
import statistics as st
import sys
import urllib.request
from collections import Counter, defaultdict

ANOS = (2005, 2008, 2011, 2014, 2017, 2021)
REGIOES = {1, 2}
GRUPOS = {40, 4004}
NOTAS = ("NT_GER", "NT_FG", "NT_CE")
CHAVE_API = {"NT_GER": "media_nt_ger", "NT_FG": "media_nt_fg", "NT_CE": "media_nt_ce"}
CHAVE_CSV = {"NT_GER": "ger", "NT_FG": "fg", "NT_CE": "ce"}
SENTINELAS = {"", ".", "NA", "N/A", "nan", "NaN", "NAN", "null", "Null", "NULL", "None", "none"}
API_BASE = "https://enadex.org/api/enade-time"
USER_AGENT = "tcc-enade-time-analise/1.0"
PUBLICA, PRIVADA = {1, 2, 3}, {4, 5}
REGIAO_NOME = {1: "Norte", 2: "Nordeste"}
CATEGORIA_NOME = {1: "Pública Federal", 2: "Pública Estadual", 3: "Pública Municipal",
                  4: "Privada com fins lucrativos", 5: "Privada sem fins lucrativos", 7: "Especial"}

# Valores publicados no artigo, usados só como conferência (nunca entram nas tabelas).
TABELA1 = {2005: dict(insc=5748, conc=2095, ingr=3653, cursos=112), 2008: dict(insc=8740, conc=3077, ingr=5663, cursos=165),
           2011: dict(insc=2463, cursos=81), 2014: dict(insc=2388, cursos=68), 2017: dict(insc=2537, cursos=74),
           2021: dict(insc=3091, cursos=82)}
TABELA5 = {(2005, "0"): (1834, 40.00, 59.41, 33.53), (2005, "1"): (2669, 29.69, 52.78, 22.00),
           (2008, "0"): (2730, 35.62, 50.23, 30.74), (2008, "1"): (3959, 29.63, 46.52, 23.99)}


# ---------------------------------------------------------------------------------------------------------------
# Fonte A: API
# ---------------------------------------------------------------------------------------------------------------
def http_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.load(r)


def obter_registros(cache):
    """Lê o cache JSON se existir; senão baixa da API (page_size=1000) e grava o cache, se pedido."""
    if cache and os.path.exists(cache):
        with open(cache, encoding="utf-8") as f:
            d = json.load(f)
        return d["registros"], d["total"], d["dims"], f"cache:{os.path.basename(cache)}"
    p1 = http_json(f"{API_BASE}/analises/registros?page=1&page_size=1000")
    regs = list(p1["items"])
    for pg in range(2, p1["total_pages"] + 1):
        regs += http_json(f"{API_BASE}/analises/registros?page={pg}&page_size=1000")["items"]
    dims = {k: http_json(f"{API_BASE}/dim/{k}") for k in ("categorias-adm", "organizacoes-academicas", "regioes")}
    if cache:
        with open(cache, "w", encoding="utf-8") as f:
            json.dump({"total": p1["total"], "registros": regs, "dims": dims}, f, ensure_ascii=False)
    return regs, p1["total"], dims, "api"


def reduzir_curso_ano(regs):
    """Um registro por (edição, curso); confere que as colunas da base são função do par."""
    grupos = defaultdict(list)
    for r in regs:
        grupos[(r["nu_ano"], r["co_curso"])].append(r)
    campos = ("media_nt_ger", "media_nt_fg", "media_nt_ce", "co_regiao_curso", "co_categad", "co_orgacad", "co_ies",
              "co_uf_curso", "co_grupo")
    divergentes = 0
    saida = []
    for (ano, curso), rs in sorted(grupos.items()):
        if len({tuple(x[c] for x in [r] for c in campos) for r in rs}) > 1:
            divergentes += 1
        r = rs[0]
        saida.append({"ano": ano, "curso": curso, "inscricoes": len(rs), "regiao": r["co_regiao_curso"],
                      "uf": r["co_uf_curso"], "categad": r["co_categad"], "orgacad": r["co_orgacad"],
                      "ies": r["co_ies"], "grupo": r["co_grupo"],
                      "ger": r["media_nt_ger"], "fg": r["media_nt_fg"], "ce": r["media_nt_ce"]})
    return saida, divergentes


CSV_CAMPOS = ["ano", "curso", "inscricoes", "regiao", "uf", "categad", "orgacad", "ger", "fg", "ce"]


def csv_curso_ano(ca):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_CAMPOS, extrasaction="ignore", lineterminator="\r\n")
    w.writeheader()
    w.writerows(ca)
    return buf.getvalue()


# ---------------------------------------------------------------------------------------------------------------
# Estatística
# ---------------------------------------------------------------------------------------------------------------
def r6(x):
    return None if x is None else round(x, 6)


def descrever(valores, atipicos=True):
    """Medidas descritivas de uma lista (None ignorado). DP e variância amostrais (n-1); quartis por interpolação
    linear (statistics.quantiles, method="inclusive"); atípicos fora de [Q1 - 1,5 IQR, Q3 + 1,5 IQR]."""
    v = sorted(x for x in valores if x is not None)
    n = len(v)
    if n == 0:
        return {"n": 0}
    media = st.mean(v)
    if n < 2:
        return {"n": n, "media": r6(media)}
    q1, med, q3 = st.quantiles(v, n=4, method="inclusive")
    dp, var = st.stdev(v), st.variance(v)
    d = {"n": n, "media": media, "dp": dp, "variancia": var, "cv_pct": 100 * dp / media if media else None,
         "minimo": v[0], "q1": q1, "mediana": med, "q3": q3, "maximo": v[-1], "iqr": q3 - q1}
    if atipicos:
        d["cerca_inferior"], d["cerca_superior"] = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)
        d["atipicos_baixos"] = [x for x in v if x < d["cerca_inferior"]]
        d["atipicos_altos"] = [x for x in v if x > d["cerca_superior"]]
        d["n_atipicos"] = len(d["atipicos_baixos"]) + len(d["atipicos_altos"])
    return {k: (r6(x) if isinstance(x, float) else [r6(y) for y in x] if isinstance(x, list) else x) for k, x in d.items()}


def correlacoes(x, y):
    try:
        return {"n": len(x), "pearson": r6(st.correlation(x, y)), "spearman": r6(st.correlation(x, y, method="ranked"))}
    except (st.StatisticsError, ValueError):
        return {"n": len(x), "pearson": None, "spearman": None}


# ---------------------------------------------------------------------------------------------------------------
# Fonte B: microdados brutos (mesma lógica de ferramentas/auditar_tipo_inscricao.py)
# ---------------------------------------------------------------------------------------------------------------
def localizar(raiz, ano, n):
    achados = sorted(glob.glob(f"{raiz}/microdados_enade_{ano}*/**/microdados{ano}_arq{n}.*", recursive=True))
    return achados[0] if achados else None


def abrir(caminho):
    for enc in ("utf-8", "latin-1"):
        try:
            with open(caminho, encoding=enc, newline="") as f:
                f.readline()
                f.seek(0)
                return enc
        except UnicodeDecodeError:
            continue
    return "latin-1"


def inteiro(texto):
    texto = (texto or "").strip().strip('"').strip("'")
    if texto in SENTINELAS:
        return None
    try:
        return int(float(texto.replace(",", ".")))
    except ValueError:
        return None


def decimal(texto):
    texto = (texto or "").strip().strip('"').strip("'")
    if texto in SENTINELAS:
        return None
    try:
        return float(texto.replace(",", "."))
    except ValueError:
        return None


def ler_colunas(caminho, colunas):
    """Gera listas com as colunas pedidas (None se a coluna não existe no arquivo). Retorna também o cabeçalho."""
    enc = abrir(caminho)
    with open(caminho, encoding=enc, newline="") as f:
        leitor = csv.reader(f, delimiter=";")
        cab = [c.strip().strip('"').lstrip("\ufeff") for c in next(leitor)]
        pos = [cab.index(c) if c in cab else None for c in colunas]
        yield cab
        for linha in leitor:
            yield [linha[p] if p is not None and p < len(linha) else None for p in pos]


def ler_bruto(raiz):
    """Por edição: contagens do arq1 do recorte e, do arq3, as notas individuais dos cursos retidos.
    Retorna {ano: {info, cursos: {curso: {tipo: {"ins": n, "NT_GER": [...], ...}}}}}."""
    saida = {}
    for ano in ANOS:
        arq1, arq3 = localizar(raiz, ano, 1), localizar(raiz, ano, 3)
        if not arq1 or not arq3:
            raise SystemExit(f"arquivo não encontrado em {ano}: arq1={arq1} arq3={arq3}")
        ins = defaultdict(Counter)  # curso -> Counter(tipo) das inscrições do arq1 no recorte
        total1 = 0
        it = ler_colunas(arq1, ("CO_REGIAO_CURSO", "CO_GRUPO", "CO_CURSO", "TP_INSCRICAO"))
        cab1 = next(it)
        tem_tipo1 = "TP_INSCRICAO" in cab1
        for reg, grp, cur, tp in it:
            total1 += 1
            if inteiro(reg) in REGIOES and inteiro(grp) in GRUPOS:
                ins[inteiro(cur)][str(inteiro(tp)) if tem_tipo1 else "NA"] += 1
        cursos = {c: {"ins": dict(cnt), "notas": defaultdict(lambda: {n: [] for n in NOTAS})} for c, cnt in ins.items()}
        it = ler_colunas(arq3, ("CO_CURSO", "TP_INSCRICAO") + NOTAS)
        cab3 = next(it)
        tem_tipo3 = "TP_INSCRICAO" in cab3
        total3 = 0
        for cur, tp, *vals in it:
            total3 += 1
            c = inteiro(cur)
            if c not in cursos:
                continue
            tipo = str(inteiro(tp)) if tem_tipo3 else "NA"
            for nome, val in zip(NOTAS, vals):
                x = decimal(val)
                if x is not None:
                    cursos[c]["notas"][tipo][nome].append(x)
        saida[ano] = {"arq1": os.path.basename(arq1), "arq3": os.path.basename(arq3), "linhas_arq1": total1,
                      "linhas_arq3": total3, "tem_tipo_arq1": tem_tipo1, "tem_tipo_arq3": tem_tipo3, "cursos": cursos}
    return saida


def agrupar_individuais(bruto_ano):
    """Notas individuais por grupo: 'todos' e, quando há TP_INSCRICAO, por tipo."""
    g = defaultdict(lambda: {n: [] for n in NOTAS})  # chaves: "todos" e cada TP_INSCRICAO
    for info in bruto_ano["cursos"].values():
        for tipo, notas in info["notas"].items():
            for n in NOTAS:
                g["todos"][n].extend(notas[n])
                if tipo != "NA":
                    g[tipo][n].extend(notas[n])
    return g


# ---------------------------------------------------------------------------------------------------------------
# Análises
# ---------------------------------------------------------------------------------------------------------------
def grupo_categoria(c):
    return "Pública" if c in PUBLICA else "Privada" if c in PRIVADA else "Outras"


def analise_curso_ano(ca):
    res = {"por_edicao": {}, "regiao": {}, "categoria": {}, "outras_categorias": {}}
    for ano in ANOS:
        sel = [x for x in ca if x["ano"] == ano]
        res["por_edicao"][ano] = {n: descrever([x[CHAVE_CSV[n]] for x in sel]) for n in NOTAS}
        res["por_edicao"][ano]["cursos_total"] = len(sel)
        res["por_edicao"][ano]["inscricoes_total"] = sum(x["inscricoes"] for x in sel)
        res["por_edicao"][ano]["cursos_sem_nota"] = sum(1 for x in sel if x["ger"] is None)
        res["por_edicao"][ano]["inscricoes_sem_nota"] = sum(x["inscricoes"] for x in sel if x["ger"] is None)
        res["regiao"][ano] = {REGIAO_NOME[r]: descrever([x["ger"] for x in sel if x["regiao"] == r], atipicos=False)
                              for r in sorted(REGIOES)}
        res["categoria"][ano] = {g: descrever([x["ger"] for x in sel if grupo_categoria(x["categad"]) == g], atipicos=False)
                                 for g in ("Pública", "Privada")}
        res["outras_categorias"][ano] = {
            CATEGORIA_NOME.get(c, str(c)): descrever([x["ger"] for x in sel if x["categad"] == c], atipicos=False)
            for c in sorted({x["categad"] for x in sel if grupo_categoria(x["categad"]) == "Outras"})}
    return res


def analise_individual(bruto):
    res = {}
    for ano, b in bruto.items():
        g = agrupar_individuais(b)
        rot = {"todos": "todos os inscritos do recorte", "0": "concluintes (TP_INSCRICAO 0)", "1": "ingressantes (TP_INSCRICAO 1)"}
        res[ano] = {"tem_tipo_inscricao": b["tem_tipo_arq3"],
                    "grupos": {k: {"rotulo": rot.get(k, f"TP_INSCRICAO {k}"),
                                   **{n: {**descrever(v[n], atipicos=False), "zeros": sum(1 for x in v[n] if x == 0)} for n in NOTAS},
                                   "fora_da_escala_0_100": sum(1 for n in NOTAS for x in v[n] if x < 0 or x > 100)}
                               for k, v in sorted(g.items(), key=lambda kv: (kv[0] != "todos", kv[0]))}}
    return res


def curso_bruto(bruto):
    """Resumo por (ano, curso) dos microdados: inscrições, composição, médias de curso (todos e só concluintes)."""
    out = {}
    for ano, b in bruto.items():
        for c, info in b["cursos"].items():
            ins = info["ins"]
            notas = info["notas"]
            ger_validas = {t: len(v["NT_GER"]) for t, v in notas.items()}
            todos = {n: [x for v in notas.values() for x in v[n]] for n in NOTAS}
            reg = {"inscricoes_arq1": sum(ins.values()), "ingressantes_arq1": ins.get("1", 0), "concluintes_arq1": ins.get("0", 0),
                   "ger_validas": sum(ger_validas.values()), "ger_validas_ingressantes": ger_validas.get("1", 0),
                   "ger_validas_concluintes": ger_validas.get("0", 0),
                   "ger_zeros": sum(1 for x in todos["NT_GER"] if x == 0),
                   "media": {n: (st.fmean(todos[n]) if todos[n] else None) for n in NOTAS}}
            if b["tem_tipo_arq3"]:
                conc = notas.get("0")
                reg["media_concluintes"] = {n: (st.fmean(conc[n]) if conc and conc[n] else None) for n in NOTAS}
                reg["prop_ingr_arq1"] = reg["ingressantes_arq1"] / reg["inscricoes_arq1"] if reg["inscricoes_arq1"] else None
                reg["prop_ingr_validas"] = (reg["ger_validas_ingressantes"] / reg["ger_validas"]) if reg["ger_validas"] else None
            out[(ano, c)] = reg
    return out


def lista_atipicos(ca, descr, cb):
    """Cursos-ano atípicos (1,5 IQR) em NT_GER, NT_FG ou NT_CE, com a composição por tipo de inscrição em 2005 e 2008."""
    saida = []
    for x in ca:
        flags = []
        for n in NOTAS:
            d = descr["por_edicao"][x["ano"]][n]
            v = x[CHAVE_CSV[n]]
            if v is None or "cerca_inferior" not in d:
                continue
            if v < d["cerca_inferior"]:
                flags.append({"nota": n, "lado": "baixo"})
            elif v > d["cerca_superior"]:
                flags.append({"nota": n, "lado": "alto"})
        if not flags:
            continue
        reg = {"ano": x["ano"], "curso": x["curso"], "inscricoes": x["inscricoes"], "regiao": REGIAO_NOME.get(x["regiao"]),
               "categoria": CATEGORIA_NOME.get(x["categad"], str(x["categad"])),
               "NT_GER": x["ger"], "NT_FG": x["fg"], "NT_CE": x["ce"], "atipico_em": flags}
        b = cb.get((x["ano"], x["curso"]))
        if b:
            reg.update({"notas_validas_ger": b["ger_validas"], "notas_ger_zero": b["ger_zeros"]})
        if b and "prop_ingr_arq1" in b:
            reg.update({"prop_ingressantes_inscricoes": r6(b["prop_ingr_arq1"]), "ingressantes_arq1": b["ingressantes_arq1"],
                        "concluintes_arq1": b["concluintes_arq1"],
                        "prop_ingressantes_notas_validas": r6(b["prop_ingr_validas"])})
        saida.append(reg)
    return saida


FAIXAS = (("só concluintes (0 %)", lambda p: p == 0), ("de 0 a 50 % de ingressantes", lambda p: 0 < p <= 0.5),
          ("de 50 a 100 % de ingressantes", lambda p: 0.5 < p < 1), ("só ingressantes (100 %)", lambda p: p == 1))


def ingressantes_x_notas(ca, cb):
    """2005 e 2008: relação, entre cursos, da proporção de ingressantes (nas notas válidas de NT_GER) com as notas."""
    res = {}
    for ano in (2005, 2008):
        linhas = []
        for x in ca:
            b = cb.get((ano, x["curso"])) if x["ano"] == ano else None
            if b and x["ger"] is not None and b.get("prop_ingr_validas") is not None:
                linhas.append((b["prop_ingr_validas"], x))
        corr = {n: correlacoes([p for p, _ in linhas], [x[CHAVE_CSV[n]] for _, x in linhas]) for n in NOTAS}
        faixas = []
        for rotulo, teste in FAIXAS:
            sel = [x for p, x in linhas if teste(p)]
            faixas.append({"faixa": rotulo, "n_cursos": len(sel),
                           **{n: r6(st.fmean([x[CHAVE_CSV[n]] for x in sel])) if sel else None for n in NOTAS}})
        res[ano] = {"cursos_com_nota": len(linhas), "correlacao_com_prop_ingressantes": corr, "faixas": faixas}
    return res


def sensibilidade_concluintes(ca, cb):
    """2005 e 2008: distribuição das médias de curso de NT_GER calculadas só com concluintes (o que a v1.2 daria)."""
    res = {}
    for ano in (2005, 2008):
        v, mistura, nconc = [], [], []
        for x in ca:
            b = cb.get((ano, x["curso"])) if x["ano"] == ano else None
            if b and b.get("media_concluintes") and b["media_concluintes"]["NT_GER"] is not None and x["ger"] is not None:
                v.append(b["media_concluintes"]["NT_GER"])
                mistura.append(x["ger"])  # média de curso da base (mistura) dos mesmos cursos
                nconc.append(b["ger_validas_concluintes"])
        res[ano] = {"NT_GER_media_de_curso_so_concluintes": descrever(v),
                    "NT_GER_media_de_curso_mistura_mesmos_cursos": descrever(mistura),
                    "concluintes_com_nota_por_curso": {"mediana": st.median(nconc) if nconc else None,
                                                       "minimo": min(nconc) if nconc else None, "maximo": max(nconc) if nconc else None}}
    return res


def conferir_api_x_bruto(ca, cb):
    """Médias de curso e inscrições da API contra as recalculadas dos microdados (tolerância do arredondamento da API)."""
    n_ok = n_div = n_nulo_ok = 0
    divergencias = []
    for x in ca:
        b = cb.get((x["ano"], x["curso"]))
        if b is None:
            divergencias.append({"ano": x["ano"], "curso": x["curso"], "motivo": "curso ausente nos microdados"})
            continue
        problemas = []
        if x["inscricoes"] != b["inscricoes_arq1"]:
            problemas.append(f"inscrições API {x['inscricoes']} x arq1 {b['inscricoes_arq1']}")
        for n in NOTAS:
            api, bru = x[CHAVE_CSV[n]], b["media"][n]
            if (api is None) != (bru is None) or (api is not None and abs(api - bru) > 6e-5):
                problemas.append(f"{n}: API {api} x bruto {bru}")
        if problemas:
            n_div += 1
            divergencias.append({"ano": x["ano"], "curso": x["curso"], "motivo": "; ".join(problemas)})
        else:
            n_ok += 1
            n_nulo_ok += 1 if x["ger"] is None else 0
    return {"pares_conferidos": len(ca), "pares_concordantes": n_ok, "pares_sem_nota_concordantes": n_nulo_ok,
            "pares_divergentes": n_div, "divergencias": divergencias[:50], "tolerancia": 6e-5}


def conferir_previa(ca, previa_csv, previa_txt, descr):
    out = {}
    if previa_csv and os.path.exists(previa_csv):
        with open(previa_csv, encoding="utf-8", newline="") as f:
            linhas = list(csv.DictReader(f))

        def num(s, tipo):
            return None if s == "" else tipo(s)
        prev = [(int(r["ano"]), int(r["curso"]), int(r["inscricoes"]), int(r["regiao"]), int(r["categad"]),
                 num(r["ger"], float), num(r["fg"], float), num(r["ce"], float)) for r in linhas]
        meu = [(x["ano"], x["curso"], x["inscricoes"], x["regiao"], x["categad"], x["ger"], x["fg"], x["ce"]) for x in ca]
        out["csv_curso_ano"] = {"arquivo": os.path.basename(previa_csv), "linhas_previa": len(prev), "linhas_atual": len(meu), "identico": prev == meu}
    if previa_txt and os.path.exists(previa_txt):
        with open(previa_txt, encoding="utf-8") as f:
            texto = f.read().splitlines()
        cab = next((i for i, ln in enumerate(texto) if ln.startswith("| Ano | n | Média")), None)
        compara = []
        if cab is not None:
            for ln in texto[cab + 1: cab + 7]:
                c = [t.strip() for t in ln.strip("|").split("|")]
                ano = int(c[0])
                d = descr["por_edicao"][ano]["NT_GER"]
                mine = [fmt_int(d["n"]), fmt(d["media"]), fmt(d["dp"]), fmt(d["variancia"]), fmt(d["cv_pct"], 1), fmt(d["minimo"]),
                        fmt(d["q1"]), fmt(d["mediana"]), fmt(d["q3"]), fmt(d["maximo"])]
                compara.append({"ano": ano, "previa": c[1:11], "atual": mine, "igual": c[1:11] == mine})
        out["txt_tabela_nt_ger"] = {"arquivo": os.path.basename(previa_txt), "linhas": compara,
                                    "todas_iguais": bool(compara) and all(r["igual"] for r in compara)}
    return out


# ---------------------------------------------------------------------------------------------------------------
# Formatação brasileira e Markdown
# ---------------------------------------------------------------------------------------------------------------
def fmt(x, c=2):
    if x is None:
        return "—"
    return f"{x:,.{c}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_int(n):
    return "—" if n is None else f"{n:,}".replace(",", ".")


def fmt_pct(p, c=1):
    return "—" if p is None else fmt(100 * p, c)


def tabela(cab, linhas, alinh=None):
    alinh = alinh or ["---"] + ["--:"] * (len(cab) - 1)
    return ["| " + " | ".join(cab) + " |", "|" + "|".join(alinh) + "|"] + ["| " + " | ".join(str(c) for c in ln) + " |" for ln in linhas]


def esc(nome):
    """Escapa o sublinhado de NT_GER etc. onde há mais de um por parágrafo ou célula (evita itálico no Markdown)."""
    return nome.replace("_", "\\_")


def lista_valores(vs):
    return "; ".join(fmt(v) for v in vs) if vs else "—"


def para_markdown(R):
    m = R["meta"]
    md = [f"# Estatística descritiva das notas do ENADE-Time ({m['data']})", ""]
    md += [f"Gerado por `ferramentas/estatistica/descritiva_notas.py`. Recorte: Computação (CO_GRUPO 40 em 2005 e 2008; 4004 a partir de 2011), "
           f"regiões Norte e Nordeste, edições {', '.join(str(a) for a in ANOS)}. Formato brasileiro (vírgula decimal, milhar com ponto).", "",
           f"- **Fonte A (curso-ano):** {m['fonte_a']['origem']}; {fmt_int(m['fonte_a']['registros'])} inscrições em "
           f"{fmt_int(m['fonte_a']['pares_curso_ano'])} pares curso-ano; SHA-256 do CSV curso-ano: `{m['fonte_a']['sha256_csv_curso_ano']}`.",
           f"- **Fonte B (individual):** microdados brutos do INEP em `{m['fonte_b']['raiz']}` (somente leitura)." if m["fonte_b"] else "- **Fonte B:** não lida nesta execução (`--sem-bruto`).",
           "- Unidade da Fonte A: **curso-ano**, sem ponderação por inscritos. DP e variância amostrais (n − 1); quartis por interpolação linear "
           "(`statistics.quantiles`, `method=\"inclusive\"`); atípicos fora de [Q1 − 1,5·IQR; Q3 + 1,5·IQR]. Comparações apenas dentro de cada edição.", ""]
    ca = R["curso_ano"]
    md += ["## 1. Curso-ano, por edição e nota (Tabela 6)", ""]
    cab = ["Nota", "Edição", "n", "Média", "DP", "Variância", "CV (%)", "Mín.", "Q1", "Mediana", "Q3", "Máx.", "IQR", "Atípicos"]
    linhas = []
    for n in NOTAS:
        for ano in ANOS:
            d = ca["por_edicao"][ano][n]
            linhas.append([n, ano, fmt_int(d["n"]), fmt(d["media"]), fmt(d["dp"]), fmt(d["variancia"]), fmt(d["cv_pct"], 1),
                           fmt(d["minimo"]), fmt(d["q1"]), fmt(d["mediana"]), fmt(d["q3"]), fmt(d["maximo"]), fmt(d["iqr"]), d["n_atipicos"]])
    md += tabela(cab, linhas, ["---", "---"] + ["--:"] * 12) + [""]
    md += ["Cursos-ano por edição: " + "; ".join(
        f"{ano}: {ca['por_edicao'][ano]['cursos_total']} ({ca['por_edicao'][ano]['cursos_sem_nota']} sem nota, "
        f"{fmt_int(ca['por_edicao'][ano]['inscricoes_sem_nota'])} inscrições)" for ano in ANOS) + ".", ""]
    md += ["### 1.1 Valores atípicos (regra de 1,5 × IQR) por edição e nota", ""]
    linhas = []
    for n in NOTAS:
        for ano in ANOS:
            d = ca["por_edicao"][ano][n]
            linhas.append([n, ano, fmt(d["cerca_inferior"]), fmt(d["cerca_superior"]), d["n_atipicos"],
                           lista_valores(d["atipicos_baixos"]), lista_valores(d["atipicos_altos"])])
    md += tabela(["Nota", "Edição", "Cerca inferior", "Cerca superior", "Atípicos", "Valores abaixo", "Valores acima"], linhas,
                 ["---", "---", "--:", "--:", "--:", "---", "---"]) + [""]

    md += ["## 2. NT_GER por região e por categoria administrativa (Tabela 7)", "",
           "Pública = categorias 1, 2 e 3; Privada = 4 e 5; as demais ficam à parte (n abaixo). DP amostral; “—” = n < 2.", ""]
    cab = ["Edição", "Norte n", "Norte média", "Norte DP", "Nordeste n", "Nordeste média", "Nordeste DP",
           "Pública n", "Pública média", "Pública DP", "Privada n", "Privada média", "Privada DP", "Outras (n)"]
    linhas = []
    for ano in ANOS:
        r, c = ca["regiao"][ano], ca["categoria"][ano]
        outras = ca["outras_categorias"][ano]
        linha = [ano]
        for g in (r["Norte"], r["Nordeste"], c["Pública"], c["Privada"]):
            linha += [fmt_int(g["n"]), fmt(g.get("media")), fmt(g.get("dp"))]
        linha.append("; ".join(f"{k}: {v['n']}" for k, v in outras.items()) if outras else "0")
        linhas.append(linha)
    md += tabela(cab, linhas, ["---"] + ["--:"] * 12 + ["---"]) + [""]
    md += ["Diferenças de média (ponto percentual da escala 0 a 100), só descritivas: " + "; ".join(
        f"{ano}: Nordeste − Norte = {fmt(ca['regiao'][ano]['Nordeste']['media'] - ca['regiao'][ano]['Norte']['media'])}, "
        f"Pública − Privada = {fmt(ca['categoria'][ano]['Pública']['media'] - ca['categoria'][ano]['Privada']['media'])}"
        for ano in ANOS) + ".", ""]

    ind = R.get("individual")
    if ind:
        md += ["## 3. Individual (microdados brutos), por edição (Tabela 8)", "",
               "Todos os inscritos do recorte com nota válida (mesmo recorte do ETL; sem o peso amostral). De 2011 em diante o dicionário só define "
               "concluinte; em 2005 e 2008 há separação por `TP_INSCRICAO`. DP amostral (n − 1); quartis por interpolação linear.", ""]
        cab = ["Edição", "Grupo", "Nota", "n válidas", "Média", "DP", "Q1", "Mediana", "Q3", "Notas iguais a 0"]
        linhas = []
        for ano in ANOS:
            for k, g in ind[ano]["grupos"].items():
                for n in NOTAS:
                    d = g[n]
                    linhas.append([ano, g["rotulo"], n, fmt_int(d["n"]), fmt(d.get("media")), fmt(d.get("dp")),
                                   fmt(d.get("q1")), fmt(d.get("mediana")), fmt(d.get("q3")), fmt_int(d["zeros"])])
        md += tabela(cab, linhas, ["---", "---", "---"] + ["--:"] * 7) + [""]
        md += ["### 3.1 Dispersão individual × dispersão entre cursos (NT_GER)", ""]
        linhas = []
        for ano in ANOS:
            gi = ind[ano]["grupos"]["todos"]["NT_GER"]
            dc = ca["por_edicao"][ano]["NT_GER"]
            linhas.append([ano, fmt_int(gi["n"]), fmt(gi["dp"]), fmt_int(dc["n"]), fmt(dc["dp"]), fmt(dc["dp"] / gi["dp"], 2)])
        md += tabela(["Edição", "n individual", "DP individual", "n cursos", "DP entre cursos", "DP entre cursos / DP individual"], linhas) + [""]
        md += ["### 3.2 Conferência com a Tabela 5 do artigo", ""]
        linhas = []
        for c in R["conferencias"]:
            if c["grupo"] == "tabela5":
                linhas.append([c["descricao"], c["esperado"], c["obtido"], "ok" if c["ok"] else "**DIVERGE**"])
        md += tabela(["Item", "Artigo", "Calculado", "Resultado"], linhas, ["---", "---", "---", "---"]) + [""]

    if R.get("atipicos_curso_ano") is not None:
        md += ["## 4. Valores atípicos curso-ano (cursos fora das cercas de 1,5 × IQR em alguma nota)", "",
               "“↓” abaixo da cerca inferior; “↑” acima da superior. Em 2005 e 2008, % de ingressantes dos microdados: entre as inscrições do arq1 "
               "(coluna “% ingr. insc.”) e entre as notas válidas de NT_GER que formam a média do curso (“% ingr. notas”).", ""]
        cab = ["Edição", "Curso", "Inscrições", "NT_GER", "NT_FG", "NT_CE", "Atípico em", "Região", "Categoria", "% ingr. insc.", "% ingr. notas",
               "Notas NT_GER válidas", "Dessas, iguais a 0"]
        linhas = []
        for a in R["atipicos_curso_ano"]:
            fl = ", ".join(f"{esc(f['nota'])}{'↓' if f['lado'] == 'baixo' else '↑'}" for f in a["atipico_em"])
            linhas.append([a["ano"], a["curso"], a["inscricoes"], fmt(a["NT_GER"]), fmt(a["NT_FG"]), fmt(a["NT_CE"]), fl, a["regiao"], a["categoria"],
                           fmt_pct(a.get("prop_ingressantes_inscricoes")), fmt_pct(a.get("prop_ingressantes_notas_validas")),
                           a.get("notas_validas_ger", "—"), a.get("notas_ger_zero", "—")])
        md += tabela(cab, linhas, ["---", "---", "--:", "--:", "--:", "--:", "---", "---", "---", "--:", "--:", "--:", "--:"]) + [""]
        md += [f"Total: {len(R['atipicos_curso_ano'])} cursos-ano atípicos em pelo menos uma nota ("
               + "; ".join(f"{ano}: {sum(1 for a in R['atipicos_curso_ano'] if a['ano'] == ano)}" for ano in ANOS) + ").", ""]
        ix = R["ingressantes_x_notas"]
        md += ["### 4.1 Proporção de ingressantes e notas médias dos cursos (2005 e 2008; todos os cursos com nota)", "",
               "Proporção = ingressantes entre as notas válidas de NT_GER do curso. Correlações (Pearson e Spearman) entre cursos; descritivas.", ""]
        for ano in (2005, 2008):
            d = ix[ano]
            md += [f"**{ano}** ({d['cursos_com_nota']} cursos-ano com nota). Correlação com a proporção de ingressantes: " + "; ".join(
                f"{esc(n)}: Pearson {fmt(d['correlacao_com_prop_ingressantes'][n]['pearson'])}, Spearman {fmt(d['correlacao_com_prop_ingressantes'][n]['spearman'])}"
                for n in NOTAS) + ".", ""]
            md += tabela(["Faixa", "Cursos", "NT_GER média", "NT_FG média", "NT_CE média"],
                         [[f["faixa"], f["n_cursos"], fmt(f["NT_GER"]), fmt(f["NT_FG"]), fmt(f["NT_CE"])] for f in d["faixas"]]) + [""]
        sc = R["sensibilidade_concluintes"]
        md += ["### 4.2 Complementar: NT_GER por curso só com concluintes (2005 e 2008)", "",
               "Média de curso recalculada dos microdados só com as notas válidas de concluintes; cursos sem concluinte com nota ficam fora. "
               "Não é a base v1.2 do ETL: é a mesma ideia calculada aqui, para dimensionar o efeito da mistura sobre a dispersão.", ""]
        linhas = []
        for ano in (2005, 2008):
            d, k = sc[ano]["NT_GER_media_de_curso_so_concluintes"], sc[ano]["concluintes_com_nota_por_curso"]
            m0 = ca["por_edicao"][ano]["NT_GER"]
            mm = sc[ano]["NT_GER_media_de_curso_mistura_mesmos_cursos"]
            linhas.append([ano, "mistura, todos os cursos (Tabela 6)", fmt_int(m0["n"]), fmt(m0["media"]), fmt(m0["dp"]), fmt(m0["cv_pct"], 1), "—"])
            linhas.append([ano, "mistura, só os cursos com concluinte com nota", fmt_int(mm["n"]), fmt(mm["media"]), fmt(mm["dp"]), fmt(mm["cv_pct"], 1), "—"])
            linhas.append([ano, "só concluintes, mesmos cursos", fmt_int(d["n"]), fmt(d["media"]), fmt(d["dp"]), fmt(d["cv_pct"], 1),
                           f"mediana {fmt(k['mediana'], 1)}; mín. {k['minimo']}; máx. {k['maximo']}"])
        md += tabela(["Edição", "Base", "Cursos", "Média", "DP", "CV (%)", "Concluintes com nota por curso"], linhas,
                     ["---", "---", "--:", "--:", "--:", "--:", "---"]) + [""]

    md += ["## 5. Conferências", ""]
    linhas = [[c["grupo"], c["descricao"], c["esperado"], c["obtido"], "ok" if c["ok"] else "**DIVERGE**"] for c in R["conferencias"]]
    md += tabela(["Grupo", "Item", "Esperado", "Obtido", "Resultado"], linhas, ["---", "---", "---", "---", "---"]) + [""]
    return "\n".join(md)


# ---------------------------------------------------------------------------------------------------------------
# Principal
# ---------------------------------------------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--raiz", required=True, help="pasta dos microdados brutos do INEP (somente leitura)")
    ap.add_argument("--saida-dir", required=True)
    ap.add_argument("--data", default="2026-11-25", help="rótulo de data nos nomes dos arquivos e no relatório")
    ap.add_argument("--registros-cache", default=None, help="JSON com os registros da API: lido se existir, gravado se não")
    ap.add_argument("--sem-bruto", action="store_true", help="não lê os microdados (só curso-ano)")
    ap.add_argument("--previa-csv", default=None)
    ap.add_argument("--previa-txt", default=None)
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    regs, total, dims, origem = obter_registros(a.registros_cache)
    ca, divergentes = reduzir_curso_ano(regs)
    csv_txt = csv_curso_ano(ca)
    sha = hashlib.sha256(csv_txt.encode("utf-8")).hexdigest()
    conf = []

    def conferir(grupo, descricao, esperado, obtido):
        conf.append({"grupo": grupo, "descricao": descricao, "esperado": str(esperado), "obtido": str(obtido), "ok": esperado == obtido})

    conferir("base", "registros da API", 24967, len(regs))
    conferir("base", "total declarado pela API", 24967, total)
    conferir("base", "pares curso-ano", 582, len(ca))
    conferir("base", "pares com colunas divergentes entre as inscrições", 0, divergentes)
    conferir("base", "pares curso-ano com NT_GER válida", 568, sum(1 for x in ca if x["ger"] is not None))
    conferir("base", "pares curso-ano sem nota", 14, sum(1 for x in ca if x["ger"] is None))
    conferir("base", "inscrições sem nota", 192, sum(x["inscricoes"] for x in ca if x["ger"] is None))
    conferir("base", "nulidades coincidentes nas três notas", 0, sum(1 for x in ca if len({x["ger"] is None, x["fg"] is None, x["ce"] is None}) > 1))
    for ano in ANOS:
        sel = [x for x in ca if x["ano"] == ano]
        conferir("tabela1", f"{ano}: inscrições (API)", TABELA1[ano]["insc"], sum(x["inscricoes"] for x in sel))
        conferir("tabela1", f"{ano}: cursos (API)", TABELA1[ano]["cursos"], len(sel))

    descr = analise_curso_ano(ca)
    R = {"meta": {"data": a.data, "script": "ferramentas/estatistica/descritiva_notas.py", "python": sys.version.split()[0],
                  "fonte_a": {"origem": "API pública" if origem == "api" else "cópia local dos registros da API (" + origem.split(":", 1)[1] + ")",
                              "url": API_BASE, "registros": len(regs), "pares_curso_ano": len(ca), "sha256_csv_curso_ano": sha},
                  "fonte_b": None if a.sem_bruto else {"raiz": a.raiz},
                  "metodo": {"dp_variancia": "amostrais, divisor n-1", "quartis": "interpolação linear (statistics.quantiles, method=inclusive)",
                             "atipicos": "fora de [Q1-1,5*IQR; Q3+1,5*IQR]", "cv": "100*DP/média", "unidade_fonte_a": "curso-ano, sem ponderação"}},
         "curso_ano": descr}

    cb = None
    if not a.sem_bruto:
        bruto = ler_bruto(a.raiz)
        R["individual"] = analise_individual(bruto)
        cb = curso_bruto(bruto)
        R["meta"]["fonte_b"]["arquivos"] = {str(ano): {"arq1": b["arq1"], "arq3": b["arq3"], "linhas_arq1": b["linhas_arq1"], "linhas_arq3": b["linhas_arq3"],
                                                       "arq3_tem_TP_INSCRICAO": b["tem_tipo_arq3"]} for ano, b in bruto.items()}
        for ano in ANOS:
            ins = Counter()
            for info in bruto[ano]["cursos"].values():
                ins.update(info["ins"])
            conferir("tabela1", f"{ano}: inscrições do recorte (arq1)", TABELA1[ano]["insc"], sum(ins.values()))
            conferir("tabela1", f"{ano}: cursos do recorte (arq1)", TABELA1[ano]["cursos"], len(bruto[ano]["cursos"]))
            if "conc" in TABELA1[ano]:
                conferir("tabela1", f"{ano}: concluintes (arq1)", TABELA1[ano]["conc"], ins.get("0", 0))
                conferir("tabela1", f"{ano}: ingressantes (arq1)", TABELA1[ano]["ingr"], ins.get("1", 0))
            fora = sum(R["individual"][ano]["grupos"][k]["fora_da_escala_0_100"] for k in R["individual"][ano]["grupos"])
            conferir("escala", f"{ano}: notas individuais fora de 0 a 100", 0, fora)
        for (ano, tipo), (n_esp, ger, fg, ce) in TABELA5.items():
            g = R["individual"][ano]["grupos"][tipo]
            nome = "Concluinte" if tipo == "0" else "Ingressante"
            conferir("tabela5", f"{ano} {nome}: notas válidas de NT_GER", fmt_int(n_esp), fmt_int(g["NT_GER"]["n"]))
            for nota, esp in zip(NOTAS, (ger, fg, ce)):
                conferir("tabela5", f"{ano} {nome}: média de {nota}", fmt(esp), fmt(g[nota]["media"]))
        r_ap = conferir_api_x_bruto(ca, cb)
        R["api_x_bruto"] = r_ap
        conferir("api_x_bruto", "pares cuja inscrição e três médias de curso coincidem (API x microdados)", len(ca), r_ap["pares_concordantes"])
        R["atipicos_curso_ano"] = lista_atipicos(ca, descr, cb)
        R["ingressantes_x_notas"] = ingressantes_x_notas(ca, cb)
        R["sensibilidade_concluintes"] = sensibilidade_concluintes(ca, cb)
    else:
        R["atipicos_curso_ano"] = None

    previa = conferir_previa(ca, a.previa_csv, a.previa_txt, descr)
    if previa:
        R["conferencia_previa"] = previa
        if "csv_curso_ano" in previa:
            conferir("previa", "CSV curso-ano idêntico ao da prévia", True, previa["csv_curso_ano"]["identico"])
        if "txt_tabela_nt_ger" in previa:
            conferir("previa", "tabela de NT_GER idêntica à da prévia (n, média, DP, variância, CV, mín., Q1, mediana, Q3, máx.)", True,
                     previa["txt_tabela_nt_ger"]["todas_iguais"])
    R["conferencias"] = conf

    os.makedirs(a.saida_dir, exist_ok=True)
    base = os.path.join(a.saida_dir, f"descritiva_{a.data}")
    with open(os.path.join(a.saida_dir, f"curso_ano_api_{a.data}.csv"), "w", encoding="utf-8", newline="") as f:
        f.write(csv_txt)
    with open(base + ".json", "w", encoding="utf-8") as f:
        json.dump(R, f, ensure_ascii=False, indent=1)
        f.write("\n")
    with open(base + ".md", "w", encoding="utf-8") as f:
        f.write(para_markdown(R))
        f.write("\n")
    falhas = [c for c in conf if not c["ok"]]
    print(f"conferências: {len(conf) - len(falhas)} ok, {len(falhas)} com divergência")
    for c in falhas:
        print("  DIVERGE:", c["grupo"], c["descricao"], "esperado", c["esperado"], "obtido", c["obtido"])
    print("escrito:", base + ".json", base + ".md", f"curso_ano_api_{a.data}.csv")
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
