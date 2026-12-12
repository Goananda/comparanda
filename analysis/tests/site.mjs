import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { runInNewContext } from 'node:vm';
import { parseHTML } from 'linkedom/worker';

const read = path => readFileSync(new URL(path, import.meta.url), 'utf8');
const html = read('../../index.html');
const d3 = read('../node_modules/d3/dist/d3.min.js');

// Exercise the built page offline, including its embedded data and navigation.
function openPage(hash) {
  const { window, document } = parseHTML(html);
  const location = { hash };
  const history = { pushState(_s, _t, url) { location.hash = url; } };
  const context = {
    window, document, history, location, navigator: { maxTouchPoints: 0 },
    ResizeObserver: class { observe() {} disconnect() {} },
    matchMedia: () => ({ matches: true }), setTimeout, clearTimeout
  };
  window.scrollTo = () => {};
  const find = s => document.querySelector(s);
  runInNewContext(d3, context);
  runInNewContext(find('script:not([id]):not([src])').textContent, context);
  function restore(h) {
    location.hash = h;
    window.dispatchEvent(new window.Event('popstate'));
    window.dispatchEvent(new window.Event('hashchange'));
  }
  return { window, document, find, location, restore, d3: context.d3 };
}

test('Each map counts the dots it draws and the subset at 15 or above', () => {
  const { document, find } = openPage('#complexes');
  const data = JSON.parse(find('#data').textContent);
  for (const lang of ['en', 'ru', 'en']) {
    find('#langSeg button[data-v="' + lang + '"]').click();
    const cards = [...document.querySelectorAll('#nmfGrid .ncard')];
    assert.equal(cards.length, 12);
    cards.forEach((card, i) => {
      const weights = data.nmf[i].w;
      const dots = card.querySelectorAll('path.mk').length;
      assert.equal(dots, weights.filter(w => w >= 5).length);
      const text = card.querySelector('.nmf-counts').textContent;
      assert.ok(text.includes(lang === 'ru' ? 'на карте' : 'on the map'));
      assert.deepEqual(text.match(/\d+/g).map(Number), [dots, weights.filter(w => w >= 15).length, 15]);
    });
  }
});

test('Atlas links survive selection, reload, history navigation and invalid codes', () => {
  const { window, find, location, restore } = openPage('#complexes');
  const code = () => find('#moHead .bigcode').textContent;
  find('#nmfGrid .ncard button[data-m]').click();
  assert.equal(location.hash, '#motifs/' + code());
  restore('#motifs');
  assert.equal(code(), 'a36');
  const input = find('#moSearch');
  input.value = 'm81';
  input.dispatchEvent(new window.Event('input'));
  input.dispatchEvent(Object.assign(new window.Event('keydown'), { key: 'Enter' }));
  assert.equal(location.hash, '#motifs/m81');
  assert.equal(code(), 'm81');
  const data = JSON.parse(find('#data').textContent);
  assert.equal(find('#moMap').querySelectorAll('path.mk.on').length, data.inc[data.m.id.indexOf('m81')].length);
  assert.equal(openPage(location.hash).find('#moHead .bigcode').textContent, 'm81');
  restore('#motifs/C6');
  assert.equal(code(), 'c6');
  restore('#motifs/m81');
  assert.equal(code(), 'm81');
  restore('#motifs/unknown');
  assert.equal(code(), 'a36');
});

test('Home and cluster maps distinguish all traditions from clustered traditions', () => {
  const { window, document, find, restore, d3 } = openPage('#home');
  const data = JSON.parse(find('#data').textContent);
  const geo = JSON.parse(find('#geo').textContent);
  const projection = d3.geoEqualEarth().rotate([-153, 0]).fitWidth(geo.W, { type: 'Sphere' });
  const expected = data.g.lon.map((lon, i) =>
    Array.from(projection([lon, data.g.lat[i]]), v => Math.round(v * 10) / 10));
  assert.deepEqual(geo.gxy, expected);
  const total = data.g.name.length;
  const kept = data.g.n.filter(n => n >= 15).length;
  assert.equal(document.querySelectorAll('#hmMap path.mk').length, total);
  restore('#clusters');
  assert.equal(document.querySelectorAll('#clMap path.mk').length, total);
  assert.equal(document.querySelectorAll('#clMap path.mk.low').length, total - kept);
  assert.equal(document.querySelectorAll('#clUmap path.mk').length, kept);
  for (const caption of document.querySelectorAll('.map-coverage')) {
    assert.deepEqual(caption.textContent.match(/\d+/g).map(Number), [total, kept, total - kept, 15]);
  }
  for (let k = 2; k <= 12; k++) {
    find('#kRange').value = String(k);
    find('#kRange').dispatchEvent(new window.Event('input'));
    const sizes = [...document.querySelectorAll('#clLegend .ct')].map(el => Number(el.textContent));
    assert.equal(sizes.length, k);
    assert.equal(sizes.reduce((a, b) => a + b), kept);
  }
});
