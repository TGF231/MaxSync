"""Marca do MaxSync: "M" sobre o acento MegUI, em quadrado com raio de cartão."""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPixmap

from sincronizador.painel.megui import tema
from sincronizador.painel.megui.tema_tokens import CLARO, RAIOS

LADOS = (16, 24, 32, 48, 64, 128, 256)
_BASE = 256                       # o raio de cartão vale para o desenho de 256px; escala com o lado


def pintar(lado: int) -> QImage:
    imagem = QImage(lado, lado, QImage.Format.Format_ARGB32)
    imagem.fill(Qt.GlobalColor.transparent)
    p = QPainter(imagem)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(CLARO.accent))
    raio = RAIOS['cartao'] * 4 * lado / _BASE
    p.drawRoundedRect(QRectF(0, 0, lado, lado), raio, raio)
    fonte = QFont(tema.FAMILIA_UI)
    fonte.setWeight(QFont.Weight.Bold)
    fonte.setPixelSize(round(lado * 0.62))
    p.setFont(fonte)
    p.setPen(QColor(CLARO.on_accent))
    p.drawText(QRectF(0, 0, lado, lado), Qt.AlignmentFlag.AlignCenter, 'M')
    p.end()
    return imagem


def icone_app() -> QIcon:
    icone = QIcon()
    for lado in LADOS:
        icone.addPixmap(QPixmap.fromImage(pintar(lado)))
    return icone
