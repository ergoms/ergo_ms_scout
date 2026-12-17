const assert = require('node:assert/strict')
const path = require('node:path')
const { pathToFileURL } = require('node:url')

module.exports = async function checkAuto(browser, output) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 980 } })
  const errors = []
  page.on('pageerror', (error) => errors.push(error.message))
  page.setDefaultTimeout(10000)
  try {
    await page.goto(pathToFileURL(path.join(output, 'fixture.html')).href)
    const ui = page.locator('.scout-workflow')
    const find = ui.getByRole('button', { name: 'Найти ссылки', exact: true })
    await find.waitFor()
    assert.equal(await ui.locator('.scout-mode').count(), 4)
    await page.screenshot({ path: path.join(output, 'auto-modes.png'), fullPage: true })
    await find.click()
    const source = ui.locator('#scout-auto-url')
    await source.fill('https://events.example/list')
    assert.equal(await ui.locator('#scout-auto-scope').inputValue(), 'follow')
    await ui.locator('#scout-auto-scope').selectOption('catalog')
    await ui.locator('#scout-auto-filter').fill('/item/')
    for (const width of [1440, 768, 360, 320]) {
      await page.setViewportSize({ width, height: 980 })
      assert.ok(
        await ui.evaluate((el) => el.scrollWidth <= el.clientWidth + 1),
        'Overflow at ' + width,
      )
      if (width === 1440 || width === 360)
        await page.screenshot({ path: path.join(output, 'auto-' + width + '.png'), fullPage: true })
    }
    await find.click()
    await ui.getByRole('heading', { name: 'Предпросмотр готов' }).waitFor()
    const data = await page.evaluate(() => window.__scoutTest)
    assert.equal(data.job.revision.crawl.auto_links, 'catalog')
    assert.equal(data.job.revision.crawl.mode, 'site')
    assert.equal(data.job.revision.crawl.auto_filter, '/item/')
    assert.deepEqual(data.job.revision.seed_urls, ['https://events.example/list'])
    assert.equal(
      data.calls.some(([, url]) => /plan-suggestions|approve|start/.test(url)),
      false,
    )
    await ui.getByRole('button', { name: 'К подтверждению', exact: true }).click()
    await ui.getByText('Только страницы каталога', { exact: true }).waitFor()
    assert.ok((await ui.locator('.scout-plan--expanded').innerText()).includes('/item/'))
    await ui.getByRole('button', { name: 'Подтвердить план и запустить', exact: true }).click()
    await ui.getByRole('button', { name: 'Пауза', exact: true }).waitFor()
    await page.evaluate(() => {
      Object.assign(window.__scoutTest.run, {
        status: 'completed_with_errors',
        stop_reason: 'captcha_required',
      })
    })
    await ui.getByText(/Сайт запросил проверку человека/).waitFor()
    assert.ok((await ui.innerText()).includes('https://events.example/item/0'))
    console.log(
      'Auto mode passed: link preview, scope, confirmation, partial result and challenge alert.',
    )
    assert.deepEqual(errors, [])
  } finally {
    await page.close()
  }
}
