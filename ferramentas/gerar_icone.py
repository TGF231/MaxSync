"""Grava o ícone do MaxSync (.ico com PNG em cada tamanho) para os EXEs e o instalador."""
import struct
import sys
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtGui import QGuiApplication

from sincronizador.painel import marca


def _png(lado: int) -> bytes:
    dados = QByteArray()
    buf = QBuffer(dados)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    marca.pintar(lado).save(buf, 'PNG')
    return bytes(dados)


def gerar(destino: Path) -> list[int]:
    if QGuiApplication.instance() is None:
        gerar._app = QGuiApplication([])
    from sincronizador.painel.megui import tema
    tema.carregar_fontes()
    imagens = [(lado, _png(lado)) for lado in marca.LADOS]
    cabecalho = struct.pack('<HHH', 0, 1, len(imagens))
    deslocamento = 6 + 16 * len(imagens)
    diretorio, corpo = b'', b''
    for lado, png in imagens:
        b = 0 if lado >= 256 else lado
        diretorio += struct.pack('<BBBBHHII', b, b, 0, 0, 1, 32, len(png), deslocamento + len(corpo))
        corpo += png
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(cabecalho + diretorio + corpo)
    return list(marca.LADOS)


if __name__ == '__main__':
    print(gerar(Path(sys.argv[1])))
