// 표 정렬: <table data-sortable> 의 th 를 누르면 숫자/문자 정렬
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
