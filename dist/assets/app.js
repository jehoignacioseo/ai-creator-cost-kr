// ---------- 통화 전환 ----------
(function () {
  var CFG = window.SITE_FX || { usd_krw: 1325, rates: { USD: 1 }, vat: 0.1 };
  var SYM = { USD: '$', EUR: '€', JPY: '¥', CNY: 'CN¥' };
  var KEY = 'acck_currency';

  function num(v, d) {
    return v.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
  }

  function convert(krw, ccy) {
    if (ccy === 'KRW') return { text: num(Math.round(krw * 10) / 10, Math.abs(krw) >= 100 ? 0 : 1) + '원' };
    var net = krw / (1 + CFG.vat);            // 한국 부가세 제외 = 각 사 표시가
    var usd = net / CFG.usd_krw;
    var v = usd * (CFG.rates[ccy] || 1);
    var d = Math.abs(v) >= 100 ? 0 : (Math.abs(v) >= 10 ? 1 : (Math.abs(v) >= 1 ? 2 : 3));
    return { text: (v < 0 ? '-' : '') + SYM[ccy] + num(Math.abs(v), d) };
  }

  function apply(ccy) {
    document.querySelectorAll('.money[data-krw]').forEach(function (el) {
      var krw = parseFloat(el.getAttribute('data-krw'));
      if (isNaN(krw)) return;
      el.textContent = convert(krw, ccy).text;
    });
    document.querySelectorAll('[data-ccy-btn]').forEach(function (b) {
      b.classList.toggle('on', b.getAttribute('data-ccy-btn') === ccy);
      b.setAttribute('aria-pressed', b.getAttribute('data-ccy-btn') === ccy ? 'true' : 'false');
    });
    document.documentElement.setAttribute('data-ccy', ccy);
  }

  function pick(ccy) {
    try { localStorage.setItem(KEY, ccy); } catch (e) {}
    apply(ccy);
  }

  document.addEventListener('click', function (e) {
    var b = e.target.closest('[data-ccy-btn]');
    if (!b) return;
    e.preventDefault();
    pick(b.getAttribute('data-ccy-btn'));
  });

  var saved = null;
  try { saved = localStorage.getItem(KEY); } catch (e) {}
  if (!saved) {
    var lg = (navigator.language || 'ko').toLowerCase();
    saved = lg.indexOf('ko') === 0 ? 'KRW' : (lg.indexOf('ja') === 0 ? 'JPY' : lg.indexOf('zh') === 0 ? 'CNY'
      : (lg.indexOf('en') === 0 ? 'USD' : 'EUR'));
  }
  window.SITE_SET_CURRENCY = pick;
  apply(saved);
})();

// ---------- 표 정렬 ----------
document.addEventListener('click', function (e) {
  var th = e.target.closest('table[data-sortable] th');
  if (!th) return;
  var table = th.closest('table');
  var idx = Array.prototype.indexOf.call(th.parentNode.children, th);
  var tbody = table.tBodies[0];
  var rows = Array.prototype.slice.call(tbody.rows);
  var asc = th.dataset.dir !== 'asc';
  Array.prototype.forEach.call(th.parentNode.children, function (h) { delete h.dataset.dir; });
  th.dataset.dir = asc ? 'asc' : 'desc';
  rows.sort(function (a, b) {
    var ca = a.cells[idx], cb = b.cells[idx];
    var va = ca ? ca.dataset.v : '', vb = cb ? cb.dataset.v : '';
    var na = parseFloat(va), nb = parseFloat(vb);
    var numeric = !isNaN(na) && !isNaN(nb);
    if (numeric) return asc ? na - nb : nb - na;
    va = ca ? ca.textContent.trim() : '';
    vb = cb ? cb.textContent.trim() : '';
    return asc ? va.localeCompare(vb, 'ko') : vb.localeCompare(va, 'ko');
  });
  rows.forEach(function (r) { tbody.appendChild(r); });
});
