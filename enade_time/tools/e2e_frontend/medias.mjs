// O painel mostra os números do artigo: as médias por região da Tabela 3 (médias simples entre os cursos-ano, com
// desvio-padrão e n), as médias por edição da Tabela 2, e os textos que o artigo fixa (DESIGN_LOG D19 e D20).
// Pré-requisitos: os mesmos de funcional.mjs. Uso: node medias.mjs [com BASE_URL/API_URL apontando para produção]
import fs from 'node:fs'

import { chromium } from 'playwright-core'

import { API, BASE, CHROME, OUT, RUIDO_CONHECIDO, criarVerificador } from './config.mjs'

const { check, encerrar } = criarVerificador()

// Artigo, Tabela 3: NT_GER média ± desvio-padrão (n) dos cursos, por edição e região.
const TABELA_3 = {
  2005: { Norte: ['32,19', '6,20', 32], Nordeste: ['33,49', '7,22', 78] },
  2008: { Norte: ['30,12', '4,27', 46], Nordeste: ['32,00', '5,53', 119] },
  2011: { Norte: ['30,49', '6,88', 21], Nordeste: ['33,21', '7,02', 58] },
  2014: { Norte: ['40,75', '7,70', 15], Nordeste: ['44,43', '9,05', 51] },
  2017: { Norte: ['37,42', '7,06', 18], Nordeste: ['42,16', '7,27', 54] },
  2021: { Norte: ['31,98', '6,85', 14], Nordeste: ['37,15', '7,41', 62] },
}
// Artigo, Tabela 2: NT_GER média por edição.
const TABELA_2 = { 2005: '33,11', 2008: '31,48', 2011: '32,48', 2014: '43,59', 2017: '40,97', 2021: '36,19' }

const browser = await chromium.launch({ executablePath: CHROME, headless: true })
const page = await (await browser.newContext({ viewport: { width: 1280, height: 900 }, acceptDownloads: true })).newPage()
const erros = []
page.on('pageerror', (e) => erros.push(e.message))
page.on('response', (r) => r.status() >= 400 && erros.push(`[http ${r.status()}] ${r.url()}`))
const texto = async () => (await page.locator('body').innerText()).replace(/\s+/g, ' ')
const linhas = () =>
  page.locator('main table tbody tr').evaluateAll((trs) => trs.map((tr) => [...tr.children].map((c) => c.textContent.trim())))
const colunas = () => page.locator('main table thead th').evaluateAll((ths) => ths.map((th) => th.textContent.trim()))

// 1) Comparar, Norte × Nordeste: média e n de cursos com nota, edição por edição
await page.goto(`${BASE}/enade-time/enade/comparar`)
await page.getByRole('cell', { name: '2005', exact: true }).waitFor({ timeout: 20000 })
await page.waitForLoadState('networkidle')
const serie = Object.fromEntries((await linhas()).map((l) => [l[0], l]))
for (const [ano, { Norte, Nordeste }] of Object.entries(TABELA_3)) {
  const l = serie[ano] ?? []
  check(
    `Comparar ${ano}: Norte ${Norte[0]} (${Norte[2]}) e Nordeste ${Nordeste[0]} (${Nordeste[2]})`,
    l[1] === Norte[0] && l[2]?.startsWith(`${Norte[2]} · `) && l[3] === Nordeste[0] && l[4]?.startsWith(`${Nordeste[2]} · `),
    l.join(' | '),
  )
}
let t = await texto()
check('Comparar: alerta conta os cursos com nota (Norte, 2021: 14)', t.includes('Norte · 2021: 14 cursos (601 inscrições)'))
check('Comparar: pede a comparação dentro de cada edição', t.includes('Compare os grupos dentro de cada edição'))
await page.screenshot({ path: `${OUT}/medias-comparar.png`, fullPage: true })
const [download] = await Promise.all([
  page.waitForEvent('download', { timeout: 8000 }),
  page.getByRole('button', { name: 'Exportar relatório (.md)' }).click(),
])
const md = fs.readFileSync(await download.path(), 'utf8')
check(
  'Relatório: Nordeste acima nas 6 edições, de 1,30 a 5,16 pontos',
  md.includes('**Norte** teve a maior média em 0 e **Nordeste**, em 6. A diferença foi de 1,30 a 5,16 pontos.'),
)
check('Relatório: não conclui tendência entre edições', !/tendência de|variação de/.test(md) && md.includes('não são diretamente comparáveis'))

