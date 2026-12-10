/* Live preview for the /admin editor.
 *
 * Draws the entry being edited with the site's own stylesheet, so the right-
 * hand pane shows (almost exactly) what the published page will look like as
 * you type. It mirrors the block renderers in build.py: when you change how a
 * block looks there, change it here too. Lists of news, jobs and so on, and
 * the featured story, need the other files, so the preview shows a stand-in
 * box for those; the live site fills them in.
 */
(function () {
  var CMS = window.CMS, h = window.h, createClass = window.createClass;

  // ------------------------------------------------------------ text
  function esc(v) {
    return (v === undefined || v === null ? '' : String(v))
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  }
  function attr(v) { return esc(v).replace(/"/g, '&quot;'); }
  function safeUrl(u) { u = (u || '').trim(); return /^(https?:\/\/|mailto:|tel:|#|\/)/i.test(u) ? u : ''; }
  function linkAttrs(u) { return /^http/i.test(u || '') ? ' target="_blank" rel="noopener"' : ''; }

  var IMG = /!\[([^\]]*)\]\(([^)\s]+)\)/g, LINK = /\[([^\]]+)\]\(([^)\s]+)\)/g;

  function inline(text) {
    var s = esc(text);
    s = s.replace(IMG, function (m, alt, src) { src = safeUrl(src); return src ? '<img src="' + attr(src) + '" alt="' + alt + '">' : ''; });
    s = s.replace(LINK, function (m, label, href) { href = safeUrl(href); return href ? '<a href="' + attr(href) + '"' + linkAttrs(href) + '>' + label + '</a>' : label; });
    s = s.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    s = s.replace(/(^|[^*\w])[*_](?!\s)(.+?)[*_](?![*\w])/g, '$1<em>$2</em>');
    return s;
  }

  function markdown(text) {
    var out = [], para = [], items = [], listTag = null, quote = [];
    function flush() {
      if (para.length) out.push('<p>' + inline(para.join(' ')) + '</p>');
      if (items.length) out.push('<' + listTag + '>' + items.map(function (i) { return '<li>' + inline(i) + '</li>'; }).join('') + '</' + listTag + '>');
      if (quote.length) out.push('<blockquote><p>' + inline(quote.join(' ')) + '</p></blockquote>');
      para = []; items = []; listTag = null; quote = [];
    }
    String(text || '').replace(/\r\n/g, '\n').split('\n').forEach(function (raw) {
      var line = raw.trim(), m;
      if (!line) { flush(); return; }
      if ((m = line.match(/^(#{1,6})\s+(.*)$/))) {
        flush(); var lv = Math.min(m[1].length + 2, 5);
        out.push('<h' + lv + '>' + inline(m[2]) + '</h' + lv + '>'); return;
      }
      var b = line.match(/^[-*+]\s+(.*)$/), n = line.match(/^\d+[.)]\s+(.*)$/);
      if (b || n) {
        var tag = b ? 'ul' : 'ol';
        if (para.length || quote.length || (listTag && listTag !== tag)) flush();
        listTag = tag; items.push((b || n)[1]); return;
      }
      if (line.charAt(0) === '>') { if (para.length || items.length) flush(); quote.push(line.replace(/^>\s*/, '')); return; }
      if (items.length) { items[items.length - 1] += ' ' + line; return; }
      if (quote.length) flush();
      para.push(line);
    });
    flush();
    return out.join('\n');
  }

  function plain(text, limit) {
    var s = String(text || '').replace(IMG, '').replace(LINK, '$1').replace(/[*_#>`]/g, '').replace(/\s+/g, ' ').trim();
    if (limit && s.length > limit) s = s.slice(0, limit - 1).replace(/\s+\S*$/, '') + '…';
    return s;
  }
  function slugify(t) { return (String(t || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')) || 'section'; }
  var MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  function niceDate(iso) {
    var m = String(iso || '').match(/^(\d{4})-(\d{2})-(\d{2})/);
    return m ? MONTHS[+m[2] - 1] + ' ' + (+m[3]) + ', ' + m[1] : esc(iso);
  }
  function badge(item) {
    return item && item.sample ? ' <span class="sample-badge" title="Placeholder content. Replace it in the site editor.">Sample</span>' : '';
  }

  // ------------------------------------------------------------ blocks
  function section(b, inner, extra) {
    var heading = b.heading, head = '';
    if (heading) head += '<h2>' + esc(heading) + '</h2>';
    if (b.intro) head += '<div class="block-intro">' + markdown(b.intro) + '</div>';
    var tone = (b.background === 'sand' || b.background === 'navy') ? ' tone-' + b.background : '';
    return '<section class="block block-' + (b.type || 'text') + (extra || '') + tone + '"' +
      (heading ? ' id="' + slugify(heading) + '"' : '') + '><div class="wrap">' + head + inner + '</div></section>';
  }
  function button(label, url, style) {
    url = safeUrl(url);
    if (!label || !url) return '';
    return '<a class="btn btn-' + (style || 'primary') + '" href="' + attr(url) + '"' + linkAttrs(url) + '>' + esc(label) + '</a>';
  }
  function standIn(text) { return '<p class="placeholder-note">' + text + '</p>'; }

  var TONE = { positive: ['good', '▲'], negative: ['bad', '▼'], neutral: ['flat', '●'] };

  function statTiles(stats) {
    return '<div class="stat-grid">' + (stats || []).map(function (s) {
      var delta = '';
      if (s.delta) { var t = TONE[s.delta_tone || 'neutral'] || TONE.neutral; delta = '<p class="stat-delta ' + t[0] + '"><span aria-hidden="true">' + t[1] + '</span> ' + esc(s.delta) + '</p>'; }
      return '<div class="stat"><p class="stat-label">' + esc(s.label) + '</p><p class="stat-value">' + esc(s.value) + '</p>' +
        badge(s).trim() + delta + (s.note ? '<p class="stat-note">' + inline(s.note) + '</p>' : '') + '</div>';
    }).join('') + '</div>';
  }

  function niceMax(v) {
    if (v <= 0) return 1;
    var mag = Math.pow(10, Math.floor(Math.log10(v))), steps = [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10];
    for (var i = 0; i < steps.length; i++) if (steps[i] * mag >= v) return steps[i] * mag;
    return 10 * mag;
  }
  function fmtNum(v, pre, suf) {
    var a = Math.abs(v), s;
    if (a >= 1e9) s = (v / 1e9).toFixed(1).replace(/\.0$/, '') + 'B';
    else if (a >= 1e6) s = (v / 1e6).toFixed(1).replace(/\.0$/, '') + 'M';
    else if (a >= 1e4) s = Math.round(v / 1e3) + 'K';
    else if (v === Math.round(v)) s = v.toLocaleString('en-US');
    else s = v.toLocaleString('en-US', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
    return (pre || '') + s + (suf || '');
  }
  function barPath(x, y, w, hgt) {
    var r = Math.min(4, w / 2, hgt), f = function (n) { return n.toFixed(1); };
    return 'M' + f(x) + ',' + f(y + hgt) + ' V' + f(y + r) + ' Q' + f(x) + ',' + f(y) + ' ' + f(x + r) + ',' + f(y) +
      ' H' + f(x + w - r) + ' Q' + f(x + w) + ',' + f(y) + ' ' + f(x + w) + ',' + f(y + r) + ' V' + f(y + hgt) + ' Z';
  }

  var BLOCKS = {
    text: function (b) { return section(b, '<div class="prose">' + markdown(b.body) + '</div>'); },

    hero_stat: function (b) {
      var x = '<div class="hero-stat">';
      if (b.eyebrow) x += '<p class="eyebrow">' + esc(b.eyebrow) + '</p>';
      x += '<p class="hero-figure">' + esc(b.value) + badge(b) + '</p><p class="hero-label">' + esc(b.label) + '</p>';
      if (b.source) x += '<p class="source">Source: ' + inline(b.source) + '</p>';
      if (b.body) x += '<div class="hero-body">' + markdown(b.body) + '</div>';
      var btns = button(b.button_label, b.button_url) + button(b.second_button_label, b.second_button_url, 'ghost');
      if (btns) x += '<div class="btn-row">' + btns + '</div>';
      return '<section class="block block-hero_stat"><div class="wrap">' + x + '</div></div></section>';
    },

    audiences: function (b) {
      return section(b, '<div class="audience-grid">' + (b.items || []).map(function (a) {
        return '<a class="audience" href="' + attr(safeUrl(a.url) || '#') + '"><span class="audience-label">' + esc(a.label) +
          '</span><span class="audience-desc">' + esc(a.description) + '</span><span class="arrow" aria-hidden="true">→</span></a>';
      }).join('') + '</div>');
    },

    cards: function (b) {
      return section(b, '<div class="card-grid">' + (b.cards || []).map(function (c) {
        var link = (safeUrl(c.link_url) && c.link_label) ? '<a class="card-link" href="' + attr(safeUrl(c.link_url)) + '">' + esc(c.link_label) + ' →</a>' : '';
        return '<div class="card"><h3>' + esc(c.title) + '</h3><div class="prose">' + markdown(c.body) + '</div>' + link + '</div>';
      }).join('') + '</div>');
    },

    stats: function (b) {
      return section(b, statTiles(b.stats) + (b.source ? '<p class="source">Source: ' + inline(b.source) + '</p>' : ''));
    },

    chart: function (b) {
      var pts = (b.points || []).map(function (p) { return [String(p.label || ''), parseFloat(p.value)]; })
        .filter(function (p) { return !isNaN(p[1]); });
      if (!pts.length) return section(b, '<p class="empty">No data yet.</p>');
      var pre = b.prefix || '', suf = b.suffix || '';
      var W = 720, H = 300, L = 56, R = 12, T = 16, B = 32, pw = W - L - R, ph = H - T - B;
      var vmax = niceMax(Math.max.apply(null, pts.map(function (p) { return p[1]; })));
      var col = pw / pts.length, gap = Math.max(2, col * 0.28), bw = col - gap, svg = '';
      for (var i = 0; i < 5; i++) {
        var y = T + ph - ph * i / 4;
        svg += '<line x1="' + L + '" x2="' + (W - R) + '" y1="' + y + '" y2="' + y + '" class="' + (i ? 'grid' : 'axis') + '"/>' +
          '<text x="' + (L - 8) + '" y="' + (y + 4) + '" class="tick" text-anchor="end">' + esc(fmtNum(vmax * i / 4, pre, suf)) + '</text>';
      }
      var hi = 0; pts.forEach(function (p, j) { if (p[1] > pts[hi][1]) hi = j; });
      var every = Math.max(1, Math.ceil(pts.length / 12));
      pts.forEach(function (p, j) {
        var x = L + j * col + gap / 2, hgt = ph * p[1] / vmax, yy = T + ph - hgt;
        svg += '<g class="bar">';
        if (hgt > 0) svg += '<path class="fill" d="' + barPath(x, yy, bw, hgt) + '"/>';
        if (j === hi || j === pts.length - 1) svg += '<text class="val" x="' + (x + bw / 2) + '" y="' + (yy - 6) + '" text-anchor="middle">' + esc(fmtNum(p[1], pre, suf)) + '</text>';
        if (j % every === 0) svg += '<text class="tick" x="' + (x + bw / 2) + '" y="' + (H - 10) + '" text-anchor="middle">' + esc(p[0]) + '</text>';
        svg += '</g>';
      });
      var cap = (b.caption || b.sample) ? '<p class="chart-caption">' + inline(b.caption || '') + badge(b) + '</p>' : '';
      if (b.source) cap += '<p class="source">Source: ' + inline(b.source) + '</p>';
      return section(b, '<figure class="chart"><div class="chart-box"><svg viewBox="0 0 ' + W + ' ' + H + '">' + svg + '</svg></div>' + cap + '</figure>');
    },

    faq: function (b) {
      return section(b, (b.items || []).map(function (q, j) {
        return '<details class="faq"' + (j === 0 ? ' open' : '') + '><summary>' + esc(q.question) + '</summary><div class="prose">' + markdown(q.answer) + '</div></details>';
      }).join(''));
    },

    cta: function (b) {
      return '<section class="block block-cta"><div class="wrap"><div class="cta-box"><div><h2>' + esc(b.heading) + '</h2><div class="prose">' +
        markdown(b.body) + '</div></div><div class="btn-row">' + button(b.button_label, b.button_url) +
        button(b.second_button_label, b.second_button_url, 'ghost') + '</div></div></div></section>';
    },

    form: function (b) {
      var url = safeUrl(b.form_url), body = '<div class="prose">' + markdown(b.body) + '</div>', inner;
      if (!url) inner = body + standIn("This form isn't connected yet. Paste a Microsoft Forms or Google Forms link into this block.");
      else if (b.embed) inner = body + standIn('The form will appear here on the live page.');
      else inner = body + '<div class="btn-row">' + button(b.button_label || 'Open the form', url) + '</div>';
      return section(b, '<div class="form-block">' + inner + '</div>');
    },

    downloads: function (b) {
      return section(b, '<ul class="download-list">' + (b.files || []).map(function (f) {
        var url = safeUrl(f.file || f.url);
        var fmt = f.format || (/\.[a-z0-9]{2,4}$/i.test(url) ? url.split('.').pop().toUpperCase() : 'Link');
        var title = url ? '<a href="' + attr(url) + '">' + esc(f.title) + '</a>' : esc(f.title);
        return '<li class="download"><span class="fmt">' + esc(fmt) + '</span><div><p class="dl-title">' + title + badge(f) +
          '</p><p class="dl-desc">' + inline(f.description || '') + '</p></div></li>';
      }).join('') + '</ul>');
    },

    video: function (b) {
      var inner = b.url ? standIn('Video: ' + esc(b.url) + '. It plays here on the live page.')
        : '<div class="video video-empty"><p>Video coming soon. Paste a YouTube or Vimeo link into this block.</p></div>';
      if (b.caption) inner += '<p class="chart-caption">' + inline(b.caption) + '</p>';
      return section(b, inner);
    },

    featured: function (b) {
      return section(b, '<div class="featured"><p class="meta">Featured story</p><h3>The newest story marked "Feature on the home page" shows here.</h3></div>');
    },

    newsletter: function (b) {
      var url = safeUrl(b.form_url);
      return '<section class="block block-newsletter"><div class="wrap"><div class="newsletter"><div><h2>' + esc(b.heading || 'Get the industry newsletter') +
        '</h2><div class="prose">' + markdown(b.body) + '</div></div><div class="btn-row">' +
        (url ? button(b.button_label || 'Sign up', url) : button(b.button_label || 'Sign up', '#')) + '</div></div></div></section>';
    },

    list: function (b) {
      var names = { news: 'news stories', jobs: 'open jobs', research: 'research reports', team: 'people', events: 'upcoming events' };
      return section(b, standIn('The ' + (names[b.source] || 'items') + (b.category ? ' in “' + esc(b.category) + '”' : '') +
        ' show here on the live page. Add or edit them in their own section of the editor.'));
    }
  };

  // ------------------------------------------------------------ previews
  function pageHtml(p) {
    var body = '';
    if (p.title && p.title !== 'Home') {
      body += '<section class="page-head"><div class="wrap"><p class="eyebrow">' + esc(p.eyebrow || '') + '</p><h1>' + esc(p.title) +
        '</h1><div class="lede">' + markdown(p.intro) + '</div>';
      var anchors = (p.blocks || []).filter(function (b) { return b.heading && b.type !== 'cta' && b.type !== 'newsletter'; });
      if (anchors.length >= 3) {
        body += '<nav class="on-this-page" aria-label="On this page"><p>On this page</p><ul>' + anchors.map(function (b) {
          return '<li><a href="#' + slugify(b.heading) + '">' + esc(b.heading) + '</a></li>';
        }).join('') + '</ul></nav>';
      }
      body += '</div></section>';
    }
    (p.blocks || []).forEach(function (b) { if (BLOCKS[b.type]) body += BLOCKS[b.type](b); });
    return body;
  }

  function newsHtml(n, asset) {
    var img = n.image ? '<img class="article-image" src="' + attr(asset(n.image)) + '" alt="' + attr(n.image_alt || '') + '">' : '';
    return '<article class="article"><div class="wrap narrow"><p class="eyebrow">News &amp; Insights</p><h1>' + esc(n.title) + badge(n) +
      '</h1><p class="meta">' + esc(n.category || 'News') + ' · ' + niceDate(n.date) + '</p>' + img +
      '<div class="prose">' + markdown(n.body) + '</div></div></article>';
  }

  function itemHtml(kind, x, asset) {
    var inner;
    if (kind === 'jobs') {
      var facts = [x.employer, x.location, x.job_type, x.pay].filter(Boolean).map(esc).join(' · ');
      inner = '<div class="job-list"><details class="job" open><summary><span class="job-title">' + esc(x.title) + badge(x) +
        '</span><span class="job-facts">' + facts + '</span><span class="job-posted">Posted ' + niceDate(x.posted) +
        '</span></summary><div class="prose">' + markdown(x.description) + '</div><div class="btn-row">' + button('Apply', x.apply_url) + '</div></details></div>';
    } else if (kind === 'research') {
      inner = '<div class="card-grid"><div class="card research"><p class="meta">' + esc(x.category) + ' · ' + esc(String(x.date || '').slice(0, 4)) +
        '</p><h3>' + esc(x.title) + badge(x) + '</h3><p>' + esc(x.summary) + '</p>' +
        ((x.file || x.url) ? '<span class="card-link">' + (x.file ? 'Download' : 'View') + ' →</span>' : '') + '</div></div>';
    } else if (kind === 'team') {
      var initials = String(x.name || '?').split(/\s+/).slice(0, 2).map(function (w) { return w.charAt(0); }).join('').toUpperCase();
      var pic = x.photo ? '<img src="' + attr(asset(x.photo)) + '" alt="">' : '<span>' + esc(initials) + '</span>';
      inner = '<div class="people-grid"><div class="person"><div class="avatar">' + pic + '</div><div><p class="person-name">' + esc(x.name) + badge(x) +
        '</p><p class="person-role">' + esc(x.role) + '</p>' + (x.email ? '<a href="mailto:' + attr(x.email) + '">' + esc(x.email) + '</a>' : '') + '</div></div></div>';
    } else {
      var m = String(x.date || '').match(/^(\d{4})-(\d{2})-(\d{2})/);
      inner = '<ul class="event-list"><li class="event"><div class="date-badge"><span>' + (m ? MONTHS[+m[2] - 1].slice(0, 3) : '') + '</span><strong>' +
        (m ? +m[3] : '') + '</strong></div><div><p class="event-title">' + esc(x.title) + badge(x) + '</p><p class="meta">' + niceDate(x.date) +
        (x.end_date ? ' – ' + niceDate(x.end_date) : '') + (x.location ? ' · ' + esc(x.location) : '') + '</p><p>' + inline(x.description || '') + '</p></div></li></ul>';
    }
    return '<section class="block"><div class="wrap"><p class="meta">How this looks in its list on the site</p>' + inner + '</div></section>';
  }

  function template(render) {
    return createClass({
      render: function () {
        var self = this;
        var data = this.props.entry.get('data');
        data = data && data.toJS ? data.toJS() : {};
        var asset = function (p) { var a = self.props.getAsset(p); return a ? a.toString() : p; };
        return h('div', { dangerouslySetInnerHTML: { __html: render(data, asset) } });
      }
    });
  }

  CMS.registerPreviewStyle('/assets/site.css');
  CMS.registerPreviewTemplate('pages', template(pageHtml));
  CMS.registerPreviewTemplate('news', template(newsHtml));
  ['jobs', 'research', 'team', 'events'].forEach(function (kind) {
    CMS.registerPreviewTemplate(kind, template(function (x, asset) { return itemHtml(kind, x, asset); }));
  });
})();
