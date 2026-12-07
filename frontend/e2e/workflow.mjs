import assert from 'node:assert/strict';
import {chromium} from 'playwright';

const [phase, sessionId] = process.argv.slice(2);
assert.ok(phase === 'live' || phase === 'archive');
const browser = await chromium.launch();
const note = 'Check the first-alert snapshot against the calibration baseline.';
try {
  const page = await browser.newPage({viewport: {width: 1360, height: 940}});
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto('http://127.0.0.1:3000');
  await page.getByText('API connected', {exact: true}).waitFor();
  const picker = page.getByRole('combobox', {name: /Monitoring session/});
  await picker.selectOption(sessionId);
  const review = page.getByRole('heading', {name: 'Incident review'});
  await review.waitFor();
  const status = page.getByLabel('Review status', {exact: true});
  if (phase === 'live') {
    await page.getByRole('button', {name: 'Inspect Cache', exact: true}).press('Enter');
    assert.match(await page.locator('.service-detail').innerText(), /Cache.*requests/s);
    await status.selectOption('investigating');
    await page.getByLabel('Investigation note').fill(note);
    await page.getByRole('button', {name: 'Save review'}).click();
    await page.getByText('Review saved.', {exact: true}).waitFor();
    await page.getByRole('link', {name: 'Research', exact: true}).click();
    await page.getByText('98.31%', {exact: true}).waitFor();
    await page.getByRole('heading', {name: 'Forecasting research'}).waitFor();
    await page.getByRole('link', {name: 'Live console', exact: true}).click();
    await page.getByLabel('INTERVENTION').selectOption('error');
    await page.getByLabel('TARGET SERVICE').selectOption('cache');
    await page.getByRole('button', {name: 'Run experiment'}).click();
    await page.getByText('Experiment finished', {exact: true}).waitFor({timeout: 60000});
    await page.getByRole('heading', {name: 'Recorded experiment'}).waitFor();
    const api = await page.request.get('http://127.0.0.1:8000/lab');
    const run = await api.json();
    assert.equal(run.batches, 14);
    assert.equal(run.status, 'complete');
    const stored = await (await page.request.get('http://127.0.0.1:8000/sessions/'+run.session_id)).json();
    assert.equal(stored.experiment.outcome, run.outcome);
  } else {
    await page.getByRole('button', {name: 'Delete archived session'}).waitFor();
    assert.equal(await status.inputValue(), 'investigating');
    assert.equal(await page.getByLabel('Investigation note').inputValue(), note);
    await page.getByRole('heading', {name: 'Incident evidence'}).waitFor();
    await page.getByLabel('Filter incidents by status').selectOption('investigating');
    assert.equal(await page.locator('#incidents tbody tr').count(), 1);
    await page.setViewportSize({width: 375, height: 812});
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Mobile overflow');
    const history = await (await page.request.get('http://127.0.0.1:8000/sessions')).json();
    const lab = history.sessions.find(s => s.experiment_status === 'complete');
    assert.ok(lab?.archived);
    await picker.selectOption(lab.session_id);
    await page.getByRole('heading', {name: 'Recorded experiment'}).waitFor();
    if (process.env.SENTINEL_E2E_SCREENSHOT) {
      await page.setViewportSize({width: 1360, height: 940});
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.screenshot({path: process.env.SENTINEL_E2E_SCREENSHOT});
    }
  }
  assert.deepEqual(errors, []);
  console.log('Chromium passed the ' + phase + ' workflow.');
} finally {
  await browser.close();
}
