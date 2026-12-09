# -*- coding: utf-8 -*-
"""Diálogo MegUI: sem moldura do Windows, barra própria com título e fechar, arrastável pela barra.

`perguntar()` e `avisar()` substituem QMessageBox, que traz a moldura nativa."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from . import tema
from .janela import BotaoJanela
from .tema_tokens import LAYOUT


class _Barra(QWidget):
    def __init__(self, dialogo, titulo):
        super().__init__(dialogo)
        self.setProperty("role", "barraTitulo")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(LAYOUT["barraTitulo"])
        lay = QHBoxLayout(self)
        lay.setContentsMargins(tema.esp(4), 0, tema.esp(2), 0)
        self.titulo = QLabel(titulo)
        self.titulo.setProperty("role", "app")
        lay.addWidget(self.titulo)
        lay.addStretch(1)
        fechar = BotaoJanela("fechar", "Fechar", self)
        fechar.clicked.connect(dialogo.reject)
        lay.addWidget(fechar)

    def mousePressEvent(self, evento):
        if evento.button() == Qt.MouseButton.LeftButton and self.window().windowHandle():
            self.window().windowHandle().startSystemMove()


class DialogoMegUI(QDialog):
    """Ponha o conteúdo em `self.corpo` (QVBoxLayout com as margens do kit)."""

    def __init__(self, titulo, parent=None):
        super().__init__(parent)
        self.setWindowTitle(titulo)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)   # só o cartão arredondado pinta
        self.setProperty("role", "dialogo")
        self.setMinimumWidth(LAYOUT["painelContexto"]["max"])
        moldura = QFrame(self)
        moldura.setProperty("role", "cartao")
        externo = QVBoxLayout(self)
        externo.setContentsMargins(0, 0, 0, 0)
        externo.addWidget(moldura)
        lay = QVBoxLayout(moldura)
        lay.setContentsMargins(1, 1, 1, 1)                  # a borda do cartão fica à vista em volta da barra
        lay.setSpacing(0)
        self._barra = _Barra(self, titulo)
        self.barra_titulo = self._barra.titulo
        lay.addWidget(self._barra)
        self.corpo = QVBoxLayout()
        self.corpo.setContentsMargins(tema.esp(6), tema.esp(2), tema.esp(6), tema.esp(6))
        self.corpo.setSpacing(tema.esp(3))
        lay.addLayout(self.corpo)

    def botoes(self, *pares):
        """(texto, ao_clicar, primario) da esquerda para a direita, alinhados à direita; devolve os botões."""
        criados = []
        linha = QHBoxLayout()
        linha.addStretch(1)
        for texto, ao_clicar, primario in pares:
            b = QPushButton(texto)
            if primario:
                b.setProperty("role", "acaoPrimaria")
                b.setDefault(True)
            b.clicked.connect(ao_clicar)
            linha.addWidget(b)
            criados.append(b)
        self.corpo.addLayout(linha)
        return criados


def _mensagem(parent, titulo, texto):
    """Texto longo rola: a altura fica limitada à metade da tela e o botão continua à vista."""
    d = DialogoMegUI(titulo, parent)
    rotulo = QLabel(texto)
    rotulo.setWordWrap(True)
    rotulo.setMaximumWidth(LAYOUT["painelContexto"]["min"] * 2)
    rolagem = QScrollArea()
    rolagem.setWidgetResizable(True)
    rolagem.setFrameShape(QScrollArea.Shape.NoFrame)
    rolagem.setWidget(rotulo)
    tela = (parent.screen() if parent is not None else None) or QApplication.primaryScreen()
    limite = tela.availableGeometry().height() // 2
    rolagem.setMaximumHeight(limite)
    rolagem.setMinimumHeight(min(rotulo.sizeHint().height(), limite))
    d.corpo.addWidget(rolagem)
    return d


def montar_pergunta(parent, titulo, texto, sim="Sim", nao="Não", perigoso=False):
    """`perigoso`: Enter responde Não; a ação continua sendo o botão de acento."""
    d = _mensagem(parent, titulo, texto)
    botao_nao, botao_sim = d.botoes((nao, d.reject, False), (sim, d.accept, True))
    if perigoso:
        botao_sim.setDefault(False)
        botao_sim.setAutoDefault(False)
        botao_nao.setDefault(True)
        botao_nao.setFocus()
    return d


def perguntar(parent, titulo, texto, sim="Sim", nao="Não", perigoso=False):
    return montar_pergunta(parent, titulo, texto, sim, nao, perigoso).exec() == QDialog.DialogCode.Accepted


def montar_aviso(parent, titulo, texto):
    d = _mensagem(parent, titulo, texto)
    d.botoes(("OK", d.accept, True))
    return d


def avisar(parent, titulo, texto):
    montar_aviso(parent, titulo, texto).exec()
