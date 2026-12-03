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

    STATUS_ATIVOS = ("confirmado",)

    def ativo(self):
        return self.status in self.STATUS_ATIVOS

    def sobrepoe(self, ini, fim):
        return self.ativo() and ini < self.fim and fim > self.inicio

    def pode_cancelar(self, agora, antecedencia_h=2):
        return self.status == "confirmado" and self.inicio - agora >= timedelta(hours=antecedencia_h)
