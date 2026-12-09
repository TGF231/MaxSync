# -*- coding: utf-8 -*-
"""Esqueleto MegUI: BarraTitulo 44 → FaixaAbas 44 → conteúdo → Rodape 28.

A janela é sem moldura do Windows e usa startSystemMove/startSystemResize,
que mantêm o Aero Snap. `<ESCOTILHA>=1` no ambiente devolve a moldura nativa
(a barra continua desenhando título e contexto, sem os botões de janela).
"""

import math
import os

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QLineEdit,
                               QMainWindow, QPushButton, QStackedWidget,
                               QStyle, QStyleOptionToolButton, QTabBar,
                               QToolButton, QVBoxLayout, QWidget)

from . import tema
from .tema_tokens import LAYOUT

BORDA_REDIM = tema.esp(1) + tema.esp("meio")   # faixa de 6px nas bordas


class BotaoJanela(QToolButton):
    """Tema, minimizar, maximizar, fechar: fundo pelo QSS, traço pintado no tema."""

    def __init__(self, tipo, rotulo, parent=None):
        super().__init__(parent)
        self.tipo = tipo
        self.setToolTip(rotulo)
        self.setAccessibleName(rotulo)
        self.setProperty("role", "botaoJanela")
        self.setProperty("perigo", tipo == "fechar")
        lado = LAYOUT["barraTitulo"] - tema.esp(3)
        self.setFixedSize(lado, lado)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def paintEvent(self, _evento):
        p = QPainter(self)
        opc = QStyleOptionToolButton()
        self.initStyleOption(opc)
        opc.text, opc.icon = "", QIcon()
        self.style().drawComplexControl(QStyle.ComplexControl.CC_ToolButton, opc, p, self)
        paleta = tema.atual()
        if self.underMouse():
            cor = paleta.on_accent if self.tipo == "fechar" else paleta.ink
        else:
            cor = paleta.ink2
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(cor), 1.0))
        c = QPointF(self.width() / 2, self.height() / 2)
        m = tema.esp(1) + 1                                    # meio-lado de 10px
        if self.tipo == "tema":
            if tema.e_escuro():                                   # sol: tema escuro ativo
                r = m / 2
                p.drawEllipse(c, r, r)
                for k in range(8):
                    d = QPointF(math.cos(k * math.pi / 4), math.sin(k * math.pi / 4))
                    p.drawLine(c + d * (r + 2), c + d * m)
            else:                                                 # lua: tema claro ativo
                r = m * 0.8
                caminho = QPainterPath()
                caminho.addEllipse(c, r, r)
                recorte = QPainterPath()
                recorte.addEllipse(QPointF(c.x() + r * 0.55, c.y() - r * 0.45), r * 0.8, r * 0.8)
                p.drawPath(caminho.subtracted(recorte))
        elif self.tipo == "minimizar":
            p.drawLine(QPointF(c.x() - m, c.y()), QPointF(c.x() + m, c.y()))
        elif self.tipo == "maximizar":
            p.drawRect(QRectF(c.x() - m + 0.5, c.y() - m + 0.5, 2 * m - 1, 2 * m - 1))
        else:
            p.drawLine(QPointF(c.x() - m, c.y() - m), QPointF(c.x() + m, c.y() + m))
            p.drawLine(QPointF(c.x() + m, c.y() - m), QPointF(c.x() - m, c.y() + m))
        p.end()


class FaixaAbas(QTabBar):
    """Abas com largura do rótulo em negrito: a aba selecionada não engorda e não empurra as vizinhas."""

    def tabSizeHint(self, indice):
        tam = super().tabSizeHint(indice)
        negrito = QFont(self.font())
        negrito.setWeight(QFont.Weight(tema.PESO_FORTE))
        largura = QFontMetrics(negrito).horizontalAdvance(self.tabText(indice))
        largura += 2 * tema.esp(4) + 2 + tema.esp(1)     # padding, borda e margin-right da folha
        tam.setWidth(largura)
        return tam

    def minimumTabSizeHint(self, indice):
        return self.tabSizeHint(indice)


