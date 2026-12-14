"""
Geração de texto interpretativo a partir dos resultados do modelo.

Extraído de app.py (2026-08-29): são funções puras (sem dependência de
Streamlit), então tanto o Streamlit quanto a API (e_xplainenade_rotas.py)
usam exatamente o mesmo texto — nenhuma lógica de interpretação deveria
divergir entre as duas interfaces.
"""
from typing import Dict, Optional, Tuple

import pandas as pd

from config.variable_map import CODE_TO_LABEL, CODE_TO_UI_LABEL, tipo_variavel
from modules.modeling import LIMIAR_MAGNITUDE
from modules.multicollinearity import VIF_MODERADO, VIF_SEVERO


def label(code: str) -> str:
    """Rótulo amigável de uma variável, priorizando o rótulo de UI (X_OPTS/Y_OPTS)."""
    return CODE_TO_UI_LABEL.get(code, CODE_TO_LABEL.get(code, code))


def p_fmt(p: float) -> str:
    if p < 0.001:
        return "< 0,001"
    return f"{p:.3f}".replace(".", ",")


def _frase_efeito(var: str, coef: float, y_label: str) -> str:
    """Frase sobre o tamanho do efeito, conforme o tipo da variável (ordinal/proporção/binária de curso)."""
    mais = "mais" if coef > 0 else "menos"
    maior = "maior" if coef > 0 else "menor"
    ab = abs(coef)
    tipo = tipo_variavel(var)
    if tipo == "proporcao":
        por10 = f"{ab / 10:.2f}"
        return (
            f"Cursos com 100% dos estudantes nessa categoria, comparados a cursos com 0%, "
            f"diferem em {ab:.2f} pontos na {y_label} (os primeiros têm nota média {maior}), o que "
            f"equivale a {por10} ponto para cada 10 pontos percentuais."
        )
    if tipo == "binaria_de_curso":
        if var == "CURSO_SI":
            return (
                f"Os cursos de SI diferem em {ab:.2f} pontos dos de CC na {y_label} (SI tem nota média {maior}), "
                f"com os outros fatores iguais; a diferença reúne a diferença entre as provas e "
                f"eventuais diferenças de desempenho, que os dados não permitem separar."
            )
        return (
            f"Cursos com valor 1 neste atributo diferem em {ab:.2f} pontos dos de valor 0 na "
            f"{y_label} (o grupo 1 tem nota média {maior}), com os outros fatores iguais."
        )
    return (
        f"Um nível a mais na média do curso se associa a {ab:.2f} pontos {mais} na {y_label}."
    )


NIVEL_SIGNIFICANCIA = 0.05


def frase_significancia_global(f_p: Optional[float]) -> str:
    """Conclusão do teste F global, que depende do p-valor. Sem o p-valor, nada é afirmado."""
    if f_p is None or pd.isna(f_p):
        return ""
    if f_p < NIVEL_SIGNIFICANCIA:
        return f"O modelo é globalmente significativo (F, p {p_fmt(f_p)}). "
    return (
        f"O modelo não é globalmente significativo ao nível de 5% (F, p {p_fmt(f_p)}): não há "
        f"evidência de que, em conjunto, os fatores escolhidos se associem às notas melhor do que "
        f"um modelo sem preditores. "
    )


