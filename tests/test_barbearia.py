import os
import sys
import re
import sqlite3
from datetime import datetime, date, timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from app import criar_app  # noqa: E402
from db import conectar, Repositorio  # noqa: E402
from regras import AgendaService, CatalogoService, LembreteService, RelatorioService, ErroRegra  # noqa: E402

AGORA = datetime(2026, 11, 10, 8, 0)  # terca 8h
AMANHA = date(2026, 11, 11)
NOITE = datetime(2026, 11, 10, 18, 0)  # hora em que o envio de lembretes roda nos testes


@pytest.fixture
def repo(tmp_path):
    return Repositorio(conectar(str(tmp_path / "t.db")))


@pytest.fixture
def base(repo):
    cat = CatalogoService(repo)
    b = cat.salvar_barbeiro("Joao", "joao@b.com")
    s = cat.salvar_servico("Corte", 40, 30)
    cid = repo.criar_usuario("Ana", "ana@x.com", "", "h")
    outro = repo.criar_usuario("Bia", "bia@x.com", "", "h")
    return repo, AgendaService(repo, lambda: AGORA), cat, b, s, cid, outro


def dt(h, m=0, d=AMANHA):
    return datetime.combine(d, datetime.min.time()).replace(hour=h, minute=m)


# ---------------- sprint 1 ----------------
def test_horarios_do_expediente(base):
    _, ag, _, b, s, *_ = base
    h = ag.gerar_horarios(b.id, s.id, AMANHA)
    assert h[0] == dt(9) and h[-1] == dt(17, 30) and len(h) == 18


def test_nao_agenda_dia_passado(base):
    _, ag, _, b, s, *_ = base
    with pytest.raises(ErroRegra):
        ag.gerar_horarios(b.id, s.id, AGORA.date() - timedelta(days=1))


def test_conflito_mesmo_barbeiro(base):
    _, ag, cat, b, s, cid, outro = base
    longo = cat.salvar_servico("Corte e barba", 70, 60)
    ag.agendar(cid, b.id, longo.id, dt(10))
    assert dt(10, 30) not in ag.gerar_horarios(b.id, s.id, AMANHA)
    with pytest.raises(ErroRegra):
        ag.agendar(outro, b.id, s.id, dt(10, 30))


def test_preco_negativo_rejeitado(base):
    _, _, cat, *_ = base
    with pytest.raises(ErroRegra):
        cat.salvar_servico("Barba", -5, 20)


# ---------------- sprint 2 ----------------
def test_cancelar_libera_horario(base):
    _, ag, _, b, s, cid, _ = base
    a = ag.agendar(cid, b.id, s.id, dt(14))
    assert dt(14) not in ag.gerar_horarios(b.id, s.id, AMANHA)
    assert ag.cancelar(a.id, cid).status == "cancelado"
    assert dt(14) in ag.gerar_horarios(b.id, s.id, AMANHA)


def test_cancelar_com_menos_de_2h_bloqueado(repo):
    cat = CatalogoService(repo)
    b, s = cat.salvar_barbeiro("Joao", "j@b.com"), cat.salvar_servico("Corte", 40, 30)
    cid = repo.criar_usuario("Ana", "ana@x.com", "", "h")
    hoje_cedo = AgendaService(repo, lambda: datetime(2026, 11, 11, 8, 0))
    a = hoje_cedo.agendar(cid, b.id, s.id, dt(10))
    perto = AgendaService(repo, lambda: datetime(2026, 11, 11, 9, 0))
    with pytest.raises(ErroRegra):
        perto.cancelar(a.id, cid)


def test_cliente_nao_cancela_agendamento_de_outro(base):
    _, ag, _, b, s, cid, outro = base
    a = ag.agendar(cid, b.id, s.id, dt(11))
    with pytest.raises(ErroRegra):
        ag.cancelar(a.id, outro)


def test_reagendar_troca_horario(base):
    repo, ag, _, b, s, cid, _ = base
    a = ag.agendar(cid, b.id, s.id, dt(9))
    novo = ag.reagendar(a.id, cid, dt(15))
    assert repo.agendamento(a.id).status == "cancelado"
    assert novo.inicio == dt(15) and novo.status == "confirmado"


def test_reagendar_para_horario_ocupado_mantem_antigo(base):
    repo, ag, _, b, s, cid, outro = base
    a = ag.agendar(cid, b.id, s.id, dt(9))
    ag.agendar(outro, b.id, s.id, dt(15))
    with pytest.raises(ErroRegra):
        ag.reagendar(a.id, cid, dt(15))
    assert repo.agendamento(a.id).status == "confirmado"


def test_folga_remove_horarios(base):
    _, ag, _, b, s, *_ = base
    ag.registrar_folga(b.id, dt(12), dt(14), "almoço")
    h = ag.gerar_horarios(b.id, s.id, AMANHA)
    assert dt(12) not in h and dt(13, 30) not in h and dt(14) in h and dt(11, 30) in h


