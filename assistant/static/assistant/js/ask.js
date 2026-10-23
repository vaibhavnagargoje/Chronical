/*
 * Ask IndianDistricts panel. Talks to POST /api/assistant/chat/ (server-sent events).
 * One conversation per browser tab, kept in sessionStorage across every page of the
 * site, together with whether the panel is open and where it was scrolled to.
 */
(function () {
  'use strict';

  var root = document.getElementById('aid-root');
  if (!root) return;

  var page = document.documentElement;
  var launcher = root.querySelector('[data-aid-open]');
  var form = root.querySelector('[data-aid-form]');
  var input = root.querySelector('[data-aid-input]');
  var sendButton = form.querySelector('.aid-send');
  var scroller = root.querySelector('[data-aid-scroll]');
  var messages = root.querySelector('[data-aid-messages]');
  var welcome = root.querySelector('[data-aid-welcome]');
  var segments = Array.prototype.slice.call(root.querySelectorAll('.aid-seg'));

  var context = {
    state: root.dataset.state,
    district: root.dataset.district,
    app: root.dataset.app,
    chapter: root.dataset.chapter
  };
  var districtName = root.dataset.districtName;
  var hasDistrict = Boolean(context.district);

  var STORE_KEY = 'aid:chat';
  var MAX_TRANSCRIPT = 40;
  var VISIBLE_SOURCES = 3;

  var ICONS = {
    chart: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path fill="currentColor" d="M4 20h16v2H2V3h2zm3-3V9h3v8zm5 0V5h3v12zm5 0v-6h3v6z"/></svg>',
    text: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path fill="currentColor" d="M6 2h9l5 5v15H6zm8 1.5V8h4.5zM8 12v2h8v-2zm0 4v2h8v-2z"/></svg>',
    place: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path fill="currentColor" d="M12 2a7 7 0 0 0-7 7c0 5.2 7 13 7 13s7-7.8 7-13a7 7 0 0 0-7-7zm0 9.5A2.5 2.5 0 1 1 12 6.5a2.5 2.5 0 0 1 0 5z"/></svg>',
    definition: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path fill="currentColor" d="M5 3h12a2 2 0 0 1 2 2v14H7a1 1 0 0 0 0 2h12v1H7a3 3 0 0 1-3-3V4a1 1 0 0 1 1-1zm3 4v2h8V7z"/></svg>',
    open: '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><path fill="currentColor" d="M14 3h7v7h-2V6.4l-9.3 9.3-1.4-1.4L17.6 5H14zM5 5h6v2H7v10h10v-4h2v6H5z"/></svg>',
    expand: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path fill="currentColor" d="M7.4 8.6 12 13.2l4.6-4.6L18 10l-6 6-6-6z"/></svg>'
  };

  // State ------------------------------------------------------------------------

  var saved = load() || {};
  var state = {
    conversationId: saved.conversationId || null,
    scopePreference: saved.scopePreference === 'all' ? 'all' : 'district',
    open: Boolean(saved.open),
    scrollTop: typeof saved.scrollTop === 'number' ? saved.scrollTop : null,
    transcript: Array.isArray(saved.transcript) ? saved.transcript : []
  };
  var busy = false;

  function load() {
    try { return JSON.parse(sessionStorage.getItem(STORE_KEY)); } catch (e) { return null; }
  }

  function save() {
    state.transcript = state.transcript.slice(-MAX_TRANSCRIPT);
    try { sessionStorage.setItem(STORE_KEY, JSON.stringify(state)); } catch (e) { /* storage unavailable */ }
  }

  function scope() {
    return hasDistrict ? state.scopePreference : 'all';
  }

  // Open / close -------------------------------------------------------------------

  function headerOffset() {
    if (window.innerWidth <= 640) return 0;
    var nav = document.querySelector('nav.sticky, header.sticky, .sticky.top-0');
    return nav ? Math.max(0, Math.round(nav.getBoundingClientRect().bottom)) : 0;
  }

  function openPanel(focus) {
    root.style.setProperty('--aid-top', headerOffset() + 'px');
    page.classList.add('aid-open');
    launcher.setAttribute('aria-expanded', 'true');
    state.open = true;
    save();
    if (focus !== false) setTimeout(function () { input.focus({ preventScroll: true }); }, 260);
  }

  function closePanel() {
    page.classList.remove('aid-open');
    launcher.setAttribute('aria-expanded', 'false');
    state.open = false;
    save();
    launcher.focus();
  }

  // Search scope -------------------------------------------------------------------

  function renderScope() {
    segments.forEach(function (segment) {
      segment.setAttribute('aria-checked', segment.dataset.scope === scope() ? 'true' : 'false');
    });
    input.placeholder = scope() === 'all' ? 'Ask about any district…' : 'Ask about ' + districtName + '…';
  }

  // Rendering ------------------------------------------------------------------------

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  function escapeHtml(text) {
    return String(text).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function addUserRow(text) {
    var row = el('div', 'aid-msg aid-msg-user');
    row.appendChild(el('div', 'aid-user-bubble', text));
    messages.appendChild(row);
    return row;
  }

  function addBotRow() {
    var row = el('div', 'aid-msg aid-msg-bot');
    var avatar = el('span', 'aid-avatar');
    var logo = el('img');
    logo.src = root.dataset.logo;
    logo.alt = '';
    avatar.appendChild(logo);
    row.appendChild(avatar);
    var body = el('div', 'aid-bot-body');
    row.appendChild(body);
    messages.appendChild(row);
    return body;
  }

  function showTyping(body, text) {
    body.innerHTML = '<div class="aid-typing"><span class="aid-dots"><i></i><i></i><i></i></span>' +
      '<span class="aid-typing-text"></span></div>';
    setTyping(body, text);
  }

  function setTyping(body, text) {
    var label = body.querySelector('.aid-typing-text');
    if (label) label.textContent = text;
  }

  function inlineHtml(text, numbers) {
    var out = escapeHtml(text).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    return out.replace(/\[(S\d+(?:,\s*S\d+)*)\]/g, function (match, ids) {
      var seen = {};
      return ids.split(/,\s*/).map(function (id) {
        var n = numbers[id];
        if (!n || seen[n]) return '';
        seen[n] = true;
        return '<button type="button" class="aid-cite" data-aid-cite="' + n + '" aria-label="Source ' + n + '">' + n + '</button>';
      }).join('');
    });
  }

  function answerHtml(text, numbers) {
    var out = [];
    var list = null;
    var paragraph = [];
    function flushParagraph() {
      if (paragraph.length) out.push('<p>' + paragraph.join('<br>') + '</p>');
      paragraph = [];
    }
    function flushList() {
      if (list) out.push('<' + list.tag + '>' + list.items.join('') + '</' + list.tag + '>');
      list = null;
    }
    text.split('\n').forEach(function (line) {
      var bullet = line.match(/^\s*(?:[-*•]|(\d+)[.)])\s+(.*)$/);
      if (bullet) {
        flushParagraph();
        var tag = bullet[1] ? 'ol' : 'ul';
        if (!list || list.tag !== tag) { flushList(); list = { tag: tag, items: [] }; }
        list.items.push('<li>' + inlineHtml(bullet[2], numbers) + '</li>');
      } else if (!line.trim()) {
        flushParagraph();
        flushList();
      } else {
        flushList();
        paragraph.push(inlineHtml(line, numbers));
      }
    });
    flushParagraph();
    flushList();
    return out.join('');
  }

  // One card per source; a chart's card and its data count as one source
  function groupSources(sources) {
    var shown = [];
    var numbers = {};
    var byKey = {};
    sources.forEach(function (source) {
      var kind = source.kind === 'chart data' ? 'chart' : source.kind;
      var key = kind + '|' + (source.title || '') + '|' + (source.district || '');
      if (!byKey[key]) {
        byKey[key] = shown.length + 1;
        shown.push(source);
      }
      numbers[source.id] = byKey[key];
    });
    return { shown: shown, numbers: numbers };
  }

  function sourceIcon(source) {
    if (source.kind === 'chart' || source.kind === 'chart data') return ICONS.chart;
    if (source.kind === 'profile') return ICONS.place;
    if (source.kind === 'glossary') return ICONS.definition;
    return ICONS.text;
  }

  function sourceMeta(source) {
    if (source.kind === 'glossary') return source.district ? 'Definition · ' + source.district : 'Definition';
    var chapter = source.breadcrumb && source.breadcrumb.length ? source.breadcrumb[0] : '';
    return [source.district, chapter].filter(Boolean).join(' · ');
  }

  function renderSources(sources) {
    var wrap = el('div', 'aid-sources');
    wrap.appendChild(el('div', 'aid-sources-title', 'Sources'));
    var list = el('ol', 'aid-source-list');
    sources.forEach(function (source, index) {
      var item = el('li', 'aid-source-item');
      item.dataset.n = String(index + 1);
      if (index >= VISIBLE_SOURCES) item.hidden = true;

      var isDefinition = source.kind === 'glossary';
      var row = el(isDefinition || !source.url ? 'button' : 'a', 'aid-source-row');
      if (row.tagName === 'A') {
        row.href = source.url;
        row.setAttribute('data-aid-link', '');
      } else {
        row.type = 'button';
        if (isDefinition) {
          row.setAttribute('data-aid-toggle', '');
          row.setAttribute('aria-expanded', 'false');
        }
      }
      row.innerHTML = '<span class="aid-source-num"></span><span class="aid-source-icon">' + sourceIcon(source) + '</span>' +
        '<span class="aid-source-text"><span class="aid-source-name"></span><span class="aid-source-meta"></span></span>' +
        '<span class="aid-source-go">' + (isDefinition ? ICONS.expand : (source.url ? ICONS.open : '')) + '</span>';
      row.querySelector('.aid-source-num').textContent = String(index + 1);
      row.querySelector('.aid-source-name').textContent = source.title || 'Source';
      row.querySelector('.aid-source-meta').textContent = sourceMeta(source);
      item.appendChild(row);

      if (isDefinition) {
        var definition = el('div', 'aid-source-def', source.snippet || '');
        definition.hidden = true;
        item.appendChild(definition);
      }
      list.appendChild(item);
    });
    wrap.appendChild(list);
    if (sources.length > VISIBLE_SOURCES) {
      var more = el('button', 'aid-sources-more', 'Show ' + (sources.length - VISIBLE_SOURCES) + ' more');
      more.type = 'button';
      more.setAttribute('data-aid-more', '');
      wrap.appendChild(more);
    }
    return wrap;
  }

  function renderAnswer(body, data) {
    body.innerHTML = '';
    var grouped = groupSources(data.sources || []);
    var answer = el('div', 'aid-answer');
    answer.innerHTML = answerHtml(data.text || '', grouped.numbers);
    body.appendChild(answer);

    var chart = grouped.shown.filter(function (s) { return s.chart_slug && s.url; })[0];
    if (chart) {
      var button = el('a', 'aid-chart-btn');
      button.href = chart.url;
      button.setAttribute('data-aid-link', '');
      button.innerHTML = ICONS.chart + '<span>View chart in page</span>';
      body.appendChild(button);
    }
    if (grouped.shown.length) body.appendChild(renderSources(grouped.shown));
    if (data.grounded === false) {
      body.appendChild(el('div', 'aid-warning', 'No source was cited for this answer. Please check it on the page.'));
    }
    if (data.followups && data.followups.length) {
      var chips = el('div', 'aid-followups');
      data.followups.forEach(function (question) {
        var chip = el('button', 'aid-chip', question);
        chip.type = 'button';
        chip.setAttribute('data-aid-ask', '');
        chips.appendChild(chip);
      });
      body.appendChild(chips);
    }
  }

  function renderError(body, message, question) {
    body.innerHTML = '';
    body.appendChild(el('div', 'aid-error', message || 'Something went wrong. Please try again.'));
    if (question) {
      var retry = el('button', 'aid-chip aid-retry', 'Try again');
      retry.type = 'button';
      retry.setAttribute('data-aid-retry', question);
      var wrap = el('div');
      wrap.appendChild(retry);
      body.appendChild(wrap);
    }
  }

  function renderTranscript() {
    messages.innerHTML = '';
    state.transcript.forEach(function (entry) {
      if (entry.role === 'user') {
        addUserRow(entry.text);
      } else if (entry.error) {
        renderError(addBotRow(), entry.error, entry.question);
      } else if (entry.data) {
        renderAnswer(addBotRow(), entry.data);
      }
    });
    welcome.hidden = state.transcript.length > 0;
  }

  // Scrolling -------------------------------------------------------------------------

  function scrollToBottom(smooth) {
    scroller.scrollTo({ top: scroller.scrollHeight, behavior: smooth ? 'smooth' : 'auto' });
  }

  function showFromQuestion(userRow) {
    // Show the question with the start of its answer, rather than the end of a long answer
    scroller.scrollTo({ top: Math.max(0, userRow.offsetTop - 12), behavior: 'smooth' });
  }

  // Asking ------------------------------------------------------------------------------

  function ask(text) {
    text = (text || '').replace(/\s+/g, ' ').trim();
    if (!text || busy) return;
    if (!page.classList.contains('aid-open')) openPanel(false);
    busy = true;
    sendButton.disabled = true;
    input.value = '';
    welcome.hidden = true;

    var userRow = addUserRow(text);
    state.transcript.push({ role: 'user', text: text });
    save();
    var body = addBotRow();
    showTyping(body, 'Searching…');
    scrollToBottom(true);

    var entry = null;

    function handleFrame(frame) {
      var event = 'message';
      var dataLines = [];
      frame.split('\n').forEach(function (line) {
        if (line.indexOf('event:') === 0) event = line.slice(6).trim();
        else if (line.indexOf('data:') === 0) dataLines.push(line.slice(5).trim());
      });
      var data;
      try { data = JSON.parse(dataLines.join('\n') || '{}'); } catch (e) { return; }

      if (event === 'meta') {
        state.conversationId = data.conversation_id;
      } else if (event === 'status') {
        setTyping(body, data.text || 'Answering…');
      } else if (event === 'answer') {
        entry = { role: 'bot', data: data };
        renderAnswer(body, data);
      } else if (event === 'error') {
        entry = { role: 'bot', error: data.message, question: text };
        renderError(body, data.message, text);
      }
    }

    fetch(root.dataset.chatUrl, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': root.dataset.csrf },
      body: JSON.stringify({ message: text, scope: scope(), conversation_id: state.conversationId, context: context })
    }).then(function (response) {
      if (!response.ok || !response.body) {
        return response.json().catch(function () { return {}; }).then(function (data) {
          throw new Error(data.error || 'Ask IndianDistricts is not available right now.');
        });
      }
      var reader = response.body.getReader();
      var decoder = new TextDecoder();
      var buffer = '';
      function pump() {
        return reader.read().then(function (chunk) {
          if (chunk.done) return;
          buffer += decoder.decode(chunk.value, { stream: true });
          var index;
          while ((index = buffer.indexOf('\n\n')) >= 0) {
            handleFrame(buffer.slice(0, index));
            buffer = buffer.slice(index + 2);
          }
          return pump();
        });
      }
      return pump();
    }).catch(function (error) {
      entry = { role: 'bot', error: error.message, question: text };
      renderError(body, error.message, text);
    }).then(function () {
      if (!entry) {
        entry = { role: 'bot', error: 'No answer was received. Please try again.', question: text };
        renderError(body, entry.error, text);
      }
      state.transcript.push(entry);
      busy = false;
      sendButton.disabled = false;
      save();
      showFromQuestion(userRow);
      input.focus({ preventScroll: true });
    });
  }

  // Sources, citations and links -----------------------------------------------------------

  function revealAllSources(body) {
    Array.prototype.forEach.call(body.querySelectorAll('.aid-source-item[hidden]'), function (item) { item.hidden = false; });
    var more = body.querySelector('[data-aid-more]');
    if (more) more.remove();
  }

  function toggleDefinition(row, open) {
    var definition = row.parentNode.querySelector('.aid-source-def');
    if (!definition) return;
    var show = open == null ? definition.hidden : open;
    definition.hidden = !show;
    row.setAttribute('aria-expanded', show ? 'true' : 'false');
  }

  function focusSource(citation) {
    var body = citation.closest('.aid-bot-body');
    var item = body && body.querySelector('.aid-source-item[data-n="' + citation.dataset.aidCite + '"]');
    if (!item) return;
    if (item.hidden) revealAllSources(body);
    var toggle = item.querySelector('[data-aid-toggle]');
    if (toggle) toggleDefinition(toggle, true);
    item.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    item.classList.add('is-flash');
    setTimeout(function () { item.classList.remove('is-flash'); }, 1500);
  }

  function jumpTo(id) {
    var target = document.getElementById(id);
    if (!target) return false;
    target.scrollIntoView({ behavior: 'smooth', block: 'start' });
    var highlight = target.nextElementSibling || target;
    highlight.classList.add('aid-flash');
    setTimeout(function () { highlight.classList.remove('aid-flash'); }, 2500);
    return true;
  }

  function followLink(event, link) {
    var url = new URL(link.getAttribute('href'), window.location.href);
    if (url.pathname === window.location.pathname && url.hash) {
      event.preventDefault();
      if (jumpTo(decodeURIComponent(url.hash.slice(1)))) history.replaceState(null, '', url.hash);
      return;
    }
    // Another page: remember where the conversation was scrolled to; it reopens there
    state.scrollTop = scroller.scrollTop;
    save();
  }

  // Wiring ---------------------------------------------------------------------------------

  launcher.addEventListener('click', function () { openPanel(); });
  root.querySelector('[data-aid-close]').addEventListener('click', closePanel);
  root.querySelector('[data-aid-new]').addEventListener('click', function () {
    state.conversationId = null;
    state.transcript = [];
    state.scrollTop = null;
    renderTranscript();
    save();
    scroller.scrollTop = 0;
    input.focus({ preventScroll: true });
  });
  segments.forEach(function (segment) {
    segment.addEventListener('click', function () {
      state.scopePreference = segment.dataset.scope;
      renderScope();
      save();
      input.focus({ preventScroll: true });
    });
  });
  form.addEventListener('submit', function (event) {
    event.preventDefault();
    ask(input.value);
  });
  root.addEventListener('click', function (event) {
    var target = event.target.closest('[data-aid-ask], [data-aid-retry], [data-aid-cite], [data-aid-toggle], [data-aid-more], [data-aid-link]');
    if (!target || !root.contains(target)) return;
    if (target.hasAttribute('data-aid-ask')) ask(target.textContent);
    else if (target.hasAttribute('data-aid-retry')) ask(target.getAttribute('data-aid-retry'));
    else if (target.hasAttribute('data-aid-cite')) focusSource(target);
    else if (target.hasAttribute('data-aid-toggle')) toggleDefinition(target);
    else if (target.hasAttribute('data-aid-more')) revealAllSources(target.closest('.aid-bot-body'));
    else if (target.hasAttribute('data-aid-link')) followLink(event, target);
  });
  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape' && page.classList.contains('aid-open')) closePanel();
  });
  window.addEventListener('resize', function () {
    if (page.classList.contains('aid-open')) root.style.setProperty('--aid-top', headerOffset() + 'px');
  });
  window.addEventListener('pagehide', function () {
    state.scrollTop = scroller.scrollTop;
    save();
  });

  // Restore the conversation exactly as it was on the previous page ----------------------------

  renderScope();
  renderTranscript();
  if (state.open && window.innerWidth > 640) openPanel(false);
  else page.classList.remove('aid-open');
  requestAnimationFrame(function () {
    if (state.scrollTop != null) scroller.scrollTop = state.scrollTop;
    else scrollToBottom(false);
    root.classList.add('aid-ready');
    setTimeout(function () { page.classList.remove('aid-no-anim'); }, 50);
  });

  // Arriving from a "View chart in page" link: charts render after load, so jump again then
  if (/^#(chart|block)-/.test(window.location.hash)) {
    window.addEventListener('load', function () {
      setTimeout(function () { jumpTo(decodeURIComponent(window.location.hash.slice(1))); }, 1200);
    });
  }
})();
