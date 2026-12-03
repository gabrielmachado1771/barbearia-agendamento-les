import os
import sys
import re
from datetime import datetime, date, timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from app import criar_app  # noqa: E402
from db import conectar, Repositorio  # noqa: E402
from regras import AgendaService, CatalogoService, ErroRegra  # noqa: E402

AGORA = datetime(2026, 11, 10, 8, 0)  # terca 8h
AMANHA = date(2026, 11, 11)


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


# ---------------- rotas ----------------
@pytest.fixture
def cliente_http(tmp_path):
    app = criar_app(str(tmp_path / "w.db"), relogio=lambda: AGORA)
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
    assert c.post("/agendamentos/1/cancelar", data={}).status_code == 400
