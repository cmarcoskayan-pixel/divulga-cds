CREATE TABLE IF NOT EXISTS produtos (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  titulo TEXT NOT NULL,
  descricao TEXT NOT NULL DEFAULT '',
  preco_centavos INTEGER NOT NULL CHECK (preco_centavos > 0),
  drive_url TEXT NOT NULL DEFAULT '',
  previa_url TEXT NOT NULL DEFAULT '',
  ativo INTEGER NOT NULL DEFAULT 1,
  criado_em TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS clientes (
  email TEXT PRIMARY KEY,
  criado_em TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS pedidos (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT NOT NULL REFERENCES clientes(email),
  produto_id INTEGER NOT NULL REFERENCES produtos(id),
  valor_centavos INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'pendente' CHECK (status IN ('pendente','pago','liberado')),
  criado_em TEXT NOT NULL DEFAULT (datetime('now')),
  pago_em TEXT,
  liberado_em TEXT
);
CREATE TABLE IF NOT EXISTS pagamentos (
  mp_id TEXT PRIMARY KEY,           -- ID unico: impede registrar o mesmo pagamento duas vezes
  pedido_id INTEGER NOT NULL REFERENCES pedidos(id),
  valor_centavos INTEGER NOT NULL,
  criado_em TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS config (
  chave TEXT PRIMARY KEY,
  valor TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS eventos (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tipo TEXT NOT NULL,               -- home | video | produto | compra
  produto_id INTEGER,
  criado_em TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_eventos_tipo_data ON eventos(tipo, criado_em);