def interpretar_modelo(
    coef_table: pd.DataFrame,
    metrics: dict,
    y_label: str,
    medias_centragem: Optional[Dict[str, float]] = None,
) -> str:
    r2, r2_adj, n = metrics["r2"], metrics["r2_adj"], metrics["n_obs"]
    f_p = metrics.get("f_pvalue")

    linhas = [
        f"O modelo de regressão linear múltipla (WLS, ponderado pelo nº de alunos "
        f"presentes de cada curso — QT_ALUNOS) ajustado com {n:,} cursos do ENADE 2021 "
        f"(CC+SI, Brasil inteiro, dados agregados por curso) "
        f"apresenta R² = {r2:.4f} (R² ajustado = {r2_adj:.4f}), explicando "
        f"**{r2*100:.1f}%** da variância (ponderada) nas notas médias de {y_label}. "
        f"{frase_significancia_global(f_p)}"
        f"Os coeficientes descrevem associações entre médias de cursos (dado "
        f"agregado por curso), não o efeito sobre um estudante individual.\n"
    ]

    # A inferência de referência é a robusta (HC3), quando a tabela a traz.
    col_p = "p_valor_robusto" if "p_valor_robusto" in coef_table.columns else "p_valor"
    base_p = "erro-padrão robusto HC3" if col_p == "p_valor_robusto" else "erro-padrão clássico"

    sig_main, sig_inter, nao_sig = [], [], []
    for _, row in coef_table.iterrows():
        var = str(row["variavel"])
        if var == "Intercept":
            continue
        if row[col_p] < 0.05:
            (sig_inter if ":" in var else sig_main).append(row)
        else:
            nao_sig.append(row)

    if sig_main:
        linhas.append(f"**Efeitos principais estatisticamente significativos (p < 0,05, {base_p}):**")
        for row in sig_main:
            coef, p = row["coeficiente"], row[col_p]
            var = str(row["variavel"])
            lbl = label(var)
            sinal = "positiva" if coef > 0 else "negativa"
            linhas.append(
                f"• **{lbl}** apresenta associação {sinal} estatisticamente distinguível de zero "
                f"(β = {coef:+.2f}, p {p_fmt(p)}). "
                + _frase_efeito(var, coef, y_label)
            )

    if sig_inter:
        linhas.append("\n**Interações estatisticamente significativas:**")
        for row in sig_inter:
            coef, p = row["coeficiente"], row[col_p]
            parts = str(row["variavel"]).split(":")
            la, lb = label(parts[0]), label(parts[1])
            if coef < 0:
                linhas.append(
                    f"• A associação de **{la}** com a nota varia conforme **{lb}** "
                    f"(interação estatisticamente distinguível de zero, β = {coef:+.2f}, p {p_fmt(p)}). "
                    f"O sinal negativo indica que a associação de cada fator é menor quando o outro é maior."
                )
            else:
                linhas.append(
                    f"• A associação de **{la}** com a nota varia conforme **{lb}** "
                    f"(interação estatisticamente distinguível de zero, β = {coef:+.2f}, p {p_fmt(p)}). "
                    f"O sinal positivo indica que a associação de cada fator é maior quando o outro é maior."
                )

    if nao_sig:
        nomes = ", ".join(
            label(str(r["variavel"])) for r in nao_sig
            if ":" not in str(r["variavel"])
        )
        if nomes:
            linhas.append(
                f"\n**Sem evidência estatística de associação (p ≥ 0,05, {base_p}):** {nomes}. "
                f"Não foi encontrada associação estatisticamente distinguível de zero "
                f"entre esses fatores e a {y_label}, nesta amostra."
            )

    if medias_centragem:
        lista = ", ".join(
            f"{label(v)} (média {f'{m:.2f}'.replace('.', ',')})"
            for v, m in medias_centragem.items()
        )
        linhas.append(
            f"\n**Variáveis centradas na média:** {lista}. Com as variáveis da "
            f"interação centradas, o coeficiente de cada efeito principal é o efeito "
            f"quando a outra variável está na média dos cursos, e o intercepto é o "
            f"valor predito para o curso médio nessas variáveis, com os demais "
            f"preditores em zero. O teste do termo de interação não muda."
        )

    return "\n".join(linhas)


def _rotulo_termo(var: str) -> str:
    return " × ".join(label(p) for p in var.split(":")) if ":" in var else label(var)


