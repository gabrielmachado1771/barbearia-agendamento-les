# Sistema de Agendamento para Barbearia

Trabalho G2 de Laboratório de Engenharia de Software (Unilasalle, 2026/2).

Sistema web onde o cliente agenda, reagenda e cancela horários na barbearia, e o administrador cuida dos barbeiros, serviços, folgas, agenda do dia, lembretes por e-mail e relatório de faturamento.

## Equipe

- Gabriel Machado de Oliveira: Product Owner
- Pedro Henrique da Silva Conceição: Scrum Master
- Vitor Ficagma Martins: back-end e banco de dados
- Nicolas Matose Adan da Costa: telas e diagramas UML

## Sprints

- **Sprint 1 (29/10):** cadastro e login, barbeiros e serviços, consulta de horários e agendamento sem conflito
- **Sprint 2 (12/11):** cancelar e reagendar, folgas do barbeiro, agenda do dia e status do atendimento
- **Sprint 3 (03/12):** lembrete por e-mail, relatório de atendimentos com CSV, preço guardado no agendamento, 25 testes

## Como rodar

```bash
pip install -r requirements.txt
python dados_demo.py      # opcional: cria um banco com dados de exemplo
python app.py             # abre em http://127.0.0.1:5000
python -m pytest          # 25 testes
```

Login de administrador: `admin@barbearia.com` / `admin123` (troque com as variáveis `ADMIN_EMAIL` e `ADMIN_SENHA`).

## Lembretes por e-mail

No servidor, agende este comando para rodar de hora em hora (cron):

```bash
flask --app "app:criar_app()" enviar-lembretes
```

Para enviar de verdade, defina `SMTP_HOST`, `SMTP_PORTA`, `SMTP_USUARIO` e `SMTP_SENHA`. Sem elas, cada e-mail é salvo como .txt na pasta `caixa_saida`.

## Estrutura

- `app.py` e `templates/`: rotas e telas
- `modelos.py`: entidades
- `regras.py`: regras de negócio (agenda, catálogo, lembretes, relatório)
- `notificacao.py`: envio de e-mail
- `db.py`: banco SQLite e repositório
- `tests/`: testes automatizados
