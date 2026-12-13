const $ = (s) => document.querySelector(s);
const money = (c) => (c / 100).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
function el(tag, props = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) k === 'class' ? n.className = v : n[k] = v;
  kids.flat().forEach((c) => n.append(c));
  return n;  // textContent/append evitam injeção de HTML
}

// Estatísticas simples para o painel (nunca atrapalha a página)
function evento(tipo, produto_id) {
  fetch('/api/evento', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ tipo, produto_id: produto_id ?? null }),
    keepalive: true,
  }).catch(() => {});
}

// Links configuráveis no painel (Instagram, WhatsApp, Sua Música) + vídeo de destaque
const configPronta = fetch('/api/config').then((r) => (r.ok ? r.json() : null)).catch(() => null);

document.addEventListener('DOMContentLoaded', () => {
  configPronta.then((cfg) => {
    if (!cfg) return;
    const redes = [
      cfg.instagram_url && ['Instagram', cfg.instagram_url],
      cfg.whatsapp && ['WhatsApp', 'https://wa.me/' + cfg.whatsapp],
      cfg.suamusica_url && ['Sua Música', cfg.suamusica_url],
    ].filter(Boolean);
    document.querySelectorAll('[data-redes]').forEach((box) => {
      box.textContent = '';
      redes.forEach(([nome, url], i) => {
        if (i && box.dataset.redes === 'inline') box.append(' · ');
        box.append(el('a', { href: url, target: '_blank', rel: 'noopener', textContent: nome }));
      });
    });

    const alvo = $('#video-destaque');
    if (alvo) montarVideo(alvo, cfg.video_url);
  });
  if (location.pathname === '/' || location.pathname === '/index.html') evento('home');
});

// Vídeo em loop estilo Instagram: toca só quando aparece na tela
function montarVideo(alvo, src) {
  const v = el('video', { src, loop: true, muted: true, playsInline: true, preload: 'metadata' });
  v.muted = true;
  const som = el('button', { class: 'som', type: 'button', textContent: '🔇' });
  som.setAttribute('aria-label', 'Ativar som');
  som.onclick = () => {
    v.muted = !v.muted;
    som.textContent = v.muted ? '🔇' : '🔊';
  };
  v.onclick = () => (v.paused ? v.play() : v.pause());
  alvo.append(v, som);

  let contou = false;
  new IntersectionObserver(([e]) => {
    if (e.isIntersecting) {
      v.play().then(() => { if (!contou) { contou = true; evento('video'); } }).catch(() => {});
    } else {
      v.pause();
    }
  }, { threshold: 0.6 }).observe(alvo);
}
