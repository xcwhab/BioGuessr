/*
 * Supabase auth + cloud save, implemented with the REST API directly
 * (no supabase-js dependency, so it works even when CDNs are unreachable).
 *
 * Auth: GoTrue   /auth/v1/*
 * Data: PostgREST /rest/v1/profiles
 */
(function () {
  'use strict';

  var CFG = window.CLOUD_CONFIG || {};
  var BASE = String(CFG.url || '').replace(/\/+$/, '');
  var KEY = CFG.anonKey || '';
  var ENABLED = !!(BASE && KEY);
  var SESSION_KEY = 'bioguessr_session_v1';
  var STATE_KEYS = [
    'bioguessr_user_v1',
    'bioguessr_coins_v1',
    'bioguessr_checkin_v1',
    'bioguessr_collection_v1',
    'bioguessr_equipped_v1',
    'bioguessr_history_v1',
    'bioguessr_gacha_stats_v1',
    'bioguessr_daily_v1',
    'bioguessr_tree_ext_v1'
  ];

  var nativeSet = Storage.prototype.setItem;
  var nativeRemove = Storage.prototype.removeItem;

  var session = loadSession();
  var profile = null;
  var listeners = [];
  var applying = false;
  var pushTimer = null;
  var initPromise = null;

  function loadSession() {
    try { return JSON.parse(localStorage.getItem(SESSION_KEY) || 'null'); }
    catch (e) { return null; }
  }

  function saveSession(value) {
    session = value || null;
    if (session) nativeSet.call(localStorage, SESSION_KEY, JSON.stringify(session));
    else nativeRemove.call(localStorage, SESSION_KEY);
  }

  function parseResponse(res) {
    return res.text().then(function (text) {
      var data = null;
      try { data = text ? JSON.parse(text) : null; } catch (e) { data = text; }
      if (!res.ok) {
        var msg = (data && (data.error_description || data.msg || data.message || data.error)) ||
                  ('HTTP ' + res.status);
        var err = new Error(msg);
        err.status = res.status;
        err.data = data;
        throw err;
      }
      return data;
    });
  }

  function api(path, opts) {
    opts = opts || {};
    var headers = { apikey: KEY };
    if (opts.token) headers.Authorization = 'Bearer ' + opts.token;
    if (opts.body !== undefined) headers['Content-Type'] = 'application/json';
    if (opts.prefer) headers.Prefer = opts.prefer;
    return fetch(BASE + path, {
      method: opts.method || 'GET',
      headers: headers,
      body: opts.body === undefined ? undefined : JSON.stringify(opts.body)
    }).then(parseResponse);
  }

  function authPost(path, body) {
    return fetch(BASE + path, {
      method: 'POST',
      headers: { apikey: KEY, 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {})
    }).then(parseResponse);
  }

  function sessionFrom(data) {
    var expiresAt = data.expires_at
      ? data.expires_at * 1000
      : Date.now() + (data.expires_in || 3600) * 1000;
    return {
      access_token: data.access_token,
      refresh_token: data.refresh_token,
      expires_at: expiresAt,
      user: data.user
    };
  }

  function ensureToken() {
    if (!session) return Promise.reject(new Error('未登录'));
    if (session.expires_at && session.expires_at > Date.now() + 60000) {
      return Promise.resolve(session.access_token);
    }
    if (!session.refresh_token) return Promise.reject(new Error('登录已过期'));
    return authPost('/auth/v1/token?grant_type=refresh_token', {
      refresh_token: session.refresh_token
    }).then(function (data) {
      saveSession(sessionFrom(data));
      return session.access_token;
    });
  }

  function signUp(email, password, name) {
    return authPost('/auth/v1/signup', {
      email: email,
      password: password,
      data: { name: name || '观察员' }
    }).then(function (data) {
      if (data && data.access_token) {
        saveSession(sessionFrom(data));
        initPromise = null;
      }
      return data;
    });
  }

  function signIn(email, password) {
    return authPost('/auth/v1/token?grant_type=password', {
      email: email,
      password: password
    }).then(function (data) {
      saveSession(sessionFrom(data));
      initPromise = null;
      return data;
    });
  }

  function signOut() {
    var req = session && session.access_token
      ? api('/auth/v1/logout', { method: 'POST', token: session.access_token }).catch(function () {})
      : Promise.resolve();
    return req.then(function () {
      saveSession(null);
      profile = null;
      initPromise = null;
      emit(null);
    });
  }

  function snapshot() {
    var state = {};
    STATE_KEYS.forEach(function (key) {
      var value = localStorage.getItem(key);
      if (value !== null) state[key] = value;
    });
    return state;
  }

  function applyState(state) {
    applying = true;
    STATE_KEYS.forEach(function (key) {
      // Only overwrite keys that exist in the cloud snapshot. Keys added
      // later (e.g. history) must survive a pull instead of being deleted.
      if (state && Object.prototype.hasOwnProperty.call(state, key)) {
        // A check-in performed just before a refresh may not have reached the
        // cloud yet. Keep the newer local date instead of allowing a second
        // check-in on the same day.
        if (key === 'bioguessr_coins_v1') {
          var localCheckin = localStorage.getItem('bioguessr_checkin_v1');
          var cloudCheckin = state['bioguessr_checkin_v1'];
          if (localCheckin && (!cloudCheckin || localCheckin > cloudCheckin)) return;
        }
        if (key === 'bioguessr_checkin_v1') {
          var local = localStorage.getItem(key);
          if (local && state[key] && local > state[key]) return;
        }
        nativeSet.call(localStorage, key, state[key]);
      }
    });
    applying = false;
  }

  function getProfile() {
    return ensureToken().then(function (token) {
      return api('/rest/v1/profiles?id=eq.' + encodeURIComponent(session.user.id) + '&select=*', {
        token: token
      });
    }).then(function (rows) {
      return Array.isArray(rows) ? (rows[0] || null) : null;
    });
  }

  function rpc(fn, args) {
    return ensureToken().then(function (token) {
      return api('/rest/v1/rpc/' + fn, {
        method: 'POST',
        token: token,
        body: args || {}
      });
    });
  }

  var awardChain = Promise.resolve();

  function awardCoins(amount) {
    amount = Math.max(0, Math.round(amount || 0));
    if (!amount || !ENABLED || !session) return Promise.resolve(null);
    awardChain = awardChain.then(function () {
      return rpc('add_coins', { p_amount: amount }).then(function (total) {
        if (typeof total === 'number') {
          nativeSet.call(localStorage, 'bioguessr_coins_v1', String(total));
        }
        return total;
      }).catch(function () { return null; });
    });
    return awardChain;
  }

  function spendCoins(amount) {
    amount = Math.max(0, Math.round(amount || 0));
    if (!amount || !ENABLED || !session) return Promise.resolve(null);
    awardChain = awardChain.then(function () {
      return rpc('spend_coins', { p_amount: amount }).then(function (total) {
        if (typeof total === 'number') {
          nativeSet.call(localStorage, 'bioguessr_coins_v1', String(total));
        }
        return total;
      }).catch(function () { return null; });
    });
    return awardChain;
  }

  function pushNow() {
    if (!ENABLED || !session || applying) return Promise.resolve(null);
    var state = snapshot();
    var user = {};
    try { user = JSON.parse(state['bioguessr_user_v1'] || '{}'); } catch (e) { user = {}; }
    var coins = parseInt(state['bioguessr_coins_v1'] || '0', 10) || 0;

    return ensureToken().then(function (token) {
      return api('/rest/v1/profiles', {
        method: 'POST',
        token: token,
        prefer: 'resolution=merge-duplicates',
        body: {
          id: session.user.id,
          name: user.name || '观察员',
          coins: coins,
          state: state,
          updated_at: new Date().toISOString()
        }
      });
    }).catch(function () { return null; });
  }

  function schedulePush() {
    if (!ENABLED || !session || applying) return;
    if (pushTimer) clearTimeout(pushTimer);
    pushTimer = setTimeout(function () {
      pushTimer = null;
      pushNow();
    }, 1200);
  }

  function emit(value) {
    listeners.slice().forEach(function (fn) {
      try { fn(value); } catch (e) { /* ignore */ }
    });
  }

  function onChange(fn) {
    if (typeof fn !== 'function') return;
    listeners.push(fn);
    if (profile) fn(profile);
  }

  function initialSync() {
    if (!ENABLED || !session) return Promise.resolve(null);
    return ensureToken().then(getProfile).then(function (row) {
      if (!row) {
        return pushNow().then(function () {
          profile = null;
          emit(null);
          return null;
        });
      }

      var cloudState = row.state || {};
      var hasCloud = Object.keys(cloudState).length > 0;
      if (!hasCloud) {
        // First login after signup: upload whatever is in this browser.
        return pushNow().then(function () {
          profile = row;
          emit(row);
          return row;
        });
      }

      applying = true;
      applyState(cloudState);
      var user = {};
      try { user = JSON.parse(localStorage.getItem('bioguessr_user_v1') || '{}'); } catch (e) { user = {}; }
      user.name = row.name || user.name || '观察员';
      if (typeof row.score === 'number') user.score = row.score;
      if (row.uid !== undefined && row.uid !== null) user.uid = row.uid;
      user.role = row.role || user.role || 'user';
      nativeSet.call(localStorage, 'bioguessr_user_v1', JSON.stringify(user));
      if (typeof row.coins === 'number') {
        nativeSet.call(localStorage, 'bioguessr_coins_v1', String(row.coins));
      }
      applying = false;

      profile = row;
      emit(row);
      // Backfill keys that only exist locally (old cloud snapshots may not
      // include them yet).
      pushNow();
      return row;
    }).catch(function () { return null; });
  }

  function init() {
    if (!initPromise) initPromise = initialSync();
    return initPromise;
  }

  // Mirror every local save into the cloud (debounced).
  Storage.prototype.setItem = function (key, value) {
    nativeSet.call(this, key, value);
    if (key !== SESSION_KEY && key.indexOf('bioguessr_') === 0) schedulePush();
  };
  Storage.prototype.removeItem = function (key) {
    nativeRemove.call(this, key);
    if (key !== SESSION_KEY && key.indexOf('bioguessr_') === 0) schedulePush();
  };

  window.BioCloud = {
    enabled: ENABLED,
    init: init,
    signUp: signUp,
    signIn: signIn,
    signOut: signOut,
    getProfile: getProfile,
    rpc: rpc,
    awardCoins: awardCoins,
    spendCoins: spendCoins,
    onChange: onChange,
    pushNow: pushNow,
    hasSession: function () { return !!session; },
    getUser: function () { return session ? session.user : null; }
  };

  if (ENABLED && session) {
    setTimeout(function () { init(); }, 0);
  }
})();
