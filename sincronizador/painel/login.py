"""Pedido da senha do dia antes de abrir o painel (e de alterar correspondência e regras)."""
from datetime import date

from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

from sincronizador.acesso import senha_valida
from sincronizador.painel.megui import tema


class DialogoSenha(QDialog):
    def __init__(self, hoje: date, parent=None):
        super().__init__(parent)
        self._hoje = hoje
        self.setWindowTitle('MaxSync')
        lay = QVBoxLayout(self)
        lay.setContentsMargins(tema.esp(6), tema.esp(6), tema.esp(6), tema.esp(6))
        lay.setSpacing(tema.esp(3))
        titulo = QLabel('Acesso ao painel')
        titulo.setProperty('role', 'titulo')
        rotulo = QLabel('Senha de acesso')
        rotulo.setProperty('role', 'rotuloCampo')
        self.campo = QLineEdit()
        self.campo.setEchoMode(QLineEdit.EchoMode.Password)
        self.campo.setAccessibleName('Senha de acesso')
        self.erro = QLabel()
        self.erro.setProperty('role', 'erro')
        self.erro.hide()
        entrar = QPushButton('Entrar')
        entrar.setProperty('role', 'acaoPrimaria')
        entrar.setDefault(True)
        entrar.clicked.connect(self.confirmar)
        cancelar = QPushButton('Cancelar')
        cancelar.clicked.connect(self.reject)
        botoes = QHBoxLayout()
        botoes.addStretch(1)
        botoes.addWidget(cancelar)
        botoes.addWidget(entrar)
        for w in (titulo, rotulo, self.campo, self.erro):
            lay.addWidget(w)
        lay.addLayout(botoes)

    def confirmar(self) -> None:
        if senha_valida(self.campo.text(), self._hoje):
            self.accept()
            return
        self.erro.setText('Senha incorreta.')
        self.erro.show()
        self.campo.selectAll()
        self.campo.setFocus()

    @staticmethod
    def pedir(parent=None, hoje: date | None = None) -> bool:
        return DialogoSenha(hoje or date.today(), parent).exec() == QDialog.DialogCode.Accepted
