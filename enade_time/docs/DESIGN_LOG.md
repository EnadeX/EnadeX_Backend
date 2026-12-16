# Design Log — ENADE-Time

**Projeto 4 — ENADE-Time · Critério B**
Aluno responsável: **Lucas Eduardo Tavares Costa**

Registro cronológico das principais decisões de projeto, com a justificativa e as
consequências de cada uma. Serve de rastro para a defesa e para futuros mantenedores.

---

## D1 — Recorte do estudo (Computação, Norte/Nordeste, 6 ciclos)
**Decisão:** processar apenas `CO_GRUPO ∈ {40, 4004}` (Computação) em
`CO_REGIAO_CURSO ∈ {1, 2}`, edições 2005/2008/2011/2014/2017/2021.
**Por quê:** tornar o experimento tratável e reprodutível, mantendo
representatividade longitudinal (ciclos trienais da área).
**Consequência:** base final de 24.967 registros; demais pastas
`microdados_enade_*` permanecem no disco mas fora do recorte.

## D2 — Harmonização do código de curso (40 ↔ 4004)
**Decisão:** tratar 40 (2005/2008) e 4004 (2011+) como equivalentes via conjunto,
**sem** recodificar para um valor único (preserva o código original do ano).
**Por quê:** manter fidelidade ao dado bruto e permitir auditoria por ano.
**Consequência:** comparação longitudinal válida; o "mapa" da equivalência fica
documentado em `DICIONARIO_VARIAVEIS.md`, não embutido como recodificação cega.
**Revista em D19 (07/12/2026):** os dois códigos não são equivalentes; a
consequência "comparação longitudinal válida" não se sustenta para 2005 e 2008.

## D3 — `CO_MODALIDADE` ausente em 2005/2008
**Decisão:** quando a coluna não existe no `arq1`, criá-la com NULL.
**Por quê:** os arquivos antigos não trazem a variável; imputar valor seria
inventar dado.
**Consequência:** modalidade fica nula nesses anos (coerente e auditável).

## D4 — Notas como média por curso (grão do `arq1`)
**Decisão:** a base consolidada está no grão de curso; cada nota é a média de
`NT_*` por `CO_CURSO` (do `arq3`).
**Por quê:** alinhar notas (nível aluno no `arq3`) ao cadastro de curso (`arq1`).
**Consequência:** linhas repetidas de um mesmo curso recebem a mesma média.

## D5 — PostgreSQL + Docker, sem ORM
**Decisão:** banco em container; API com SQL explícito (psycopg2), sem ORM.
**Por quê:** reprodutibilidade (container) e auditabilidade (SQL explícito) para
um projeto acadêmico de dados tabulares read-only.

## D6 — API read-only e CORS restrito
**Decisão:** expor apenas `GET`, sem mutações, CORS só para `localhost:5173/3000`.
**Por quê:** o dashboard nunca deve alterar dados; segurança por padrão.

## D7 — Métrica principal dos gráficos = Nota Geral (NT GER)
**Decisão:** gráficos principais usam `media_nt_ger`; tabelas mantêm FG/CE/GER.
**Por quê:** decisão pedagógica do projeto (Nota Geral como indicador-síntese).
**Consequência:** ranking de IES passou a ordenar por `media_nt_ger` no backend.

## D8 — Adição controlada de `MEDIA_NT_GER` e `MEDIA_NT_CE` (v1.0 → v1.1)
**Decisão:** acrescentar as duas notas ao consolidado por um utilitário dedicado
[`tools/adicionar_notas_ger_ce_consolidado.py`](../tools/adicionar_notas_ger_ce_consolidado.py),
com **backup automático**, **reconstrução a partir dos brutos** e **validação
linha-a-linha** contra a base anterior antes de gravar.
**Por quê:** evoluir o schema sem risco de corromper a base já validada.
**Consequência:** backup `*.backup_20260616_223051.csv` (v1.0, 11 colunas)
preservado; v1.1 com 13 colunas. Propagado ao schema/carga/validação (scripts
05/06/07), API e frontend.

