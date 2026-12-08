"""Trabalho fora da thread da tela (adotar, ciclo rodado pelo próprio painel com o serviço parado)."""
import threading

from PySide6.QtCore import QObject, Signal


class Tarefa(QObject):
    """Roda `funcao()` numa thread; `terminou(resultado)` ou `falhou(mensagem)` chegam na thread da tela."""
    terminou = Signal(object)
    falhou = Signal(str)

    def __init__(self, funcao, parent=None):
        super().__init__(parent)
        self._funcao = funcao
        self._thread = threading.Thread(target=self._rodar, daemon=True)

    def iniciar(self) -> 'Tarefa':
        self._thread.start()
        return self

    def esperar(self, segundos: float | None = None) -> None:
        self._thread.join(segundos)

    def _rodar(self) -> None:
        try:
            resultado = self._funcao()
        except Exception as erro:
            self.falhou.emit(str(erro))
        else:
            self.terminou.emit(resultado)
