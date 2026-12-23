const imp = document.getElementById('imp'), f = document.getElementById('f');
f.onchange = async () => { imp.elements.data.value = await f.files[0].text(); imp.submit(); };
document.getElementById('print').onclick = () => print();
document.querySelectorAll('form.del').forEach(x => x.onsubmit = () => confirm('حذف المادة؟'));
if (+imp.dataset.alert) addEventListener('click', () => {
  const c = new AudioContext(), o = c.createOscillator();
  o.connect(c.destination); o.start(); o.stop(c.currentTime + .6);
}, { once: true });
setTimeout(() => { if (!location.search.includes('edit')) location.reload(); }, 3600000);
