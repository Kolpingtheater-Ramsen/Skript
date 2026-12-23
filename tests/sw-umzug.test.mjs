import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'
import vm from 'node:vm'

const source = await readFile(new URL('../sw-umzug.js', import.meta.url), 'utf8')

/** Run the worker with a fake browser and return what it did, in order. */
async function activate({ cacheNames = [], urls = [], failingCaches = false } = {}) {
  const calls = []
  const listeners = {}
  const self = {
    addEventListener: (type, listener) => { listeners[type] = listener },
    skipWaiting: () => calls.push('skipWaiting'),
    clients: {
      claim: async () => calls.push('claim'),
      matchAll: async () => urls.map((url) => ({
        url,
        navigate: async (next) => {
          calls.push(`navigate ${next}`)
          throw new TypeError('already leaving')
        },
      })),
    },
    registration: { unregister: async () => calls.push('unregister') },
  }
  const caches = {
    keys: async () => {
      if (failingCaches) throw new Error('storage unavailable')
      return cacheNames
    },
    delete: async (name) => calls.push(`delete ${name}`),
  }
  vm.runInNewContext(source, { self, caches, URL, console: { warn() {} } })

  listeners.install()
  let done
  listeners.activate({ waitUntil: (promise) => { done = promise } })
  await done
  return { calls, listeners }
}

test('the last worker removes only the caches of this site, leaves and reloads', async () => {
  const { calls, listeners } = await activate({
    cacheNames: ['drehbuch-cache-v1', 'drehbuch-cache-nexus', 'something-else'],
    urls: ['https://skript.example/?play=a', 'https://skript.example/viewer.html'],
  })

  assert.deepEqual(calls, [
    'skipWaiting',
    'delete drehbuch-cache-v1',
    'delete drehbuch-cache-nexus',
    'claim',
    'unregister',
    'navigate https://skript.example/?play=a',
    'navigate https://skript.example/viewer.html',
  ])
  assert.deepEqual(Object.keys(listeners).sort(), ['activate', 'install'])
})

test('the page with the notes is not reloaded', async () => {
  const { calls } = await activate({ urls: ['https://skript.example/umzug?play=a'] })
  assert.deepEqual(calls, ['skipWaiting', 'claim', 'unregister'])
})

test('unavailable cache storage does not keep the worker installed', async () => {
  const { calls } = await activate({ failingCaches: true, urls: ['https://skript.example/'] })
  assert.deepEqual(calls, ['skipWaiting', 'claim', 'unregister', 'navigate https://skript.example/'])
})
