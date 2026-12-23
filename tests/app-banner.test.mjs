import assert from 'node:assert/strict'
import test from 'node:test'
import vm from 'node:vm'
import { readFile } from 'node:fs/promises'

const APP = 'https://app.kolpingtheater-ramsen.de/'
const html = await readFile(new URL('../templates/index.html', import.meta.url), 'utf8')
const plays = JSON.parse(
  await readFile(new URL('../static/data/plays.json', import.meta.url), 'utf8')
)
const script = html.match(/<script id="app-banner-script">([\s\S]*?)<\/script>/)[1]
const startHref = html.match(/<a id="app-banner-link"[^>]* href="([^"]*)"/)[1]

function storage(values = {}) {
  return {
    getItem: (key) => values[key] ?? null,
    setItem: (key, value) => { values[key] = String(value) },
  }
}

const blockedStorage = {
  getItem() { throw new Error('blocked') },
  setItem() { throw new Error('blocked') },
}

function runBanner({ search = '', local = storage(), session = storage() } = {}) {
  const banner = { hidden: false }
  const link = { href: startHref }
  const close = { addEventListener(type, listener) { this[type] = listener } }
  const elements = { 'app-banner': banner, 'app-banner-link': link, 'app-banner-close': close }
  vm.runInNewContext(script, {
    URLSearchParams,
    document: { getElementById: (id) => elements[id] },
    localStorage: local,
    location: { search },
    sessionStorage: session,
  })
  return { banner, link, close }
}

const address = (search, playId) =>
  runBanner({ search, local: storage(playId === undefined ? {} : { playId }) }).link.href
const playAddress = (id) => `${APP}?target=theaterapp%3A%2F%2Fapp%2Fproductions%2F${id}`

test('banner links to the selected play', () => {
  assert.equal(address(''), APP)
  assert.equal(address('?play=winterstueck2026'), playAddress('winterstueck2026'))
  assert.equal(address('', 'winterstueck2025'), playAddress('winterstueck2025'))
  assert.equal(address('?play=winterstueck2026', 'winterstueck2025'), playAddress('winterstueck2026'))
})

test('banner resolves "default" to the play with the same sheet', () => {
  const [playId] = Object.entries(plays).find(
    ([id, play]) => id !== 'default' && play.sheet === plays.default.sheet
  )
  assert.equal(address('?play=default'), playAddress(playId))
  assert.equal(address('', 'default'), playAddress(playId))
})

test('banner links to the start page for IDs the app would not accept', () => {
  for (const id of ['../events/1', 'a b', 'a/b', '.hidden', 'ä', 'a\n', '"><script>', 'a'.repeat(129)]) {
    assert.equal(address(`?play=${encodeURIComponent(id)}`), APP, JSON.stringify(id))
  }
})

test('banner stays closed for the visit and survives blocked storage', () => {
  const session = storage()
  const first = runBanner({ session })
  assert.equal(first.banner.hidden, false)
  first.close.click()
  assert.equal(first.banner.hidden, true)
  assert.equal(runBanner({ session }).banner.hidden, true)
  assert.equal(runBanner().banner.hidden, false)

  const blocked = runBanner({ local: blockedStorage, session: blockedStorage })
  assert.equal(blocked.link.href, APP)
  assert.equal(blocked.banner.hidden, false)
  blocked.close.click()
  assert.equal(blocked.banner.hidden, true)
})
