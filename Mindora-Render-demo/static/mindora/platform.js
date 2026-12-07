(() => {
  'use strict';
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  let catalog = {};
  let language = document.documentElement.lang || localStorage.getItem('mindora-language') || 'ru';

  fetch('/static/mindora/translations.json').then(r => r.json()).then(data => {
    catalog = data;
    if (!catalog[language]) language = 'ru';
    applyLanguage();
  }).catch(() => {});

  function applyLanguage() {
    document.documentElement.lang = language;
    const picker = $('#language-toggle');
    if (picker) picker.value = language;
    $$('[data-i18n]').forEach(el => {
      const text = catalog[language]?.[el.dataset.i18n];
      if (text) el.innerHTML = text;
    });
    $$('[data-i18n-placeholder]').forEach(el => {
      const text = catalog[language]?.[el.dataset.i18nPlaceholder];
      if (text) el.placeholder = text;
    });
    $$('[data-skip-option]').forEach(el => {
      const option = el.querySelector('option[value=""]');
      if (option && catalog[language]?.skip_option) option.textContent = catalog[language].skip_option;
    });
    $$('.notice[data-i18n]').forEach(el => { el.textContent = catalog[language]?.[el.dataset.i18n] || el.textContent; });
  }

  const langForm = $('.language-form');
  const languagePicker = $('#language-toggle');
  if (languagePicker) languagePicker.addEventListener('change', () => {
    language = languagePicker.value;
    localStorage.setItem('mindora-language', language);
    if (catalog[language]) applyLanguage();
    langForm?.requestSubmit();
  });

  const menuButton = $('#menu-toggle');
  const nav = $('#main-nav');
  menuButton?.addEventListener('click', () => {
    const opened = nav.classList.toggle('open');
    menuButton.setAttribute('aria-expanded', opened ? 'true' : 'false');
  });
  $$('#main-nav a').forEach(link => link.addEventListener('click', () => nav.classList.remove('open')));

  const accountType = $('#id_account_type');
  const workerFields = $('#worker-fields');
  const psychologistFields = $('#psychologist-fields');
  function syncSignupFields() {
    if (!accountType) return;
    const isPsychologist = accountType.value === 'psychologist';
    if (workerFields) workerFields.hidden = isPsychologist;
    if (psychologistFields) psychologistFields.hidden = !isPsychologist;
  }
  accountType?.addEventListener('change', syncSignupFields);
  syncSignupFields();

  // A quiet, opt-out cursor sparkle effect; touch and reduced-motion users do not receive it.
  const sparkleKey = `mindora-sparkles-${document.body.dataset.userId || 'guest'}`;
  const reduceMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  let sparkleAt = 0;
  document.addEventListener('pointermove', event => {
    if (event.pointerType !== 'mouse' || reduceMotion || localStorage.getItem(sparkleKey) === 'off') return;
    const now = Date.now(); if (now - sparkleAt < 90) return; sparkleAt = now;
    const sparkle = document.createElement('span'); sparkle.className = 'cursor-sparkle'; sparkle.textContent = Math.random() > .45 ? '✦' : '✧';
    sparkle.style.left = `${event.clientX + (Math.random() * 14 - 7)}px`; sparkle.style.top = `${event.clientY + (Math.random() * 14 - 7)}px`;
    document.body.append(sparkle); setTimeout(() => sparkle.remove(), 850);
  }, {passive:true});

  // Sparse translucent clouds glide across the full site, behind page content.
  const cloudLayer = $('#ambient-clouds');
  if (cloudLayer) {
    const cloudSpecs = [
      {top:'18%',size:68,duration:94,delay:-43},
      {top:'53%',size:48,duration:112,delay:-76},
      {top:'78%',size:59,duration:103,delay:-18}
    ];
    cloudSpecs.forEach((spec, i) => {
      const cloud = document.createElement('span'); cloud.className = 'ambient-cloud'; cloud.textContent = '☁';
      cloud.style.top = spec.top; cloud.style.fontSize = `${spec.size}px`; cloud.style.animationDuration = `${spec.duration}s`; cloud.style.animationDelay = `${spec.delay}s`; cloud.dataset.cloud = `${i}`;
      cloudLayer.append(cloud);
    });
  }

  // The member companion gives optional, non-clinical support. Answers stay in this page only.
  const fairy = $('#fairy-widget');
  if (fairy) {
    const launch = $('#fairy-launch'); const close = $('#fairy-close');
    const reply = $('#fairy-reply'); const options = $('#fairy-options'); const again = $('#fairy-again');
    function resetQuestion() {
      fairy.dataset.active = 'true';
      fairy.dataset.emotion = 'asking';
      options.hidden = false;
      reply.hidden = true;
      again.hidden = true;
    }
    fairy.addEventListener('toggle', () => {
      if (fairy.open) resetQuestion();
      else {
        fairy.dataset.active = 'false';
        fairy.dataset.emotion = 'idle';
      }
    });
    close.addEventListener('click', () => {
      fairy.open = false;
      launch.focus();
    });
    again.addEventListener('click', resetQuestion);
    function translate(key, fallback) { return catalog[language]?.[key] || fallback; }
    function screenCelebration(kind) {
      const glyph = kind === 'heart' ? '♥' : '✦';
      const count = Math.min(34, Math.max(22, Math.round(window.innerWidth / 32)));
      for (let i = 0; i < count; i++) {
        const bit = document.createElement('i'); bit.className = `companion-burst ${kind}`; bit.textContent = glyph;
        bit.style.left = `${Math.random() * Math.max(1, window.innerWidth - 20)}px`;
        bit.style.top = `${Math.random() * Math.max(1, window.innerHeight - 90)}px`;
        bit.style.setProperty('--dx', `${Math.random() * 46 - 23}px`);
        bit.style.setProperty('--dy', `${-45 - Math.random() * 95}px`);
        bit.style.setProperty('--wait', `${Math.random() * .45}s`);
        bit.style.setProperty('--life', `${1.8 + Math.random() * .9}s`);
        document.body.append(bit); setTimeout(() => bit.remove(), 3000);
      }
    }
    function floatHearts() { screenCelebration('heart'); }
    function floatStars() { screenCelebration('star'); }
    $$('.fairy-options [data-mood]').forEach(button => button.addEventListener('click', () => {
      const mood = button.dataset.mood; options.hidden = true; reply.hidden = false; again.hidden = false;
      if (mood === 'low') {
        fairy.dataset.emotion = 'concerned';
        reply.innerHTML = `${translate('fairy_reply_low','Thank you for telling me. You do not have to carry this alone.')}<div class="fairy-help-links"><a href="/app/journal/">${translate('fairy_journal_link','Write in your private journal')}</a><a href="/app/psychologists/">${translate('fairy_psych_link','Find a verified psychologist')}</a><span>${translate('fairy_trusted_link','You could also reach out to someone you trust.')}</span></div>`;
        floatHearts();
      } else if (mood === 'good') {
        fairy.dataset.emotion = 'happy';
        reply.textContent = translate('fairy_reply_good','I am glad things feel good right now. Take this moment as it comes.'); floatStars();
      } else {
        fairy.dataset.emotion = 'calm';
        reply.textContent = translate('fairy_reply_okay','Thanks for checking in. It is okay if feelings are mixed; you can take one small pause.'); floatStars();
      }
    }));
  }

  const timerButton = $('#breathing-start');
  if (timerButton) {
    const word = $('#breath-word');
    const readout = $('#timer-readout');
    let interval = null;
    timerButton.addEventListener('click', () => {
      if (interval) { clearInterval(interval); interval = null; }
      let remaining = Number(timerButton.dataset.seconds || 120);
      timerButton.disabled = true;
      const started = Date.now();
      const tick = () => {
        remaining = Math.max(0, Number(timerButton.dataset.seconds || 120) - Math.floor((Date.now() - started) / 1000));
        const phase = Math.floor((Number(timerButton.dataset.seconds || 120) - remaining) % 10);
        word.textContent = phase < 4 ? (language === 'ru' ? 'Вдох' : language === 'kk' ? 'Дем алу' : 'Breathe in') : (language === 'ru' ? 'Выдох' : language === 'kk' ? 'Дем шығару' : 'Breathe out');
        readout.textContent = `${Math.floor(remaining / 60)}:${String(remaining % 60).padStart(2, '0')}`;
        if (!remaining) {
          clearInterval(interval); interval = null; timerButton.disabled = false;
          word.textContent = language === 'ru' ? 'Готово' : language === 'kk' ? 'Дайын' : 'Complete';
        }
      };
      tick(); interval = setInterval(tick, 250);
    });
  }

  const finder = $('#finder-topic');
  if (finder) {
    const destinations = {recovery:'/app/recovery/', workload:'/app/workload/', peer:'/app/community/', rest:'/app/recovery/'};
    finder.addEventListener('change', () => {
      const topic = finder.value; const result = $('#finder-result');
      if (!topic) { result.hidden = true; return; }
      $('#finder-copy').textContent = catalog[language]?.[`finder_${topic}_text`] || '';
      const link = $('#finder-link'); link.href = destinations[topic];
      link.textContent = catalog[language]?.finder_link || 'Open section';
      result.hidden = false;
    });
  }

  // The original floating ornaments remain inside the hero illustration, can be dragged, and burst on tap.
  let activeDrag = null;
  let suppressClickUntil = 0;
  function burstAt(x, y, kind = 'confetti') {
    if (kind === 'heart' || kind === 'star') {
      const glyph = kind === 'heart' ? '♥' : '✦';
      for (let i = 0; i < 12; i++) {
        const bit = document.createElement('i'); bit.className = `companion-burst ${kind}`; bit.textContent = glyph; bit.style.left = `${x}px`; bit.style.top = `${y}px`;
        const angle = i * Math.PI * 2 / 12; const distance = 45 + (i % 4) * 19;
        bit.style.setProperty('--dx', `${Math.cos(angle) * distance}px`); bit.style.setProperty('--dy', `${Math.sin(angle) * distance}px`);
        document.body.append(bit); setTimeout(() => bit.remove(), 1450);
      }
      return;
    }
    const ring = document.createElement('i'); ring.className = 'firework-ring'; ring.style.left = `${x}px`; ring.style.top = `${y}px`; document.body.append(ring); setTimeout(() => ring.remove(), 900);
    const colors = ['#f2c45e', '#83a779', '#e89a83', '#d2c6e9', '#9ec8bd'];
    for (let i = 0; i < 18; i++) {
      const bit = document.createElement('i'); bit.className = 'confetti-burst'; bit.style.left = `${x}px`; bit.style.top = `${y}px`; bit.style.background = colors[i % colors.length];
      const angle = i * Math.PI * 2 / 18; const distance = 42 + (i % 4) * 15;
      bit.style.setProperty('--dx', `${Math.cos(angle) * distance}px`); bit.style.setProperty('--dy', `${Math.sin(angle) * distance}px`);
      document.body.append(bit); setTimeout(() => bit.remove(), 1100);
    }
  }
  function popOrnament(el) {
    if (!el.isConnected || el.classList.contains('disappearing')) return;
    const rect = el.getBoundingClientRect(); burstAt(rect.left + rect.width / 2, rect.top + rect.height / 2);
    el.classList.add('disappearing'); setTimeout(() => el.remove(), 800);
  }
  $$('.hero-art .decor-ornament').forEach(el => {
    el.addEventListener('pointerdown', event => {
      if (event.button !== 0) return;
      const box = el.parentElement.getBoundingClientRect(); const rect = el.getBoundingClientRect();
      activeDrag = {el, id: event.pointerId, box, dx: event.clientX - rect.left, dy: event.clientY - rect.top, x: event.clientX, y: event.clientY, moved: false};
      el.setPointerCapture(event.pointerId); el.classList.add('is-dragging'); event.preventDefault();
    });
    el.addEventListener('pointermove', event => {
      const drag = activeDrag; if (!drag || drag.el !== el || drag.id !== event.pointerId) return;
      if (Math.hypot(event.clientX - drag.x, event.clientY - drag.y) > 4) drag.moved = true;
      if (!drag.moved) return;
      const rect = drag.box; let x = event.clientX - rect.left - drag.dx; let y = event.clientY - rect.top - drag.dy;
      x = Math.max(3, Math.min(rect.width - el.offsetWidth - 3, x)); y = Math.max(3, Math.min(rect.height - el.offsetHeight - 3, y));
      el.style.left = `${x}px`; el.style.top = `${y}px`; el.style.right = 'auto'; event.preventDefault();
    });
    el.addEventListener('pointerup', event => {
      const drag = activeDrag; if (!drag || drag.el !== el || drag.id !== event.pointerId) return;
      activeDrag = null; el.classList.remove('is-dragging');
      if (drag.moved) suppressClickUntil = Date.now() + 350;
      else popOrnament(el);
    });
    el.addEventListener('pointercancel', () => { activeDrag = null; el.classList.remove('is-dragging'); });
    el.addEventListener('click', event => { if (event.detail === 0) popOrnament(el); else if (Date.now() > suppressClickUntil) popOrnament(el); });
  });

})();
