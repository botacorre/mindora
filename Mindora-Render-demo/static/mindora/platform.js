(() => {
  'use strict';
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  let catalog = {};
  const catalogReady = fetch('/static/mindora/translations.json?v=care9')
    .then(response => response.json())
    .catch(() => ({}));
  let language = document.documentElement.lang || localStorage.getItem('mindora-language') || 'ru';

  catalogReady.then(data => {
    catalog = data;
    applyLanguage();
  });

  function applyLanguage() {
    document.documentElement.lang = language;
    const picker = $('#language-toggle');
    if (picker) picker.value = language;
    $$('[data-i18n]').forEach(el => {
      const text = catalog[language]?.[el.dataset.i18n];
      if (typeof text === 'string') el.innerHTML = text;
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
  function closeMenu() {
    nav?.classList.remove('open');
    menuButton?.setAttribute('aria-expanded', 'false');
  }
  menuButton?.addEventListener('click', () => {
    const opened = nav.classList.toggle('open');
    menuButton.setAttribute('aria-expanded', String(opened));
  });
  $$('#main-nav a').forEach(link => link.addEventListener('click', closeMenu));
  document.addEventListener('click', event => {
    if (nav?.classList.contains('open') && !event.target.closest('.site-header')) closeMenu();
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && nav?.classList.contains('open')) {
      closeMenu();
      menuButton?.focus();
    }
  });
  window.matchMedia?.('(max-width: 1280px)').addEventListener?.('change', closeMenu);

  const accountType = $('#id_account_type');
  const workerFields = $('#worker-fields');
  const psychologistFields = $('#psychologist-fields');
  function syncSignupFields() {
    if (!accountType) return;
    const isPsychologist = ['psychologist', 'priority'].includes(accountType.value);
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


  function celebrate(x, y) {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const colors = ['#ddbc64', '#b7d6ac', '#e8b9c8', '#c7b7e5'];
    for (let i = 0; i < 22; i++) {
      const particle = document.createElement('span');
      particle.textContent = ['✦', '♥', '✧'][i % 3];
      particle.style.cssText = 'position:fixed;z-index:200;pointer-events:none;font-size:18px;left:' + x + 'px;top:' + y + 'px;color:' + colors[i % colors.length];
      document.body.appendChild(particle);
      const angle = Math.PI * 2 * i / 22;
      particle.animate([{transform:'translate(0,0) scale(.6)',opacity:1},{transform:'translate(' + Math.cos(angle)*110 + 'px,' + Math.sin(angle)*110 + 'px) scale(1.2)',opacity:0}], {duration:1000,easing:'ease-out'}).onfinish = () => particle.remove();
    }
  }
  const memberPage = $('.member-page');
  if (memberPage && document.body.dataset.member === 'true') {
    const magic = document.createElement('button');
    magic.type = 'button'; magic.className = 'magic-button'; magic.textContent = '✦';
    magic.setAttribute('aria-label', 'Sparkles');
    document.body.appendChild(magic);
    magic.addEventListener('click', () => { const r=magic.getBoundingClientRect(); celebrate(r.left+r.width/2,r.top+r.height/2); });
  }
  const letter = $('.support-letter');
  if (letter) letter.addEventListener('toggle', () => { if(letter.open){const r=letter.getBoundingClientRect(); celebrate(r.left+r.width/2,Math.min(r.top+80,innerHeight-30));} });
  if (document.querySelector('.notice[data-i18n="msg_shift"]')) celebrate(innerWidth/2,innerHeight/3);
  const notification = $('[data-notification-url]');
  if (notification) {
    let previous = null;
    async function refreshNotifications() {
      try {
        const response = await fetch(notification.dataset.notificationUrl, {credentials:'same-origin',cache:'no-store'});
        if (!response.ok) return;
        const data = await response.json();
        $('[data-unread-count]',notification).textContent = data.unread;
        $('[data-pending-count]',notification).textContent = data.pending;
        const total = data.unread + data.pending;
        $('[data-notification-total]',notification).textContent = total ? '(' + total + ')' : '';
        if (previous !== null && total > previous) {
          celebrate(innerWidth - 120, 90);
          const toast = document.createElement('div'); toast.className = 'notification-toast';
          toast.textContent = catalog[language]?.notification_new || 'Новое уведомление ✦';
          toast.setAttribute('role','status'); document.body.append(toast); setTimeout(() => toast.remove(), 7000);
        }
        previous = total;
      } catch (_) {}
    }
    refreshNotifications();
    const notificationsTimer = setInterval(refreshNotifications, 15000);
    window.addEventListener('pagehide', () => clearInterval(notificationsTimer), {once:true});
  }

  // The member companion gives optional, non-clinical support. Answers stay in this page only.
  const fairy = $('#fairy-widget');
  if (fairy) {
    const launch = $('#fairy-launch');
    const close = $('#fairy-close');
    const question = $('#fairy-question');
    const options = $('#fairy-options');
    const reply = $('#fairy-reply');
    const response = $('#fairy-response');
    const help = $('#fairy-help');
    const again = $('#fairy-again');
    const buttons = $$('[data-mood]', options);
    const fallbackQuestion = {
      prompt: 'Как вы себя сейчас чувствуете?',
      options: ['Хорошо', 'Нормально', 'Не очень'],
    };
    let nextIndex = 0;

    function showQuestion(focusAnswer = false) {
      const questions = catalog[language]?.fairy_questions || [fallbackQuestion];
      const current = questions[nextIndex % questions.length];
      nextIndex += 1;
      fairy.dataset.active = 'true';
      fairy.dataset.emotion = 'asking';
      question.textContent = current.prompt;
      buttons.forEach((button, index) => { button.textContent = current.options[index]; });
      options.hidden = false;
      reply.hidden = true;
      again.hidden = true;
      if (focusAnswer) buttons[0].focus();
    }

    fairy.addEventListener('toggle', async () => {
      if (!fairy.open) {
        fairy.dataset.active = 'false';
        fairy.dataset.emotion = 'idle';
        return;
      }
      await catalogReady;
      if (fairy.open) showQuestion();
    });
    close.addEventListener('click', () => {
      fairy.open = false;
      launch.focus();
    });
    again.addEventListener('click', () => showQuestion(true));

    function screenCelebration(kind) {
      if (reduceMotion) return;
      $$('.fairy-particle').forEach(bit => bit.remove());
      const glyph = kind === 'heart' ? '♥' : '✦';
      const count = Math.min(34, Math.max(22, Math.round(window.innerWidth / 32)));
      for (let i = 0; i < count; i++) {
        const bit = document.createElement('i'); bit.className = `companion-burst fairy-particle ${kind}`; bit.textContent = glyph; bit.setAttribute('aria-hidden', 'true');
        bit.style.left = `${Math.random() * Math.max(1, window.innerWidth - 20)}px`;
        bit.style.top = `${Math.random() * Math.max(1, window.innerHeight - 90)}px`;
        bit.style.setProperty('--dx', `${Math.random() * 46 - 23}px`);
        bit.style.setProperty('--dy', `${-45 - Math.random() * 95}px`);
        bit.style.setProperty('--wait', `${Math.random() * .45}s`);
        bit.style.setProperty('--life', `${1.8 + Math.random() * .9}s`);
        document.body.append(bit); setTimeout(() => bit.remove(), 3000);
      }
    }
    const reactions = {
      good: ['happy', 'star', 'Здорово, что сейчас вам легче. Эти звёздочки для вас.'],
      okay: ['calm', 'star', 'Спасибо, что поделились. Можно сделать небольшую паузу.'],
      low: ['concerned', 'heart', 'Спасибо, что поделились. Эти сердечки для вас. Можно начать с маленького шага.'],
    };
    buttons.forEach(button => button.addEventListener('click', () => {
      const mood = button.dataset.mood;
      const [emotion, effect, fallback] = reactions[mood];
      fairy.dataset.emotion = emotion;
      options.hidden = true;
      reply.hidden = false;
      help.hidden = mood !== 'low';
      again.hidden = false;
      response.textContent = catalog[language]?.[`fairy_reply_${mood}`] || fallback;
      response.focus();
      screenCelebration(effect);
    }));
  }

  const sun = $('#sun-button');
  if (sun) {
    const message = $('#sun-message');
    let nextMessage = 0;
    let hideMessage;
    sun.addEventListener('click', async () => {
      await catalogReady;
      const affirmations = catalog[language]?.sun_affirmations || [
        'Вдохните. У вас есть время.', 'Вы так же важны, как и ваша работа.',
      ];
      message.textContent = affirmations[nextMessage % affirmations.length];
      nextMessage += 1;
      message.classList.add('sun-message-visible');
      clearTimeout(hideMessage);
      hideMessage = setTimeout(() => {
        message.classList.remove('sun-message-visible');
        message.textContent = '';
      }, 6200);
      const rect = sun.getBoundingClientRect();
      if (!reduceMotion) burstAt(rect.left + rect.width / 2, rect.top + rect.height / 2, 'sun');
    });
  }

  const player = $('[data-practice]');
  if (player) {
    const get = name => $(`[data-practice-${name}]`, player);
    const breathing = player.dataset.practice === 'breathing';
    const steps = $$('[data-practice-item]', player);
    const start = get('start');
    const position = get('position');
    const controls = get('controls');
    const save = get('save');
    const done = get('done');
    const clock = get('clock');
    const back = get('back');
    const next = get('next');
    const finish = get('finish');
    const stop = get('stop');
    const restart = get('restart');
    const symbol = get('symbol');
    const initialSymbol = symbol.textContent;
    const interaction = get('interaction');
    const stars = $$('[data-practice-star]', player);
    stars.forEach(star => star.addEventListener('click', () => {
      star.classList.toggle('is-lit');
      star.setAttribute('aria-pressed', String(star.classList.contains('is-lit')));
      if (star.classList.contains('is-lit')) {
        const rect = star.getBoundingClientRect();
        celebrate(rect.left + rect.width / 2, rect.top + rect.height / 2);
      }
    }));
    let index = 0;
    let interval = null;

    function showStep(stepIndex) {
      index = stepIndex;
      const step = steps[index];
      if (interaction) interaction.hidden = false;
      stars.forEach(star => { star.classList.remove('is-lit'); star.setAttribute('aria-pressed', 'false'); });
      steps.forEach((item, itemIndex) => { item.hidden = itemIndex !== index; });
      get('number').textContent = index + 1;
      symbol.textContent = step.dataset.icon;
      player.dataset.step = index + 1;
      back.hidden = breathing || index === 0;
      next.hidden = breathing || index === steps.length - 1;
      finish.hidden = breathing || index !== steps.length - 1;
      $('h3', step).focus({preventScroll: true});
    }

    function stopTimer() {
      clearInterval(interval);
      interval = null;
      delete player.dataset.phase;
      if (clock) clock.hidden = true;
    }

    function reset() {
      stopTimer();
      player.dataset.state = 'ready';
      if (interaction) interaction.hidden = true;
      delete player.dataset.step;
      start.hidden = false;
      position.hidden = true;
      controls.hidden = true;
      save.hidden = true;
      done.hidden = true;
      restart.hidden = true;
      steps.forEach((step, i) => { step.hidden = !breathing || i !== 0; });
      symbol.textContent = initialSymbol;
    }

    function complete() {
      stopTimer();
      player.dataset.state = 'done';
      if (interaction) interaction.hidden = true;
      controls.hidden = true;
      position.hidden = true;
      if (breathing) steps.forEach((step, i) => { step.hidden = i !== steps.length - 1; });
      symbol.textContent = '✧';
      save.hidden = false;
      done.hidden = false;
      restart.hidden = false;
      done.focus({preventScroll: true});
    }

    function runBreathingTimer() {
      clock.hidden = false;
      const time = get('time');
      const phase = get('phase');
      const duration = Number(player.dataset.minutes) * 60;
      const startTime = performance.now();
      function tick() {
        const elapsed = Math.floor((performance.now() - startTime) / 1000);
        const remaining = Math.max(0, duration - elapsed);
        time.textContent = `${Math.floor(remaining / 60)}:${String(remaining % 60).padStart(2, '0')}`;
        if (remaining === 0) {
          complete();
          return;
        }
        const phaseName = elapsed % 10 < 4 ? 'in' : 'out';
        if (player.dataset.phase !== phaseName) {
          player.dataset.phase = phaseName;
          const fallback = phaseName === 'in' ? 'Вдох' : 'Выдох';
          phase.dataset.i18n = `practice_breath_${phaseName}`;
          phase.textContent = catalog[language]?.[phase.dataset.i18n] || fallback;
        }
      }
      tick();
      interval = setInterval(tick, 200);
    }

    start.addEventListener('click', () => {
      player.dataset.state = 'active';
      start.hidden = true;
      controls.hidden = false;
      position.hidden = breathing;
      showStep(breathing ? 1 : 0);
      if (breathing) runBreathingTimer();
    });
    next.addEventListener('click', () => showStep(index + 1));
    back.addEventListener('click', () => showStep(index - 1));
    finish.addEventListener('click', complete);
    [stop, restart].forEach(button => button.addEventListener('click', () => {
      reset();
      start.focus({preventScroll: true});
    }));
    reset();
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
    const isSun = kind === 'sun';
    if (isSun) $$('.sun-particle').forEach(bit => bit.remove());
    const ring = document.createElement('i'); ring.setAttribute('aria-hidden', 'true'); ring.className = isSun ? 'firework-ring sun-particle' : 'firework-ring'; ring.style.left = `${x}px`; ring.style.top = `${y}px`; document.body.append(ring); setTimeout(() => ring.remove(), 900);
    const colors = ['#f2c45e', '#83a779', '#e89a83', '#d2c6e9', '#9ec8bd'];
    const count = isSun ? 8 : 18;
    for (let i = 0; i < count; i++) {
      const bit = document.createElement('i'); bit.className = isSun ? 'confetti-burst sun-particle' : 'confetti-burst'; bit.setAttribute('aria-hidden', 'true'); bit.style.left = `${x}px`; bit.style.top = `${y}px`; bit.style.background = colors[i % colors.length];
      const angle = i * Math.PI * 2 / count;
      const distance = isSun ? 22 + (i % 3) * 9 : 42 + (i % 4) * 15;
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

(() => {
  'use strict';
  const chat = document.querySelector('[data-care-chat]');
  if (!chat) return;
  const timeline = chat.querySelector('[data-care-messages]');
  const status = chat.querySelector('[data-care-status]');
  let lastId = Number(chat.dataset.lastId);
  let loading = false;
  async function updateMessages() {
    if (document.hidden || loading) return;
    loading = true;
    try {
      const url = new URL(chat.dataset.updatesUrl, location.origin);
      url.searchParams.set('after', String(lastId));
      const response = await fetch(url, {credentials: 'same-origin', cache: 'no-store'});
      if (!response.ok || response.redirected) throw new Error('unavailable');
      const data = await response.json();
      const atBottom = timeline.scrollHeight - timeline.scrollTop - timeline.clientHeight < 100;
      for (const message of data.messages) {
        if (message.id <= lastId) continue;
        timeline.querySelector('[data-care-empty]')?.remove();
        const article = document.createElement('article');
        article.className = 'care-message' + (message.mine ? ' care-message-mine' : '');
        article.dataset.messageId = String(message.id);
        const body = document.createElement('p');
        body.textContent = message.body;
        const time = document.createElement('time');
        time.dateTime = message.created_at;
        time.textContent = new Date(message.created_at).toLocaleString(document.documentElement.lang);
        article.append(body, time);
        timeline.append(article);
        lastId = message.id;
      }
      if (atBottom) timeline.scrollTop = timeline.scrollHeight;
      status.hidden = true;
    } catch {
      status.hidden = false;
      // This text is translated with the rest of the page.
      status.dataset.i18n = 'care_refresh';
      const copies = {
        ru: 'Не удалось обновить переписку. Обновите страницу, чтобы проверить новые сообщения.',
        en: 'Messages could not refresh. Reload the page to check for replies.',
        kk: 'Хабарламалар жаңартылмады. Жаңа жауаптарды көру үшін бетті жаңартыңыз.',
      };
      status.textContent = copies[document.documentElement.lang] || copies.en;
    } finally {
      loading = false;
    }
  }
  timeline.scrollTop = timeline.scrollHeight;
  const timer = setInterval(updateMessages, 8000);
  document.addEventListener('visibilitychange', updateMessages);
  window.addEventListener('pagehide', () => clearInterval(timer), {once: true});
})();
