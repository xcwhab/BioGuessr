/* Fragment collection shared by the game, codex, profile and gacha. */
(function () {
  'use strict';

  var KEY = 'bioguessr_collection_v1';
  var NEED = 10;

  function load() {
    try {
      var d = JSON.parse(localStorage.getItem(KEY) || '{}');
      return d && typeof d === 'object' && !Array.isArray(d) ? d : {};
    } catch (e) { return {}; }
  }

  function save(d) {
    try { localStorage.setItem(KEY, JSON.stringify(d)); } catch (e) { /* ignore */ }
  }

  function frag(id) {
    if (!id) return 0;
    var d = load();
    return Math.max(0, d[id] || 0);
  }

  function add(id, n) {
    if (!id) return 0;
    var d = load();
    d[id] = Math.max(0, (d[id] || 0) + (n || 1));
    save(d);
    return d[id];
  }

  function unlock(id) {
    if (!id) return;
    var d = load();
    d[id] = Math.max(NEED, d[id] || 0);
    save(d);
  }

  function owned(id) {
    return frag(id) >= NEED;
  }

  // Fragments beyond the 10 needed to unlock: every 10 overflow = +1 level.
  function level(id) {
    var f = frag(id);
    return f >= NEED ? Math.floor((f - NEED) / 10) : 0;
  }

  function overflow(id) {
    var f = frag(id);
    return f >= NEED ? (f - NEED) % 10 : 0;
  }

  window.BioCollection = {
    KEY: KEY,
    NEED: NEED,
    load: load,
    save: save,
    frag: frag,
    add: add,
    unlock: unlock,
    owned: owned,
    level: level,
    overflow: overflow
  };
})();
