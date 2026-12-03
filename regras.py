import sqlite3
from datetime import datetime, date, time, timedelta

from modelos import Agendamento, Barbeiro, Servico, Folga, Lembrete, LinhaRelatorio, Relatorio

ABRE = time(9, 0)
FECHA = time(18, 0)
PASSO_MIN = 30
ANTECEDENCIA_CANCELAMENTO_H = 2
JANELA_LEMBRETE_H = 24
MAX_DIAS_RELATORIO = 366


class ErroRegra(Exception):
    pass


class CatalogoService:
    """manter barbeiros e servicos (UC03, UC04)"""

    def __init__(self, repo):
        self.repo = repo

    def salvar_barbeiro(self, nome, email, telefone="", id=None, ativo=True):
        nome, email = (nome or "").strip(), (email or "").strip().lower()
        if not nome:
            raise ErroRegra("Informe o nome do barbeiro.")
        if "@" not in email:
            raise ErroRegra("E-mail inválido.")
        try:
            return self.repo.salvar_barbeiro(Barbeiro(id, nome, email, telefone, ativo))
        except sqlite3.IntegrityError:
            raise ErroRegra("Já existe um barbeiro com esse e-mail.")

    def salvar_servico(self, nome, preco, duracao, id=None, ativo=True):
        nome = (nome or "").strip()
        try:
            preco, duracao = float(preco), int(duracao)
        except (TypeError, ValueError):
            raise ErroRegra("Preço e duração precisam ser números.")
        if not nome:
            raise ErroRegra("Informe o nome do serviço.")
        if preco < 0:
            raise ErroRegra("O preço não pode ser negativo.")
        if duracao <= 0:
            raise ErroRegra("A duração precisa ser maior que zero.")
        try:
            return self.repo.salvar_servico(Servico(id, nome, preco, duracao, ativo))
        except sqlite3.IntegrityError:
            raise ErroRegra("Já existe um serviço com esse nome.")


class AgendaService:
    """regras da agenda (UC06, UC07, UC09 a UC13)"""

    def __init__(self, repo, relogio=datetime.now):
        self.repo = repo
        self.agora = relogio

    def gerar_horarios(self, barbeiro_id, servico_id, dia: date):
        if dia < self.agora().date():
            raise ErroRegra("Não dá para agendar em dia que já passou.")
        serv = self.repo.servico(servico_id)
        barb = self.repo.barbeiro(barbeiro_id)
        if not serv or not serv.ativo or not barb or not barb.ativo:
            raise ErroRegra("Serviço ou barbeiro indisponível.")
        dur = timedelta(minutes=serv.duracao_min)
        ocupados = self.repo.agendamentos_do_barbeiro(barbeiro_id, dia)
        folgas = self.repo.folgas_do_barbeiro(barbeiro_id, dia)
        livres = []
        ini = datetime.combine(dia, ABRE)
        fecha = datetime.combine(dia, FECHA)
        while ini + dur <= fecha:
            fim = ini + dur
            if ini > self.agora() and not any(a.sobrepoe(ini, fim) for a in ocupados) \
                    and not any(f.sobrepoe(ini, fim) for f in folgas):
                livres.append(ini)
            ini += timedelta(minutes=PASSO_MIN)
        return livres

    def agendar(self, cliente_id, barbeiro_id, servico_id, inicio: datetime):
        serv = self.repo.servico(servico_id)
        if not serv or not serv.ativo:
            raise ErroRegra("Serviço indisponível.")
        self.repo.begin()
        try:
            if inicio not in self.gerar_horarios(barbeiro_id, servico_id, inicio.date()):
                raise ErroRegra("Esse horário não está mais disponível. Escolha outro.")
            ag = self.repo.inserir_agendamento(Agendamento(
                None, cliente_id, barbeiro_id, servico_id, inicio, inicio + timedelta(minutes=serv.duracao_min),
                valor=serv.preco))
            self.repo.commit()
            return ag
        except sqlite3.IntegrityError:
            self.repo.rollback()
            raise ErroRegra("Esse horário não está mais disponível. Escolha outro.")
        except Exception:
            self.repo.rollback()
            raise

    def _do_cliente(self, agendamento_id, cliente_id):
        ag = self.repo.agendamento(agendamento_id)
        if not ag or ag.cliente_id != cliente_id:
            raise ErroRegra("Agendamento não encontrado.")
        return ag

    def cancelar(self, agendamento_id, cliente_id):
        ag = self._do_cliente(agendamento_id, cliente_id)
        if ag.status != "confirmado":
            raise ErroRegra("Esse agendamento não está mais ativo.")
        if not ag.pode_cancelar(self.agora(), ANTECEDENCIA_CANCELAMENTO_H):
            raise ErroRegra(f"O cancelamento só pode ser feito até {ANTECEDENCIA_CANCELAMENTO_H}h antes do horário.")
        self.repo.mudar_status(ag.id, "cancelado", cliente_id)
        return self.repo.agendamento(ag.id)

    def reagendar(self, agendamento_id, cliente_id, novo_inicio: datetime):
        ag = self._do_cliente(agendamento_id, cliente_id)
        if not ag.pode_cancelar(self.agora(), ANTECEDENCIA_CANCELAMENTO_H):
            raise ErroRegra(f"O reagendamento só pode ser feito até {ANTECEDENCIA_CANCELAMENTO_H}h antes do horário.")
        serv = self.repo.servico(ag.servico_id)
        self.repo.begin()
        try:
            # libera o horario antigo e confere o novo na mesma transacao
            self.repo.mudar_status(ag.id, "cancelado", cliente_id)
            if novo_inicio not in self.gerar_horarios(ag.barbeiro_id, ag.servico_id, novo_inicio.date()):
                raise ErroRegra("Esse horário não está disponível. Seu agendamento antigo foi mantido.")
            novo = self.repo.inserir_agendamento(Agendamento(
                None, cliente_id, ag.barbeiro_id, ag.servico_id, novo_inicio,
                novo_inicio + timedelta(minutes=serv.duracao_min),
                valor=ag.valor if ag.valor is not None else serv.preco))
            self.repo.commit()
            return novo
        except sqlite3.IntegrityError:
            self.repo.rollback()
            raise ErroRegra("Esse horário não está disponível. Seu agendamento antigo foi mantido.")
        except Exception:
            self.repo.rollback()
            raise

    def registrar_folga(self, barbeiro_id, inicio: datetime, fim: datetime, motivo=""):
        if fim <= inicio:
            raise ErroRegra("O fim da folga precisa ser depois do início.")
        conflitos, dia = [], inicio.date()
        while dia <= fim.date():  # folga pode durar mais de um dia
            conflitos += [a for a in self.repo.agendamentos_do_barbeiro(barbeiro_id, dia)
                          if a.sobrepoe(inicio, fim)]
            dia += timedelta(days=1)
        if conflitos:
            raise ErroRegra(f"Já existem {len(conflitos)} agendamento(s) nesse período. Remarque antes de bloquear.")
        return self.repo.inserir_folga(Folga(None, barbeiro_id, inicio, fim, motivo))

    def agenda_do_dia(self, dia: date):
        # barbeiro inativo continua na agenda enquanto tiver atendimentos no dia (UC03 3a)
        agenda = [(b, self.repo.agendamentos_do_barbeiro(b.id, dia)) for b in self.repo.barbeiros(so_ativos=False)]
        return [(b, ags) for b, ags in agenda if b.ativo or ags]

    def atualizar_status(self, agendamento_id, novo_status, admin_id):
        if novo_status not in ("concluido", "nao_compareceu"):
            raise ErroRegra("Status inválido.")
        ag = self.repo.agendamento(agendamento_id)
        if not ag or ag.status != "confirmado":
            raise ErroRegra("Só agendamentos confirmados podem ser finalizados.")
        if ag.inicio > self.agora():
            raise ErroRegra("O atendimento ainda não começou.")
        self.repo.mudar_status(ag.id, novo_status, admin_id)
        return self.repo.agendamento(ag.id)


