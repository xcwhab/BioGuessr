/* 保护物种 ↔ 图鉴卡牌：发光特效、碎片奖励共用逻辑。 */
(function () {
  'use strict';

  var NEED_FALLBACK = 10;

  function buildMap() {
    var map = {};
    var data = window.CODEX_DATA;
    var cats = (data && data.categories) || [];
    cats.forEach(function (cat) {
      if (!cat || !cat.slots) return;
      var tier = cat.key === 'extinct' ? 3 :
        (cat.key === 'animal1' || cat.key === 'plant1') ? 1 : 2;
      cat.slots.forEach(function (slot) {
        if (!slot || !slot.sci) return;
        var key = String(slot.sci).trim().toLowerCase();
        map[key] = {
          key: key,
          name: slot.name || '',
          sci: slot.sci,
          img: slot.img || '',
          credit: slot.credit || '',
          tier: tier,
          category: cat.key || '',
          categoryLabel: cat.label || (tier === 1 ? '国家一级保护' : '国家二级保护')
        };
      });
    });
    return map;
  }

  var MAP = buildMap();

  function cardFor(sci) {
    if (!sci) return null;
    return MAP[String(sci).trim().toLowerCase()] || null;
  }

  function progressOf(card) {
    var col = window.BioCollection;
    var need = col ? col.NEED : NEED_FALLBACK;
    var frag = col ? col.frag(card.key) : 0;
    return {
      frag: frag,
      need: need,
      owned: frag >= need,
      level: col ? col.level(card.key) : 0,
      overflow: col ? col.overflow(card.key) : 0
    };
  }

  // 轮次结束调用一次：+1 碎片并返回最新进度。
  function award(sci) {
    var card = cardFor(sci);
    if (!card) return null;
    if (window.BioCollection) window.BioCollection.add(card.key, 1);
    return { card: card, progress: progressOf(card) };
  }

  // 给图片框加上与卡牌一致的分级发光。
  function applyStage(stageEl, sci) {
    if (!stageEl) return null;
    stageEl.classList.remove('is-protected', 'tier1', 'tier2');
    var card = cardFor(sci);
    if (card) stageEl.classList.add('is-protected', 'tier' + card.tier);
    return card;
  }

  // 把奖励进度画进结算卡片；result 为 null 时隐藏。
  function paintAward(el, result) {
    if (!el) return;
    if (!result) { el.hidden = true; return; }

    var card = result.card;
    var p = result.progress;

    el.hidden = false;
    el.className = 'protect-award tier' + card.tier + (p.owned ? ' is-owned' : '');

    var img = el.querySelector('.pa-img');
    if (img) {
      img.hidden = !card.img;
      img.src = card.img || '';
      img.alt = card.name;
    }

    var tag = el.querySelector('.pa-tag');
    if (tag) tag.textContent = card.categoryLabel;

    var count = el.querySelector('.pa-count');
    if (count) {
      if (p.owned) {
        count.textContent = '碎片 +1 · Lv.' + p.level + '（' + p.overflow + ' / ' + p.need + '）';
      } else {
        count.innerHTML = '碎片 +1 · <strong>' + p.frag + '</strong> / ' + p.need;
      }
    }

    var fill = el.querySelector('.pa-fill');
    if (fill) {
      var ratio = p.owned ? (p.overflow / p.need) : (p.frag / p.need);
      fill.style.width = Math.max(0, Math.min(100, ratio * 100)) + '%';
    }
  }

  window.BioProtected = {
    map: MAP,
    get: cardFor,
    progress: function (sci) {
      var card = cardFor(sci);
      return card ? progressOf(card) : null;
    },
    award: award,
    applyStage: applyStage,
    paintAward: paintAward
  };
})();