class BarraTitulo(QWidget):
    def __init__(self, janela, app_nome, nativa):
        super().__init__(janela)
        self._janela = janela
        self.setProperty("role", "barraTitulo")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(LAYOUT["barraTitulo"])
        lay = QHBoxLayout(self)
        lay.setContentsMargins(tema.esp(4), 0, tema.esp(2), 0)
        lay.setSpacing(tema.esp(3))

        self.app = QLabel(app_nome)
        self.app.setProperty("role", "app")
        self.contexto = QLabel()
        self.contexto.setProperty("role", "contexto")
        lay.addWidget(self.app)
        lay.addWidget(self.contexto)
        self._lay_marcas = QHBoxLayout()
        self._lay_marcas.setSpacing(tema.esp(2))
        lay.addLayout(self._lay_marcas)
        lay.addStretch(1)

        self.busca = QLineEdit()
        self.busca.setClearButtonEnabled(True)
        self.busca.setFixedWidth(LAYOUT["painelContexto"]["min"])
        self.busca.hide()
        lay.addWidget(self.busca)

        self.botoes = []
        b = BotaoJanela("tema", janela.rotulo_tema(), self)
        b.clicked.connect(janela.alternar_tema)
        lay.addWidget(b)
        self.botoes.append(b)
        if not nativa:
            for tipo, rotulo, acao in (("minimizar", "Minimizar", janela.showMinimized),
                                       ("maximizar", "Maximizar", janela.alternar_maximizar),
                                       ("fechar", "Fechar", janela.close)):
                b = BotaoJanela(tipo, rotulo, self)
                b.clicked.connect(acao)
                lay.addWidget(b)
                self.botoes.append(b)

    def definir_contexto(self, texto, marcas=()):
        self.contexto.setText(texto)
        while self._lay_marcas.count():
            self._lay_marcas.takeAt(0).widget().deleteLater()
        for rotulo in marcas:
            m = QLabel(rotulo)
            m.setProperty("role", "marca")
            m.setFixedHeight(tema.px("dica") + tema.esp(2) + 2)
            self._lay_marcas.addWidget(m, 0, Qt.AlignmentFlag.AlignVCenter)

    def mousePressEvent(self, evento):
        if evento.button() == Qt.MouseButton.LeftButton and not self._janela.nativa:
            self.window().windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, evento):
        if evento.button() == Qt.MouseButton.LeftButton and not self._janela.nativa:
            self._janela.alternar_maximizar()


class Rodape(QWidget):
    def __init__(self, versao, parent=None):
        super().__init__(parent)
        self.setProperty("role", "rodape")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(LAYOUT["rodape"])
        lay = QHBoxLayout(self)
        lay.setContentsMargins(tema.esp(4), 0, tema.esp(4), 0)
        lay.setSpacing(tema.esp(4))
        self.estado = QLabel()
        self.contagem = QLabel()
        self.contagem.setProperty("role", "mono")
        self.versao = QLabel("versão " + versao)
        self.versao.setProperty("role", "mono")
        lay.addWidget(self.estado, 1)
        lay.addWidget(self.contagem)
        lay.addWidget(self.versao)


