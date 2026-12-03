"""cria um banco com dados de exemplo para a apresentacao

uso:  python dados_demo.py   (gera barbearia.db; apaga o anterior)
login do admin: admin@barbearia.com / admin123
login de cliente: ana@email.com / 123456
"""
import os
import random
from datetime import datetime, date, time, timedelta

from werkzeug.security import generate_password_hash

from db import conectar, Repositorio
from modelos import Agendamento
from regras import CatalogoService

CAMINHO = os.environ.get("BARBEARIA_DB", "barbearia.db")


def main():
    if os.path.exists(CAMINHO):
        os.remove(CAMINHO)
    repo = Repositorio(conectar(CAMINHO))
    cat = CatalogoService(repo)
    repo.criar_usuario("Administrador", "admin@barbearia.com", "", generate_password_hash("admin123"), "admin")
    barbeiros = [cat.salvar_barbeiro("Carlos Souza", "carlos@barbearia.com", "(51) 99999-1001"),
                 cat.salvar_barbeiro("Rafael Lima", "rafael@barbearia.com", "(51) 99999-1002")]
    servicos = [cat.salvar_servico("Corte", 45, 30), cat.salvar_servico("Barba", 35, 30),
                cat.salvar_servico("Corte e barba", 70, 60), cat.salvar_servico("Sobrancelha", 20, 30)]
    senha = generate_password_hash("123456")
    nomes = ["Ana Pereira", "Bruno Costa", "Diego Martins", "Eduardo Rocha", "Felipe Alves", "Gustavo Ramos"]
    clientes = [repo.criar_usuario(n, n.split()[0].lower() + "@email.com", "", senha, aceite=datetime.now()) for n in nomes]

    rnd = random.Random(7)
    hoje = date.today()
    ocupado = set()

    def marcar(dia, cliente, barb, serv, h, status, min_=0):
        ini = datetime.combine(dia, time(h, min_))
        if (barb.id, ini) in ocupado:
            return
        ocupado.add((barb.id, ini))
        repo.inserir_agendamento(Agendamento(None, cliente, barb.id, serv.id, ini,
                                             ini + timedelta(minutes=serv.duracao_min), status, valor=serv.preco))

    # historico das ultimas semanas para o relatorio
    for d in range(1, 29):
        dia = hoje - timedelta(days=d)
        if dia.weekday() == 6:
            continue
        for _ in range(rnd.randint(3, 6)):
            st = rnd.choices(["concluido", "cancelado", "nao_compareceu"], [8, 1, 1])[0]
            marcar(dia, rnd.choice(clientes), rnd.choice(barbeiros), rnd.choice(servicos), rnd.randint(9, 16), st)
    # amanha: entram na janela de 24h do lembrete
    amanha = hoje + timedelta(days=1)
    marcar(amanha, clientes[1], barbeiros[0], servicos[2], 10, "confirmado")
    marcar(amanha, clientes[2], barbeiros[1], servicos[0], 11, "confirmado")
    marcar(amanha, clientes[3], barbeiros[0], servicos[1], 15, "confirmado")
    print(f"banco de demonstração criado em {CAMINHO}")


if __name__ == "__main__":
    main()