## D9 — Incidente: `--reset` esvaziou o benchmark local
**Decisão/ocorrência:** ao recriar o schema com `scripts/05 --reset` (para
propagar as novas colunas), as tabelas `benchmark_execucao`/`benchmark_etapa`
foram dropadas; esses dados existiam **apenas** no banco (sem dump/CSV).
**Mitigação adotada:** **não** rerodar o benchmark nem fabricar dados; os números
oficiais permanecem em [`RESULTADOS_BENCHMARK.md`](RESULTADOS_BENCHMARK.md) e na
apresentação. As telas SPD do dashboard ficam temporariamente vazias.
**Pendência:** decidir, em etapa separada, entre restaurar de backup real ou
rerodar a suíte fora do OneDrive.

## D10 — Critério B: entregar Módulos 1 + 3
**Decisão:** priorizar ETL/Harmonização (Módulo 1, documentação) + Dashboard/
Exportação (Módulo 3, frontend), deixando o Módulo 2 (IC 95%, regressão/LOESS,
quebra estrutural) como complementar.
**Por quê:** Módulos 1 e 3 estão majoritariamente prontos e têm baixo risco;
Módulo 2 exige estatística inferencial pesada.
**Consequência:** criados 4 docs do Módulo 1 e a página `/enade/comparar` com
comparação de 2 grupos por NT GER, exportações (CSV/SVG/relatório) e alerta de
amostra reduzida.

## D11 — Migração para o ecossistema EnadeX com arquitetura híbrida
**Data:** 2026-09-01 (plano v3 aprovado).
**Decisão:** o subprojeto entra no monorepo `paulogosik/EnadeX` como `enade_time/`;
o **Postgres local (Docker) continua sendo o instrumento do experimento** e o
**Supabase passa a ser o contrato de publicação** (fato, dimensões, resultados do
benchmark e views), com a API lendo de um ou de outro conforme `ENADE_TIME_DB_URL`.
**Por quê:** mover a medição para um serviço de rede substituiria uma variável
controlada por uma que não controlamos — o mesmo erro do OneDrive (D9/RESULTADOS);
o plano free do Supabase pausa após 7 dias e derrubaria a demo; o experimento tem
de ser reprodutível offline. O custo de mover a persistência para a nuvem é medido
à parte (D17), não escondido.
**Consequência:** rotas como `APIRouter(prefix="/api/enade-time")`, porta standalone
8002, pool de conexões preguiçoso, papel de leitura dedicado no Supabase.
Verificação completa em [`RELATORIO_VERIFICACAO.md`](RELATORIO_VERIFICACAO.md).

## D12 — Nomes na convenção do grupo (`tbl_enade_time_*`) nos dois bancos
**Decisão:** `fato_enade → tbl_enade_time_fato`, `dim_x → tbl_enade_time_dim_x`,
`benchmark_* → tbl_enade_time_benchmark_*`, `v_benchmark_metricas →
v_enade_time_benchmark_metricas`, novas `v_enade_time_benchmark_resumo`,
`v_enade_time_curso_ano`, `tbl_enade_time_benchmark_carga`, `tbl_enade_time_publicacao`.
Renome local só no reempacotamento (Fase 2); no Supabase, na publicação (Fase 4);
sempre por `ALTER … RENAME`, com `--desfazer-renome` no script 14.
**Por quê:** `tbl_<subprojeto>_<analise>` é a convenção verificada no repositório
(`tbl_multi_enade_*`); nada consome os nomes atuais no Supabase.
**Pendência:** se o `DEVELOPMENT.md` do grupo (fora do repositório) trouxer outra
convenção, registrar aqui; a decisão foi tomada sem ele.
**Aplicado no banco local em 12/10/2026** (dump de segurança antes; 59 execuções, 354
etapas e 24.967 linhas preservadas). O script 14 renomeia de forma idempotente e agora
roda antes da migração v2; todo o SQL do projeto (API, scripts 05–13, ETL, geradores e
testes) usa os nomes novos, então instalações novas já nascem com eles. A coluna
`id` e os índices mantêm os nomes internos antigos (`idx_fato_*`, `fato_enade_id_seq`):
são só de implementação. O texto das seções D1–D11 e dos relatórios históricos
continua com os nomes da época.

