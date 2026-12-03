"""envio dos e-mails de lembrete (RF15)

Com SMTP_HOST configurado, manda de verdade por SMTP.
Sem ele (desenvolvimento e apresentacao), grava cada e-mail como .txt
na pasta caixa_saida, para dar para mostrar o que seria enviado.
"""
import os
import smtplib
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path


class EnviadorSMTP:
    def __init__(self, host, porta=587, usuario=None, senha=None, remetente=None):
        self.host, self.porta = host, int(porta)
        self.usuario, self.senha = usuario, senha
        self.remetente = remetente or usuario or "nao-responda@barbearia.com"

    def enviar(self, para, assunto, corpo):
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self.remetente, para, assunto
        msg.set_content(corpo)
        with smtplib.SMTP(self.host, self.porta, timeout=15) as s:
            s.starttls()
            if self.usuario:
                s.login(self.usuario, self.senha)
            s.send_message(msg)


class EnviadorArquivo:
    def __init__(self, pasta="caixa_saida"):
        self.pasta = Path(pasta)

    def enviar(self, para, assunto, corpo):
        self.pasta.mkdir(exist_ok=True)
        nome = f"{datetime.now():%Y%m%d-%H%M%S-%f}_{para.replace('@', '_at_')}.txt"
        (self.pasta / nome).write_text(f"Para: {para}\nAssunto: {assunto}\n\n{corpo}", encoding="utf-8")


def enviador_padrao():
    if os.environ.get("SMTP_HOST"):
        return EnviadorSMTP(os.environ["SMTP_HOST"], os.environ.get("SMTP_PORTA", 587),
                            os.environ.get("SMTP_USUARIO"), os.environ.get("SMTP_SENHA"),
                            os.environ.get("SMTP_REMETENTE"))
    return EnviadorArquivo(os.environ.get("CAIXA_SAIDA", "caixa_saida"))
