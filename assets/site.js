(function () {
  var today = new Date().toISOString().slice(0, 10);

  // Mobile menu
  var toggle = document.querySelector('.nav-toggle');
  var nav = document.getElementById('site-nav');
  if (toggle && nav) {
    toggle.addEventListener('click', function () {
      var open = nav.classList.toggle('open');
      toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
  }

  // Translate links point at the page being read
  document.querySelectorAll('.translate-link').forEach(function (a) {
    a.href = a.href.replace(/([?&]u=)[^&]*/, '$1' + encodeURIComponent(location.href));
  });

  // Job posts past their closing date and events that have ended drop off
  // between site rebuilds too.
  function hidePast(list, attr) {
    var shown = 0;
    list.querySelectorAll('[' + attr + ']').forEach(function (el) {
      var d = el.getAttribute(attr);
      if (d && d < today) el.setAttribute('data-expired', '');
      if (!el.hasAttribute('data-expired')) shown++;
    });
    var empty = list.querySelector('.empty');
    if (empty) empty.hidden = shown > 0;
  }
  document.querySelectorAll('.job-list').forEach(function (l) { hidePast(l, 'data-expires'); });
  document.querySelectorAll('.event-list').forEach(function (l) { hidePast(l, 'data-date'); });
  var style = document.createElement('style');
  style.textContent = '[data-expired]{display:none!important}';
  document.head.appendChild(style);

  // Category filter chips
  document.querySelectorAll('.filter-bar').forEach(function (bar) {
    var list = bar.parentElement.querySelector('.filterable');
    bar.addEventListener('click', function (e) {
      var chip = e.target.closest('.chip');
      if (!chip || !list) return;
      bar.querySelectorAll('.chip').forEach(function (c) { c.setAttribute('aria-pressed', c === chip ? 'true' : 'false'); });
      var f = chip.getAttribute('data-filter');
      list.querySelectorAll('[data-category]').forEach(function (el) {
        if (!f || el.getAttribute('data-category') === f) el.removeAttribute('data-hidden');
        else el.setAttribute('data-hidden', '');
      });
    });
  });

  // Chart tooltips on hover and keyboard focus
  document.querySelectorAll('.chart-box').forEach(function (box) {
    var tip = box.querySelector('.chart-tip');
    var svg = box.querySelector('svg');
    function show(bar) {
      var fill = bar.querySelector('.fill') || bar.querySelector('.hit');
      var r = fill.getBoundingClientRect(), b = box.getBoundingClientRect();
      tip.textContent = bar.getAttribute('data-tip');
      tip.style.left = (r.left - b.left + r.width / 2) + 'px';
      tip.style.top = (r.top - b.top) + 'px';
      tip.hidden = false;
    }
    svg.querySelectorAll('.bar').forEach(function (bar) {
      bar.addEventListener('mouseenter', function () { show(bar); });
      bar.addEventListener('focus', function () { show(bar); });
      bar.addEventListener('mouseleave', function () { tip.hidden = true; });
      bar.addEventListener('blur', function () { tip.hidden = true; });
    });
  });

  // Site search
  var results = document.getElementById('search-results');
  if (results) {
    var input = document.getElementById('q');
    var status = document.getElementById('search-status');
    var q = new URLSearchParams(location.search).get('q') || '';
    input.value = q;
    if (q.trim()) {
      fetch('/search-index.json').then(function (r) { return r.json(); }).then(function (docs) {
        var terms = q.toLowerCase().split(/\s+/).filter(Boolean);
        var hits = docs.map(function (d) {
          var t = (d.t || '').toLowerCase(), x = (d.x || '').toLowerCase(), score = 0;
          for (var i = 0; i < terms.length; i++) {
            if (t.indexOf(terms[i]) >= 0) score += 5;
            else if (x.indexOf(terms[i]) >= 0) score += 1;
            else return null;
          }
          return { d: d, score: score };
        }).filter(Boolean).sort(function (a, b) { return b.score - a.score; });
        status.textContent = hits.length + (hits.length === 1 ? ' result' : ' results') + ' for “' + q + '”';
        hits.slice(0, 50).forEach(function (h) {
          var li = document.createElement('li');
          var a = document.createElement('a');
          a.href = h.d.u; a.textContent = h.d.t;
          var p = document.createElement('p');
          var x = h.d.x || '', at = Math.max(0, x.toLowerCase().indexOf(terms[0]) - 60);
          p.textContent = h.d.k + ' · ' + (at ? '…' : '') + x.slice(at, at + 180) + (x.length > at + 180 ? '…' : '');
          li.appendChild(a); li.appendChild(p); results.appendChild(li);
        });
      });
    }
  }
})();
