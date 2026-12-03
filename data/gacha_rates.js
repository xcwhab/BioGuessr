/* Gacha probability table.
   Full-card rate is 2%. Inside both full cards and fragments:
   extinct : first-class : second-class = 5% : 35% : 60%. */
window.GACHA_RATES = {
  version: 2,
  fullRate: 0.02,
  tiers: [
    { tier: 3, key: 'extinct', label: '灭绝', fullWeight: 5, fragmentWeight: 5 },
    { tier: 1, key: 'tier1', label: '一级保护', fullWeight: 35, fragmentWeight: 35 },
    { tier: 2, key: 'tier2', label: '二级保护', fullWeight: 60, fragmentWeight: 60 }
  ]
};
