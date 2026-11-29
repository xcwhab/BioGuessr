/* Gacha probability table. More tiers can be appended later. */
window.GACHA_RATES = {
  version: 1,
  fullRate: 0.01,
  tiers: [
    { tier: 1, key: 'tier1', label: '一级保护', fullWeight: 35, fragmentWeight: 35 },
    { tier: 2, key: 'tier2', label: '二级保护', fullWeight: 65, fragmentWeight: 65 }
  ]
};
