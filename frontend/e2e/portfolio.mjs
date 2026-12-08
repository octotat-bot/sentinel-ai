import assert from 'node:assert/strict';
import {chromium} from 'playwright';

const browser = await chromium.launch();
try {
  const visitor = await browser.newContext();
  const page = await visitor.newPage();
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/scenarios', route => route.fulfill({status:503}), {times:1});
  await page.goto('http://127.0.0.1:3100');
  await page.getByText(/free instance can take a few minutes/).waitFor();
  await page.getByRole('heading', {name:'Cache latency', exact:true}).waitFor();
  const slider = page.getByRole('slider', {name:'Replay batch'});
  const evidence = page.getByRole('heading', {name:'Incident evidence'});
  assert.equal(await evidence.count(), 0);
  await page.getByRole('button', {name:'Play replay'}).click();
  await page.waitForFunction(() => Number(document.querySelector('input[type=range]').value) > 0);
  await page.getByRole('button', {name:'Pause replay'}).click();
  await slider.press('End');
  await evidence.waitFor();
  await page.getByRole('button', {name:'Inspect Cache', exact:true}).press('Enter');
  assert.match(await page.locator('.service-detail').innerText(), /Cache.*requests/s);
  const other = await browser.newPage();
  await other.goto('http://127.0.0.1:3100');
  assert.equal(await other.getByRole('slider').inputValue(), '0');
  assert.equal(await other.getByRole('heading',{name:'Incident evidence'}).count(), 0);
  await page.getByLabel('Recorded scenario').selectOption('gateway-ramp');
  await page.getByRole('heading', {name:'Gradual gateway latency',exact:true}).waitFor();
  assert.equal(await slider.inputValue(), '0');
  await slider.press('End');
  await page.getByRole('heading',{name:'Forecast research lab'}).waitFor();
  assert.equal(await page.getByRole('button',{name:'Run experiment'}).count(), 0);
  await page.getByRole('link',{name:'Research', exact:true}).click();
  await page.getByRole('heading',{name:'Recorded RCAEval benchmark'}).waitFor();
  await page.reload();
  await page.getByText('98.31%',{exact:true}).waitFor();
  await page.getByRole('link',{name:'Recorded replay',exact:true}).click();
  await page.getByRole('heading',{name:'Incident replay'}).waitFor();
  await page.setViewportSize({width:375,height:812});
  await page.getByRole('slider').waitFor();
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  assert.deepEqual(errors, []);
  console.log('Static portfolio passed cold-start recovery, independent visitor playback, diagnosis, forecasting and research navigation.');
} finally {
  await browser.close();
}
