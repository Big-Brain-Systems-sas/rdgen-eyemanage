// EyeManage Support downloadpagina (DT-66666-26): versie en datum uit versie.json.
'use strict';
fetch('versie.json', { cache: 'no-store' })
  .then(function (r) { return r.ok ? r.json() : null; })
  .then(function (v) {
    if (!v || !v.versie) { return; }
    var d = v.gepubliceerd ? new Date(v.gepubliceerd) : null;
    var datum = d && !isNaN(d) ? d.toLocaleDateString('nl-NL', { day: 'numeric', month: 'long', year: 'numeric' }) : '';
    document.getElementById('versie').textContent =
      'Versie ' + v.versie + (v.build ? ' (build ' + v.build + ')' : '') + (datum ? ', ' + datum : '');
  })
  .catch(function () {});