def test_folga_sobre_agendamento_bloqueada(base):
    _, ag, _, b, s, cid, _ = base
    ag.agendar(cid, b.id, s.id, dt(12))
    with pytest.raises(ErroRegra):
        ag.registrar_folga(b.id, dt(11), dt(13))


def test_barbeiro_inativo_some_da_lista(base):
    repo, ag, cat, b, s, *_ = base
    cat.salvar_barbeiro("Joao", "joao@b.com", id=b.id, ativo=False)
    assert repo.barbeiros() == []
    with pytest.raises(ErroRegra):
        ag.gerar_horarios(b.id, s.id, AMANHA)


def test_editar_servico_muda_duracao(base):
    repo, ag, cat, b, s, *_ = base
    cat.salvar_servico("Corte", 45, 60, id=s.id)
    assert repo.servico(s.id).duracao_min == 60
    assert ag.gerar_horarios(b.id, s.id, AMANHA)[-1] == dt(17)


def test_status_concluido_registra_quem_alterou(repo):
    cat = CatalogoService(repo)
    b, s = cat.salvar_barbeiro("Joao", "j@b.com"), cat.salvar_servico("Corte", 40, 30)
    cid = repo.criar_usuario("Ana", "ana@x.com", "", "h")
    adm = repo.criar_usuario("Adm", "adm@x.com", "", "h", "admin")
    a = AgendaService(repo, lambda: AGORA).agendar(cid, b.id, s.id, dt(10))
    with pytest.raises(ErroRegra):  # ainda nao comecou
        AgendaService(repo, lambda: AGORA).atualizar_status(a.id, "concluido", adm)
    depois = AgendaService(repo, lambda: dt(10, 40))
    r = depois.atualizar_status(a.id, "nao_compareceu", adm)
    assert r.status == "nao_compareceu" and r.alterado_por == adm and r.alterado_em


# ---------------- sprint 3: lembretes (RF15) ----------------
class EnviadorFalso:
    def __init__(self, falhar_para=()):
        self.caixa, self.falhar_para = [], set(falhar_para)

    def enviar(self, para, assunto, corpo):
        if para in self.falhar_para:
            raise ConnectionError("servidor de e-mail fora do ar")
        self.caixa.append((para, assunto, corpo))


def test_lembrete_so_para_proximas_24h(base):
    repo, ag, _, b, s, cid, outro = base
    ag.agendar(cid, b.id, s.id, dt(9))                              # amanha 9h: dentro das 24h
    ag.agendar(outro, b.id, s.id, dt(9, d=AMANHA + timedelta(1)))   # depois de amanha: fora
    env = EnviadorFalso()
    enviados, falhas = LembreteService(repo, env, lambda: NOITE).enviar_pendentes()
    assert len(enviados) == 1 and not falhas
    para, assunto, corpo = env.caixa[0]
    assert para == "ana@x.com" and "Corte" in assunto and "Joao" in corpo and "11/11/2026 às 09:00" in corpo


def test_lembrete_nao_repete(base):
    repo, ag, _, b, s, cid, _ = base
    a = ag.agendar(cid, b.id, s.id, dt(9))
    env = EnviadorFalso()
    serv = LembreteService(repo, env, lambda: NOITE)
    serv.enviar_pendentes()
    serv.enviar_pendentes()
    assert len(env.caixa) == 1 and repo.agendamento(a.id).lembrete_enviado_em == NOITE


def test_lembrete_ignora_cancelado(base):
    repo, ag, _, b, s, cid, _ = base
    a = ag.agendar(cid, b.id, s.id, dt(14))
    ag.cancelar(a.id, cid)
    env = EnviadorFalso()
    LembreteService(repo, env, lambda: NOITE).enviar_pendentes()
    assert env.caixa == []


def test_lembrete_com_falha_tenta_de_novo(base):
    repo, ag, _, b, s, cid, outro = base
    a = ag.agendar(cid, b.id, s.id, dt(9))
    ag.agendar(outro, b.id, s.id, dt(10))
    env = EnviadorFalso(falhar_para={"ana@x.com"})
    enviados, falhas = LembreteService(repo, env, lambda: NOITE).enviar_pendentes()
    assert len(enviados) == 1 and len(falhas) == 1  # a falha da Ana nao impediu a Bia
    assert repo.agendamento(a.id).lembrete_enviado_em is None
    env.falhar_para.clear()
    enviados, _ = LembreteService(repo, env, lambda: NOITE).enviar_pendentes()
    assert [l.para for l in enviados] == ["ana@x.com"]


def test_reagendar_gera_novo_lembrete(base):
    repo, ag, _, b, s, cid, _ = base
    a = ag.agendar(cid, b.id, s.id, dt(9))
    env = EnviadorFalso()
    LembreteService(repo, env, lambda: NOITE).enviar_pendentes()
    ag.reagendar(a.id, cid, dt(16))
    LembreteService(repo, env, lambda: NOITE).enviar_pendentes()
    assert len(env.caixa) == 2 and "16:00" in env.caixa[1][2]


