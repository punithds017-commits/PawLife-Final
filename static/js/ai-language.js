const aiLanguage = (() => {
  const select = document.getElementById('ai-language');
  const legacy = document.getElementById('legacy-ai');
  const key = 'pawlife.responseLanguage';
  try {
    const saved = localStorage.getItem(key);
    if (['auto', 'en', 'kn', 'hi'].includes(saved)) select.value = saved;
  } catch {}
  select.addEventListener('change', () => {
    try { localStorage.setItem(key, select.value); } catch {}
  });
  legacy?.addEventListener('change', () => { select.disabled = legacy.checked; });
  return {
    get value() { return legacy?.checked ? undefined : select.value; },
    text(en, kn) { return this.value === 'kn' ? kn : en; },
    get network() {
      return this.text('Cannot reach PawLife. Check your connection.', 'PawLife ಸಂಪರ್ಕ ಸಾಧ್ಯವಾಗಿಲ್ಲ. ಇಂಟರ್ನೆಟ್ ಸಂಪರ್ಕ ಪರಿಶೀಲಿಸಿ.');
    },
    get server() {
      return this.text('Server error. Try again later.', 'ಸರ್ವರ್ ದೋಷ. ನಂತರ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.');
    }
  };
})();
