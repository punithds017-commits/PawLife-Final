(() => {
  const form = document.querySelector('#checkoutForm');
  const message = document.querySelector('#paymentMessage');
  const say = text => { if (message) message.textContent = text; };
  const format = value => new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR'}).format(value);
  if (form) {
    function update() {
      const method = form.elements.payment_method.value;
      const amount = Number(form.dataset.total) -
        (form.elements.use_points?.checked ? Number(form.dataset.discount) : 0);
      const price = format(amount);
      const tax=document.querySelector('#included');
      if(tax){
        const rate=Number(tax.dataset.rate);
        tax.textContent=format(Math.round(amount*100*rate/(10000+rate))/100);
      }
      document.querySelector('#sum').textContent = price;
      document.querySelector('#place').textContent = method === 'Cash on Delivery' ?
        'Place Cash on Delivery Order' : method === 'demo' ? 'Simulate ' + price :
        method === 'qr' ? 'Scan & Pay ' + price : 'Pay ' + price;
    }
    form.addEventListener('change',update);
    update();
  }
  document.querySelectorAll('form[data-lock]').forEach(f => {
    f.addEventListener('submit', event => {
      if (f.dataset.locked) return event.preventDefault();
      f.dataset.locked='yes';
      const button=event.submitter;
      if (button) {
        button.setAttribute('aria-disabled','true');
        button.innerHTML='<span class="wait-dot"></span> Processing...';
      }
    });
  });
  window.addEventListener('pageshow',e=>{ if(e.persisted) location.reload(); });
  const dialog=document.querySelector('#payQR');
  if (dialog) {
    document.querySelector('[data-open-qr]').onclick=()=>dialog.showModal();
    dialog.querySelector('[data-close-qr]').onclick=()=>dialog.close();
    const qr = dialog.querySelector('.qr-image');
    const notice = document.createElement('p');
    notice.setAttribute('role','status');
    qr.after(notice);
    qr.decode().catch(()=> {
      notice.textContent='QR could not load. Check your connection and reload this order.';
      qr.hidden=true;
    });
    dialog.showModal();
  }
  const watch = document.querySelector('[data-watch]');
  if (!watch) return;
  const csrf = document.querySelector('meta[name=csrf-token]').content;
  const time = document.querySelector('[data-expiry]');
  if (time) {
    const end = time.dataset.expiry.includes('T') ? Date.parse(time.dataset.expiry) : Number(time.dataset.expiry)*1000;
    function tick(){
      const s=Math.max(0,Math.ceil((end-Date.now())/1000));
      document.querySelectorAll('[data-expiry]').forEach(el=>el.textContent=Math.floor(s/60)+':'+String(s%60).padStart(2,'0'));
      if (!s && dialog) {
        dialog.querySelector('.qr-image').hidden=true;
        dialog.close();
      }
    }
    tick();setInterval(tick,1000);
  }
  let count=0;
  async function poll(){
    const ctrl = new AbortController();
    const timer = setTimeout(()=>ctrl.abort(),12000);
    try {
      if (watch.dataset.check && ++count%4===0) {
        const check=await fetch(watch.dataset.check,{method:'POST',headers:{'X-Payment-Poll':'1'},body:new URLSearchParams({csrf}),signal:ctrl.signal});
        if (!check.ok && check.status!==409) throw Error();
      }
      const response=await fetch(watch.dataset.watch,{cache:'no-store',signal:ctrl.signal});
      if (response.redirected || [403,404].includes(response.status)) {
        location.replace('/dashboard');return;
      }
      if(!response.ok) throw Error();
      const data=await response.json();
      if(data.status!==watch.dataset.state || (watch.dataset.preparing && data.ready)) {
        location.reload();return;
      }
      if(message?.dataset.offline){say('Connection restored. Waiting for confirmation.');delete message.dataset.offline;if(dialog && !dialog.querySelector('img').hidden) dialog.querySelector('[role=status]').textContent='';}
    } catch {
      say('Connection interrupted. Checking again automatically. Do not pay twice.');
      if(message) message.dataset.offline='1';
      if(dialog?.open) dialog.querySelector('[role=status]').textContent='Connection interrupted. Retrying verification. Do not pay twice.';
    } finally { clearTimeout(timer); }
    setTimeout(poll,3000);
  }
  setTimeout(poll,3000);
})();