# ---------------- sprint 3: relatorio (RF16) ----------------
def _atendimentos(repo, ag, cat, b, s, cid, outro):
    b2 = cat.salvar_barbeiro("Carlos", "carlos@b.com")
    barba = cat.salvar_servico("Barba", 30, 30)
    a1 = ag.agendar(cid, b.id, s.id, dt(9))
    a2 = ag.agendar(outro, b.id, barba.id, dt(10))
    a3 = ag.agendar(cid, b2.id, s.id, dt(11))
    a4 = ag.agendar(outro, b2.id, s.id, dt(15))
    ag.cancelar(a4.id, outro)
    depois = AgendaService(repo, lambda: dt(17))
    depois.atualizar_status(a1.id, "concluido", 1)
    depois.atualizar_status(a2.id, "concluido", 1)
    depois.atualizar_status(a3.id, "nao_compareceu", 1)
    return b2


def test_relatorio_soma_so_concluidos(base):
    repo, ag, cat, b, s, cid, outro = base
    _atendimentos(repo, ag, cat, b, s, cid, outro)
    r = RelatorioService(repo).gerar(AMANHA, AMANHA)
    assert (r.concluidos, r.cancelados, r.nao_compareceu) == (2, 1, 1)
    assert r.faturamento == 70 and r.ticket_medio == 35
    assert [(l.nome, l.faturamento) for l in r.por_servico] == [("Corte", 40), ("Barba", 30)]
    assert [l.nome for l in r.por_barbeiro] == ["Joao"]


def test_relatorio_usa_preco_da_epoca(base):
    repo, ag, cat, b, s, cid, outro = base
    _atendimentos(repo, ag, cat, b, s, cid, outro)
    cat.salvar_servico("Corte", 60, 30, id=s.id)  # aumento de preco depois do atendimento
    assert RelatorioService(repo).gerar(AMANHA, AMANHA).faturamento == 70


def test_relatorio_filtra_barbeiro_e_periodo(base):
    repo, ag, cat, b, s, cid, outro = base
    b2 = _atendimentos(repo, ag, cat, b, s, cid, outro)
    r = RelatorioService(repo).gerar(AMANHA, AMANHA, b2.id)
    assert (r.concluidos, r.nao_compareceu, r.cancelados) == (0, 1, 1)
    assert RelatorioService(repo).gerar(AGORA.date(), AGORA.date()).concluidos == 0
    with pytest.raises(ErroRegra):
        RelatorioService(repo).gerar(AMANHA, AGORA.date())


def test_banco_da_sprint2_ganha_colunas_novas(tmp_path):
    caminho = str(tmp_path / "antigo.db")
    con = sqlite3.connect(caminho)
    con.execute("CREATE TABLE agendamentos (id INTEGER PRIMARY KEY, cliente_id INTEGER, barbeiro_id INTEGER, "
                "servico_id INTEGER, inicio TEXT, fim TEXT, status TEXT, alterado_em TEXT, alterado_por INTEGER)")
    con.commit()
    con.close()
    cols = {r["name"] for r in conectar(caminho).execute("PRAGMA table_info(agendamentos)")}
    assert {"valor", "lembrete_enviado_em"} <= cols


# ---------------- rotas ----------------
@pytest.fixture
def cliente_http(tmp_path):
    app = criar_app(str(tmp_path / "w.db"), relogio=lambda: AGORA, enviador=EnviadorFalso())
    app.config["TESTING"] = True
    return app.test_client()


def _csrf(c, url):
    return re.search(r'name="csrf" value="(\w+)"', c.get(url).get_data(as_text=True)).group(1)


def test_cliente_nao_acessa_admin_e_post_sem_csrf(cliente_http):
    c = cliente_http
    tok = _csrf(c, "/cadastro")
    c.post("/cadastro", data=dict(csrf=tok, nome="Ana", email="ana@x.com", senha="123456", aceite="1"))
    c.post("/login", data=dict(csrf=tok, email="ana@x.com", senha="123456"))
    assert c.get("/admin/agenda").status_code == 403
    assert c.get("/admin/relatorio").status_code == 403
    assert c.post("/agendamentos/1/cancelar", data={}).status_code == 400


def test_admin_abre_relatorio_e_csv(cliente_http):
    c = cliente_http
    tok = _csrf(c, "/login")
    c.post("/login", data=dict(csrf=tok, email="admin@barbearia.com", senha="admin123"))
    assert "Relatório de atendimentos" in c.get("/admin/relatorio").get_data(as_text=True)
    r = c.get("/admin/relatorio?inicio=2026-11-01&fim=2026-11-30&formato=csv")
    assert r.mimetype == "text/csv" and "Faturamento" in r.get_data(as_text=True)
    assert "Lembretes por e-mail" in c.get("/admin/lembretes").get_data(as_text=True)
