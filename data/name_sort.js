/* Sort taxon names by first letter; Chinese before English on the same letter. */
(function () {
  'use strict';

  var BOUNDARIES = [
    ['A', '阿'], ['B', '八'], ['C', '擦'], ['D', '搭'], ['E', '蛾'], ['F', '发'],
    ['G', '噶'], ['H', '哈'], ['J', '击'], ['K', '喀'], ['L', '拉'], ['M', '妈'],
    ['N', '拿'], ['O', '哦'], ['P', '趴'], ['Q', '七'], ['R', '然'], ['S', '撒'],
    ['T', '塌'], ['W', '挖'], ['X', '昔'], ['Y', '压'], ['Z', '匝']
  ];

  var collator = new Intl.Collator('zh-CN');
  var HAN = /[\u3400-\u9fff]/;

  function initial(ch) {
    if (!HAN.test(ch)) return '';
    var out = '#';
    for (var i = 0; i < BOUNDARIES.length; i++) {
      if (collator.compare(ch, BOUNDARIES[i][1]) >= 0) out = BOUNDARIES[i][0];
      else break;
    }
    return out;
  }

  function info(name) {
    var s = String(name || '');
    var ch = s.charAt(0);
    var latin = /[A-Za-z]/.test(ch);
    return {
      initial: latin ? ch.toUpperCase() : initial(ch),
      chinese: HAN.test(ch) ? 0 : 1,
      name: s
    };
  }

  function compare(a, b) {
    var x = info(a);
    var y = info(b);
    if (x.initial !== y.initial) return x.initial < y.initial ? -1 : 1;
    if (x.chinese !== y.chinese) return x.chinese - y.chinese;
    return x.name.localeCompare(y.name, 'zh-CN');
  }

  window.BioNameSort = { compare: compare, initial: initial };
})();
