import struct

from ferramentas import gerar_icone
from sincronizador.painel import app as modulo
from sincronizador.painel import marca


def test_icone_tem_todos_os_tamanhos(tmp_path, qapp):
    destino = tmp_path / 'm.ico'
    assert gerar_icone.gerar(destino) == [16, 24, 32, 48, 64, 128, 256]
    reservado, tipo, quantos = struct.unpack('<HHH', destino.read_bytes()[:6])
    assert (reservado, tipo, quantos) == (0, 1, 7)


def test_marca_desenha_em_todos_os_tamanhos(qapp):
    icone = marca.icone_app()
    assert not icone.isNull()
    assert sorted(s.width() for s in icone.availableSizes()) == [16, 24, 32, 48, 64, 128, 256]


def test_configurar_poe_o_icone_no_aplicativo(qapp, monkeypatch):
    monkeypatch.setattr(modulo, 'tema_salvo', lambda: False)
    modulo.configurar(qapp)
    assert not qapp.windowIcon().isNull()
    assert qapp.applicationName() == 'MaxSync'
