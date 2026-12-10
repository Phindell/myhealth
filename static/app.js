/* MyHealth charts (Chart.js). Dates are plotted on a linear axis of day timestamps. */
(function () {
  'use strict';
  var DAY = 864e5;
  var charts = {};

  function css(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
  function ts(s) { return Date.parse(s.slice(0, 10) + 'T12:00:00'); }
  function fmtDay(v) { return new Date(v).toLocaleDateString(undefined, { day: 'numeric', month: 'short' }); }
  function fmtDayY(v) { return new Date(v).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }); }

  function get(params) {
    var q = new URLSearchParams();
    Object.keys(params || {}).forEach(function (k) { if (params[k] !== null && params[k] !== '' && params[k] !== undefined) q.set(k, params[k]); });
    return fetch('/api/series?' + q.toString(), { credentials: 'same-origin' }).then(function (r) { return r.json(); });
  }

  // Vertical dashed lines at dose changes, labelled at the top.
  var doseMarkers = {
    id: 'doseMarkers',
    afterDatasetsDraw: function (chart, args, opts) {
      var marks = opts && opts.marks; if (!marks || !marks.length) return;
      var x = chart.scales.x, area = chart.chartArea, ctx = chart.ctx;
      ctx.save();
      ctx.strokeStyle = css('--marker'); ctx.fillStyle = css('--text-2');
      ctx.setLineDash([4, 4]); ctx.lineWidth = 1;
      ctx.font = '11px -apple-system, sans-serif'; ctx.textAlign = 'left';
      var lastLabelX = -1e9;
      marks.forEach(function (m) {
        var px = x.getPixelForValue(ts(m.date));
        if (px < area.left || px > area.right) return;
        ctx.beginPath(); ctx.moveTo(px, area.top); ctx.lineTo(px, area.bottom); ctx.stroke();
        if (px - lastLabelX > 44) { ctx.fillText(m.label, Math.min(px + 3, area.right - 36), area.top + 10); lastLabelX = px; }
      });
      ctx.restore();
    }
  };
  // Shaded reference band (lab range) and goal line.
  var bands = {
    id: 'bands',
    beforeDatasetsDraw: function (chart, args, opts) {
      if (!opts) return;
      var y = chart.scales.y, a = chart.chartArea, ctx = chart.ctx;
      ctx.save();
      if (opts.lo != null || opts.hi != null) {
        var top = opts.hi != null ? y.getPixelForValue(opts.hi) : a.top;
        var bot = opts.lo != null ? y.getPixelForValue(opts.lo) : a.bottom;
        top = Math.max(top, a.top); bot = Math.min(bot, a.bottom);
        if (bot > top) { ctx.fillStyle = css('--good-bg'); ctx.fillRect(a.left, top, a.right - a.left, bot - top); }
      }
      if (opts.goal != null) {
        var gy = y.getPixelForValue(opts.goal);
        if (gy >= a.top && gy <= a.bottom) {
          ctx.strokeStyle = css('--good'); ctx.lineWidth = 1.5; ctx.setLineDash([2, 3]);
          ctx.beginPath(); ctx.moveTo(a.left, gy); ctx.lineTo(a.right, gy); ctx.stroke();
          ctx.fillStyle = css('--text-2'); ctx.font = '11px -apple-system, sans-serif'; ctx.fillText('Goal', a.left + 4, gy - 4);
        }
      }
      ctx.restore();
    }
  };

  function baseOptions(o) {
    o = o || {};
    var grid = css('--grid'), text = css('--text-2');
    return {
      responsive: true, maintainAspectRatio: false, animation: false,
      interaction: { mode: 'nearest', axis: 'x', intersect: false },
      layout: { padding: { top: 14 } },
      scales: {
        x: { type: 'linear', min: o.min, max: o.max, grid: { display: false }, border: { color: grid },
             ticks: { color: text, maxTicksLimit: 5, maxRotation: 0, callback: fmtDay, font: { size: 11 } } },
        y: { grid: { color: grid }, border: { display: false }, beginAtZero: !!o.zero, suggestedMin: o.ymin, suggestedMax: o.ymax, max: o.yhard,
             ticks: { color: text, maxTicksLimit: 6, stepSize: o.ystep, font: { size: 11 } } }
      },
      plugins: {
        legend: { display: false },
        tooltip: { displayColors: (o.series || 1) > 1, callbacks: { title: function (it) { return it.length ? fmtDayY(it[0].parsed.x) : ''; } } },
        doseMarkers: { marks: o.marks || [] },
        bands: o.bands || null
      }
    };
  }

  function draw(id, type, datasets, opts) {
    var el = document.getElementById(id); if (!el) return;
    if (charts[id]) charts[id].destroy();
    var hasData = datasets.some(function (d) { return d.data.length; });
    var holder = el.parentNode;
    var empty = holder.querySelector('.empty');
    if (!hasData) {
      el.style.display = 'none';
      if (!empty) { empty = document.createElement('div'); empty.className = 'empty'; empty.textContent = 'No data for this period yet.'; holder.appendChild(empty); }
      return;
    }
    el.style.display = ''; if (empty) empty.remove();
    charts[id] = new Chart(el, { type: type, data: { datasets: datasets }, options: baseOptions(opts), plugins: [doseMarkers, bands] });
  }

  function line(label, color, data, extra) {
    var d = { label: label, data: data, borderColor: color, backgroundColor: color, borderWidth: 2, tension: 0.25,
              pointRadius: data.length > 40 ? 0 : 3, pointHoverRadius: 5, pointBackgroundColor: color, spanGaps: true };
    return Object.assign(d, extra || {});
  }
  function bar(label, color, data) {
    return { label: label, data: data, backgroundColor: color, borderRadius: 4, borderSkipped: 'bottom', barPercentage: 0.8, categoryPercentage: 1, maxBarThickness: 14 };
  }
  function xrange(days) { return days ? { min: Date.now() - days * DAY, max: Date.now() + DAY / 2 } : {}; }
  function pts(rows, key, xkey) { return rows.filter(function (r) { return r[key] != null; }).map(function (r) { return { x: ts(r[xkey || 'date']), y: r[key] }; }); }

  function wireRange(container, fn) {
    if (!container) return;
    container.querySelectorAll('button').forEach(function (b) {
      b.addEventListener('click', function (e) {
        e.preventDefault();
        container.querySelectorAll('button').forEach(function (x) { x.classList.add('ghost'); });
        b.classList.remove('ghost');
        fn(b.dataset.days ? +b.dataset.days : null);
      });
    });
  }

  var GLP = {};

  GLP.weightChart = function (id, days, sinceDate) {
    function render(d) {
      get({ days: d }).then(function (s) {
        var w = s.weights;
        if (sinceDate) {
          var i = w.findIndex(function (r) { return r.date >= sinceDate; });
          w = i > 0 ? w.slice(i - 1) : w;
        }
        draw(id, 'line', [line('Weight (' + s.unit + ')', css('--s1'), pts(w, 'weight'))],
             Object.assign(xrange(d), { marks: s.doses, bands: { goal: s.goal } }));
      });
    }
    render(days);
    wireRange(document.querySelector('[data-range-for="' + id + '"]'), render);
  };

  GLP.bpChart = function (id, days) {
    function render(d) {
      get({ days: d }).then(function (s) {
        draw(id, 'line', [
          line('Systolic', css('--s1'), pts(s.bp, 'systolic', 'taken_at')),
          line('Diastolic', css('--s2'), pts(s.bp, 'diastolic', 'taken_at'))
        ], Object.assign(xrange(d), { marks: s.doses, series: 2 }));
      });
    }
    render(days);
    wireRange(document.querySelector('[data-range-for="' + id + '"]'), render);
  };

  GLP.labChart = function (id, name) {
    get({ lab: name }).then(function (s) {
      var rows = s.lab || [], last = rows[rows.length - 1] || {};
      var vals = rows.map(function (r) { return r.value; });
      var lo = last.ref_low, hi = last.ref_high;
      var all = vals.concat([lo, hi].filter(function (v) { return v != null; }));
      var pad = (Math.max.apply(null, all) - Math.min.apply(null, all)) * 0.15 || 1;
      var opts = { marks: s.doses, bands: { lo: lo, hi: hi }, ymin: Math.min.apply(null, all) - pad, ymax: Math.max.apply(null, all) + pad };
      if (rows.length === 1) { var t = ts(rows[0].date); opts.min = t - 30 * DAY; opts.max = t + 30 * DAY; }
      draw(id, 'line', [line(name, css('--s1'), pts(rows, 'value'), { pointRadius: 4 })], opts);
    });
  };

  GLP.trends = function (days) {
    function render(d) {
      get({ days: d }).then(function (s) {
        var r = xrange(d), m = s.doses;
        var o = function (x) { return Object.assign({}, r, { marks: m }, x || {}); };
        draw('tWeight', 'line', [line('Weight', css('--s1'), pts(s.weights, 'weight'))], o({ bands: { goal: s.goal } }));
        draw('tFat', 'line', [line('Body fat %', css('--s2'), pts(s.weights, 'fat_pct'))], o());
        draw('tMuscle', 'line', [line('Muscle', css('--s3'), pts(s.weights, 'muscle'))], o());
        var worst = {};
        s.symptoms.forEach(function (x) { worst[x.date] = Math.max(worst[x.date] || 0, x.severity); });
        draw('tSym', 'bar', [bar('Worst severity', css('--s2'), Object.keys(worst).map(function (k) { return { x: ts(k), y: worst[k] }; }))], o({ zero: true, yhard: 5, ystep: 1 }));
        draw('tSteps', 'bar', [bar('Steps', css('--s1'), pts(s.stats, 'steps'))], o({ zero: true }));
        draw('tSleep', 'bar', [bar('Sleep (h)', css('--s1'), pts(s.stats, 'sleep_hours'))], o({ zero: true }));
        draw('tRhr', 'line', [line('Resting HR', css('--s1'), pts(s.stats, 'resting_hr'))], o());
      });
    }
    render(days);
    wireRange(document.getElementById('globalRange'), render);
  };

  // Share the summary PDF through the iPhone/iPad share sheet. The Web Share API needs https;
  // on plain http it falls back to opening the PDF, which has its own share button.
  GLP.sharePdf = function (id, url, viewUrl) {
    var btn = document.getElementById(id); if (!btn) return;
    btn.addEventListener('click', function () {
      var label = btn.textContent;
      btn.disabled = true; btn.textContent = 'Preparing…';
      fetch(url, { credentials: 'same-origin' }).then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.blob();
      }).then(function (blob) {
        var name = 'MyHealth summary ' + new Date().toISOString().slice(0, 10) + '.pdf';
        var file = new File([blob], name, { type: 'application/pdf' });
        if (navigator.canShare && navigator.canShare({ files: [file] })) {
          return navigator.share({ files: [file], title: 'MyHealth summary' }).catch(function (e) {
            if (e && e.name !== 'AbortError') throw e;
          });
        }
        window.open(viewUrl, '_blank');
      }).catch(function (e) {
        alert('Could not make the PDF: ' + e.message);
      }).finally(function () { btn.disabled = false; btn.textContent = label; });
    });
  };

  // Default the "time" field on BP to now.
  document.querySelectorAll('input[data-now]').forEach(function (i) {
    if (!i.value) { var n = new Date(); i.value = String(n.getHours()).padStart(2, '0') + ':' + String(n.getMinutes()).padStart(2, '0'); }
  });

  window.GLP = GLP;
})();
