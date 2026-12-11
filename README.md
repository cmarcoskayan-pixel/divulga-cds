# Divulga CDs - loja de repertorios (FastAPI + Cloudflare Workers + D1)

## 1) Preparar (uma vez)
Instale: Python 3.13+, Node.js (LTS) e uv.
```
uv sync
npm install -D wrangler
copy .dev.vars.example .dev.vars     (Windows)  |  cp .dev.vars.example .dev.vars   (Linux/Mac)
```
Edite o `.dev.vars` com: token de TESTE do Mercado Pago, chave do Resend e a senha do painel.

## 2) Criar o banco local e rodar
```
npx wrangler d1 execute divulga-cds --local --file=db/schema.sql
npx wrangler d1 execute divulga-cds --local --file=db/seed.sql
uv run pywrangler dev
```
Loja: http://localhost:8787  |  Painel: http://localhost:8787/admin (qualquer usuario + ADMIN_PASSWORD)

## 3) Testar o pagamento
O Mercado Pago so avisa o webhook em URL https publica. Para testar tudo:
`npx cloudflared tunnel --url http://localhost:8787`, copie a URL https gerada e coloque em SITE_URL no wrangler.toml.
Use contas/cartoes de teste do Mercado Pago (painel de desenvolvedores).

## 4) Publicar
```
npx wrangler login
npx wrangler d1 create divulga-cds          # copie o database_id para o wrangler.toml
npx wrangler d1 execute divulga-cds --remote --file=db/schema.sql
npx wrangler secret put MP_ACCESS_TOKEN     # token de PRODUCAO
npx wrangler secret put RESEND_API_KEY
npx wrangler secret put ADMIN_PASSWORD
# ajuste SITE_URL, MAIL_FROM e ADMIN_EMAIL no wrangler.toml
uv run pywrangler deploy
```
Depois, no painel do Cloudflare, aponte seu dominio para o Worker.
Em producao, o dominio do `MAIL_FROM` precisa estar verificado no Resend.

## Fluxo de venda
Cliente paga -> webhook confirma consultando a API do Mercado Pago -> pedido vira "pago" e voce recebe e-mail ->
voce compartilha a pasta do Drive com o e-mail do cliente -> clica "Liberar" no /admin -> cliente recebe o e-mail de acesso.

## Checklist antes de vender de verdade
1. Troque o `ADMIN_PASSWORD` por uma senha forte (`npx wrangler secret put ADMIN_PASSWORD`).
2. Use o token de PRODUÇÃO do Mercado Pago (não o `TEST-`) e, no painel do Mercado Pago, confira se o webhook aponta para `https://seudominio/api/webhook/mercadopago`.
3. Verifique o domínio no Resend e ajuste `MAIL_FROM`.
4. Faça uma compra de teste ponta a ponta: pagar -> e-mail de venda -> "Liberar" no /admin -> e-mail de acesso.
5. No /admin, cadastre os repertórios reais com o link da pasta do Drive e apague/desative os exemplos do `db/seed.sql`.
