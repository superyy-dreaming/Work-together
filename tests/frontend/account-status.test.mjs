import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
const dataURL = text => `data:text/javascript;base64,${Buffer.from(text).toString('base64')}`;
const ui = dataURL(await readFile(new URL('../../app/static/ui.js', import.meta.url),'utf8'));
const source = (await readFile(new URL('../../app/static/account-status.js',import.meta.url),'utf8')).replace("'./ui.js'", JSON.stringify(ui));
const {usageSummary} = await import(dataURL(source));
test('已用和剩余明确区分，0%不被当成缺失值',()=>{
  assert.equal(usageSummary({state:'reported',used_pct:23,remaining_pct:77,period:'weekly'}).main,'剩余 77%');
  assert.equal(usageSummary({state:'recent',used_pct:100,remaining_pct:0}).main,'剩余 0%');
  assert.equal(usageSummary({state:'recent',used_pct:0,remaining_pct:100}).main,'剩余 100%');
});
test('未知、异常和周期到期不显示虚构余额',()=>{
  assert.equal(usageSummary().main,'剩余未知');
  assert.equal(usageSummary({state:'unavailable',remaining_pct:77}).main,'上次剩余 77%');
  const expired = usageSummary({state:'reset_due',remaining_pct:null,last_remaining_pct:77});
  assert.equal(expired.main,'剩余未知');
  assert.equal(expired.previous,'上一周期剩余 77%');
});
