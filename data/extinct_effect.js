/* Non-blocking gray/white particle flourish for extinct species in matches. */
(function () {
  'use strict';
  var el = null;
  var timer = null;
  var lastKey = '';
  var seeds = [
    [7, 16, -70, -36, 15, 5.4, .1], [22, 7, -40, -66, 10, 6.1, 1.3],
    [42, 3, -10, -76, 17, 4.9, 2.2], [64, 5, 18, -72, 12, 5.8, .7],
    [84, 14, 54, -54, 16, 6.3, 1.8], [94, 34, 76, -20, 11, 5.2, 2.6],
    [96, 56, 80, 10, 17, 6.5, .4], [90, 78, 62, 34, 12, 5.5, 1.5],
    [74, 92, 32, 62, 16, 6.2, 2.7], [54, 96, 5, 76, 13, 5.0, .9],
    [34, 94, -26, 68, 18, 6.6, 1.9], [16, 86, -56, 46, 11, 5.3, 2.8],
    [6, 66, -78, 16, 16, 6.0, .2], [4, 44, -82, -8, 12, 5.6, 1.3],
    [11, 24, -60, -38, 17, 6.4, 2.4], [26, 6, -32, -66, 11, 5.4, .6],
    [46, 4, -6, -80, 15, 6.3, 1.7], [66, 6, 20, -74, 12, 5.9, 2.9]
  ];

  function build() {
    if (el) return;
    el = document.createElement('div');
    el.className = 'extinct-encounter';
    el.setAttribute('aria-hidden', 'true');
    el.innerHTML = seeds.map(function (s) {
      return '<i style="--x:' + s[0] + '%;--y:' + s[1] + '%;--tx:' + s[2] +
        'px;--ty:' + s[3] + 'px;--s:' + s[4] + 'px;--d:' + s[5] +
        's;--delay:' + s[6] + 's"></i>';
    }).join('');
    document.body.appendChild(el);
  }

  function play(key) {
    key = String(key || 'extinct');
    if (lastKey === key) return;
    lastKey = key;
    build();
    el.classList.remove('on');
    void el.offsetWidth;
    el.classList.add('on');
    clearTimeout(timer);
    timer = setTimeout(function () {
      el.classList.remove('on');
      lastKey = '';
    }, 4200);
  }

  window.BioExtinctEffect = { play: play };
})();