// 2) Por região: média, desvio-padrão e n da Tabela 3, por edição
for (const [ano, regioes] of Object.entries(TABELA_3)) {
  await page.goto(`${BASE}/enade-time/enade/regional?nu_ano=${ano}`)
  await page.getByRole('cell', { name: 'Nordeste', exact: true }).waitFor({ timeout: 20000 })
  const cab = await colunas()
  const [iN, iMedia, iDp] = ['Cursos-ano', 'Média GER', 'Desvio-padrão GER'].map((c) => cab.indexOf(c))
  const obtidas = Object.fromEntries((await linhas()).map((l) => [l[0], [l[iMedia], l[iDp], Number(l[iN])]]))
  check(
    `Por região ${ano}: média ± desvio-padrão (n) iguais aos do artigo`,
    ['Norte', 'Nordeste'].every((r) => JSON.stringify(obtidas[r]) === JSON.stringify(regioes[r])),
    ['Norte', 'Nordeste'].map((r) => `${r} ${obtidas[r]?.[0]} ± ${obtidas[r]?.[1]} (${obtidas[r]?.[2]})`).join('; '),
  )
}
check('Por região: diz que a média não pondera por inscritos', (await texto()).includes('sem ponderar pelo número de inscritos'))

// 3) Visão geral: médias da Tabela 2, com o nome da nota
await page.goto(`${BASE}/enade-time`)
await page.getByText('Edição 2021').waitFor({ timeout: 20000 })
t = await texto()
check(
  'Visão geral: NT GER média por edição igual à da Tabela 2',
  Object.entries(TABELA_2).every(([ano, media]) => new RegExp(`Edição ${ano} [\\d.]+ reg\\. média NT GER ${media}`).test(t)),
)

// 4) UF e IES: a tela mostra o que a API devolve, com o n da média
const fmt = (v) => v.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
for (const [rotulo, caminho, rota, chave] of [
  ['Por UF', 'uf', 'resumo-uf', 'sigla'],
  ['Ranking de IES', 'ies', 'resumo-ies?limit=20&min_cursos=1', 'co_ies'],
]) {
  const dados = await (await fetch(`${API}/analises/${rota}`)).json()
  await page.goto(`${BASE}/enade-time/enade/${caminho}`)
  await page.getByRole('cell', { name: String(dados[0][chave]), exact: true }).first().waitFor({ timeout: 20000 })
  const cab = await colunas()
  const [iChave, iN, iMedia] = [chave === 'sigla' ? 'UF' : 'Cód. IES', 'Cursos-ano', 'Média GER'].map((c) => cab.indexOf(c))
  const porChave = Object.fromEntries((await linhas()).map((l) => [l[iChave], l]))
  check(
    `${rotulo}: média e n de cada linha iguais aos da API (${dados.length})`,
    dados.every((d) => porChave[d[chave]]?.[iMedia] === fmt(d.media_geral_ger) && Number(porChave[d[chave]]?.[iN]) === d.cursos_ano_com_nota),
  )
}

// 5) Textos que o artigo fixa
await page.goto(`${BASE}/enade-time/sobre`)
t = await texto()
check('Sobre: os códigos 40 e 4004 não cobrem os mesmos cursos', t.includes('não cobrem os mesmos cursos') && !t.includes('mesmo curso'))
check('Sobre: a aplicação de 2020 foi adiada para 2021', t.includes('adiada para 2021') && !t.includes('reaplicação'))
check('Sobre: a v1.2 aparece como proposta', t.includes('(proposto, não implementado): versão v1.2'))
await page.goto(`${BASE}/enade-time/enade/anual`)
await page.locator('label:has-text("Grupo (curso)") option').nth(1).waitFor({ state: 'attached', timeout: 20000 })
const grupos = await page.locator('label:has-text("Grupo (curso)") option').allTextContents()
check('Filtro de grupo: 40 é a área inteira e 4004, o bacharelado', grupos.some((g) => /^40 — .*área inteira/.test(g)) && grupos.some((g) => /^4004 — .*bacharelado/.test(g)), grupos.join(' | '))
await page.goto(`${BASE}/enade-time/spd/comparativo`)
await page.getByText('Duas ordens de submissão foram medidas').waitFor({ timeout: 20000 })
t = await texto()
check('Comparativo: com um worker por ano, o teto não depende da ordem', t.includes('o teto é o mesmo nas duas ordens') && !t.includes('não de contenção'))

const relevantes = erros.filter((e) => !RUIDO_CONHECIDO.some((re) => re.test(e)))
check('Sem erros de página nem respostas HTTP >= 400 (descontado o ruído do layout raiz)', relevantes.length === 0, relevantes.slice(0, 5).join(' | '))
await browser.close()
encerrar()
