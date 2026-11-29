/* Lazy taxonomy expansion.
 * When a family has no genera in the local tree, fetch them from iNaturalist
 * on demand and cache the additions in localStorage (the page cannot write
 * data/tree.js itself).
 */
(function () {
  'use strict';

  var KEY = 'bioguessr_tree_ext_v1';
  var API = 'https://api.inaturalist.org/v1';

  function load(tree) {
    try {
      var ext = JSON.parse(localStorage.getItem(KEY) || '{}');
      Object.keys(ext).forEach(function (fid) {
        (ext[fid] || []).forEach(function (n) {
          if (n && n.id && !tree[n.id]) {
            tree[n.id] = { name: n.name || n.id, rank: '属', parent: fid };
          }
        });
      });
    } catch (e) { /* ignore */ }
  }

  function persist(fid, nodes) {
    try {
      var ext = JSON.parse(localStorage.getItem(KEY) || '{}');
      ext[fid] = nodes;
      localStorage.setItem(KEY, JSON.stringify(ext));
    } catch (e) { /* ignore */ }
  }

  function getJSON(url) {
    return fetch(url).then(function (r) {
      return r.ok ? r.json() : null;
    }).catch(function () { return null; });
  }

  function pickName(t) {
    return t.preferred_common_name || t.name || String(t.id);
  }

  function add(tree, familyId, list, out) {
    (list || []).forEach(function (t) {
      if (!t || !t.id) return;
      var id = String(t.id);
      if (tree[id]) return;
      tree[id] = { name: pickName(t), rank: '属', parent: familyId };
      out.push({ id: id, name: tree[id].name, rank: '属' });
    });
  }

  function fetchGenera(tree, familyId, done) {
    var out = [];
    var base = API + '/taxa?parent_id=' + encodeURIComponent(familyId) +
               '&rank=genus&per_page=200&locale=zh-CN';

    getJSON(base).then(function (d1) {
      add(tree, familyId, (d1 && d1.results) || [], out);

      if (out.length) {
        persist(familyId, out);
        done(out);
        return;
      }

      // Fallback: direct children may be subfamilies/tribes; pull their genera.
      return getJSON(API + '/taxa?parent_id=' + encodeURIComponent(familyId) +
                     '&per_page=100&locale=zh-CN').then(function (d2) {
        var kids = (d2 && d2.results) || [];
        add(tree, familyId, kids.filter(function (t) { return t.rank === 'genus'; }), out);

        var subs = kids.filter(function (t) {
          return t.rank === 'subfamily' || t.rank === 'tribe';
        }).slice(0, 6);

        if (!subs.length) {
          persist(familyId, out);
          done(out);
          return;
        }

        var pending = subs.length;
        subs.forEach(function (s) {
          getJSON(API + '/taxa?parent_id=' + encodeURIComponent(s.id) +
                  '&rank=genus&per_page=200&locale=zh-CN').then(function (d3) {
            add(tree, familyId, (d3 && d3.results) || [], out);
            pending -= 1;
            if (!pending) {
              persist(familyId, out);
              done(out);
            }
          });
        });
      });
    }).catch(function () { done([]); });
  }

  window.BioTreeExt = { load: load, fetchGenera: fetchGenera };
})();
