window.initializeTables=()=>{
document.querySelectorAll('.manager').forEach(section=>{
 const rows=[...section.querySelectorAll('tbody tr')], [query,role,status]=section.querySelectorAll('.filters input,.filters select');
 let page=0;
 const controls=document.createElement('div');
 controls.innerHTML='<button>Previous</button><span></span><button>Next</button>';
 section.append(controls);
 const [prev,label,next]=controls.children;
 function show(){
 const visible=rows.filter(row=>(!role?.value||role.value===row.dataset.role)&&(!status?.value||status.value===row.dataset.state)&&row.textContent.toLowerCase().includes(query.value.toLowerCase()));
 rows.forEach(r=>r.hidden=true);visible.slice(page*10,page*10+10).forEach(r=>r.hidden=false);
 prev.disabled=!page;next.disabled=(page+1)*10>=visible.length;label.textContent=visible.length?'Page '+(page+1)+' of '+Math.ceil(visible.length/10):'No matches';
 }
 prev.onclick=()=>{page--;show()};next.onclick=()=>{page++;show()};
 section.querySelector('.filters').oninput=()=>{page=0;show()};
 section.querySelectorAll('th').forEach((th,i)=>{
 const b=document.createElement('button');b.textContent=th.textContent;th.replaceChildren(b);
 let sign=1;b.onclick=()=>{rows.sort((a,b)=>sign*a.cells[i].textContent.localeCompare(b.cells[i].textContent,undefined,{numeric:true}));sign*=-1;section.querySelector('tbody').append(...rows);page=0;show()};
 });
 show();
});
};
window.initializeTables();
document.querySelectorAll('[data-dialog="editProduct"]').forEach(b=>b.onclick=()=>{
 const p=JSON.parse(b.dataset.item||'{}'),form=document.querySelector('#editProduct form');
 form.reset();form.action='/manage/product/'+(p.id||0);
 for(const k of ['name','brand','category','pet','pack','info','price','mrp','stock'])form.elements[k].value=p[k]??'';
});
