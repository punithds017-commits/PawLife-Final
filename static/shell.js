(()=>{
const body=document.body,menu=document.querySelector('#menuBtn'),close=()=>body.classList.remove('open');
menu.onclick=()=>body.classList.toggle(innerWidth<=900?'open':'compact');
document.querySelector('#sidebarClose').onclick=document.querySelector('#shade').onclick=close;
document.querySelectorAll('#sidebar a').forEach(a=>a.onclick=close);
document.addEventListener('keydown',e=>{if(e.key==='Escape')close()});
document.querySelectorAll('[data-theme],#themeToggle').forEach(b=>b.onclick=()=>localStorage.setItem('pawlife-theme',body.classList.toggle('dark-mode')?'dark':'light'));
document.querySelectorAll('.toast').forEach(t=>setTimeout(()=>t.remove(),6000));
document.addEventListener('click',e=>{
 const trigger=e.target.closest('[data-dialog]');
 if(trigger) document.getElementById(trigger.dataset.dialog).showModal();
 if(e.target.closest('[data-close]'))e.target.closest('dialog').close();
});
document.addEventListener('submit',e=>{
 if(e.submitter?.dataset.confirm&&!confirm(e.submitter.dataset.confirm))e.preventDefault();
});
document.addEventListener('change',e=>{
 const file=e.target.files?.[0];
 if(!file||!file.type.startsWith('image/'))return;
 const preview=document.createElement('img');
 preview.width=100;preview.alt='Upload preview';preview.src=URL.createObjectURL(file);
 e.target.parentNode.querySelector('img')?.remove();e.target.after(preview);
});
})();
