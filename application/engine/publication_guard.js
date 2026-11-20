/* Shared presentation eligibility, not trade authorization or provenance proof. */
(function (root) {
  'use strict';
  function create(wall = () => Date.now(), mono = () => performance.now()) {
    const receipts = new WeakMap();
    const object = p => p !== null && typeof p === 'object' && !Array.isArray(p);
    const number = n => typeof n === 'number' && Number.isFinite(n);
    function mark(p, started = mono()) {
      // Start at request dispatch, so network/JSON latency cannot extend a gate.
      if (object(p) && number(started) && started >= 0 && started <= mono()) receipts.set(p, started);
      return p;
    }
    function elapsed(p) {
      const at = object(p) ? receipts.get(p) : undefined;
      return at === undefined ? Infinity : (mono() - at) / 1000;
    }
    function instant(value) {
      if (typeof value !== 'string' || !/(?:Z|[+-]\d{2}:\d{2})$/i.test(value)) return NaN;
      return Date.parse(value);
    }
    function available(p) {
      return object(p) && (!Object.hasOwn(p, 'ready') || p.ready === true)
        && p.cached_previous_analysis !== true;
    }
    function gate(p) {
      const age = elapsed(p), g = p?.publication_gate;
      return available(p) && number(age) && age >= 0 && age <= 24
        && object(g) && g.ready === true
        && number(g.age_seconds) && g.age_seconds >= 0 && g.age_seconds + age <= 24
        && number(g.quote_age_seconds) && g.quote_age_seconds >= -2 && g.quote_age_seconds + age <= 30;
    }
    function packet(p) {
      const age = (wall() - instant(p?.generated_utc)) / 1000;
      return gate(p) && p.evidence_freshness?.ready === true
        && p.evidence_freshness?.role !== 'historical_research'
        && number(age) && age >= -2 && age <= 30;
    }
    function state(p) {
      const age = (wall() - instant(p?.quote_time_utc)) / 1000;
      return gate(p) && p.connected === true && number(age) && age >= -2 && age <= 30;
    }
    function signal(p) {
      const expiry = instant(p?.expires_utc);
      return object(p) && number(expiry) && wall() <= expiry;
    }
    function oscillator(n) { return number(n) && n >= 0 && n <= 100 ? n : null; }
    function candles(rows) {
      if (!Array.isArray(rows)) return false;
      let prior = -Infinity;
      for (const r of rows) {
        if (!object(r)) return false;
        const t = instant(r.t);
        if (!number(t) || t <= prior || !['o', 'h', 'l', 'c'].every(k => number(r[k]) && r[k] > 0)
            || !number(r.v) || r.v < 0 || r.l > Math.min(r.o, r.c) || r.h < Math.max(r.o, r.c)) return false;
        prior = t;
      }
      return true;
    }
    // Shared display validation: a fresh packet is not necessarily well formed.
    function radarCandidates(p) {
      if (!packet(p) || !Array.isArray(p.candidates)) return null;
      const tfs = ['M1','M5','M15','M30','H1','H4','D1','W1'];
      for (const x of p.candidates) {
        if (!object(x) || !['BUY','SELL'].includes(x.direction) || !tfs.includes(x.timeframe)
            || typeof x.setup !== 'string' || !x.setup.trim()) return null;
        if (!['trigger','invalidation','target1'].every(k => number(x[k]) && x[k] > 0)) return null;
        if (!(x.direction === 'BUY' ? x.invalidation < x.trigger && x.trigger < x.target1
                                    : x.target1 < x.trigger && x.trigger < x.invalidation)) return null;
        if (x.market_price != null && (!number(x.market_price) || x.market_price <= 0)) return null;
        for (const k of ['confluence_score','readiness'])
          if (x[k] != null && (!number(x[k]) || x[k] < 0 || x[k] > 100)) return null;
        for (const k of ['distance_to_trigger_atr','risk_reward_target1'])
          if (x[k] != null && (!number(x[k]) || x[k] < 0)) return null;
        if (x.grade != null && !['A','B','C','D'].includes(x.grade)) return null;
        if (x.blockers != null && (!Array.isArray(x.blockers) || !x.blockers.every(y => typeof y === 'string'))) return null;
      }
      return p.candidates;
    }
    return Object.freeze({mark, gate, packet, state, signal, number, oscillator, candles, radarCandidates});
  }
  const api = Object.freeze({...create(), create});
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.PublicationGuard = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
