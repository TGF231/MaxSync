"""MaxSync.exe: ícone na bandeja; o painel abre com a senha do dia, pedida uma vez por sessão."""
import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from sincronizador.motor.estado import Estado
from sincronizador.painel.bandeja import Bandeja, estado_bandeja
from sincronizador.painel.login import DialogoSenha
from sincronizador.painel.megui import tema
from sincronizador.raiz import pasta_perfis
from sincronizador.servico.windows import estado_servico


def _estados() -> list[Estado]:
    pasta = pasta_perfis()
    if not pasta.is_dir():
        return []
    return [Estado(p / 'estado.sqlite') for p in sorted(pasta.iterdir()) if (p / 'perfil.json').is_file()]


class Aplicativo:
    def __init__(self, app: QApplication):
        self.app = app
        self.janela = None
        self.liberado = False
        self.bandeja = Bandeja(self.abrir, self.sincronizar_agora, self.sair)
        self.bandeja.show()
        self._relogio = QTimer()
        self._relogio.timeout.connect(self.atualizar_bandeja)
        self._relogio.start(5000)
        self.atualizar_bandeja()

    def abrir(self) -> None:
        if not self.liberado:
            if not DialogoSenha.pedir():
                return
            self.liberado = True
        if self.janela is None:
            from sincronizador.painel.janela import JanelaPrincipal
            self.janela = JanelaPrincipal()
        self.janela.show()
        self.janela.raise_()
        self.janela.activateWindow()

    def sincronizar_agora(self) -> None:
        """Pede um ciclo a cada perfil; com o serviço parado, o painel roda os ciclos ele mesmo."""
        from sincronizador.painel.trabalho import sincronizar_todos
        sincronizar_todos(estado_servico())

    def atualizar_bandeja(self) -> None:
        estados = _estados()
        try:
            self.bandeja.mostrar(estado_bandeja([e.ultimos_resultados() for e in estados], estado_servico()))
        finally:
            for e in estados:
                e.close()

    def sair(self) -> None:
        self.bandeja.hide()
        self.app.quit()


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName('MaxSync')
    app.setQuitOnLastWindowClosed(False)
    tema.iniciar(app)
    aplicativo = Aplicativo(app)
    if '--abrir' in sys.argv:
        aplicativo.abrir()
    return app.exec()
