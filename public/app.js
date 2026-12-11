const $ = (s) => document.querySelector(s);
const money = (c) => (c / 100).toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
function el(tag, props = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) k === 'class' ? n.className = v : n[k] = v;
  kids.flat().forEach((c) => n.append(c));
  return n;  // textContent/append evitam injeção de HTML
}
