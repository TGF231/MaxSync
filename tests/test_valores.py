from decimal import Decimal

from sincronizador.motor.valores import igual, texto_dbf, vazio


def test_igual():
    assert igual('ABC  ', 'ABC') and igual(35, Decimal('35.00')) and igual('', None)
    assert igual(b'texto \xe7', 'texto ç') and not igual('1', 1) and not igual(Decimal('1.5'), 1)


def test_vazio():
    assert vazio(None) and vazio('') and vazio('  ') and not vazio(0) and not vazio('a')


def test_texto_dbf():
    assert texto_dbf('AÇÚCAR'.encode('cp1252')) == 'AÇÚCAR'
    assert texto_dbf('AÇÚCAR'.encode('utf-8')) == 'AÇÚCAR'
    assert texto_dbf(b'  ABC   ') == 'ABC' and texto_dbf(b'   ') == ''