class AreaConteudo(QWidget):
    """Hospeda as páginas e a ação primária flutuante no canto inferior direito."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.pilha = QStackedWidget()
        lay.addWidget(self.pilha)
        self.acao = QPushButton(self)
        self.acao.setProperty("role", "acaoPrimaria")
        self.acao.setCursor(Qt.CursorShape.PointingHandCursor)

    def resizeEvent(self, evento):
        super().resizeEvent(evento)
        self.posicionar_acao()

    def posicionar_acao(self):
        margem = LAYOUT["acaoFlutuante"]["margem"]
        self.acao.adjustSize()
        alt = LAYOUT["acaoFlutuante"]["tamanho"]
        if self.width() < LAYOUT["virada"]["largura"]:            # retrato
            larg = self.width() - 2 * margem
        else:
            larg = max(self.acao.sizeHint().width(), alt * 3)
        self.acao.setGeometry(self.width() - margem - larg,
                              self.height() - margem - alt, larg, alt)
        self.acao.raise_()


class JanelaMegUI(QMainWindow):
    """Janela base: chame adicionar_aba() e ligue `acao_primaria`; `tema_trocado(escuro)` avisa a troca de tema."""

    tema_trocado = Signal(bool)

    def __init__(self, app_nome, versao, escotilha="MEGUI_BARRA_NATIVA"):
        super().__init__()
        self.nativa = os.environ.get(escotilha) == "1"
        self.setWindowTitle(app_nome)
        if not self.nativa:
            self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
            QApplication.instance().installEventFilter(self)

        raiz = QWidget()
        lay = QVBoxLayout(raiz)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.barra = BarraTitulo(self, app_nome, self.nativa)
        self.abas = FaixaAbas()
        self.abas.setExpanding(False)
        self.abas.setDrawBase(False)
        faixa = QWidget()
        faixa.setFixedHeight(LAYOUT["faixaAbas"])
        lay_faixa = QHBoxLayout(faixa)
        lay_faixa.setContentsMargins(tema.esp(4), 0, tema.esp(4), 0)
        lay_faixa.addWidget(self.abas)
        lay_faixa.addStretch(1)

        self.area = AreaConteudo()
        self.acao_primaria = self.area.acao
        self.rodape = Rodape(versao)

        lay.addWidget(self.barra)
        lay.addWidget(faixa)
        lay.addWidget(self.area, 1)
        lay.addWidget(self.rodape)
        self.setCentralWidget(raiz)

        self._buscas = []          # placeholder da busca por aba (None = sem busca)
        self.abas.currentChanged.connect(self._ao_trocar_aba)

    # ---------------------------------------------------------------- abas
    def adicionar_aba(self, rotulo, pagina, busca=None):
        self.area.pilha.addWidget(pagina)
        self._buscas.append(busca)
        self.abas.addTab(rotulo)

    def _ao_trocar_aba(self, indice):
        # a aba ativa fica em negrito: sem remedir, o texto corta e surgem setas de rolagem
        QApplication.sendEvent(self.abas, QEvent(QEvent.Type.StyleChange))
        self.area.pilha.setCurrentIndex(indice)
        busca = self._buscas[indice]
        self.barra.busca.setVisible(busca is not None)
        if busca:
            self.barra.busca.setPlaceholderText(busca)
            self.barra.busca.setAccessibleName(busca)
        self.ao_trocar_aba(indice)

    def ao_trocar_aba(self, indice):
        """Gancho para a subclasse."""

    # ---------------------------------------------------------------- tema
    def aplicar_tema(self, escuro):
        tema.definir_escuro(escuro)
        QApplication.instance().setStyleSheet(tema.folha_estilo())
        tema.brilho_acao(self.acao_primaria)
        botao = self.barra.botoes[0]
        botao.setToolTip(self.rotulo_tema())
        botao.setAccessibleName(self.rotulo_tema())
        botao.update()
        self.ao_trocar_tema()

    @staticmethod
    def rotulo_tema():
        return "Tema claro" if tema.e_escuro() else "Tema escuro"

    def alternar_tema(self):
        self.aplicar_tema(not tema.e_escuro())
        self.tema_trocado.emit(tema.e_escuro())

    def ao_trocar_tema(self):
        """Gancho: repinte aqui o que o QSS não alcança (cor de item, sombra)."""

    # --------------------------------------------------- janela sem moldura
    def alternar_maximizar(self):
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def _bordas(self, pos):
        if self.isMaximized() or self.isFullScreen():
            return Qt.Edge(0)
        b, r = BORDA_REDIM, self.rect()
        bordas = Qt.Edge(0)
        if pos.x() <= b:
            bordas |= Qt.Edge.LeftEdge
        if pos.x() >= r.width() - b:
            bordas |= Qt.Edge.RightEdge
        if pos.y() <= b:
            bordas |= Qt.Edge.TopEdge
        if pos.y() >= r.height() - b:
            bordas |= Qt.Edge.BottomEdge
        return bordas

    _CURSORES = {
        Qt.Edge.LeftEdge: Qt.CursorShape.SizeHorCursor,
        Qt.Edge.RightEdge: Qt.CursorShape.SizeHorCursor,
        Qt.Edge.TopEdge: Qt.CursorShape.SizeVerCursor,
        Qt.Edge.BottomEdge: Qt.CursorShape.SizeVerCursor,
    }

    def eventFilter(self, obj, evento):
        tipo = evento.type()
        if tipo in (QEvent.Type.MouseMove, QEvent.Type.MouseButtonPress) \
                and isinstance(obj, QWidget) and obj.window() is self:
            pos = self.mapFromGlobal(evento.globalPosition().toPoint())
            bordas = self._bordas(pos)
            if tipo == QEvent.Type.MouseMove and evento.buttons() == Qt.MouseButton.NoButton:
                if bordas == Qt.Edge(0):
                    if self.testAttribute(Qt.WidgetAttribute.WA_SetCursor):
                        self.unsetCursor()
                else:
                    diag = {Qt.Edge.LeftEdge | Qt.Edge.TopEdge, Qt.Edge.RightEdge | Qt.Edge.BottomEdge}
                    anti = {Qt.Edge.RightEdge | Qt.Edge.TopEdge, Qt.Edge.LeftEdge | Qt.Edge.BottomEdge}
                    if bordas in diag:
                        self.setCursor(Qt.CursorShape.SizeFDiagCursor)
                    elif bordas in anti:
                        self.setCursor(Qt.CursorShape.SizeBDiagCursor)
                    else:
                        self.setCursor(self._CURSORES.get(bordas, Qt.CursorShape.ArrowCursor))
            elif tipo == QEvent.Type.MouseButtonPress and bordas != Qt.Edge(0) \
                    and evento.button() == Qt.MouseButton.LeftButton:
                self.windowHandle().startSystemResize(bordas)
                return True
        return super().eventFilter(obj, evento)
