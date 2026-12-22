// The expected commit is supplied by the release, never inferred from the page.
const assert = require('node:assert/strict')
const path = require('node:path')
const { chromium } = require(require.resolve('playwright', {
  paths: [__dirname, path.resolve(__dirname, '../packages/trajectory-workbench')],
}))

async function verify(lane, origin, revision) {
  assert.match(revision, /^[a-f0-9]{40}$/)
  const expected = lane + ' · ' + revision.slice(0, 9)
  const browser = await chromium.launch({ headless: true, channel: 'chrome' })
    .catch(() => chromium.launch({ headless: true }))
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 960 } })
    page.setDefaultTimeout(15000)
    const response = await page.request.get(new URL('/api/v1/deployment-version', origin).href)
    assert.equal(response.ok(), true, 'Cannot read the deployment receipt')
    const receipt = await response.json()
    for (const key of ['revision', 'backend', 'executor']) {
      assert.equal(receipt[key], revision, lane + ' ' + key)
    }
    const access = await page.request.get(new URL('/api/v1/thread-access', origin).href)
    assert.ok(access.ok(), 'Cannot determine the App entry point')
    const { mode, authenticated } = await access.json()
    const surface = mode === 'account' && !authenticated ? '.auth-gate-card' : '.workspace-navfoot'
    await page.goto(origin, { waitUntil: 'domcontentloaded' })
    const badge = page.locator(surface + ' .app-version[aria-label="App 版本"]:visible')
    // A transient workspace shell can precede the login form.
    await badge.first().waitFor()
    await page.waitForFunction(selector => Array.from(document.querySelectorAll(selector))
      .some(el => el.getClientRects().length && !el.innerText.includes('版本待核对')), surface + ' .app-version')
    assert.equal(await badge.count(), 1, 'Expected one visible version')
    const shown = (await badge.innerText()).trim()
    assert.equal(shown, expected, 'Unexpected version in the App')
    const lines = (await badge.getAttribute('title'))?.split('\n')
    assert.ok(lines?.includes('前端 ' + revision), 'App commit mismatch')
    assert.ok(await badge.evaluate(el => {
      const box = el.getBoundingClientRect()
      return el.scrollWidth <= el.clientWidth && box.left >= 0 && box.right <= innerWidth &&
        box.top >= 0 && box.bottom <= innerHeight
    }), 'Version is clipped')
    const clip = await badge.boundingBox()
    assert.ok(clip, 'No visible version')
    await page.screenshot({
      clip,
      path: path.join('runs', 'verification', lane + '-' + revision.slice(0, 9) + '-version.png'),
    })
    assert.equal((await badge.innerText()).trim(), expected, 'Version changed during load')
    console.log('Verified ' + shown)
  } finally {
    await browser.close()
  }
}

verify(...process.argv.slice(2)).catch(error => {
  console.error(error.message)
  process.exitCode = 1
})