## D13 — Bug do baseline no comparativo, ordem de despacho, máquina e campanha oficial
**Ocorrência:** `api/repositories/benchmark_repo.py::comparativo` dividia **todas** as
execuções pelo **sequencial mais recente**. Enquanto o banco tinha uma rodada só,
o número coincidia com a view; quando passou a ter duas (ids 1–3 de 21/06 e 4–6 de
21/08), o dashboard de 21/08 mostrou a execução **#3 (43,17 s, 21/06) dividida pelo
baseline #4 (112,93 s, 21/08) → 2,6157× / 65,39 %**, quando o valor pareado com o
próprio baseline (#1, 89,58 s) é **2,0749× / 51,87 %**; o sequencial #1 apareceu
com "speedup 1,26". Esse card entrou no documento acadêmico de 21/08. A rodada de
21/08 em si é consistente (1,5165× e 2,4632×). A rodada citada na apresentação
(243,55 / 198,57 / 218,97 s) foi perdida no `--reset` (D9) e **não tem suporte em
banco** — deixa de ser citada.
**Achados associados (verificados em 2026-09-01):**
- O `ProcessPoolExecutor` entrega cada tarefa ao primeiro worker livre **na ordem de
  submissão**; o script 09 submetia os anos em ordem crescente. Os pids da rodada de
  21/08 confirmam a atribuição gulosa `[[2005, 2017], [2008], [2011, 2021], [2014]]`.
  Tetos de speedup só por granularidade + escalonamento (tempos por ano do sequencial
  de 21/08): ordem crescente p=2 1,81× · p=3 2,70× · p=4 3,01× · p=6 5,04×; LPT
  1,98× · 2,83× · 3,27× · 5,04×. O medido de 21/08 estava a 84 % (p=2) e 82 % (p=4)
  do teto da ordem real.
- A máquina é um **i5-1135G7: 4 núcleos físicos / 8 lógicos** (o `cpu_count = 8`
  gravado era lógico); NVMe; 24 GB. p=4 satura os núcleos físicos; p=6 roda em
  hyperthreads; com 6 unidades de trabalho, p=8 tem dois workers ociosos por
  construção. Após a primeira passada, os 3 GB de microdados ficam no cache de
  páginas.
- O sequencial do smoke pós-migração leu 814 MB do disco; a paralela seguinte, 5,7 MB
  — o pipeline em regime quente não é limitado por disco.
**Decisão:**
1. **Uma definição de métrica:** `v_benchmark_metricas` pareia cada paralela com o
   sequencial da **mesma suíte** (`suite_id`); linhas antigas mantêm o pareamento
   temporal (ids 1–6 devolvem exatamente o que devolviam). A API **só lê** as views;
   o recálculo em Python vira checagem cruzada (`scripts/13_validar_metricas.py`,
   `tests/test_view_metricas.py`).
2. **Schema aditivo** (`scripts/14_migrar_schema_v2.py`, nunca `--reset`): `campanha_id`,
   `suite_id`, `oficial`, `execucao_uid`, `ordem_submissao`, `cpu_fisicos`,
   `cpu_logicos`, `cpu_percent_medio`, `disco_bytes_lidos`, `cache_quente`,
   `aquecimento`; `v_benchmark_resumo` (mediana/mín/máx/IQR/n por campanha × workers
   × ordem). Backfill factual: `ordem_submissao = 'crescente'` nas paralelas antigas,
   `cpu_logicos = cpu_count_maquina`; `cpu_fisicos` fica NULL nas antigas.
3. **Ordem de submissão como variável:** `09 --ordem {crescente|lpt}` (LPT = Graham
   1969, com os tempos por ano do sequencial da própria suíte).
4. **Campanha oficial** (`10 --oficial`): aquecimento descartado + 5 suítes ×
   (1 sequencial + {2, 3, 4, 6} × {crescente, lpt}) = 45 execuções; CPU ociosa medida
   por 10 s antes; CPU média e bytes de disco por execução; `cache_quente = TRUE`
   declarado. p=8 fora da campanha (granularidade).
   **Execução real (01–02/09/2026):** a campanha `899faa82…` foi interrompida por
   desligamento da máquina durante a 4ª suíte e retomada no dia seguinte com
   `10 --campanha-id` (novo aquecimento — o cache esfriou no reinício). A suíte
   interrompida gravou 3 execuções válidas antes da queda (sequencial + 2w e 3w
   crescente, pareadas ao próprio sequencial) e **permanece no banco como suíte
   parcial** — nada foi apagado. Resultado: **5 suítes completas + 1 parcial,
   48 execuções oficiais**; o n por configuração varia entre 5 e 6 e está nas
   tabelas de `RESULTADOS_BENCHMARK.md`.
5. **Resposta do comparativo retrocompatível:** `itens[]` (execuções) + `resumo[]`
   (agregados) + `maquina`; dashboard usa `resumo[]` (mediana ± mín–máx).
6. Documento e apresentação passam a ser **gerados a partir das views**
   (`docs/geradores/`), e `verificar_numeros.py` confere cada número citado.
**Números oficiais:** [`RESULTADOS_BENCHMARK.md`](RESULTADOS_BENCHMARK.md).

## D14 — Incidente: chave de serviço do Supabase exposta
**Ocorrência:** a `SUPABASE_KEY` compartilhada pelo grupo (formato `sb_secret_…`,
equivalente a `service_role`, BYPASSRLS) foi exposta fora do repositório.
**Ação:** rotação individual no painel (*Settings → API Keys*: nova secret key,
distribuição, exclusão da comprometida) — a cargo do Lucas, 2026-09-01; não afeta
`anon`/`publishable` nem o JWT secret. Comunicado ao líder em
[`COMUNICADO_SEGURANCA.md`](COMUNICADO_SEGURANCA.md) com dois itens: revogar
`EXECUTE` da RPC `truncar_tabela` (SECURITY DEFINER, executável por `anon`) e o
modelo de chaves do grupo (17 tabelas com RLS sem policy só funcionam com a chave
de serviço).
**Regra daqui em diante:** meus scripts de escrita usam a senha do banco (papel
próprio), nunca a chave do grupo; segredos nunca em código nem em commit.
**Atualização (2026-09-02):** por decisão do Lucas, a **rotação foi adiada** para
o fim do projeto (dados públicos, sem PII — os microdados já são anonimizados
pelo INEP). O comunicado foi enviado ao líder. Consequência aceita: até a
rotação, quem tiver a chave exposta pode ler/escrever/truncar qualquer tabela
do projeto — a cópia local continua sendo a canônica e a republicação é
idempotente (detecção via `13 --cruzado` e `/health` a partir da Fase 4).

## D15 — Contrato de integração com o E-XplainENADE (swap point)
**Decisão:** publicar `v_enade_time_curso_ano` (582 linhas, curso × ano) com os
identificadores exatos do `load_raw()` do JP — `"NU_ANO", "CO_CURSO", "NT_GER",
"NT_FG", "NT_CE", "QT_ALUNOS", "CO_GRUPO", "CO_REGIAO", "TP_CATEGAD_BIN"` — e
`COMMENT ON COLUMN` avisando que `QT_ALUNOS` aqui é inscritos (linhas do arq1), não
`TP_PRES == 555`. É **extensão longitudinal** (2005–2017 para os 82 cursos do
recorte), não substituição: o recorte dele (753 cursos, CC+SI, Brasil, 2021) segue
em `tbl_arq*_2021`. Formalização com o JP pendente (evidência dos dois lados).

## D16 — Unidade analítica é curso-ano (582), não 24.967
**Fato:** as 13 colunas do consolidado são função de (ano, curso): 582 pares, 24.385
linhas integralmente duplicadas. Médias sobre a fato são ponderadas por matrícula;
N para inferência é 582.
**Consequência:** `v_enade_time_curso_ano` como resposta preparada; KPI "Total de
registros" rotulado como inscrições; `AlertaAmostra` passa a contar cursos
(`total_cursos` na API); documentado em `DICIONARIO_VARIAVEIS` e `GUIA_APRESENTACAO`.
**Implementado em 12/10/2026:**
- `resumo-anual/regiao/uf/ies` devolvem `total_cursos` (`COUNT(DISTINCT co_curso)`), campo
  aditivo. Conferido no dado: somar os cursos distintos de cada ano dá exatamente 582, e por
  região também fecha (`tests/test_repositorios.py`).
- O dashboard (módulo `/enade-time` do `EnadeX_Frontend`) alerta quando o grupo tem menos de
  30 **cursos** no ano, mostrando as inscrições ao lado. Contra uma API antiga, volta a contar
  inscrições. O efeito é grande: por UF e ano a mediana é de 5 a 10 cursos, e o alerta antigo
  (n < 30 inscrições) marcava só 5 dos 92 pares UF×ano, subestimando a fragilidade.
- `min_cursos` do ranking de IES contava inscrições (`COUNT(*)`) apesar do nome; passou a
  contar cursos distintos. Muda o resultado de `resumo-ies` com `min_cursos > 1` (exceção
  documentada no `diff_golden`, sem outras regressões nas 30 rotas).
- O verificador de números (`docs/geradores/verificar_numeros.py`) não conferia nenhum
  speedup: a regex terminava em `\b`, e depois de "×" não há fronteira de palavra. Corrigido
  (com teste): passou de 43/39 para 98/122 números conferidos no .pptx/.docx, todos
  rastreados às views em modo estrito.

## D17 — Eixo de carga local × nuvem como medição situada (essencial)
**Decisão:** medir, com o mesmo instrumental, a etapa de carga das 24.967 linhas por
estratégia, n = 10, sempre em **tabela vazia** e dedicada (`tbl_enade_time_fato_bench`,
truncada por conexão direta fora do tempo medido), com RTT medido no canal testado, bytes
de payload (1.767.079 no COPY), host e rede registrados e o md5 do destino conferido contra a
fato em cada repetição. Reportado como **custo de publicação** (mediana, mín–máx e IQR),
nunca como speedup. Repetições intercaladas entre as estratégias para que a deriva da
rede não se concentre numa delas. Script `15_benchmark_carga.py`; tabela
`tbl_enade_time_benchmark_carga`; view `v_enade_time_benchmark_carga_resumo`; rota
`GET /api/enade-time/benchmark/carga`; página `/enade-time/spd/carga`.

**Medido** (rodada 3, a mais recente; Wi-Fi, RTT local ≈ 0,6 ms e da nuvem ≈ 175 ms):

| Estratégia | Mediana | Mín–máx | IQR |
|---|---|---|---|
| COPY local, sem índices nem FKs (controle) | 0,09 s | 0,06–0,10 s | 0,02 s |
| COPY local, só PK e índices (controle) | 0,51 s | 0,38–0,75 s | 0,08 s |
| COPY local, só PK e FKs (controle) | 3,42 s | 3,28–4,09 s | 0,20 s |
| COPY local, estrutura completa | 3,73 s | 3,55–4,16 s | 0,15 s |
| COPY pelo Session Pooler, sem estrutura (controle) | 3,42 s | 3,09–4,68 s | 0,23 s |
| COPY pelo Session Pooler, estrutura completa | 5,35 s | 5,14–10,69 s | 0,57 s |
| Upsert em lotes de 2.000 pelo PostgREST (`util_db`) | 22,34 s | 21,21–25,43 s | 1,41 s |

**Leitura (e o que ela NÃO diz):**
- **O nível absoluto dos tempos muda de uma rodada para a outra.** O COPY local deu 5,62 s, 5,89 s
  e 3,73 s nas três rodadas; o COPY pelo pooler, 5,59 s, 7,54 s e 5,35 s. Na primeira rodada
  (só essas duas estratégias, sem controles) local e nuvem praticamente empataram; nas outras
  duas a nuvem ficou cerca de 1,6 s acima. A variação entre rodadas é maior do que o IQR dentro
  de cada uma. Não há uma constante "a nuvem custa X": só medições situadas.
- Os controles mostram que, no local, o custo é quase todo **manutenção de estrutura do destino**:
  sem índices nem FKs o mesmo COPY leva 0,09 s; as FKs respondem por quase todo o resto
  (3,42 s) e os índices por pouco (0,51 s). Pelo pooler, mesmo sem estrutura a carga leva
  3,42 s: custo de transporte (conexão, TLS e envio) nas condições da medição.
- As repetições mais lentas do pooler não coincidem com os maiores RTT medidos antes de cada
  carga (na primeira rodada coincidiam). O RTT sozinho não explica a cauda; a vazão do enlace
  durante o envio não foi medida.
- **Upsert pelo PostgREST:** 22,34 s de mediana, cerca de 4,2 vezes o COPY pelo pooler e 6 vezes
  o local; são 13 requisições HTTP em sequência. O RTT registrado nesse canal (≈ 303 ms) é de um
  GET pequeno ao PostgREST e não é comparável ao do `SELECT 1` pelo pooler. Como não há controle
  sem estrutura para o upsert, a medição não separa rede de manutenção de estrutura. Foi
  feito como `anon`, com uma política temporária `USING (true)` só na tabela de teste (aberta
  durante a medição e fechada no `finally`; conferido depois: sem privilégio nem política). Não
  usei a chave de serviço, que é a que o `util_db` usa em escritas reais e que ignora a RLS: os
  tempos com ela podem ser um pouco menores.
- **Achado de integridade (arredondamento):** o primeiro upsert não passou na conferência de md5
  (276, 88 e 190 linhas diferiam em `media_nt_fg/ger/ce`, sempre 0,0001 acima do COPY). Causa:
  43,53125 é empate exato em binário. O COPY da etapa 06 formata com `%.4f` do Python, que vai
  para o par (43,5312); como número no JSON, o `NUMERIC(7,4)` do PostgreSQL arredonda para cima
  (43,5313). São 12 valores distintos de média na base (de 582 curso-ano). A fato publicada
  mantém os valores do COPY (nada foi alterado); o upsert passou a enviar as três colunas como o
  mesmo texto do COPY (`enade_time_dados.normalizar_decimais`), com teste. Fica o aviso para
  quem gravar `NUMERIC` pelo `util_db`: arredondar no cliente com a mesma regra do ETL, ou
  conferir por md5 depois.
- **Hipótese a testar, não afirmada:** carregar sem as FKs e criá-las depois, com validação em
  bloco, reduziria o custo de republicar. Não foi feito: a publicação mantém a estrutura
  completa e a conferência por md5.
- Limites: uma máquina, uma rede, um horário, n = 10 por rodada.
- Três registros de teste (uma repetição de upsert cada; os dois primeiros com md5 divergente, pelo
  arredondamento acima) foram apagados da tabela de carga local antes da rodada oficial; nada foi
  publicado a partir deles.

---

## D18 — Estatística descritiva por curso-ano (25/11/2026)
**Problema:** a D16 fixou o curso-ano (582) como unidade de análise, mas `desvio_padrao`,
`media_min`, `media_max` e `media_geral` dos resumos ainda eram calculados sobre as 24.967
linhas de inscrição (cada uma repete a média do curso) e só para a NT_FG. Na NT_FG por edição
o desvio-padrão por inscrição era 7,97 / 6,38 / 5,23 / 6,03 / 6,04 / 5,80 contra 8,73 / 6,93 /
6,26 / 6,90 / 6,83 / 6,41 por curso-ano: cursos grandes pesavam mais e a dispersão entre
cursos saía subestimada. No painel, o indicador "Média NT GER" (37,14) era a média simples das
seis médias anuais, uma média entre edições que o trabalho declara não comparáveis (o INEP não
garante comparabilidade; 2005 e 2008 ainda misturam ingressantes).
**Decisão:** `GET /analises/descritiva` devolve, por `nu_ano` e para NT_GER, NT_FG e NT_CE, n,
média, desvio-padrão e variância amostrais, coeficiente de variação, mínimo, Q1, mediana, Q3 e
máximo. A fato é reduzida a um registro por (`nu_ano`, `co_curso`) (`MAX` da média, igual em todo
o par, ignorando nulos) antes de agregar; quartis por `PERCENTILE_CONT` (interpolação linear).
Os resumos por região e UF ganham `desvio_padrao_{ger,fg,ce}_curso_ano` (aditivos). Os campos
antigos continuam na resposta, marcados como legados no OpenAPI.
**Verificação:** sem filtros, a rota reproduz a base publicada (`tests/dados/curso_ano_api_2026-11-25.csv`,
582 pares, 568 com NT_GER) e a prévia do trabalho (2005: n = 110, média 33,11, DP 6,93; 2014:
n = 66, média 43,59, DP 8,84), mais testes com dados sintéticos contra `statistics` (n = 1, nota
nula, média zero, peso de inscrições). Diferença conhecida: NT_CE do curso 20239 em 2008 vale
28,6938 na base publicada e 28,6937 no banco local (empate de arredondamento do NUMERIC(7,4)).

## D19 — Códigos de grupo 40 e 4004 não são equivalentes (revisão da D2, 07/12/2026)
**Problema:** a D2 tratou o 40 (2005 e 2008) e o 4004 (2011 em diante) como o mesmo curso.
A conferência dos dicionários do INEP de 2005, 2008 e 2011 e dos microdados, feita em
02/12/2026 durante a redação do TCC, mostrou que não são: o grupo 40 é a área inteira de
Computação, com subáreas em 2008 (Ciência da Computação, Sistemas de Informação e Engenharia da
Computação); o 4004 é "Computação (Bacharelado)", e Sistemas de Informação e Engenharia passam
a grupos próprios. No recorte de 2008, são 61 cursos de Ciência da Computação, 98 de Sistemas
de Informação e 6 de Engenharia da Computação; em 2005, que não registra a subárea, 59 dos 112
cursos aparecem em 2008 como Sistemas de Informação. É a causa principal da queda de 165
cursos (2008) para 81 (2011).
**Decisão:** a base continua a v1.1, com o código original de cada edição; a não equivalência
fica documentada aqui, no `README.md` e no `DICIONARIO_VARIAVEIS.md`, e é declarada como ameaça
à validade no artigo do TCC (seções 3.2, 4.1 e 4.7). Restringir 2005 e 2008 à Ciência da
Computação fica para uma v1.2, junto com a separação de concluintes e ingressantes.
**Consequência:** médias e contagens de 2005 e 2008 não são comparáveis com as de 2011 em
diante sem essa correção; o experimento de desempenho não é afetado, porque mede o tempo de
processar os arquivos.
**Complemento (15/12/2026):** a dimensão de grupos ainda chamava os dois códigos de "Ciência da
Computação", e o filtro do painel repetia esse nome. A API passa a devolver "Computação, área
inteira (2005 e 2008)" e "Computação, bacharelado (2011 em diante)" (`NOME_GRUPO`, em
`dimensoes_repo.py`), o script do schema grava os mesmos nomes, e os textos do projeto que
tratavam os códigos como o mesmo curso foram corrigidos. As tabelas já carregadas não mudaram: a
próxima publicação da base leva o nome novo.

