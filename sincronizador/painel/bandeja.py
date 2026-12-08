"""Ícone na área de notificação: cor pelo estado dos perfis; menu Abrir painel, Sincronizar agora, Sair."""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from sincronizador.painel.megui import tema

_DICA = {'ok': 'MaxSync: sincronização em dia', 'aviso': 'MaxSync: último ciclo com avisos',
         'erro': 'MaxSync: último ciclo com erro', 'parado': 'MaxSync: serviço parado'}


def estado_bandeja(resultados_por_perfil: list[dict[str, dict]], servico: str) -> str:
    """`parado` (serviço fora) > `erro` (algum cadastro com erro) > `aviso` > `ok`."""
    if servico != 'rodando':
        return 'parado'
    todos = [r for resultados in resultados_por_perfil for r in resultados.values()]
    if any(r.get('erro') for r in todos):
        return 'erro'
    if any(r.get('avisos') for r in todos):
        return 'aviso'
    return 'ok'


def icone(estado: str) -> QIcon:
    p = tema.atual()
    cor = {'ok': p.ok, 'aviso': p.warn, 'erro': p.bad, 'parado': p.ink3}[estado]
    from sincronizador.painel import marca
    lado = tema.esp(8)
    imagem = QPixmap.fromImage(marca.pintar(lado))
    pintor = QPainter(imagem)
    pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
    pintor.setPen(QPen(QColor(p.surface), lado * 0.06))       # contorno separa o selo do quadrado
    pintor.setBrush(QColor(cor))
    pintor.drawEllipse(QRectF(lado * 0.52, lado * 0.52, lado * 0.44, lado * 0.44))
    pintor.end()
    return QIcon(imagem)


class Bandeja(QSystemTrayIcon):
    def __init__(self, abrir, sincronizar, sair, parent=None):
        super().__init__(parent)
        menu = QMenu()
        for texto, funcao in (('Abrir painel', abrir), ('Sincronizar agora', sincronizar), ('Sair', sair)):
            acao = QAction(texto, menu)
            acao.triggered.connect(funcao)
            menu.addAction(acao)
        self._menu = menu
        self.setContextMenu(menu)
        self.activated.connect(lambda motivo: abrir() if motivo == QSystemTrayIcon.ActivationReason.DoubleClick
                               else None)
        self.mostrar('parado')

    def mostrar(self, estado: str) -> None:
        self.setIcon(icone(estado))
        self.setToolTip(_DICA[estado])