def interpretar_sensibilidade(comparison_table: pd.DataFrame, cov_type: str = "HC3") -> str:
    """
    Frase-resumo da comparação WLS × OLS (clássico × robusto).

    "Robustos à ponderação" só aparece se não houver divergência de sinal, de
    significância NEM de magnitude. A magnitude (|WLS − OLS| / maior > LIMIAR_MAGNITUDE)
    só é sinalizada para termos significativos (p HC3 < 0,05) em ao menos um ajuste:
    é regra de triagem, não teste de hipótese.
    WLS e OLS não formam um intervalo de confiança: os dois ajustes são
    reportados lado a lado.
    """
    termos = comparison_table[comparison_table["variavel"] != "Intercept"]
    sinal = termos[termos["sinal_diverge"]]
    signif = termos[termos["signif_diverge"]]
    if "magnitude_diverge" in termos.columns:
        magn = termos[termos["magnitude_diverge"] & ~termos["sinal_diverge"]]
    else:
        magn = termos.iloc[0:0]
    limiar = f"{LIMIAR_MAGNITUDE * 100:.0f}%".replace(".", ",")

    if sinal.empty and signif.empty and magn.empty:
        return (
            f"Os resultados são robustos à ponderação: nenhum fator muda de sinal "
            f"entre o WLS (ponderado por QT_ALUNOS) e o OLS sem pesos, nem de "
            f"significância a 5% com erros-padrão robustos ({cov_type}), e nenhum fator "
            f"significativo em ao menos um dos ajustes tem coeficiente que difira em mais de "
            f"{limiar} entre os dois."
        )

    # Inversão de sinal só pesa na conclusão se o termo for significativo em
    # algum dos ajustes; entre duas estimativas próximas de zero, não muda nada.
    algum_sig = (sinal[["p_wls", "p_wls_robust", "p_ols", "p_ols_robust"]] < 0.05).any(axis=1)
    sinal_relevante, sinal_irrelevante = sinal[algum_sig], sinal[~algum_sig]

    partes = []
    if not sinal_relevante.empty:
        nomes = ", ".join(f"**{_rotulo_termo(v)}**" for v in sinal_relevante["variavel"])
        partes.append(f"Mudam de sinal entre WLS e OLS sem pesos: {nomes}.")
    if not sinal_irrelevante.empty:
        nomes = ", ".join(f"**{_rotulo_termo(v)}**" for v in sinal_irrelevante["variavel"])
        partes.append(
            f"Também mudam de sinal, mas sem significância em nenhum dos ajustes "
            f"(estimativas próximas de zero, a conclusão não muda): {nomes}."
        )
    if sinal_relevante.empty and signif.empty and magn.empty:
        return " ".join(partes)
    if not signif.empty:
        itens = [
            f"**{_rotulo_termo(r['variavel'])}** (p WLS robusto {p_fmt(r['p_wls_robust'])}, "
            f"p OLS robusto {p_fmt(r['p_ols_robust'])})"
            for _, r in signif.iterrows()
        ]
        partes.append(
            f"Mudam de significância a 5% com erros-padrão robustos ({cov_type}): "
            + "; ".join(itens) + "."
        )
    if not magn.empty:
        itens = [
            f"**{_rotulo_termo(r['variavel'])}** (WLS {r['coef_wls']:+.2f}, OLS {r['coef_ols']:+.2f}, "
            f"diferença relativa de {r['dif_rel'] * 100:.0f}%)"
            for _, r in magn.iterrows()
        ]
        so_magnitude = sinal_relevante.empty and signif.empty
        prefixo = ("Sinal e significância se mantêm, mas a" if so_magnitude else "A")
        partes.append(
            f"{prefixo} magnitude muda mais que o limiar de {limiar} (regra de triagem, aplicada só a "
            f"fatores significativos, p {cov_type} < 0,05, em ao menos um ajuste) para: " + "; ".join(itens) + "."
        )
    partes.append(
        "Para esses fatores, o valor do coeficiente depende da ponderação. Os dois "
        "ajustes são reportados lado a lado; interprete com cautela."
    )
    return " ".join(partes)


def interpretar_ponderacao(diag_ols: dict) -> str:
    """Explica, a partir do OLS sem pesos, se há evidência que justifique o WLS."""
    rho = f"{diag_ols['spearman_rho']:+.3f}".replace(".", ",")
    sp = p_fmt(diag_ols["spearman_pvalue"])
    bp = (
        f"Breusch-Pagan do OLS sem pesos: p {p_fmt(diag_ols['bp_pvalue'])} "
        f"({'não rejeita' if diag_ols['bp_homocedastic'] else 'rejeita'} a homocedasticidade)."
    )
    if diag_ols["erro_cai_com_tamanho"]:
        return (
            f"No OLS sem pesos, o tamanho do erro diminui com o nº de alunos do curso "
            f"(Spearman |resíduo| × QT_ALUNOS: ρ = {rho}, p {sp}): cursos pequenos têm "
            f"médias mais ruidosas, o que justifica ponderar por QT_ALUNOS. " + bp
        )
    return (
        f"No OLS sem pesos, não há evidência de que o erro diminua com o nº de alunos "
        f"do curso (Spearman |resíduo| × QT_ALUNOS: ρ = {rho}, p {sp}). A ponderação "
        f"por QT_ALUNOS não é exigida por esse diagnóstico — compare os ajustes na "
        f"tabela de sensibilidade. " + bp
    )


