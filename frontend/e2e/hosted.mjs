import assert from 'node:assert/strict';
import {chromium} from 'playwright';

const browser = await chromium.launch();
try {
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto('http://127.0.0.1:3100');
  await page.getByLabel('Operator key').fill(process.env.E2E_OPERATOR_KEY);
  await page.getByRole('button', {name:'Sign in'}).click();
  await page.getByText('API connected', {exact:true}).waitFor();
  await page.getByRole('heading', {name:'Recorded experiment'}).waitFor();
  await page.getByRole('button', {name:'Inspect Cache'}).click();
  assert.match(await page.locator('.service-detail').innerText(), /Cache/);
  await page.getByLabel('INTERVENTION').selectOption('delay');
  await page.getByRole('button', {name:'Run experiment'}).click();
  await page.getByText('Experiment finished', {exact:true}).waitFor({timeout:240000});
  await page.getByText('14/14 batches').waitFor();
  const response = await page.request.get('http://127.0.0.1:8100/lab', {
    headers: {Authorization: 'Bearer ' + process.env.E2E_OPERATOR_KEY}
  });
  assert.equal(response.status(), 200);
  const result = await response.json();
  assert.equal(result.status, 'complete');
  console.log('Live latency verdict:', result.outcome);
  await page.getByRole('button', {name:'Sign out'}).click();
  await page.getByLabel('Operator key').waitFor();
  await page.getByRole('link', {name:'Research',exact:true}).click();
  await page.getByText('98.31%', {exact:true}).waitFor();
  await page.getByRole('heading', {name:'Forecasting research'}).waitFor();
  assert.deepEqual(errors, []);
  console.log('Authenticated Chromium workflow passed, including a fresh latency intervention.');
} finally {
  await browser.close();
}
