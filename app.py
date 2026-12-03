import csv
import io
import os
import secrets
from datetime import datetime, date, timedelta
from functools import wraps

from flask import Flask, g, render_template, request, redirect, url_for, session, flash, abort, Response
from werkzeug.security import generate_password_hash, check_password_hash

from db import conectar, Repositorio
from notificacao import enviador_padrao
from regras import AgendaService, CatalogoService, LembreteService, RelatorioService, ErroRegra


def criar_app(caminho_db="barbearia.db", relogio=datetime.now, enviador=None):
    app = Flask(__name__)
    app.secret_key = os.environ.get("SECRET_KEY", secrets.token_hex(16))
    app.config["DB"] = caminho_db
    enviador = enviador or enviador_padrao()
    app.jinja_env.filters["brl"] = lambda v: f"{v:,.2f}".replace(",", "#").replace(".", ",").replace("#", ".")

    def repo():
        if "repo" not in g:
            g.repo = Repositorio(conectar(app.config["DB"]))
        return g.repo

    def agenda():
        return AgendaService(repo(), relogio)

    def catalogo():
        return CatalogoService(repo())

    def lembretes():
        return LembreteService(repo(), enviador, relogio)

    @app.teardown_appcontext
    def fechar(_):
        r = g.pop("repo", None)
        if r:
            r.con.close()

    with app.app_context():
        r = repo()
        email_admin = os.environ.get("ADMIN_EMAIL", "admin@barbearia.com")
        if not r.usuario_por_email(email_admin):
            r.criar_usuario("Administrador", email_admin, "",
                            generate_password_hash(os.environ.get("ADMIN_SENHA", "admin123")), "admin")

    # csrf simples: token na sessao conferido em todo POST
    @app.before_request
    def csrf():
        session.setdefault("csrf", secrets.token_hex(16))
        if request.method == "POST" and request.form.get("csrf") != session["csrf"]:
            abort(400)

    @app.context_processor
    def ctx():
        return {"csrf": session.get("csrf"), "usuario": session.get("nome"), "perfil": session.get("perfil")}

    def login_obrigatorio(perfil=None):
        def deco(f):
            @wraps(f)
            def w(*a, **k):
                if "uid" not in session:
                    return redirect(url_for("login"))
                if perfil and session.get("perfil") != perfil:
                    abort(403)
                return f(*a, **k)
            return w
        return deco

    @app.route("/")
    def inicio():
        if session.get("perfil") == "admin":
            return redirect(url_for("admin_agenda"))
        return redirect(url_for("agendar") if "uid" in session else url_for("login"))

    @app.route("/cadastro", methods=["GET", "POST"])
    def cadastro():
        if request.method == "POST":
            f = request.form
            email = f.get("email", "").strip().lower()
            if not f.get("aceite"):
                flash("É preciso aceitar o tratamento dos dados pessoais.")
            elif not f.get("nome") or "@" not in email or len(f.get("senha", "")) < 6:
                flash("Preencha nome, e-mail válido e senha com pelo menos 6 caracteres.")
            elif repo().usuario_por_email(email):
                flash("Esse e-mail já está cadastrado.")
            else:
                repo().criar_usuario(f["nome"].strip(), email, f.get("telefone", ""),
                                     generate_password_hash(f["senha"]), aceite=datetime.now())
                flash("Cadastro feito! Agora é só entrar.")
                return redirect(url_for("login"))
        return render_template("cadastro.html")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            u = repo().usuario_por_email(request.form.get("email", "").strip().lower())
            if u and check_password_hash(u["senha_hash"], request.form.get("senha", "")):
                session.update(uid=u["id"], nome=u["nome"], perfil=u["perfil"])
                return redirect(url_for("inicio"))
            flash("E-mail ou senha incorretos.")
        return render_template("login.html")

    @app.route("/logout", methods=["POST"])
    def logout():
        session.clear()
        return redirect(url_for("login"))

    # ---------- cliente ----------
    @app.route("/agendar", methods=["GET", "POST"])
    @login_obrigatorio("cliente")
    def agendar():
        servicos, barbeiros = repo().servicos(), repo().barbeiros()
        a = request.values
        horarios, erro = [], None
        if request.method == "POST":
            try:
                ag = agenda().agendar(session["uid"], int(a["barbeiro"]), int(a["servico"]),
                                      datetime.fromisoformat(a["horario"]))
                return redirect(url_for("confirmacao", aid=ag.id))
            except (ErroRegra, KeyError, ValueError) as e:
                flash(str(e) if isinstance(e, ErroRegra) else "Dados inválidos.")
        if a.get("servico") and a.get("barbeiro") and a.get("dia"):
            try:
                horarios = agenda().gerar_horarios(int(a["barbeiro"]), int(a["servico"]),
                                                   date.fromisoformat(a["dia"]))
            except ErroRegra as e:
                erro = str(e)
        return render_template("agendar.html", servicos=servicos, barbeiros=barbeiros,
                               horarios=horarios, erro=erro, sel=a, reagendar=None)

    @app.route("/confirmacao/<int:aid>")
    @login_obrigatorio("cliente")
    def confirmacao(aid):
        ag = repo().agendamento(aid)
        if not ag or ag.cliente_id != session["uid"]:
            abort(404)
        return render_template("confirmacao.html", ag=ag, s=repo().servico(ag.servico_id),
                               b=repo().barbeiro(ag.barbeiro_id))

    @app.route("/meus-agendamentos")
    @login_obrigatorio("cliente")
    def meus():
        ags = repo().agendamentos_do_cliente(session["uid"])
        return render_template("meus.html", ags=ags, serv=repo().servico, barb=repo().barbeiro)

    @app.route("/agendamentos/<int:aid>/cancelar", methods=["POST"])
    @login_obrigatorio("cliente")
    def cancelar(aid):
        try:
            agenda().cancelar(aid, session["uid"])
            flash("Agendamento cancelado.")
        except ErroRegra as e:
            flash(str(e))
        return redirect(url_for("meus"))

    @app.route("/agendamentos/<int:aid>/reagendar", methods=["GET", "POST"])
    @login_obrigatorio("cliente")
    def reagendar(aid):
        ag = repo().agendamento(aid)
        if not ag or ag.cliente_id != session["uid"]:
            abort(404)
        a = request.values
        if request.method == "POST":
            try:
                novo = agenda().reagendar(aid, session["uid"], datetime.fromisoformat(a["horario"]))
                return redirect(url_for("confirmacao", aid=novo.id))
            except (ErroRegra, KeyError, ValueError) as e:
                flash(str(e) if isinstance(e, ErroRegra) else "Dados inválidos.")
        horarios, erro = [], None
        if a.get("dia"):
            try:
                horarios = agenda().gerar_horarios(ag.barbeiro_id, ag.servico_id, date.fromisoformat(a["dia"]))
            except ErroRegra as e:
                erro = str(e)
        return render_template("agendar.html", servicos=[], barbeiros=[], horarios=horarios, erro=erro,
                               sel=a, reagendar=ag)

    # ---------- administrador ----------
    @app.route("/admin/barbeiros", methods=["GET", "POST"])
    @login_obrigatorio("admin")
    def admin_barbeiros():
        if request.method == "POST":
            f = request.form
            try:
                catalogo().salvar_barbeiro(f.get("nome"), f.get("email"), f.get("telefone", ""),
                                           int(f["id"]) if f.get("id") else None, f.get("ativo", "1") == "1")
                flash("Barbeiro salvo.")
            except ErroRegra as e:
                flash(str(e))
        return render_template("admin_barbeiros.html", barbeiros=repo().barbeiros(so_ativos=False))

    @app.route("/admin/servicos", methods=["GET", "POST"])
    @login_obrigatorio("admin")
    def admin_servicos():
        if request.method == "POST":
            f = request.form
            try:
                catalogo().salvar_servico(f.get("nome"), f.get("preco"), f.get("duracao"),
                                          int(f["id"]) if f.get("id") else None, f.get("ativo", "1") == "1")
                flash("Serviço salvo.")
            except ErroRegra as e:
                flash(str(e))
        return render_template("admin_servicos.html", servicos=repo().servicos(so_ativos=False))

    @app.route("/admin/folgas", methods=["GET", "POST"])
    @login_obrigatorio("admin")
    def admin_folgas():
        if request.method == "POST":
            f = request.form
            try:
                agenda().registrar_folga(int(f["barbeiro"]), datetime.fromisoformat(f["inicio"]),
                                         datetime.fromisoformat(f["fim"]), f.get("motivo", ""))
                flash("Folga registrada.")
            except (ErroRegra, KeyError, ValueError) as e:
                flash(str(e) if isinstance(e, ErroRegra) else "Dados inválidos.")
        return render_template("admin_folgas.html", barbeiros=repo().barbeiros())

    @app.route("/admin/agenda")
    @login_obrigatorio("admin")
    def admin_agenda():
        dia = date.fromisoformat(request.args.get("dia", relogio().date().isoformat()))
        return render_template("admin_agenda.html", dia=dia, agenda=agenda().agenda_do_dia(dia),
                               serv=repo().servico, cli=repo().usuario)

    @app.route("/admin/agendamentos/<int:aid>/status", methods=["POST"])
    @login_obrigatorio("admin")
    def admin_status(aid):
        try:
            agenda().atualizar_status(aid, request.form.get("status"), session["uid"])
            flash("Status atualizado.")
        except ErroRegra as e:
            flash(str(e))
        return redirect(url_for("admin_agenda", dia=request.form.get("dia")))

    # ---------- sprint 3 ----------
    @app.route("/admin/lembretes", methods=["GET", "POST"])
    @login_obrigatorio("admin")
    def admin_lembretes():
        enviados, falhas = [], []
        if request.method == "POST":
            enviados, falhas = lembretes().enviar_pendentes()
            flash(f"{len(enviados)} lembrete(s) enviado(s)." + (f" {len(falhas)} falharam e serão tentados de novo."
                                                                 if falhas else ""))
        agora = relogio()
        pendentes = repo().agendamentos_sem_lembrete(agora, agora + timedelta(hours=24))
        return render_template("admin_lembretes.html", pendentes=pendentes, enviados=enviados, falhas=falhas,
                               serv=repo().servico, cli=repo().usuario, barb=repo().barbeiro)

    @app.route("/admin/relatorio")
    @login_obrigatorio("admin")
    def admin_relatorio():
        hoje = relogio().date()
        a = request.args
        rel, erro = None, None
        try:
            ini = date.fromisoformat(a.get("inicio") or hoje.replace(day=1).isoformat())
            fim = date.fromisoformat(a.get("fim") or hoje.isoformat())
            bid = int(a["barbeiro"]) if a.get("barbeiro") else None
            rel = RelatorioService(repo()).gerar(ini, fim, bid)
        except ErroRegra as e:
            erro = str(e)
        except ValueError:
            erro = "Datas inválidas."
        if rel and a.get("formato") == "csv":
            buf = io.StringIO()
            w = csv.writer(buf, delimiter=";")
            w.writerow(["Relatório", f"{rel.inicio:%d/%m/%Y} a {rel.fim:%d/%m/%Y}"])
            w.writerow(["Concluídos", rel.concluidos])
            w.writerow(["Cancelados", rel.cancelados])
            w.writerow(["Não compareceu", rel.nao_compareceu])
            w.writerow(["Faturamento", f"{rel.faturamento:.2f}".replace(".", ",")])
            for titulo, linhas in (("Barbeiro", rel.por_barbeiro), ("Serviço", rel.por_servico)):
                w.writerow([])
                w.writerow([titulo, "Atendimentos", "Faturamento"])
                for l in linhas:
                    w.writerow([l.nome, l.concluidos, f"{l.faturamento:.2f}".replace(".", ",")])
            return Response("﻿" + buf.getvalue(), mimetype="text/csv",
                            headers={"Content-Disposition": f"attachment; filename=relatorio_{rel.inicio}_{rel.fim}.csv"})
        return render_template("admin_relatorio.html", rel=rel, erro=erro, sel=a,
                               barbeiros=repo().barbeiros(so_ativos=False))

    @app.cli.command("enviar-lembretes")
    def cmd_enviar_lembretes():
        """para rodar de hora em hora no agendador do servidor (cron)"""
        enviados, falhas = lembretes().enviar_pendentes()
        print(f"{len(enviados)} enviados, {len(falhas)} falhas")

    return app


# lembretes pelo cron:  flask --app "app:criar_app()" enviar-lembretes
if __name__ == "__main__":
    criar_app().run(debug=True)
