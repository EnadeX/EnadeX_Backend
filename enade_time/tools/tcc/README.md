# Scripts do TCC: estatística descritiva, Figura 2 e auditoria do tipo de inscrição

Scripts do Trabalho de Conclusão de Curso de Lucas Eduardo Tavares Costa (Engenharia de Software, ULBRA, 2026),
"ENADE-Time: Consolidação Histórica e Análise de Escalabilidade no Processamento Paralelo de Microdados do ENADE".

Eles geram os números das seções 3.2, 3.3, 4.2 e 4.7 do artigo. Todos só leem os dados: a API pública do ENADE-Time e
os microdados brutos do INEP. Nenhum grava em banco ou nos diretórios dos dados.

| Script | O que gera | No artigo |
|---|---|---|
| `descritiva_notas.py` | Estatística descritiva das notas por edição: n, média, desvio-padrão e variância amostrais, CV, quartis, IQR e atípicos. A unidade é o curso-ano (API pública); as notas individuais vêm dos microdados. Também roda as conferências internas (`conferencias` no JSON). | Tabelas 2, 3 e 4 e seção 4.2 |
| `figura4_boxplot.py` | Boxplot da NT_GER média dos cursos por edição. Antes de desenhar, confere os quartis com o JSON da estatística. | Figura 2 |
| `auditar_tipo_inscricao.py` | Contagem de concluintes e ingressantes por edição e médias por tipo de inscrição, com o mesmo filtro do ETL. | Tabela 8 e seções 3.3 e 4.7 |

Os nomes internos (por exemplo "Figura 4" e "Tabela 5") são os da versão de trabalho. No artigo final, a figura é a
Figura 2 e a tabela das notas individuais é a Tabela 4.

## Como rodar

Requisitos:
- Python 3.12 ou superior;
- para a figura, o matplotlib;
- os microdados do ENADE das edições de 2005, 2008, 2011, 2014, 2017 e 2021, baixados da página do INEP e descompactados
  numa pasta (`--raiz`). Os scripts procuram `microdados_enade_<ano>*/**/microdados<ano>_arq1.*` e `..._arq3.*`.

```
python -I descritiva_notas.py --raiz <microdados> --saida-dir <saída> --data 2026-11-25
python -I figura4_boxplot.py <saída>/curso_ano_api_2026-11-25.csv <saída>/descritiva_2026-11-25.json figura2.png
python -I auditar_tipo_inscricao.py --raiz <microdados> --saida auditoria.md
```

A estatística lê a API pública (`https://enadex.org/api/enade-time`). Com `--registros-cache arquivo.json`, ela guarda
os registros lidos e os usa nas execuções seguintes. A execução termina com código 1 se alguma conferência falhar.

O processamento é determinístico: a mesma entrada produz a mesma saída. Em 01/12/2026, uma execução sobre a API
pública reproduziu os valores de 25/11/2026 (59 de 59 conferências).

## Uso de IA

Os scripts foram escritos com apoio do Claude Code (Anthropic). O autor definiu o método e conferiu os resultados com
os dados, como declara o Apêndice A do artigo.
