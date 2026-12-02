# -*- coding: utf-8 -*-
"""Figura 4 do artigo: boxplot da NT_GER média dos cursos (unidade curso-ano), uma caixa por edição.

Dados: curso_ano_api_<data>.csv (uma linha por par edição-curso, gerado por descritiva_notas.py a
partir da API pública do ENADE-Time). Bigodes em 1,5 x IQR (regra de Tukey); pontos = cursos-ano fora dos bigodes.
Antes de desenhar, confere n, Q1, mediana, Q3 e o número de atípicos de cada edição com o JSON da estatística descritiva
(Tabela 6), do mesmo modo que a Figura 3 confere as medianas com a Tabela 2.
Uso: python figura4_boxplot.py <curso_ano.csv> <descritiva.json> <saida.png>
"""
import csv
import io
import json
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402
from matplotlib.cbook import boxplot_stats  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

entrada, descritiva, saida = sys.argv[1], sys.argv[2], sys.argv[3]
ANOS = (2005, 2008, 2011, 2014, 2017, 2021)
MISTURA = {2005, 2008}  # edições com concluintes e ingressantes na base

valores = {a: [] for a in ANOS}
with io.open(entrada, encoding="utf-8", newline="") as f:
    for linha in csv.DictReader(f):
        if linha["ger"] != "":
            valores[int(linha["ano"])].append(float(linha["ger"]))
ref = json.load(io.open(descritiva, encoding="utf-8"))["curso_ano"]["por_edicao"]

stats = {a: boxplot_stats(valores[a], whis=1.5)[0] for a in ANOS}
for a in ANOS:
    d, s = ref[str(a)]["NT_GER"], stats[a]
    assert len(valores[a]) == d["n"], (a, len(valores[a]), d["n"])
    for chave, jchave in (("q1", "q1"), ("med", "mediana"), ("q3", "q3")):
        assert abs(s[chave] - d[jchave]) < 5e-6, (a, chave, s[chave], d[jchave])
    assert len(s["fliers"]) == d["n_atipicos"], (a, len(s["fliers"]), d["n_atipicos"])
print("n, quartis e atípicos conferem com a Tabela 6")

for arq in (r"C:\Windows\Fonts\times.ttf", r"C:\Windows\Fonts\timesbd.ttf", r"C:\Windows\Fonts\timesi.ttf"):
    try:  # a figura do artigo usa a Times New Roman do Windows; sem ela, o matplotlib cai na serifa padrão
        font_manager.fontManager.addfont(arq)
    except (FileNotFoundError, OSError):
        pass
plt.rcParams.update({
    "font.family": "Times New Roman", "font.size": 10, "axes.labelsize": 10, "legend.fontsize": 9,
    "xtick.labelsize": 9.5, "ytick.labelsize": 9.5, "axes.spines.top": False, "axes.spines.right": False,
    "savefig.dpi": 300,
})

PRETO, CINZA_ESCURO = "#1f1f1f", "#8c8c8c"
FUNDO_CONCLUINTE, FUNDO_MISTURA = "#8c8c8c", "#e4e4e4"

fig, ax = plt.subplots(figsize=(16 / 2.54, 8.4 / 2.54), constrained_layout=True)
ax.yaxis.grid(True, color="#e6e6e6", linewidth=0.7, zorder=0)
ax.set_axisbelow(True)

posicoes = list(range(1, len(ANOS) + 1))
caixas = ax.boxplot([valores[a] for a in ANOS], positions=posicoes, widths=0.55, whis=1.5, patch_artist=True,
                    manage_ticks=False, showfliers=True,
                    medianprops=dict(color=PRETO, linewidth=1.5), whiskerprops=dict(color=PRETO, linewidth=1.0),
                    capprops=dict(color=PRETO, linewidth=1.0), boxprops=dict(color=PRETO, linewidth=1.0),
                    flierprops=dict(marker="o", markersize=3.6, markerfacecolor="white", markeredgecolor=PRETO,
                                    markeredgewidth=0.8, linestyle="none"))
for a, caixa in zip(ANOS, caixas["boxes"]):
    caixa.set_facecolor(FUNDO_MISTURA if a in MISTURA else FUNDO_CONCLUINTE)
    caixa.set_zorder(2)

ax.set_xticks(posicoes)
ax.set_xticklabels([f"{a}\n(n = {len(valores[a])})" for a in ANOS])
ax.set_xlim(0.4, len(ANOS) + 0.6)
ax.set_ylim(0, 70)
ax.set_yticks(range(0, 71, 10))
ax.set_ylabel("NT_GER média do curso (0 a 100)")
ax.set_xlabel("Edição do ENADE")
ax.legend(handles=[
    Patch(facecolor=FUNDO_CONCLUINTE, edgecolor=PRETO, linewidth=1.0, label="Somente concluintes"),
    Patch(facecolor=FUNDO_MISTURA, edgecolor=PRETO, linewidth=1.0, label="Inclui ingressantes"),
    Line2D([], [], marker="o", markersize=3.6, markerfacecolor="white", markeredgecolor=PRETO, markeredgewidth=0.8,
           linestyle="none", label="Valor atípico (> 1,5 × IQR)"),
], loc="upper left", frameon=False, handlelength=1.4)

fig.savefig(saida, dpi=300, facecolor="white")
print("gerada:", saida)
