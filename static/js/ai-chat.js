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
    log.appendChild(el);
    log.scrollTop = log.scrollHeight;
    return el;
  }

  function showError(text, retryText) {
    const el = document.createElement('div');
    el.className = 'msg error';
    el.setAttribute('role', 'alert');
    renderText(el, t(text));
    if (retryText) {
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'retry'; b.textContent = 'Try again';
      b.addEventListener('click', function () { el.remove(); send(retryText, true); });
      el.appendChild(b);
    }
    log.appendChild(el);
    log.scrollTop = log.scrollHeight;
  }

  function setBusy(v) { busy = v; for(const el of [sendBtn,input,petSelect,threads,$('clear'),$('mic')]) if(el) el.disabled=v;
    language.disabled=v;
    $('delete-chat').disabled=v||!conversationId;
     log.setAttribute('aria-busy', String(v)); }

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

  const $ = id => document.getElementById(id);
  const petSelect = $('pet'), language = $('language'), threads = $('threads');
  const {t,apply,severity}=assistantLocale(language,chat.dataset.owner);
  function setEmergency(data){
    emergency.hidden=data?.urgency!=='emergency';
    const kn=data?.language==='kn';
    $('emergency-text').hidden=kn;
    $('emergency-kn').hidden=!kn;
  }
  const status = text => { $('ai-status').textContent = t(text); };
  const cloud = chat.dataset.cloud === '1';
  let attachment = null, controller = null, last = null, objectURL = null;
  const historyHeaders = {'X-CSRF-Token':csrf};
  function removeImage() {
    if (objectURL) URL.revokeObjectURL(objectURL);
    objectURL = null;
    attachment = null;
    $('thumbnail').removeAttribute('src');
    $('preview').hidden = true;
  }
  function attach(file,kind){
    if (!file || busy) return;
    removeImage();
    if (!cloud) return status('Gemini needs a server key before it can analyze uploads.');
    if (!['image/jpeg','image/png','image/webp'].includes(file.type) ||
        file.size>Number(chat.dataset.maxMb)*1024*1024) {
      return status('Choose a JPEG, PNG or WebP within the size limit.');
    }
    attachment = {file,kind};
    objectURL = URL.createObjectURL(file);
    $('thumbnail').src = objectURL;
    $('attachment-label').textContent = t(kind==='screen' ? 'Screenshot or report' : 'Photo');
    $('preview').hidden = false;
    status('Review your image. Nothing is uploaded until you press Send.');
    input.focus();
  }
  $('remove-image').onclick = () => { removeImage();status('Attachment removed.'); };
  for (const button of chat.querySelectorAll('[data-picker]')){
    const picker=$(button.dataset.picker);
    button.disabled=!cloud;
    button.onclick=()=>picker.click();
    picker.onchange=()=>{
      attach(picker.files[0],picker.id==='screen-file'?'screen':'image');
      picker.value='';
    };
  }
  document.addEventListener('paste',e=>{
    if(busy || !e.clipboardData) return;
    const file=Array.from(e.clipboardData.files).find(f=>f.type.startsWith('image/'));
    if(file){e.preventDefault();attach(file,'screen');}
  });
  chat.ondragover=e=>{e.preventDefault();chat.classList.add('dragging');};
  chat.ondragleave=()=>chat.classList.remove('dragging');
  chat.ondrop=e=>{
    e.preventDefault();
    chat.classList.remove('dragging');
    if(e.dataTransfer.files.length!==1) return status('Drop one photo at a time.');
    attach(e.dataTransfer.files[0],'image');
  };
  if(matchMedia('(max-width:840px)').matches) document.querySelector('.ai-history').open=false;
  else threads.size=8;
  const capture=$('capture-screen');
  capture.hidden=!(cloud && window.isSecureContext && navigator.mediaDevices?.getDisplayMedia);
  capture.onclick=async()=>{
    if(busy) return;
    let stream;
    const video=document.createElement('video');
    capture.disabled=true;
    try {
      stream=await navigator.mediaDevices.getDisplayMedia({video:true,audio:false});
      video.srcObject=stream;
      video.muted=true;
      await video.play();
      const canvas=document.createElement('canvas');
      const ratio=Math.min(1,2048/Math.max(video.videoWidth,video.videoHeight));
      canvas.width=video.videoWidth*ratio;
      canvas.height=video.videoHeight*ratio;
      canvas.getContext('2d').drawImage(video,0,0,canvas.width,canvas.height);
      canvas.toBlob(file=>attach(file,'screen'),'image/png');
    } catch {status('No screen captured. You can paste or upload a screenshot.');}
    finally{
      stream?.getTracks().forEach(t=>t.stop());
      video.srcObject=null;
      capture.disabled=false;
    }
  };
  function decorate(el,data,question){
    el.lang=data.language||"en";
    if(data.urgency){
      const badge=document.createElement('span');
      badge.className='ai-level level-'+data.urgency;
      badge.textContent=data.language==='kn'?'ತೀವ್ರತೆ: '+(severity[data.urgency]||data.urgency):'Urgency: '+data.urgency;
      el.prepend(badge);
    }
    if(data.disclaimer){
      const meta=document.createElement('span');
      meta.className='meta';
      meta.textContent=data.disclaimer;
      el.append(meta);
    }
    const copy=document.createElement('button');
    copy.dataset.control='Copy response';copy.textContent=t(copy.dataset.control);
    copy.onclick=async()=>{
      try{await navigator.clipboard.writeText(data.reply||data.content);status('Copied.');}
      catch{status('Copy unavailable. Select the text to copy manually.');}
    };
    el.append(copy);
    if(question){
      const again=document.createElement('button');
      again.className='regenerate';
      again.dataset.control='Regenerate';again.textContent=t(again.dataset.control);
      again.onclick=()=>{if(last&&!busy) send(last.text,true,last);};
      el.append(again);
    }
    log.scrollTop=log.scrollHeight;
  }
  async function refreshHistory(){
    const r=await fetch('/api/ai/history',{cache:'no-store'});
    if(!r.ok) throw Error();
    const data=await r.json();
    threads.replaceChildren(new Option(t('New conversation'),''));
    for(const c of data.conversations) threads.add(new Option(c.preview||'Conversation',c.id.slice(5)));
    threads.value=conversationId||'';
    $('delete-chat').disabled=!conversationId;
  }
  function display(messages){
    last=null;
    removeImage();
    log.replaceChildren();
    suggestions.hidden=!!messages.length;
    followUpRow.hidden=true;
    setEmergency(messages.at(-1));
    const latest=messages.at(-1);
    if(latest?.pet) petSelect.value=String(latest.pet);

    for(const m of messages){
      const el=addMessage(m.role,m.content,{emergency:m.urgency==='emergency'});
      if(m.role==='assistant') decorate(el,m);
    }
    if(!messages.length) greet();
    $('delete-chat').disabled=!conversationId;
    triggerPetChips(petSelect);
  }
  function newChat(){
    if(busy) return;
    conversationId=null;
    threads.value='';
    input.value='';
    status('');
    display([]);
    updateCounter();
  }
  threads.onchange=async()=>{
    if(!threads.value) return newChat();
    const id=Number(threads.value);
    setBusy(true);
    try{
      const r=await fetch('/api/ai/history/chat-'+id,{cache:'no-store'});
      if(!r.ok) throw Error();
      const data=await r.json();
      conversationId=id;
      petSelect.value='';
      input.value='';
      display(data.messages);
      status('');
    }catch{status('Could not open this conversation.');threads.value=conversationId||'';}
    finally{setBusy(false);}
  };
  $('delete-chat').onclick=async()=>{
    if(!conversationId||busy||!confirm(t('Delete this conversation and all its messages?'))) return;
    try{
      const r=await fetch('/api/ai/history/chat-'+conversationId,{method:'DELETE',headers:historyHeaders});
      if(!r.ok) throw Error();
      newChat();
      await refreshHistory();
    }catch{status('Could not update history. Refresh and try again.');}
  };
  $('stop').onclick=()=>controller?.abort();
  async function send(text,isRetry=false,reuse=null,explicit=false){
    if(busy) return;
    if(reuse && attachment) return status("Remove or send the new attachment first.");
    text=text.trim();
    if(attachment&&!reuse&&isRetry) return status('Review the attachment and press Send.');
    if(attachment&&!reuse&&!isRetry && !explicit){
      input.value=text;input.focus();return status('Review the attachment and press Send.');
    }
    const file=reuse?.attachment||attachment;
    if(!text&&!file) return;
    if(!text) text=t(file.kind==='screen'?'Explain this screenshot or report.':'What is visible in this photo?');
    const pet=reuse?reuse.pet:petSelect.value;
    const lang=language.value;
    const body=new FormData();
    body.append('message',text);
    body.append('language',lang);
    if(pet) body.append('pet_id',pet);
    if(conversationId) body.append('conversation_id',String(conversationId));
    if(file) body.append('image',file.file,'attachment');
    const path=file?'/api/ai/analyze-'+file.kind:'/api/ai/chat';
    if(!isRetry) addMessage('user',text);
    suggestions.hidden=true;
    followUpRow.hidden=true;
    controller=new AbortController();
    setBusy(true);
    $('stop').hidden=false;
    status('Preparing answer...');
    const typing=addMessage('assistant','');
    typing.classList.add('typing');
    for(let i=0;i<3;i++) typing.append(document.createElement('span'));
    let partial=null;
    try{
      const response=await fetch(path,{method:'POST',body,signal:controller.signal,
        headers:{...historyHeaders,Accept:'application/x-ndjson'}});
      if(!response.ok){
        const data=await response.json().catch(()=>({}));
        return showError(data.error||'Could not send your question. Check your login and try again.');
      }
      const reader=response.body.pipeThrough(new TextDecoderStream()).getReader();
      let buffer='',answer;
      while(true){
        const {done,value}=await reader.read();
        if(done) break;
        buffer+=value;
        const lines=buffer.split('\n');
        buffer=lines.pop();
        for(const line of lines){
          if(!line) continue;
          const event=JSON.parse(line);
          if(event.error) return showError(event.error);
          if(event.event==='progress') status('Reading and checking the response...');
          if(event.event==='section'){
            typing.remove();
            if(!partial) partial=addMessage('assistant','');
            renderText(partial,event.text);
          }
          if(event.event==='complete') answer=event;
        }
      }
      if(!answer) throw Error();
      conversationId=answer.conversation_id;
      log.querySelector('.regenerate')?.remove();
      last={text,pet,lang,attachment:file};
      if(!reuse) {removeImage();input.value='';updateCounter();}
      setEmergency(answer);
      const el=addMessage('assistant',answer.reply,{emergency:!emergency.hidden});
      decorate(el,answer,true);
      if(emergency.hidden) showFollowUp(answer.follow_up);
      await refreshHistory().catch(()=>status('History refresh failed.'));
    }catch(e){
      showError(e.name==='AbortError'?'Generation stopped.':'Connection interrupted. If urgent, call your veterinarian now.');
    }finally{
      typing.remove();partial?.remove();
      controller=null;
      $('stop').hidden=true;
      setBusy(false);status('');input.focus();
    }
  }

  function updateCounter() {
    const left = maxChars - input.value.length;
    counter.textContent = left < 200 ? left + ' characters left' : '';
  }

  function greet() {
    if(language.value==='kn'){
      addMessage('assistant','ನಮಸ್ಕಾರ! ನಿಮ್ಮ ಸಾಕುಪ್ರಾಣಿಯ ಆರೋಗ್ಯ, ಆಹಾರ ಅಥವಾ ಆರೈಕೆಯ ಬಗ್ಗೆ ಪ್ರಶ್ನೆಯನ್ನು ಕೇಳಿ.');
      return;
    }
    var sel = document.getElementById('pet');
    var opt = sel && sel.selectedOptions[0];
    var petName = opt && opt.value ? opt.textContent.trim() : '';
    if (petName) {
      addMessage('assistant', 'Hi! I can see you have ' + petName + '. I will tailor my answers accordingly. What would you like to know about their care?');
    } else {
      addMessage('assistant', 'Hi! I can help with general pet care — health, nutrition, behaviour, vaccines, grooming and more. What would you like to know?');
    }
  }

  sendBtn.addEventListener('click', function () { send(input.value,false,null,true); });
  input.addEventListener('keydown', function (e) {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(input.value,false,null,true); }
  });
  input.addEventListener('input', updateCounter);
  document.getElementById('clear').addEventListener('click', newChat);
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
    if(language.value==="kn") return refreshChips(["ನನ್ನ ಸಾಕುಪ್ರಾಣಿಗೆ ಯಾವ ಆಹಾರ ಸೂಕ್ತ?","ಯಾವ ಲಕ್ಷಣಗಳಿಗೆ ತುರ್ತು ಚಿಕಿತ್ಸೆ ಬೇಕು?","ಲಸಿಕೆಗಳ ಬಗ್ಗೆ ತಿಳಿಸಿ"]);
    var opt = sel.selectedOptions[0];
    var t = opt && opt.dataset.type;
    if (t === 'dog') refreshChips(dogChips);
    else if (t === 'cat') refreshChips(catChips);
    else if(t) refreshChips(['What is a balanced diet for my '+t+'?', 'What changes in my '+t+' need urgent care?']);
    else refreshChips(defaultChips);
  }

  petSelect.onchange=newChat;
  language.onchange=()=>{
    apply(true);
    triggerPetChips(petSelect);
    if(!conversationId && !busy && !last && log.children.length===1){
      log.replaceChildren();greet();
    }
  };
  if(chat.dataset.pet) petSelect.value=chat.dataset.pet;
  display(JSON.parse($('initial-messages').textContent || '[]'));
  refreshHistory().catch(()=>status('History unavailable.'));
  if(chat.dataset.prefill){input.value=chat.dataset.prefill;updateCounter();input.focus();}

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
      input.focus();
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
      if (listening) { recog.abort(); } else { input.value = ''; recog.lang=language.value==='kn'?'kn-IN':'en-US'; recog.start(); }
    });
  })();
})();
