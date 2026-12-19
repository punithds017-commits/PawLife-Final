document.querySelectorAll('.locate').forEach(button => {
  button.onclick = () => {
    const box = button.closest('fieldset');
    const status = box.querySelector('small');
    const fail = () => status.textContent = 'Location unavailable. Enter coordinates manually.';
    if (!navigator.geolocation) return fail();
    status.textContent = 'Finding location...';
    navigator.geolocation.getCurrentPosition(({coords}) => {
      box.querySelector('[name=lat]').value = coords.latitude;
      box.querySelector('[name=lon]').value = coords.longitude;
      status.textContent = 'Coordinates filled.';
    }, fail, {timeout:10000});
  };
});
