(function () {
  'use strict';
  const csrf = document.querySelector('meta[name="csrf-token"]').content;
  const chat = document.getElementById('chat');
  const log = document.getElementById('log');
  const input = document.getElementById('msg');
  const sendBtn = document.getElementById('send');
  const counter = document.getElementById('counter');
  const emergency = document.getElementById('emergency');
  const suggestions = document.getElementById('suggestions');
  const followUpRow = document.getElementById('follow-up-row');
  const maxChars = parseInt(chat.dataset.max, 10) || 1000;
  let conversationId = chat.dataset.conversationId ? parseInt(chat.dataset.conversationId, 10) : null;
  let busy = false;

  // Pre-select pet from ?pet= query param (set by dashboard "Ask AI" links).
  (function () {
    var petId = chat.dataset.pet;
    if (petId) {
      var sel = document.getElementById('pet');
      if (sel) { sel.value = petId; triggerPetChips(sel); }
    }
  })();

  // Model output is untrusted: build DOM with textContent only, never innerHTML.
  function renderText(el, text) {
    text.split(/\n{2,}/).forEach(function (block) {
      const lines = block.split('\n').filter(Boolean);
      if (!lines.length) return;
      if (lines.every(function (l) { return /^\s*[-*•]\s+/.test(l); })) {
        const ul = document.createElement('ul');
        lines.forEach(function (l) {
          const li = document.createElement('li');
          li.textContent = l.replace(/^\s*[-*•]\s+/, '');
          ul.appendChild(li);
        });
        el.appendChild(ul);
      } else {
        const p = document.createElement('p');
        lines.forEach(function (l, i) {
          if (i) p.appendChild(document.createElement('br'));
          // Bold text wrapped in ** **
          const parts = l.split(/\*\*([^*]+)\*\*/g);
          parts.forEach(function(part, idx) {
            if (idx % 2 === 1) {
              const b = document.createElement('strong');
              b.textContent = part;
              p.appendChild(b);
            } else {
              p.appendChild(document.createTextNode(part));
            }
          });
        });
        el.appendChild(p);
      }
    });
  }

  function addMessage(role, text, opts) {
    opts = opts || {};
    const el = document.createElement('div');
    el.className = 'msg ' + role + (opts.emergency ? ' emergency' : '');
    renderText(el, text);
    if(role==='assistant'){
      const copy=document.createElement('button');
      copy.textContent='Copy';
      copy.onclick=async()=>{try{await navigator.clipboard.writeText(text);copy.textContent='Copied'}catch{copy.textContent='Select the text to copy'}};
      el.append(copy);
    }
    log.appendChild(el);
    log.scrollTop = log.scrollHeight;
    return el;
  }

  function showError(text, retryText) {
    const el = document.createElement('div');
    el.className = 'msg error';
    el.setAttribute('role', 'alert');
    renderText(el, text);
    if (retryText) {
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'retry'; b.textContent = 'Try again';
      b.addEventListener('click', function () { el.remove(); send(retryText, true); });
      el.appendChild(b);
    }
    log.appendChild(el);
    log.scrollTop = log.scrollHeight;
  }

  function setBusy(v) { busy = v; sendBtn.disabled = v; log.setAttribute('aria-busy', String(v)); }

  // ---- Follow-up suggestion chips shown after each assistant answer ----
  function showFollowUp(questions) {
    if (!followUpRow || !questions || !questions.length) {
      if (followUpRow) followUpRow.hidden = true;
      return;
    }
    followUpRow.textContent = '';
    const label = document.createElement('span');
    label.className = 'followup-label';
    label.textContent = 'Related:';
    followUpRow.appendChild(label);
    questions.slice(0, 3).forEach(function (q) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'chip followup-chip';
      btn.textContent = q;
      btn.addEventListener('click', function () {
        followUpRow.hidden = true;
        send(q);
      });
      followUpRow.appendChild(btn);
    });
    followUpRow.hidden = false;
  }

  // ---- Urgency badge helpers ----
  var URGENCY_CONFIG = {
    routine:   { icon: '', cls: '', text: '' },
    soon:      { icon: '⚠️', cls: 'urgency-soon',      text: 'Consider seeing a vet soon' },
    emergency: { icon: '🚨', cls: 'urgency-emergency',  text: 'Seek emergency vet care now' }
  };

  async function send(text, isRetry) {
    if (busy) return;
    text = text.trim();
    if (!text) return;
    if (!isRetry) addMessage('user', text);
    suggestions.hidden = true;
    if (followUpRow) followUpRow.hidden = true;
    input.value = ''; updateCounter();
    setBusy(true);
    const typing = document.createElement('div');
    typing.className = 'msg assistant typing';
    typing.setAttribute('aria-label', 'Assistant is typing');
    typing.innerHTML = '<span></span><span></span><span></span>'; // static markup, no user data
    log.appendChild(typing); log.scrollTop = log.scrollHeight;
    try {
      const pet = document.getElementById('pet').value;
      const res = await fetch('/api/ai/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
        body: JSON.stringify({ language: aiLanguage.value, message: text, pet_id: pet ? parseInt(pet, 10) : null, conversation_id: conversationId })
      });
      const data = await res.json().catch(function () { return {}; });
      typing.remove();
      if (!res.ok) { showError(data.error || aiLanguage.server, res.status >= 500 || res.status === 429 ? text : null); return; }
      conversationId = data.conversation_id;
      const isEmergency = data.urgency === 'emergency';
      emergency.hidden = !isEmergency;
      const el = addMessage('assistant', data.reply, { emergency: isEmergency });

      // Source badge — shows AI mode (Local AI / Fine-tuned / FAQ / Hosted AI)
      var sourceCfg = {
        pawlife: { cls: 'source-badge--local', label: 'PawLife records' },
        gemini: { cls: 'source-badge--hosted', label: 'Gemini' },
        'local_llm_finetuned': { cls: 'source-badge--finetuned', label: '✦ Fine-tuned AI' },
        'local_llm':           { cls: 'source-badge--local',     label: '🧠 Local AI' },
        'model':               { cls: 'source-badge--hosted',    label: '☁ Hosted AI' },
        'faq':                 { cls: 'source-badge--faq',       label: '📖 FAQ' },
      };
      var sc = sourceCfg[data.source];
      if (sc) {
        var srcBadge = document.createElement('span');
        srcBadge.className = 'source-badge ' + sc.cls;
        srcBadge.textContent = sc.label;
        el.insertBefore(srcBadge, el.firstChild);
      }
      // Topic badge (KB matched topic)
      if (data.topic && data.source === 'faq') {
        const topicBadge = document.createElement('span');
        topicBadge.className = 'topic-badge';
        topicBadge.textContent = data.topic;
        el.insertBefore(topicBadge, el.firstChild);
      }

      // Urgency badge
      var uc = URGENCY_CONFIG[data.urgency] || URGENCY_CONFIG.routine;
      if (uc.text) {
        const badge = document.createElement('span');
        badge.className = 'urgency-badge ' + uc.cls;
        badge.textContent = (uc.icon ? uc.icon + ' ' : '') + uc.text;
        el.appendChild(badge);
      }

      const meta = document.createElement('span');
      meta.className = 'meta'; meta.textContent = data.disclaimer;
      el.appendChild(meta);

      // Follow-up related questions
      if (!isEmergency && data.follow_up && data.follow_up.length) {
        showFollowUp(data.follow_up);
      }
    } catch (e) {
      typing.remove();
      showError(aiLanguage.network, text);
    } finally { setBusy(false); input.focus(); }
  }

  function updateCounter() {
    const left = maxChars - input.value.length;
    counter.textContent = left < 200 ? left + ' characters left' : '';
  }

  async function clearConversation() {
    if (busy) return;
    if (conversationId && !confirm("Delete this chat?")) return;
    if (conversationId) {
      const res = await fetch('/api/ai/history/chat-' + conversationId, { method: 'DELETE', headers: { 'X-CSRF-Token': csrf } });
      if (!res.ok && res.status !== 404) { showError('Could not clear the conversation. Try again.'); return; }
    }
    if(conversationId)document.querySelector('.history a[href$="chat='+conversationId+'"]')?.remove();
    conversationId = null;
    log.textContent = '';
    emergency.hidden = true;
    if (followUpRow) followUpRow.hidden = true;
    suggestions.hidden = false;
    greet();
  }

  function greet() {
    var sel = document.getElementById('pet');
    var opt = sel && sel.selectedOptions[0];
    var petName = opt && opt.value ? opt.textContent.trim() : '';
    if (petName) {
      addMessage('assistant', 'Hi! I can see you have ' + petName + '. I will tailor my answers accordingly. What would you like to know about their care?');
    } else {
      addMessage('assistant', 'Hi! I can help with general dog and cat care — health, nutrition, behaviour, vaccines, grooming and more. What would you like to know?');
    }
  }

  sendBtn.addEventListener('click', function () { send(input.value); });
  input.addEventListener('keydown', function (e) {
    if (!e.isComposing && e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(input.value); }
  });
  input.addEventListener('input', updateCounter);
  document.getElementById('clear').addEventListener('click', clearConversation);
  suggestions.querySelectorAll('.chip').forEach(function (c) {
    c.addEventListener('click', function () { send(c.textContent); });
  });

  // ---- Topic grid cards ----
  document.querySelectorAll('.topic-card').forEach(function (card) {
    card.addEventListener('click', function () {
      var q = card.dataset.query;
      var species = card.dataset.species;
      // If no species on the card, check the pet selector
      if (!species) {
        var sel = document.getElementById('pet');
        var opt = sel && sel.selectedOptions[0];
        species = opt && opt.dataset.type;
      }
      // For the query, prepend dog/cat if we know the species
      if (species === 'dog' || species === 'cat') {
        q = q.replace(/\bmy pet\b/g, 'my ' + species);
      }
      input.value = q;
      input.focus();
      updateCounter();
    });
  });

  // ---- Quick symptom chips ----
  document.querySelectorAll('.symptom-chip').forEach(function (chip) {
    chip.addEventListener('click', function () {
      var q = chip.dataset.query;
      var sel = document.getElementById('pet');
      var opt = sel && sel.selectedOptions[0];
      var species = opt && opt.dataset.type;
      if (species === 'dog' || species === 'cat') {
        q = q.replace(/\bmy pet\b/g, 'my ' + species);
      }
      send(q);
    });
  });

  // ---- Species-aware suggestion chips ----
  var dogChips = [
    'What should I feed my puppy and how often?',
    'My dog has not eaten today — what should I watch for?',
    'My dog is shaking its head — ear infection?',
    'How do I keep my dog calm during fireworks?',
    'My dog is limping after playing in the park.',
    'What human foods are toxic to dogs?'
  ];
  var catChips = [
    'What should I feed my kitten and how often?',
    'My cat is drinking a lot and losing weight.',
    'My cat is straining to urinate — is this urgent?',
    'My old cat yowls at night and seems confused.',
    'My cat has stopped using the litter tray.',
    'What are signs of kidney disease in cats?'
  ];
  var defaultChips = [
    'My dog has not eaten today. What should I observe?',
    'What vaccinations are recommended for a puppy?',
    'My cat is drinking a lot. Could it be kidney disease?',
    'My dog is shaking its head — ear infection?',
    'What foods are toxic to pets?',
    'How do I keep my dog calm during fireworks?'
  ];

  function refreshChips(chipTexts) {
    suggestions.textContent = '';
    chipTexts.forEach(function (q) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'chip';
      btn.textContent = q;
      btn.addEventListener('click', function () { send(q); });
      suggestions.appendChild(btn);
    });
  }

  function triggerPetChips(sel) {
    var opt = sel.selectedOptions[0];
    var t = opt && opt.dataset.type;
    if (t === 'dog') refreshChips(dogChips);
    else if (t === 'cat') refreshChips(catChips);
    else refreshChips(defaultChips);
  }

  document.getElementById('pet').addEventListener('change', function () {
    triggerPetChips(this);
  });

  let initial = [];
  try { initial = JSON.parse(document.getElementById('initial-messages').textContent) || []; } catch (e) {}
  if (initial.length) {
    suggestions.hidden = true;
    initial.forEach(function (m) { addMessage(m.role, m.content); });
  } else { greet(); }

  // ---- Prefill from ?prefill= (e.g. from image screening "Ask AI about this") ----
  var prefill = chat.dataset.prefill || '';
  if (prefill) {
    // Small delay so greeting finishes rendering
    setTimeout(function () {
      input.value = prefill;
      input.focus();
      updateCounter();
      // Wait for explicit submission before sending context to Gemini.
    }, 100);
  }

  // ---- Voice input (Web Speech API — Chrome/Edge/Safari; hidden in Firefox) ----
  (function () {
    var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) return; // not supported → mic button stays hidden

    var micBtn    = document.getElementById('mic');
    var micStatus = document.getElementById('mic-status');
    if (!micBtn) return;
    micBtn.hidden = false; // reveal only when API is available

    var recog = new SR();
    recog.lang            = 'en-US';
    recog.interimResults  = true;  // show live transcript while speaking
    recog.maxAlternatives = 1;
    recog.continuous      = false; // auto-stop after a natural pause

    var listening = false;

    function setListening(v) {
      listening = v;
      micBtn.classList.toggle('mic-btn--listening', v);
      micBtn.setAttribute('aria-label', v ? 'Listening \u2014 click to stop' : 'Start voice input');
      micBtn.title = v ? 'Listening \u2014 click to stop' : 'Speak your question';
      if (micStatus) micStatus.textContent = v ? 'Listening\u2026' : '';
    }

    recog.onstart = function () { setListening(true); };

    recog.onresult = function (e) {
      var t = '';
      for (var i = e.resultIndex; i < e.results.length; i++) {
        t += e.results[i][0].transcript;
      }
      input.value = t;
      updateCounter();
    };

    recog.onend = function () {
      setListening(false);
      if (input.value.trim()) send(input.value); // auto-send transcript
    };

    recog.onerror = function (e) {
      setListening(false);
      if (e.error === 'not-allowed') {
        showError('Microphone permission denied. Please allow microphone access in your browser settings.');
      } else if (e.error !== 'aborted') {
        showError('Voice input error: ' + e.error + '. Please try typing instead.');
      }
    };

    micBtn.addEventListener('click', function () {
      recog.lang = aiLanguage.value === 'kn' ? 'kn-IN' : 'en-US';
      if (listening) { recog.abort(); } else { input.value = ''; recog.start(); }
    });
  })();
})();
