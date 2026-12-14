# -*- coding: utf-8 -*-
"""Auditoria (somente leitura) do tipo de inscrição nos microdados brutos do recorte do ENADE-Time.

Pergunta: a base consolidada (24.967 inscrições) mistura concluintes e ingressantes? Reproduz o filtro do ETL
(enade_time/scripts/02_processar_microdados_enade.py: CO_REGIAO_CURSO em {1,2} e CO_GRUPO em {40,4004} no arq1) e conta, por
edição, as linhas do arq1 por TP_INSCRICAO (0 = Concluinte, 1 = Ingressante, segundo os dicionários do INEP de 2005 e
2008; de 2011 em diante o dicionário só define 0 = Concluinte). Para os cursos do recorte, calcula a média de NT_GER,
NT_FG e NT_CE por tipo no arq3 (valores válidos), para dimensionar o efeito sobre as médias do artefato.

Só biblioteca padrão. Não escreve nada nos diretórios do projeto ENADE.
Uso: python auditar_tipo_inscricao.py --raiz <pasta dos microdados do INEP> [--saida caminho.md]
"""
import argparse
import csv
import glob
import json
import sys
from collections import Counter, defaultdict

ANOS = (2005, 2008, 2011, 2014, 2017, 2021)
REGIOES = {1, 2}
GRUPOS = {40, 4004}
NOTAS = ("NT_GER", "NT_FG", "NT_CE")
SENTINELAS = {"", ".", "NA", "N/A", "nan", "NaN", "NAN", "null", "Null", "NULL", "None", "none"}


def localizar(raiz, ano, n):
    # a extensão varia entre edições (o arq3 de 2017 é .csv); o ETL aceita qualquer uma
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


def linhas(caminho):
    enc = abrir(caminho)
    with open(caminho, encoding=enc, newline="") as f:
        leitor = csv.DictReader(f, delimiter=";")
        for linha in leitor:
            yield linha


def auditar(raiz):
    saida = {}
    for ano in ANOS:
        arq1, arq3 = localizar(raiz, ano, 1), localizar(raiz, ano, 3)
        if not arq1 or not arq3:
            saida[ano] = {"erro": f"arquivo não encontrado (arq1={arq1}, arq3={arq3})"}
            continue
        total = 0
        recorte = Counter()
        cursos = defaultdict(set)
        tem_tipo = None
        peso_presente = None
        for linha in linhas(arq1):
            total += 1
            if tem_tipo is None:
                tem_tipo = "TP_INSCRICAO" in linha
                peso_presente = "PESO_AMOSTRA" in linha
            if inteiro(linha.get("CO_REGIAO_CURSO")) in REGIOES and inteiro(linha.get("CO_GRUPO")) in GRUPOS:
                tipo = inteiro(linha.get("TP_INSCRICAO")) if tem_tipo else None
                recorte[tipo] += 1
                cursos[tipo].add(inteiro(linha.get("CO_CURSO")))
        todos_cursos = set().union(*cursos.values()) if cursos else set()

        soma = defaultdict(lambda: defaultdict(float))
        qtd = defaultdict(lambda: defaultdict(int))
        arq3_tem_tipo = None
        n_arq3 = 0
        for linha in linhas(arq3):
            n_arq3 += 1
            if arq3_tem_tipo is None:
                arq3_tem_tipo = "TP_INSCRICAO" in linha
            if inteiro(linha.get("CO_CURSO")) not in todos_cursos:
                continue
            tipo = inteiro(linha.get("TP_INSCRICAO")) if arq3_tem_tipo else None
            for nota in NOTAS:
                valor = decimal(linha.get(nota))
                if valor is not None:
                    soma[tipo][nota] += valor
                    qtd[tipo][nota] += 1
        saida[ano] = {
            "arq1_linhas": total,
            "arq1_tem_TP_INSCRICAO": bool(tem_tipo),
            "arq1_tem_PESO_AMOSTRA": bool(peso_presente),
            "recorte_linhas": sum(recorte.values()),
            "recorte_por_tipo": {("sem coluna" if k is None else str(k)): v for k, v in sorted(recorte.items(), key=lambda kv: (kv[0] is None, kv[0]))},
            "cursos_do_recorte": len(todos_cursos),
            "cursos_com_ingressante": len(cursos.get(1, set())),
            "cursos_com_concluinte": len(cursos.get(0, set())),
            "arq3_linhas": n_arq3,
            "arq3_tem_TP_INSCRICAO": bool(arq3_tem_tipo),
            "notas_por_tipo": {
                ("sem coluna" if t is None else str(t)): {
                    n: {"validos": qtd[t][n], "media": round(soma[t][n] / qtd[t][n], 4) if qtd[t][n] else None} for n in NOTAS
                }
                for t in sorted(qtd, key=lambda k: (k is None, k))
            },
        }
    return saida


def para_markdown(dados):
    md = ["# Auditoria do tipo de inscrição (TP_INSCRICAO) no recorte do ENADE-Time", ""]
    md += ["Gerado por `ferramentas/auditar_tipo_inscricao.py` (somente leitura dos microdados brutos). Filtro do ETL:",
           "`CO_REGIAO_CURSO` ∈ {1, 2} e `CO_GRUPO` ∈ {40, 4004} no arq1. Dicionários do INEP: 2005 e 2008 definem",
           "`TP_INSCRICAO` 0 = Concluinte e 1 = Ingressante; 2011 a 2021 só definem 0 = Concluinte.", ""]
    md += ["| Edição | Linhas do recorte (arq1) | Concluintes (0) | Ingressantes (1) | Cursos | Cursos com ingressante |",
           "|---|--:|--:|--:|--:|--:|"]
    for ano, d in dados.items():
        if "erro" in d:
            md.append(f"| {ano} | erro: {d['erro']} | | | | |")
            continue
        t = d["recorte_por_tipo"]
        conc = t.get("0", "—") if d["arq1_tem_TP_INSCRICAO"] else "sem coluna"
        ingr = t.get("1", 0) if d["arq1_tem_TP_INSCRICAO"] else "sem coluna"
        md.append(f"| {ano} | {d['recorte_linhas']:,} | {conc if isinstance(conc, str) else f'{conc:,}'} | "
                  f"{ingr if isinstance(ingr, str) else f'{ingr:,}'} | {d['cursos_do_recorte']} | {d['cursos_com_ingressante']} |".replace(",", "."))
    md += ["", "## Médias das notas por tipo, nos cursos do recorte (arq3, valores válidos)", ""]
    md += ["| Edição | Tipo | NT_GER válidos | NT_GER média | NT_FG média | NT_CE média |", "|---|---|--:|--:|--:|--:|"]
    for ano, d in dados.items():
        if "erro" in d:
            continue
        for tipo, notas in d["notas_por_tipo"].items():
            rotulo = {"0": "Concluinte", "1": "Ingressante", "sem coluna": "(sem coluna no arq3)"}.get(tipo, tipo)
            md.append(f"| {ano} | {rotulo} | {notas['NT_GER']['validos']:,} | {notas['NT_GER']['media']} | {notas['NT_FG']['media']} | {notas['NT_CE']['media']} |".replace(",", "."))
    md += ["", "```json", json.dumps(dados, ensure_ascii=False, indent=1), "```", ""]
    return "\n".join(md)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--raiz", required=True, help="pasta dos microdados brutos do INEP (somente leitura)")
    ap.add_argument("--saida", default=None)
    args = ap.parse_args()
    texto = para_markdown(auditar(args.raiz))
    if args.saida:
        with open(args.saida, "w", encoding="utf-8") as f:
            f.write(texto)
        print("escrito:", args.saida)
    print(texto)