def interpretar_vif(vif_table: pd.DataFrame) -> Tuple[str, str]:
    prob = vif_table[vif_table["vif"] > VIF_MODERADO]
    if prob.empty:
        return "ok", (
            "Não foi detectada multicolinearidade relevante pelos limiares usados "
            "(todos os VIF ≤ 5)."
        )
    worst = prob.sort_values("vif", ascending=False).iloc[0]
    nivel = "severa" if worst["vif"] > VIF_SEVERO else "moderada"
    return "warning", (
        f"Pelos limiares usados, **{label(worst['variavel'])}** apresenta multicolinearidade "
        f"{nivel} com as outras variáveis (VIF = {worst['vif']:.1f}; moderado > 5, severo > 10). "
        f"Isso infla o erro-padrão do coeficiente desta variável e torna a estimativa instável. "
        f"Considere removê-la do modelo."
    )


def interpretar_residuos(diag: dict) -> str:
    from modules.residuals import _SHAPIRO_MAX_N
    partes = []
    if diag["shapiro_normal"]:
        partes.append(
            "**Distribuição dos erros:** Os erros do modelo seguem um padrão normal — "
            "erros pequenos são mais comuns e erros grandes são raros. Isso é o esperado."
        )
    elif not diag.get("shapiro_confiavel", True):
        # n > 5000: o teste rodou numa amostra e é sensível a desvios mínimos.
        limite = f"{_SHAPIRO_MAX_N:,}".replace(",", ".")
        partes.append(
            f"**Distribuição dos erros:** Os erros não seguem exatamente um padrão normal "
            f"(Shapiro-Wilk p {p_fmt(diag['shapiro_pvalue'])}, avaliado em amostra de {limite} "
            f"observações). Com mais de {limite} observações, o teste acusa desvios mínimos e o "
            f"impacto na validade dos resultados é pequeno."
        )
    else:
        # Até 2026-10-14 este ramo dizia "Com mais de 5.000 observações..." mesmo
        # com n de algumas centenas de cursos (ver DEVELOPMENT.md).
        n = diag.get("shapiro_n_usado")
        partes.append(
            f"**Distribuição dos erros:** Os erros não seguem exatamente um padrão normal "
            f"(Shapiro-Wilk p {p_fmt(diag['shapiro_pvalue'])}, {n} cursos). Os intervalos de "
            f"confiança e os p-valores podem ser afetados — confira o QQ-plot para ver se o "
            f"desvio está concentrado nos extremos."
        )
    if diag["bp_homocedastic"]:
        partes.append(
            "**Consistência dos erros:** O modelo erra de forma parecida para todos os grupos. "
            "Não há indício de que a precisão das estimativas varie entre perfis de curso."
        )
    else:
        partes.append(
            f"**Consistência dos erros:** O modelo erra mais para alguns grupos do que para outros "
            f"(p {p_fmt(diag['bp_pvalue'])}). "
            f"Os intervalos de confiança podem ser menos precisos para grupos extremos."
        )
    return "\n\n".join(partes)


def interpretar_shap(shap_summary: pd.DataFrame, y_label: str) -> str:
    if shap_summary.empty:
        return ""
    top = shap_summary.iloc[0]
    second = shap_summary.iloc[1] if len(shap_summary) > 1 else None
    label_top = (" × ".join(label(p) for p in top["variavel"].split(":"))
                 if ":" in top["variavel"] else label(top["variavel"]))
    msg = (
        f"O fator que **mais influencia** a {y_label} é **{label_top}** "
        f"— a diferença entre cursos com valores altos e baixos neste fator "
        f"representa, em média, {top['shap_mean_abs']:.1f} pontos na nota."
    )
    if second is not None:
        label_2 = (" × ".join(label(p) for p in second["variavel"].split(":"))
                   if ":" in second["variavel"] else label(second["variavel"]))
        msg += (f" Em segundo lugar aparece **{label_2}** "
                f"(impacto médio de {second['shap_mean_abs']:.1f} pontos).")
    msg += " O gráfico mostra todos os fatores ordenados do mais para o menos influente."
    return msg
