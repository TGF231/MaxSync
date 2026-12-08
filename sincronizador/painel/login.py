"""Pedido da senha do dia antes de abrir o painel (e de alterar correspondência e regras)."""
from datetime import date

from PySide6.QtWidgets import QDialog, QLabel, QLineEdit

from sincronizador.acesso import senha_valida
from sincronizador.painel.megui.dialogo import DialogoMegUI


class DialogoSenha(DialogoMegUI):
    def __init__(self, hoje: date, parent=None):
        super().__init__('Acesso ao painel', parent)
        self._hoje = hoje
        rotulo = QLabel('Senha de acesso')
        rotulo.setProperty('role', 'rotuloCampo')
        self.campo = QLineEdit()
        self.campo.setEchoMode(QLineEdit.EchoMode.Password)
        self.campo.setAccessibleName('Senha de acesso')
        self.erro = QLabel()
        self.erro.setProperty('role', 'erro')
        self.erro.hide()
        for w in (rotulo, self.campo, self.erro):
            self.corpo.addWidget(w)
        self.botoes(('Cancelar', self.reject, False), ('Entrar', self.confirmar, True))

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