## D20 — Resumos da API e do painel na unidade curso-ano (15/12/2026)
**Problema:** a D18 criou a rota `descritiva` por curso-ano, mas as médias de `resumo-anual`,
`resumo-regiao`, `resumo-uf` e `resumo-ies` continuaram sobre as linhas de inscrição. Como cada
linha repete a média do curso, cursos grandes pesavam mais, e o painel mostrava duas médias
diferentes para o mesmo recorte: no Nordeste, em 2011, 34,71 na página Comparar e 33,21 na
Tabela 3 do artigo. O trabalho fixa o curso-ano como unidade (D16): a ponderação por inscrição era
herança da primeira versão da API, e não uma escolha de análise.
**Decisão:** os quatro resumos reduzem a fato a curso-ano antes de agregar, com a mesma CTE da
`descritiva`. As médias passam a ser simples entre os cursos-ano, e `desvio_padrao` (NT_FG) passa a
ser o desvio-padrão amostral entre eles. Os nomes dos campos não mudam. Entra um campo,
`cursos_ano_com_nota`, o n da média: em 2021, o Norte tem 19 cursos, e 14 têm nota. No `resumo-ies`,
a ordem do ranking segue a nova média, e empates saem por inscrições e por `co_ies`.
**O que não muda:** `total_registros` continua contando inscrições e `total_cursos`, cursos
distintos (a soma por edição segue 582); `media_min` e `media_max` são os mesmos, porque o mínimo e
o máximo não dependem do peso.
**Efeito nos valores (NT_GER, sem filtro):** 2005, 33,86 → 33,11; 2008, 31,95 → 31,48; 2011,
33,51 → 32,48; 2014, 44,19 → 43,59; 2017, 42,31 → 40,97; 2021, 37,03 → 36,19. São as médias da
Tabela 2 do artigo. O Nordeste segue acima do Norte em todas as edições, agora com as médias da
Tabela 3.
**Verificação:** `tests/test_resumos_curso_ano.py` fixa os valores da Tabela 3, compara o
`resumo-anual` com a `descritiva` sob sete recortes, recalcula UF e IES em Python a partir da base
publicada e das linhas da fato, e testa o peso das inscrições com dados sintéticos. Contra o cálculo
anterior, 29 dos 34 testes reprovam. O `diff_golden` aceita a troca de valor só nos quatro campos
da decisão e reprova qualquer outra diferença; das 30 rotas, nenhuma regrediu.
**Desempenho:** `resumo-regiao` e `resumo-uf` liam a fato duas vezes e passam a ler uma. No banco
local, com cache quente, a mediana de 30 execuções caiu de 35,0 e 33,1 ms para 10,8 ms nas duas.
**Consequência:** capturas do painel anteriores a 15/12/2026, como a Figura 4(b) do artigo (26/11),
mostram a média ponderada.

## Convenções de ambiente
- Diretório oficial: `C:\Projetos\ENADE` (rodar **fora** do OneDrive).
- Comandos Node em `frontend/`; Python/Docker na raiz.
- Nada de alterar dados brutos, CSV consolidado, scripts 01–10, schema, benchmark
  ou carga sem decisão explícita.
