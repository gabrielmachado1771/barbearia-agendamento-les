import sqlite3
from datetime import datetime

from modelos import Barbeiro, Servico, Agendamento, Folga

ESQUEMA = """
CREATE TABLE IF NOT EXISTS usuarios (
  id INTEGER PRIMARY KEY, nome TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
  telefone TEXT, senha_hash TEXT NOT NULL, perfil TEXT NOT NULL DEFAULT 'cliente',
  aceite_lgpd_em TEXT);
CREATE TABLE IF NOT EXISTS barbeiros (
  id INTEGER PRIMARY KEY, nome TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
  telefone TEXT, ativo INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS servicos (
  id INTEGER PRIMARY KEY, nome TEXT UNIQUE NOT NULL, preco REAL NOT NULL CHECK (preco >= 0),
  duracao_min INTEGER NOT NULL CHECK (duracao_min > 0), ativo INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS agendamentos (
  id INTEGER PRIMARY KEY, cliente_id INTEGER NOT NULL REFERENCES usuarios(id),
  barbeiro_id INTEGER NOT NULL REFERENCES barbeiros(id), servico_id INTEGER NOT NULL REFERENCES servicos(id),
  inicio TEXT NOT NULL, fim TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'confirmado',
  alterado_em TEXT, alterado_por INTEGER, valor REAL, lembrete_enviado_em TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS ux_agenda_ativa ON agendamentos(barbeiro_id, inicio) WHERE status = 'confirmado';
CREATE TABLE IF NOT EXISTS folgas (
  id INTEGER PRIMARY KEY, barbeiro_id INTEGER NOT NULL REFERENCES barbeiros(id),
  inicio TEXT NOT NULL, fim TEXT NOT NULL, motivo TEXT);
"""

# colunas novas da sprint 3, para bancos criados nas sprints anteriores
MIGRACOES = {"valor": "REAL", "lembrete_enviado_em": "TEXT"}


