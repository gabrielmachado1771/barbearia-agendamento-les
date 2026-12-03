from dataclasses import dataclass, field
from datetime import datetime, date, time, timedelta


@dataclass
class Usuario:
    id: int | None
    nome: str
    email: str
    senha_hash: str
    perfil: str = "cliente"  # cliente ou admin

    def eh_admin(self):
        return self.perfil == "admin"


@dataclass
class Cliente(Usuario):
    telefone: str = ""
    aceite_lgpd_em: datetime | None = None


@dataclass
class Administrador(Usuario):
    perfil: str = "admin"


@dataclass
class Barbeiro:
    id: int | None
    nome: str
    email: str
    telefone: str = ""
    ativo: bool = True


@dataclass
class Servico:
    id: int | None
    nome: str
    preco: float
    duracao_min: int
    ativo: bool = True


@dataclass
class Folga:
    id: int | None
    barbeiro_id: int
    inicio: datetime
    fim: datetime
    motivo: str = ""

    def sobrepoe(self, ini, fim):
        return ini < self.fim and fim > self.inicio


@dataclass
class Agendamento:
    id: int | None
    cliente_id: int
    barbeiro_id: int
    servico_id: int
    inicio: datetime
    fim: datetime
    status: str = "confirmado"  # confirmado, cancelado, concluido, nao_compareceu
    alterado_em: datetime | None = None
    alterado_por: int | None = None
    valor: float | None = None  # preco do servico no momento do agendamento (sprint 3)
    lembrete_enviado_em: datetime | None = None  # sprint 3

    STATUS_ATIVOS = ("confirmado",)

    def ativo(self):
        return self.status in self.STATUS_ATIVOS

    def sobrepoe(self, ini, fim):
        return self.ativo() and ini < self.fim and fim > self.inicio

    def pode_cancelar(self, agora, antecedencia_h=2):
        return self.status == "confirmado" and self.inicio - agora >= timedelta(hours=antecedencia_h)

    def precisa_lembrete(self, agora, janela_h=24):
        return (self.status == "confirmado" and self.lembrete_enviado_em is None
                and agora < self.inicio <= agora + timedelta(hours=janela_h))


@dataclass
class Lembrete:
    """e-mail de lembrete montado para um agendamento (sprint 3)"""
    agendamento_id: int
    para: str
    assunto: str
    corpo: str


@dataclass
class LinhaRelatorio:
    nome: str
    concluidos: int = 0
    faturamento: float = 0.0


@dataclass
class Relatorio:
    """relatorio de atendimentos e faturamento num periodo (sprint 3)"""
    inicio: date
    fim: date
    concluidos: int = 0
    cancelados: int = 0
    nao_compareceu: int = 0
    faturamento: float = 0.0
    por_barbeiro: list = field(default_factory=list)
    por_servico: list = field(default_factory=list)

    @property
    def ticket_medio(self):
        return self.faturamento / self.concluidos if self.concluidos else 0.0

    @property
    def taxa_falta(self):
        base = self.concluidos + self.nao_compareceu
        return self.nao_compareceu / base if base else 0.0
