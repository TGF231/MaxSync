# -*- coding: utf-8 -*-
"""Setas e marcas desenhadas em runtime, na tinta do tema.

O QSS não aceita data URI e o desenho nativo do Qt é preto nos dois temas,
então os poucos ícones de controle são pintados aqui e gravados numa pasta
temporária, um arquivo por paleta: `check`, `check_menu`, `ponto`, `fechar`,
`fechar_hover` e `seta_cima|baixo|direita|esquerda` (com a variante `_off`).

Cada app chama `definir_prefixo("seuapp_icones")` antes da primeira folha de
estilo, para dois programas abertos juntos não trocarem ícones de paleta.
"""

import os
import tempfile

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QPolygonF

PREFIXO = "megui_icones"
_cache = {}


def definir_prefixo(nome):
    global PREFIXO
    PREFIXO = nome or PREFIXO
    _cache.clear()


def _gravar(nome, pixmap):
    pasta = os.path.join(tempfile.gettempdir(), PREFIXO)
    os.makedirs(pasta, exist_ok=True)
    caminho = os.path.join(pasta, nome)
    pixmap.save(caminho, "PNG")
    return caminho.replace("\\", "/")


def _caneta(cor, largura):
    caneta = QPen(QColor(cor))
    caneta.setWidthF(largura)
    caneta.setCapStyle(Qt.PenCapStyle.RoundCap)
    caneta.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return caneta


def _desenhar(tam, pintar):
    pixmap = QPixmap(tam, tam)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pintar(p)
    p.end()
    return pixmap


def _check(tam, cor):
    def pintar(p):
        p.setPen(_caneta(cor, tam * 0.14))
        p.drawPolyline(QPolygonF([QPointF(tam * 0.22, tam * 0.52),
                                  QPointF(tam * 0.42, tam * 0.72),
                                  QPointF(tam * 0.78, tam * 0.28)]))
    return _desenhar(tam, pintar)


_PONTAS = {
    "baixo": ((0.22, 0.38), (0.50, 0.66), (0.78, 0.38)),
    "cima": ((0.22, 0.62), (0.50, 0.34), (0.78, 0.62)),
    "direita": ((0.38, 0.22), (0.66, 0.50), (0.38, 0.78)),
    "esquerda": ((0.62, 0.22), (0.34, 0.50), (0.62, 0.78)),
}


def _seta(tam, cor, direcao):
    def pintar(p):
        p.setPen(_caneta(cor, 1.5))
        p.drawPolyline(QPolygonF([QPointF(tam * x, tam * y)
                                  for x, y in _PONTAS[direcao]]))
    return _desenhar(tam, pintar)


def _ponto(tam, cor):
    """Miolo do botão de opção marcado."""
    def pintar(p):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(cor))
        p.drawEllipse(QPointF(tam / 2, tam / 2), tam * 0.2, tam * 0.2)
    return _desenhar(tam, pintar)


def _fechar(tam, cor):
    """O x do botão de fechar aba, no mesmo traço das setas."""
    def pintar(p):
        p.setPen(_caneta(cor, 1.5))
        a, b = tam * 0.3, tam * 0.7
        p.drawLine(QPointF(a, a), QPointF(b, b))
        p.drawLine(QPointF(b, a), QPointF(a, b))
    return _desenhar(tam, pintar)


def caminhos(paleta):
    """Gera (uma vez por paleta) e devolve os caminhos dos ícones."""
    if paleta.nome in _cache:
        return _cache[paleta.nome]
    n = paleta.nome
    art = {
        "check": _gravar("check_%s.png" % n, _check(14, paleta.on_accent)),
        "check_menu": _gravar("check_menu_%s.png" % n, _check(14, paleta.ink)),
        "ponto": _gravar("ponto_%s.png" % n, _ponto(14, paleta.on_accent)),
        "fechar": _gravar("fechar_%s.png" % n, _fechar(16, paleta.ink2)),
        "fechar_hover": _gravar("fechar_hover_%s.png" % n, _fechar(16, paleta.ink)),
    }
    for direcao in _PONTAS:
        for suf, cor in (("", paleta.ink2), ("_off", paleta.ink3)):
            chave = "seta_%s%s" % (direcao, suf)
            art[chave] = _gravar("%s_%s.png" % (chave, n), _seta(12, cor, direcao))
    _cache[n] = art
    return art
