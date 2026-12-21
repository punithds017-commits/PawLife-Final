(()=>{
const $=s=>document.querySelector(s), form=$('#checkout'), f=form.elements, next=$('#forward'), place=$('#place');
const screens=[$('#basket'),$('#addressStep'),$('#paymentStep')],steps=[...document.querySelectorAll('[data-step]')];
let step=1;
const isCOD=()=>f.payment_method.value==='Cash on Delivery';
function update(){
 const total=Number(form.dataset.subtotal),code=f.coupon.value.trim().toUpperCase(),valid=!code||code==='PAW10';
 f.coupon.setCustomValidity(valid?'':'Unknown coupon code');
 $('#promoMessage').textContent=!valid?'Check the coupon code':code?'PAW10 applied · 10% off':'Use PAW10 for 10% off';
 $('#deliveryFields').disabled=step===1||!!f.address_id.value;
 $('#deliveryFields').hidden=!!f.address_id.value;
 $('#pointsRow').hidden=!isCOD()||!Number(form.dataset.points);
 f.use_points.disabled=!isCOD();
 const savings=(code==='PAW10'?Math.floor(total/10):0)+(isCOD()&&f.use_points.checked?Number(form.dataset.points):0);
 $('#discount').textContent='− ₹'+savings;
 document.querySelectorAll('[data-total]').forEach(el=>el.textContent='₹'+(total-savings));
 place.textContent=isCOD()?'Place Order':'Continue to Pay';
}
function show(n){
 step=n;
 screens.forEach((s,i)=>s.hidden=i+1!==n);
 steps.forEach((b,i)=>{b.disabled=i+1>step;b.classList.toggle('reached',i+1<=step);b.setAttribute('aria-current',i+1===step?'step':'false')});
 if(next){next.hidden=step===3;next.textContent=step===1?'Proceed to Checkout →':'Continue to Payment →'}
 update();
}
function advance(){
 if(!form.reportValidity())return;
 show(step+1);
 window.scrollTo(0,0);
}
if(next)next.onclick=advance;
steps.forEach((b,i)=>b.onclick=()=>show(i+1));
document.addEventListener('input',update);
form.onsubmit=e=>{if(step<3){e.preventDefault();advance()}else place.disabled=true};
window.addEventListener('pageshow',()=>{place.disabled=false;update()});
show(1);
$('#locateAddress').onclick=()=>{
 const msg=$('#locationMessage');
 if(!navigator.geolocation){msg.textContent='Location unavailable. Enter your address manually.';return}
 msg.textContent='Finding your location…';
 navigator.geolocation.getCurrentPosition(async ({coords})=>{
 try{
 const r=await fetch('https://nominatim.openstreetmap.org/reverse?format=jsonv2&lat='+coords.latitude+'&lon='+coords.longitude);
 if(!r.ok)throw Error();
 const {address:a}=await r.json();
 for(const [key,v] of Object.entries({house:a.house_number,street:a.road||a.suburb,city:a.city||a.town||a.village,state:a.state,pin:a.postcode}))if(v)f[key].value=v;
 msg.textContent='Check the address before continuing.';
 }catch{msg.textContent='Address lookup failed. Enter the address manually.'}
 },()=>msg.textContent='Location unavailable. Enter the address manually.',{timeout:12000});
};
})();
