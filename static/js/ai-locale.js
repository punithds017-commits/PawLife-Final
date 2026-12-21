// Only assistant controls are localized. Never substitute translated strings for clinical output.
function assistantLocale(language, owner) {
  const key = 'pawlife.ai.language.' + owner;
  try {
    const stored = localStorage.getItem(key);
    if (['auto','kn','en'].includes(stored)) language.value = stored;
  } catch { /* Private browsing may disable storage. */ }
  const controls = {
    '.ai-workspace h1':'PawLife AI ಸಹಾಯಕ',
    '.ai-workspace .page-header p':'ಆಹಾರ, ಲಸಿಕೆ, ಲಕ್ಷಣಗಳು, ಆರೈಕೆ ಅಥವಾ ನಡವಳಿಕೆಯ ಬಗ್ಗೆ ಕೇಳಿ.',
    '.ai-workspace a[href="/care?category=General"]':'ಪಶುವೈದ್ಯರ ಭೇಟಿ ನಿಗದಿಪಡಿಸಿ',
    '.ai-workspace a[href="/care?category=Emergency"]':'ತುರ್ತು ಸಹಾಯ',
    '#language-label':'ಭಾಷೆಯನ್ನು ಆಯ್ಕೆಮಾಡಿ',
    '.ai-history summary':'ಸಂಭಾಷಣೆಯ ಇತಿಹಾಸ',
    '#conversation-label':'ಸಂಭಾಷಣೆ',
    '#clear':'ಹೊಸ ಸಂಭಾಷಣೆ',
    '#delete-chat':'ಸಂಭಾಷಣೆಯನ್ನು ಅಳಿಸಿ',
    '#pet-label':'ಸಾಕುಪ್ರಾಣಿ (ಐಚ್ಛಿಕ)',
    '#pet option:first-child':'ಸಾಕುಪ್ರಾಣಿಯನ್ನು ಆಯ್ಕೆ ಮಾಡಿಲ್ಲ',
    '[data-picker="photo-file"]':'ಚಿತ್ರ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ',
    '[data-picker="camera-file"]':'ಕ್ಯಾಮೆರಾ',
    '[data-picker="screen-file"]':'ಪರದೆಯ ವಿಶ್ಲೇಷಣೆ',
    '#capture-screen':'ಪರದೆ ಅಥವಾ ಟ್ಯಾಬ್ ಸೆರೆಹಿಡಿಯಿರಿ',
    '#remove-image':'ತೆಗೆದುಹಾಕಿ',
    'label[for="msg"]':'ಪ್ರಶ್ನೆಯನ್ನು ಕೇಳಿ',
    '#send':'ಕಳುಹಿಸಿ', '#stop':'ನಿಲ್ಲಿಸಿ',
    '.ai-main details summary':'ವಿಷಯಗಳು ಮತ್ತು ಲಕ್ಷಣಗಳ ಬಗ್ಗೆ ಪ್ರಶ್ನೆಗಳು'
  };
  const elements = Object.entries(controls).map(([selector,kn])=>{
    const el=document.querySelector(selector);
    return [el,el.textContent,kn];
  });
  const messages={
    'New conversation':'ಹೊಸ ಸಂಭಾಷಣೆ','Copy response':'ಉತ್ತರವನ್ನು ನಕಲಿಸಿ',
    'Regenerate':'ಮತ್ತೊಮ್ಮೆ ಉತ್ತರಿಸಿ','Copied.':'ನಕಲಿಸಲಾಗಿದೆ.',
    'Preparing answer...':'ಉತ್ತರ ಸಿದ್ಧವಾಗುತ್ತಿದೆ…',
    'Reading and checking the response...':'ಉತ್ತರವನ್ನು ಪರಿಶೀಲಿಸಲಾಗುತ್ತಿದೆ…',
    'Generation stopped.':'ಉತ್ತರ ರಚನೆಯನ್ನು ನಿಲ್ಲಿಸಲಾಗಿದೆ.',
    'Delete this conversation and all its messages?':'ಈ ಸಂಭಾಷಣೆ ಮತ್ತು ಅದರ ಎಲ್ಲ ಸಂದೇಶಗಳನ್ನು ಅಳಿಸಬೇಕೇ?',
    'Review your image. Nothing is uploaded until you press Send.':'ಚಿತ್ರವನ್ನು ಪರಿಶೀಲಿಸಿ. ಕಳುಹಿಸುವವರೆಗೆ ಚಿತ್ರ ಅಪ್‌ಲೋಡ್ ಆಗುವುದಿಲ್ಲ.',
    'Attachment removed.':'ಚಿತ್ರವನ್ನು ತೆಗೆದುಹಾಕಲಾಗಿದೆ.',
    'Screenshot or report':'ಪರದೆಯ ಚಿತ್ರ ಅಥವಾ ವರದಿ','Photo':'ಚಿತ್ರವನ್ನು ವಿಶ್ಲೇಷಿಸಿ',
    'Explain this screenshot or report.':'ಈ ಪರದೆಯ ಚಿತ್ರ ಅಥವಾ ವರದಿಯನ್ನು ವಿವರಿಸಿ.',
    'What is visible in this photo?':'ಈ ಚಿತ್ರವನ್ನು ವಿಶ್ಲೇಷಿಸಿ.',
    'Gemini needs a server key before it can analyze uploads.':'ಚಿತ್ರ ವಿಶ್ಲೇಷಣೆಗೆ Gemini API ಕೀ ಅಗತ್ಯವಿದೆ.'
  };
  const t = text => language.value==='kn' ? messages[text] || text : text;
  const msg=document.getElementById('msg'), hint=msg.placeholder;
  const severity={low:'ಕಡಿಮೆ',moderate:'ಮಧ್ಯಮ',high:'ಹೆಚ್ಚು',emergency:'ತುರ್ತು ಪರಿಸ್ಥಿತಿ',soon:'ಶೀಘ್ರದಲ್ಲೇ'};
  function apply(save=false){
    if(save) try { localStorage.setItem(key,language.value); } catch {}
    const kn=language.value==='kn';
    document.querySelector('.ai-workspace').lang=kn?'kn':'en';
    for(const [el,en,label] of elements) el.textContent=kn?label:en;
    document.getElementById('privacy-en').hidden=kn;
    document.getElementById('privacy-kn').hidden=!kn;
    msg.placeholder=kn?'ಪ್ರಶ್ನೆಯನ್ನು ಕೇಳಿ':hint;
    document.querySelector('#threads option').textContent=t('New conversation');
    document.querySelectorAll('[data-control]').forEach(el=>el.textContent=t(el.dataset.control));
  }
  apply();
  return {t,apply,severity};
}
