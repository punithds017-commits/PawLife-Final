(function () {
  'use strict';
  const csrf      = document.querySelector('meta[name="csrf-token"]').content;
  const form      = document.getElementById('screen-form');
  const fileInput = document.getElementById('file');
  const camFallback = document.getElementById('camera-fallback');
  const camBtn    = document.getElementById('camera-btn');
  const preview   = document.getElementById('preview');
  const resultBox = document.getElementById('result');
  const emergency = document.getElementById('emergency');
  const errBox    = document.getElementById('form-error');
  const btn       = document.getElementById('analyse');
  const species   = document.getElementById('species');
  const pet       = document.getElementById('pet');

  // Camera modal elements
  const camModal   = document.getElementById('camera-modal');
  const camVideo   = document.getElementById('camera-video');
  const camCanvas  = document.getElementById('camera-canvas');
  const camCapture = document.getElementById('camera-capture');
  const camCancel  = document.getElementById('camera-cancel');

  let chosen = null, objectUrl = null, cameraStream = null;

  // ---- Pre-select pet + species from ?pet= query param ----
  (function () {
    var params = new URLSearchParams(window.location.search);
    var petId = params.get('pet');
    if (petId && pet) {
      pet.value = petId;
      var t = pet.selectedOptions[0] && pet.selectedOptions[0].dataset.type;
      if (t === 'dog' || t === 'cat') species.value = t;
    }
  })();

  // ---- Helpers ----
  function el(tag, text, cls) {
    const n = document.createElement(tag);
    if (text) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  }
  function showError(msg) { errBox.textContent = msg; errBox.hidden = !msg; }

  function setFile(f) {
    if (!f) return;
    if (btn.disabled) return;
    resultBox.hidden = true;
    document.getElementById('consent').checked = false;
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(f.type) ||
        f.size > Number(fileInput.dataset.limit) * 1024 * 1024 || !f.size) {
      chosen = null;
      preview.textContent = '';
      return showError(aiLanguage.text('Choose a JPEG, PNG or WebP within the size limit.',
        'ನಿಗದಿತ ಗಾತ್ರದೊಳಗಿನ JPEG, PNG ಅಥವಾ WebP ಚಿತ್ರ ಆಯ್ಕೆಮಾಡಿ.'));
    }
    chosen = f;
    if (objectUrl) URL.revokeObjectURL(objectUrl);
    objectUrl = URL.createObjectURL(f);
    preview.textContent = '';
    const img = document.createElement('img');
    img.src = objectUrl;
    img.alt = 'Preview of the photo you chose';
    preview.appendChild(img);
    showError('');
  }

  document.addEventListener('paste', event => {
    const image = Array.from(event.clipboardData?.files || []).find(f => f.type.startsWith('image/'));
    if (image) {
      event.preventDefault();
      setFile(image);
    }
  });

  const capture = document.getElementById('screen-btn');
  capture.hidden = !navigator.mediaDevices?.getDisplayMedia;
  capture.addEventListener('click', async () => {
    if (btn.disabled || capture.disabled) return;
    let stream;
    capture.disabled = true;
    try {
      stream = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: false });
      const video = document.createElement('video');
      video.muted = true;
      video.srcObject = stream;
      await video.play();
      const canvas = document.createElement('canvas');
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      canvas.getContext('2d').drawImage(video, 0, 0);
      canvas.toBlob(blob => setFile(blob), 'image/jpeg', 0.94);
    } catch {
      showError(aiLanguage.text('Screen capture cancelled or unavailable.', 'ಪರದೆ ಸೆರೆಹಿಡಿಯಲು ಸಾಧ್ಯವಾಗಿಲ್ಲ.'));
    } finally {
      stream?.getTracks().forEach(track => track.stop());
      capture.disabled = false;
    }
  });

  async function compressed(file) {
    if (file.size < 1024 * 1024 || !window.createImageBitmap) return file;
    const bitmap = await createImageBitmap(file);
    try {
      const scale = Math.min(1, 2048 / Math.max(bitmap.width, bitmap.height));
      const canvas = document.createElement('canvas');
      canvas.width = Math.round(bitmap.width * scale);
      canvas.height = Math.round(bitmap.height * scale);
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = 'white';
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.92));
      return blob && blob.size < file.size ? blob : file;
    } finally {
      bitmap.close();
    }
  }

  // ---- File input (choose from gallery) ----
  fileInput.addEventListener('change', function () {
    setFile(fileInput.files[0]);
    camFallback.value = '';
  });

  // ---- Camera fallback input (mobile capture attribute) ----
  camFallback.addEventListener('change', function () {
    setFile(camFallback.files[0]);
    fileInput.value = '';
  });

  // ---- Pet dropdown auto-fills species ----
  pet.addEventListener('change', function () {
    const t = pet.selectedOptions[0].dataset.type;
    if (t === 'dog' || t === 'cat') species.value = t;
  });

  // ================================================================
  // Camera button — getUserMedia on desktop/modern mobile,
  // or fallback to <input capture> on older mobile.
  // ================================================================
  camBtn.addEventListener('click', async function () {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      // Browser doesn't support camera API — use file input capture
      camFallback.click();
      return;
    }
    try {
      // Prefer rear camera on mobile, any camera on desktop
      const constraints = {
        video: {
          facingMode: { ideal: 'environment' },
          width:  { ideal: 1280 },
          height: { ideal: 960 }
        }
      };
      const stream = await navigator.mediaDevices.getUserMedia(constraints);
      openCameraModal(stream);
    } catch (err) {
      if (err.name === 'NotFoundError' || err.name === 'DevicesNotFoundError') {
        // No camera found — fall back to file picker
        showError('No camera found on this device. Please choose a photo from your files instead.');
        camFallback.click();
      } else if (err.name === 'NotAllowedError' || err.name === 'PermissionDeniedError') {
        showError('Camera access was denied. Please allow camera access in your browser settings, or choose a photo from your files.');
      } else {
        // Any other error — fall back to file picker
        camFallback.click();
      }
    }
  });

  function openCameraModal(stream) {
    cameraStream = stream;
    camVideo.srcObject = stream;
    camModal.hidden = false;
    document.body.style.overflow = 'hidden';
    camCapture.focus();
  }

  function closeCameraModal() {
    if (cameraStream) {
      cameraStream.getTracks().forEach(function (t) { t.stop(); });
      cameraStream = null;
    }
    camVideo.srcObject = null;
    camModal.hidden = true;
    document.body.style.overflow = '';
    camBtn.focus();
  }

  camCancel.addEventListener('click', closeCameraModal);

  // Close on backdrop click
  camModal.addEventListener('click', function (e) {
    if (e.target === camModal) closeCameraModal();
  });

  // Close on Escape key
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && !camModal.hidden) closeCameraModal();
  });

  camCapture.addEventListener('click', function () {
    const vw = camVideo.videoWidth  || 1280;
    const vh = camVideo.videoHeight || 960;
    camCanvas.width  = vw;
    camCanvas.height = vh;
    const ctx = camCanvas.getContext('2d');
    ctx.drawImage(camVideo, 0, 0, vw, vh);
    camCanvas.toBlob(function (blob) {
      if (!blob) { showError('Could not capture photo. Please try again.'); return; }
      const file = new File([blob], 'camera_photo.jpg', { type: 'image/jpeg' });
      setFile(file);
      closeCameraModal();
    }, 'image/jpeg', 0.92);
  });

  // ================================================================
  // Render analysis result
  // ================================================================

  // Colour for each condition class
  var classColors = {
    normal_appearance: '#1f9d69',
    skin_irritation:   '#d97706',
    wound_lesion:      '#dc2626',
    eye_abnormality:   '#7c3aed',
    ear_abnormality:   '#0284c7'
  };

  function renderConfidenceBars(allScores) {
    if (!allScores || !allScores.length) return null;
    const wrap = el('div', null, 'confidence-wrap');
    const heading = el('p', 'Confidence breakdown', 'confidence-heading');
    wrap.appendChild(heading);
    allScores.forEach(function (item) {
      const pct = Math.round(item.score * 100);
      const row = el('div', null, 'conf-row');
      const lbl = el('span', item.label, 'conf-label');
      const track = el('div', null, 'conf-track');
      const fill  = el('div', null, 'conf-fill');
      fill.style.width = pct + '%';
      fill.style.background = classColors[item.key] || 'var(--teal)';
      const pctEl = el('span', pct + '%', 'conf-pct');
      track.appendChild(fill);
      row.appendChild(lbl);
      row.appendChild(track);
      row.appendChild(pctEl);
      wrap.appendChild(row);
    });
    return wrap;
  }

  function renderResult(d) {
    resultBox.textContent = '';
    resultBox.hidden = false;

    if (d.analysis) {
      resultBox.appendChild(el('p', d.analysis, 'analysis'));
      return;
    }

    // Species mismatch warning (soft — still show the result)
    if (d.species_warning) {
      const warn = el('div', null, 'notice warning-banner');
      warn.innerHTML = '<strong>Species mismatch detected.</strong> ' + d.species_warning;
      resultBox.appendChild(warn);
    }

    const statusMeta = {
      completed:        { title: 'Screening result', cls: 'status-completed' },
      uncertain:        { title: 'Uncertain result', cls: 'status-uncertain' },
      unable_to_assess: { title: 'Unable to assess this photo', cls: 'status-unable' },
      unavailable:      { title: 'Analysis unavailable', cls: 'status-unavailable' }
    };
    const meta = statusMeta[d.status] || { title: 'Result', cls: '' };

    // Status badge row
    const statusRow = el('div', null, 'result-status-row');
    statusRow.appendChild(el('h2', meta.title));
    const badge = el('span', d.status.replace(/_/g, ' '), 'result-badge ' + meta.cls);
    statusRow.appendChild(badge);
    resultBox.appendChild(statusRow);

    if (d.status === 'completed') {
      const condBox = el('div', null, 'condition-box');
      const condLabel = el('p', null, 'condition-label');
      condLabel.innerHTML = 'The photo may show: <strong>' + d.category_label + '</strong>.';
      condBox.appendChild(condLabel);
      resultBox.appendChild(condBox);
      if (d.next_step) {
        const ns = el('div', null, 'next-step-box');
        ns.appendChild(el('p', d.next_step));
        resultBox.appendChild(ns);
      }
    } else {
      resultBox.appendChild(el('p', d.message));
      if (d.status === 'uncertain' || d.status === 'unable_to_assess') {
        const note = el('p', 'This does not mean nothing is wrong. If you are worried, ask a vet.', 'muted');
        resultBox.appendChild(note);
      }
    }

    // Confidence bars (shown when model ran)
    if (d.all_scores && d.all_scores.length && d.status !== 'unable_to_assess' && d.status !== 'unavailable') {
      const bars = renderConfidenceBars(d.all_scores);
      if (bars) resultBox.appendChild(bars);
    }

    if (d.status === 'completed') {
      resultBox.appendChild(el('p', d.disclaimer || '', 'muted'));
    }

    // Action buttons
    const actions = el('div', null, 'result-actions');
    const book = el('a', 'Book a vet consultation', 'btn');
    book.href = '/consult'; book.style.marginRight = '8px';
    actions.appendChild(book);

    // "Ask AI about this" cross-link
    if (d.status === 'completed' && d.predicted_category) {
      const condName = (d.category_label || d.predicted_category).toLowerCase();
      const spVal = species.value || '';
      const question = encodeURIComponent('My ' + (spVal || 'pet') + ' may have ' + condName + '. What should I watch for and do next?');
      const petVal = pet && pet.value ? '&pet=' + pet.value : '';
      const askAi = el('a', 'Ask AI about this', 'btn alt');
      askAi.href = '/ai/assistant?prefill=' + question + petVal;
      actions.appendChild(askAi);
    }

    resultBox.appendChild(actions);
    resultBox.setAttribute('tabindex', '-1');
    resultBox.scrollIntoView({ behavior: 'smooth', block: 'start' });
    resultBox.focus();
  }

  // ================================================================
  // Form submit
  // ================================================================
  form.addEventListener('submit', async function (e) {
    e.preventDefault();
    showError('');
    if (btn.disabled) return;
    if (!aiLanguage.value && !species.value) return showError('Choose dog or cat.');
    if (!chosen)        return showError(aiLanguage.text('Choose or take a photo first.', 'ಮೊದಲು ಚಿತ್ರ ಆಯ್ಕೆಮಾಡಿ.'));
    if (!document.getElementById('consent').checked)
      return showError(aiLanguage.text('Tick the box to agree to send the photo.', 'ಚಿತ್ರ ಕಳುಹಿಸಲು ಒಪ್ಪಿಗೆ ನೀಡಿ.'));

    const fd = new FormData();
    if (aiLanguage.value) {
      fd.append('language', aiLanguage.value);
      fd.append('message', document.getElementById('image-question').value);
    }
    fd.append('species', species.value);
    if (pet.value) fd.append('pet_id', pet.value);
    form.querySelectorAll('input[name="signs"]:checked').forEach(function (c) {
      fd.append('signs', c.value);
    });

    emergency.hidden = !fd.has('signs');
    emergency.textContent = aiLanguage.text('Emergency signs selected. Contact a vet immediately.',
      'ತುರ್ತು ಲಕ್ಷಣಗಳಿವೆ. ಕೂಡಲೇ ಪಶುವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ.');
    btn.disabled = true; btn.textContent = 'Analysing…';
    resultBox.hidden = false;
    resultBox.setAttribute('aria-busy', 'true');
    resultBox.textContent = 'Analysing your photo…';

    try {
      const image = await compressed(chosen).catch(() => chosen);
      fd.append('image', image, 'photo');
      const res = await fetch('/api/ai/image-screening', {
        method: 'POST',
        headers: { 'X-CSRF-Token': csrf, 'X-Language': aiLanguage.value || 'en' },
        body: fd
      });
      const d = await res.json().catch(function () { return {}; });
      if (!res.ok) {
        resultBox.hidden = true;
        return showError(d.error || aiLanguage.server);
      }
      emergency.hidden = !d.emergency;
      if (d.emergency && !d.analysis) {
        emergency.textContent = '';
        emergency.appendChild(el('strong', 'This may be an emergency.'));
        d.emergency_message.split('\n\n').forEach(function (p) {
          emergency.appendChild(el('p', p));
        });
        emergency.scrollIntoView({ block: 'start' });
      }
      renderResult(d);
      loadHistory();
    } catch (err) {
      resultBox.hidden = true;
      showError(aiLanguage.network);
    } finally {
      btn.disabled = false;
      btn.textContent = 'Analyse photo';
      resultBox.setAttribute('aria-busy', 'false');
    }
  });

  // ================================================================
  // Screening history
  // ================================================================
  const labels = { completed: 'Result given', uncertain: 'Uncertain', unable_to_assess: 'Unable to assess' };

  async function loadHistory() {
    const box = document.getElementById('history');
    try {
      const res = await fetch('/api/ai/history');
      if (!res.ok) throw new Error();
      const items = (await res.json()).image_analyses;
      box.textContent = '';
      const clearBtn = document.getElementById('clear-history-btn');
      if (clearBtn) clearBtn.style.display = items.length ? '' : 'none';
      if (!items.length) {
        box.appendChild(el('p', 'No screenings yet. Your results will appear here.', 'muted'));
        return;
      }
      // Condition colors for history badges
      var historyColors = {
        normal_appearance: 'hist-normal',
        skin_irritation:   'hist-irritation',
        wound_lesion:      'hist-wound',
        eye_abnormality:   'hist-eye',
        ear_abnormality:   'hist-ear'
      };
      var statusBadgeClass = {
        completed:        'hist-badge-done',
        uncertain:        'hist-badge-uncertain',
        unable_to_assess: 'hist-badge-unable',
        unavailable:      'hist-badge-unable'
      };

      items.slice(0, 10).forEach(function (it) {
        const row = el('div', null, 'history-item-card');

        // Left: date + species + status badge
        const info = el('div', null, 'hist-info');
        const dateStr = it.created_at ? it.created_at.replace('T', ' ').substring(0, 16) : '';
        info.appendChild(el('span', dateStr + ' · ' + (it.species || ''), 'hist-date'));

        const statusTxt = labels[it.status] || it.status;
        const sb = el('span', statusTxt, 'hist-badge ' + (statusBadgeClass[it.status] || ''));
        info.appendChild(sb);

        if (it.predicted_category) {
          const catCls = historyColors[it.predicted_category] || '';
          const cb = el('span', it.predicted_category.replace(/_/g, ' '), 'hist-cond-badge ' + catCls);
          info.appendChild(cb);
        }

        row.appendChild(info);

        // Right: delete button
        const del = el('button', 'Delete', 'link-btn hist-del');
        del.type = 'button';
        del.setAttribute('aria-label', 'Delete screening from ' + it.created_at);
        del.addEventListener('click', async function () {
          row.style.opacity = '0.4';
          const r = await fetch('/api/ai/history/' + it.id, {
            method: 'DELETE', headers: { 'X-CSRF-Token': csrf }
          });
          if (r.ok || r.status === 404) loadHistory();
          else row.style.opacity = '1';
        });
        row.appendChild(del);
        box.appendChild(row);
      });
    } catch (e) {
      box.textContent = '';
      box.appendChild(el('p', 'Could not load your history.', 'muted'));
    }
  }

  // Clear all screenings button
  const clearBtn = document.getElementById('clear-history-btn');
  if (clearBtn) {
    clearBtn.addEventListener('click', async function () {
      if (!confirm('Delete all your screening history? This cannot be undone.')) return;
      clearBtn.disabled = true;
      clearBtn.textContent = 'Clearing…';
      try {
        const res = await fetch('/api/ai/history', {
          method: 'DELETE', headers: { 'X-CSRF-Token': csrf }
        });
        if (res.ok) {
          loadHistory();
        } else {
          alert('Could not clear history. Please try again.');
        }
      } catch (e) {
        alert('Network error. Please try again.');
      } finally {
        clearBtn.disabled = false;
        clearBtn.textContent = 'Clear all';
      }
    });
  }

  loadHistory();
})();
