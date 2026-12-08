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


def rodar_ciclo_no_painel(perfil, raiz, fabrica=None, **opcoes) -> list:
    """Ciclo rodado pelo próprio painel (serviço parado ou não instalado); os resultados vão para o estado."""
    from datetime import datetime

    from sincronizador.motor.agendador import Sincronizador
    sinc = (fabrica or Sincronizador)(perfil, raiz=raiz)
    try:
        inicio = datetime.now()
        resultados = sinc.ciclo(**opcoes)
        sinc.estado.registrar_resultados('painel', inicio, resultados)
        return resultados
    finally:
        sinc.fechar()


def sincronizar_todos(servico: str) -> None:
    """Sincronizar agora (bandeja): pede ao serviço; sem serviço, roda cada perfil numa thread do painel."""
    from sincronizador.motor.agendador import CicloEmAndamento, carregar_perfil
    from sincronizador.motor.estado import Estado
    from sincronizador.raiz import pasta_perfis
    pasta = pasta_perfis()
    nomes = [p.name for p in sorted(pasta.iterdir()) if (p / 'perfil.json').is_file()] if pasta.is_dir() else []
    for nome in nomes:
        if servico == 'rodando':
            estado = Estado(pasta / nome / 'estado.sqlite')
            estado.pedir('sincronizar')
            estado.close()
            continue

        def rodar(n=nome):
            try:
                rodar_ciclo_no_painel(carregar_perfil(n, pasta), pasta)
            except CicloEmAndamento:
                pass
        threading.Thread(target=rodar, daemon=True).start()