class LembreteService:
    """RF15 / UC14 - envia por e-mail o lembrete dos agendamentos das proximas 24h"""

    def __init__(self, repo, enviador, relogio=datetime.now):
        self.repo = repo
        self.enviador = enviador
        self.agora = relogio

    def montar(self, ag: Agendamento):
        cli = self.repo.usuario(ag.cliente_id)
        serv = self.repo.servico(ag.servico_id)
        barb = self.repo.barbeiro(ag.barbeiro_id)
        corpo = (f"Olá, {cli['nome']}!\n\n"
                 f"Passando para lembrar do seu horário na barbearia:\n"
                 f"{serv.nome} com {barb.nome}\n"
                 f"{ag.inicio.strftime('%d/%m/%Y às %H:%M')}\n\n"
                 f"Se não puder vir, cancele ou remarque pelo site até "
                 f"{ANTECEDENCIA_CANCELAMENTO_H}h antes para liberar o horário.\n")
        return Lembrete(ag.id, cli["email"], f"Lembrete: {serv.nome} em {ag.inicio.strftime('%d/%m às %H:%M')}",
                        corpo)

    def enviar_pendentes(self):
        """retorna (enviados, falhas). Um e-mail com erro nao impede os outros
        e fica sem marca para ser tentado de novo na proxima rodada."""
        agora = self.agora()
        enviados, falhas = [], []
        for ag in self.repo.agendamentos_sem_lembrete(agora, agora + timedelta(hours=JANELA_LEMBRETE_H)):
            lem = self.montar(ag)
            try:
                self.enviador.enviar(lem.para, lem.assunto, lem.corpo)
            except Exception as e:  # servidor fora, e-mail recusado etc.
                falhas.append((lem, str(e)))
                continue
            self.repo.marcar_lembrete(ag.id, agora)
            enviados.append(lem)
        return enviados, falhas


class RelatorioService:
    """RF16 / UC15 - atendimentos e faturamento por periodo"""

    def __init__(self, repo):
        self.repo = repo

    def gerar(self, inicio: date, fim: date, barbeiro_id=None):
        if fim < inicio:
            raise ErroRegra("A data final precisa ser igual ou depois da inicial.")
        if (fim - inicio).days > MAX_DIAS_RELATORIO:
            raise ErroRegra("Escolha um período de até 1 ano.")
        rel = Relatorio(inicio, fim)
        por_barb, por_serv = {}, {}
        for ag in self.repo.agendamentos_no_periodo(inicio, fim):
            if barbeiro_id and ag.barbeiro_id != barbeiro_id:
                continue
            if ag.status == "cancelado":
                rel.cancelados += 1
            elif ag.status == "nao_compareceu":
                rel.nao_compareceu += 1
            elif ag.status == "concluido":
                serv = self.repo.servico(ag.servico_id)
                valor = ag.valor if ag.valor is not None else serv.preco
                rel.concluidos += 1
                rel.faturamento += valor
                for chave, nome, tabela in ((ag.barbeiro_id, self.repo.barbeiro(ag.barbeiro_id).nome, por_barb),
                                            (ag.servico_id, serv.nome, por_serv)):
                    linha = tabela.setdefault(chave, LinhaRelatorio(nome))
                    linha.concluidos += 1
                    linha.faturamento += valor
        ordem = lambda l: (-l.faturamento, l.nome)
        rel.por_barbeiro = sorted(por_barb.values(), key=ordem)
        rel.por_servico = sorted(por_serv.values(), key=ordem)
        return rel
