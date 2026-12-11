const $ = (s) => document.querySelector(s);
const money = (c) => (c / 100).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
function el(tag, props = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) k === 'class' ? n.className = v : n[k] = v;
  kids.flat().forEach((c) => n.append(c));
  return n;  // textContent/append evitam injeção de HTML
}

// Abertura: primeiros 10s do video, uma vez por sessao, so na pagina inicial
(function () {
  if (location.pathname !== '/' && location.pathname !== '/index.html') return;
  if (sessionStorage.getItem('abertura-vista')) return;
  const iniciar = () => {
    const box = el('div', { id: 'abertura' });
    const v = el('video', { src: '/abertura.mp4', autoplay: true, muted: true, playsInline: true });
    v.muted = true;
    const fechar = () => {
      sessionStorage.setItem('abertura-vista', '1');
      box.classList.add('fim');
      setTimeout(() => box.remove(), 600);
    };
    const som = el('button', { class: 'som', textContent: '🔇 Ativar som' });
    som.onclick = () => { v.muted = !v.muted; som.textContent = v.muted ? '🔇 Ativar som' : '🔊 Desativar som'; };
    const pular = el('button', { class: 'pular', textContent: 'Pular ›' });
    pular.onclick = fechar;
    v.addEventListener('ended', fechar);
    v.addEventListener('error', fechar);
    v.addEventListener('timeupdate', () => { if (v.currentTime >= 10) fechar(); });
    box.append(v, som, pular);
    document.body.append(box);
    v.play().catch(() => {});
  };
  document.body ? iniciar() : document.addEventListener('DOMContentLoaded', iniciar);
})();