def conectar(caminho):
    con = sqlite3.connect(caminho, isolation_level=None, detect_types=0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(ESQUEMA)
    existentes = {r["name"] for r in con.execute("PRAGMA table_info(agendamentos)")}
    for col, tipo in MIGRACOES.items():
        if col not in existentes:
            con.execute(f"ALTER TABLE agendamentos ADD COLUMN {col} {tipo}")
    return con


def _dt(s):
    return datetime.fromisoformat(s) if s else None


class Repositorio:
    """acesso a dados - so SQL aqui"""

    def __init__(self, con):
        self.con = con

    # usuarios
    def criar_usuario(self, nome, email, telefone, senha_hash, perfil="cliente", aceite=None):
        cur = self.con.execute(
            "INSERT INTO usuarios (nome,email,telefone,senha_hash,perfil,aceite_lgpd_em) VALUES (?,?,?,?,?,?)",
            (nome, email, telefone, senha_hash, perfil, aceite.isoformat() if aceite else None))
        return cur.lastrowid

    def usuario_por_email(self, email):
        return self.con.execute("SELECT * FROM usuarios WHERE email=?", (email,)).fetchone()

    def usuario(self, uid):
        return self.con.execute("SELECT * FROM usuarios WHERE id=?", (uid,)).fetchone()

    # barbeiros
    def salvar_barbeiro(self, b: Barbeiro):
        if b.id is None:
            b.id = self.con.execute("INSERT INTO barbeiros (nome,email,telefone,ativo) VALUES (?,?,?,?)",
                                    (b.nome, b.email, b.telefone, int(b.ativo))).lastrowid
        else:
            self.con.execute("UPDATE barbeiros SET nome=?,email=?,telefone=?,ativo=? WHERE id=?",
                             (b.nome, b.email, b.telefone, int(b.ativo), b.id))
        return b

    def barbeiros(self, so_ativos=True):
        sql = "SELECT * FROM barbeiros" + (" WHERE ativo=1" if so_ativos else "") + " ORDER BY nome"
        return [Barbeiro(r["id"], r["nome"], r["email"], r["telefone"], bool(r["ativo"]))
                for r in self.con.execute(sql)]

    def barbeiro(self, bid):
        r = self.con.execute("SELECT * FROM barbeiros WHERE id=?", (bid,)).fetchone()
        return Barbeiro(r["id"], r["nome"], r["email"], r["telefone"], bool(r["ativo"])) if r else None

    # servicos
    def salvar_servico(self, s: Servico):
        if s.id is None:
            s.id = self.con.execute("INSERT INTO servicos (nome,preco,duracao_min,ativo) VALUES (?,?,?,?)",
                                    (s.nome, s.preco, s.duracao_min, int(s.ativo))).lastrowid
        else:
            self.con.execute("UPDATE servicos SET nome=?,preco=?,duracao_min=?,ativo=? WHERE id=?",
                             (s.nome, s.preco, s.duracao_min, int(s.ativo), s.id))
        return s

    def servicos(self, so_ativos=True):
        sql = "SELECT * FROM servicos" + (" WHERE ativo=1" if so_ativos else "") + " ORDER BY nome"
        return [Servico(r["id"], r["nome"], r["preco"], r["duracao_min"], bool(r["ativo"]))
                for r in self.con.execute(sql)]

    def servico(self, sid):
        r = self.con.execute("SELECT * FROM servicos WHERE id=?", (sid,)).fetchone()
        return Servico(r["id"], r["nome"], r["preco"], r["duracao_min"], bool(r["ativo"])) if r else None

    # agendamentos
    def _ag(self, r):
        return Agendamento(r["id"], r["cliente_id"], r["barbeiro_id"], r["servico_id"], _dt(r["inicio"]),
                           _dt(r["fim"]), r["status"], _dt(r["alterado_em"]), r["alterado_por"],
                           r["valor"], _dt(r["lembrete_enviado_em"]))

    def agendamentos_do_barbeiro(self, bid, dia):
        rows = self.con.execute(
            "SELECT * FROM agendamentos WHERE barbeiro_id=? AND substr(inicio,1,10)=? ORDER BY inicio",
            (bid, dia.isoformat()))
        return [self._ag(r) for r in rows]

    def agendamentos_do_cliente(self, cid):
        return [self._ag(r) for r in self.con.execute(
            "SELECT * FROM agendamentos WHERE cliente_id=? ORDER BY inicio DESC", (cid,))]

    def agendamento(self, aid):
        r = self.con.execute("SELECT * FROM agendamentos WHERE id=?", (aid,)).fetchone()
        return self._ag(r) if r else None

    def inserir_agendamento(self, a: Agendamento):
        a.id = self.con.execute(
            "INSERT INTO agendamentos (cliente_id,barbeiro_id,servico_id,inicio,fim,status,valor) VALUES (?,?,?,?,?,?,?)",
            (a.cliente_id, a.barbeiro_id, a.servico_id, a.inicio.isoformat(), a.fim.isoformat(), a.status,
             a.valor)).lastrowid
        return a

    def mudar_status(self, aid, status, por):
        self.con.execute("UPDATE agendamentos SET status=?, alterado_em=?, alterado_por=? WHERE id=?",
                         (status, datetime.now().isoformat(timespec="seconds"), por, aid))

    # lembretes (sprint 3)
    def agendamentos_sem_lembrete(self, de: datetime, ate: datetime):
        rows = self.con.execute(
            "SELECT * FROM agendamentos WHERE status='confirmado' AND lembrete_enviado_em IS NULL "
            "AND inicio > ? AND inicio <= ? ORDER BY inicio", (de.isoformat(), ate.isoformat()))
        return [self._ag(r) for r in rows]

    def marcar_lembrete(self, aid, quando: datetime):
        self.con.execute("UPDATE agendamentos SET lembrete_enviado_em=? WHERE id=?",
                         (quando.isoformat(timespec="seconds"), aid))

    # relatorio (sprint 3)
    def agendamentos_no_periodo(self, de, ate):
        rows = self.con.execute(
            "SELECT * FROM agendamentos WHERE substr(inicio,1,10) BETWEEN ? AND ? ORDER BY inicio",
            (de.isoformat(), ate.isoformat()))
        return [self._ag(r) for r in rows]

    # folgas
    def inserir_folga(self, f: Folga):
        f.id = self.con.execute("INSERT INTO folgas (barbeiro_id,inicio,fim,motivo) VALUES (?,?,?,?)",
                                (f.barbeiro_id, f.inicio.isoformat(), f.fim.isoformat(), f.motivo)).lastrowid
        return f

    def folgas_do_barbeiro(self, bid, dia):
        rows = self.con.execute(
            "SELECT * FROM folgas WHERE barbeiro_id=? AND substr(inicio,1,10)<=? AND substr(fim,1,10)>=?",
            (bid, dia.isoformat(), dia.isoformat()))
        return [Folga(r["id"], r["barbeiro_id"], _dt(r["inicio"]), _dt(r["fim"]), r["motivo"]) for r in rows]

    # transacao
    def begin(self):
        self.con.execute("BEGIN IMMEDIATE")

    def commit(self):
        self.con.execute("COMMIT")

    def rollback(self):
        self.con.execute("ROLLBACK")
