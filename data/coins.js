/* Eco-coin wallet + daily check-in, shared by profile, gacha and the games. */
(function () {
  'use strict';

  var KEY = 'bioguessr_coins_v1';
  var CHECK = 'bioguessr_checkin_v1';
  var DAILY = 50;
  var COST = 50;

  function load() {
    try {
      var n = parseInt(localStorage.getItem(KEY) || '0', 10);
      return isNaN(n) || n < 0 ? 0 : n;
    } catch (e) { return 0; }
  }

  function save(n) {
    try { localStorage.setItem(KEY, String(Math.max(0, n | 0))); } catch (e) { /* ignore */ }
  }

  function addLocal(n) {
    var v = load() + (n || 0);
    save(v);
    return v;
  }

  function add(n) {
    var v = addLocal(n);
    // Persist the reward server-side immediately; the debounced cloud push
    // is too easy to lose when the player leaves the page right after a game.
    if (window.BioCloud && typeof window.BioCloud.awardCoins === 'function') {
      window.BioCloud.awardCoins(n || 0);
    }
    return v;
  }

  function spend(n) {
    var v = load();
    if (v < n) return false;
    save(v - n);
    // Deduct server-side too, so refreshing or switching pages cannot
    // restore the coins that were just spent.
    if (window.BioCloud && typeof window.BioCloud.spendCoins === 'function') {
      window.BioCloud.spendCoins(n || 0);
    }
    return true;
  }

  function today() {
    var d = new Date();
    return d.getFullYear() + '-' +
           ('0' + (d.getMonth() + 1)).slice(-2) + '-' +
           ('0' + d.getDate()).slice(-2);
  }

  function checkedToday() {
    try { return localStorage.getItem(CHECK) === today(); } catch (e) { return false; }
  }

  function checkin() {
    if (checkedToday()) return { ok: false, reason: 'done', coins: load() };
    addLocal(DAILY);
    try { localStorage.setItem(CHECK, today()); } catch (e) { /* ignore */ }
    // Check-in is local-first: push the absolute value once, without also
    // calling awardCoins (that would risk crediting twice).
    if (window.BioCloud && typeof window.BioCloud.pushNow === 'function') {
      window.BioCloud.pushNow();
    }
    return { ok: true, coins: load() };
  }

  window.BioCoins = {
    KEY: KEY,
    CHECK: CHECK,
    DAILY: DAILY,
    COST: COST,
    load: load,
    save: save,
    add: add,
    spend: spend,
    today: today,
    checkedToday: checkedToday,
    checkin: checkin
  };
})();
