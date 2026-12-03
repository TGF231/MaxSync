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


def test_igual_bytes_exato():
    assert igual(b'\x00\x81ab', b'\x00\x81ab')
    assert not igual(b'a\x81b', b'a\x8db')
    assert not igual(b'ab', b'ab ') and not igual(b'ab\n', b'ab')
    assert igual(b'a\x81b', 'a\x81b') and not igual(b'a\x81b', 'a\x8db')
    assert igual(None, b'  ') and igual(b'', None)


def test_igual_bytes_vazios():
    assert igual(b'', b'  ') and igual(b'  ', None)
    assert not igual(b'a\x81', b'a\x8d')


def test_canonico_segue_igual():
    from decimal import Decimal
    from sincronizador.motor.valores import canonico
    assert canonico('789A   ') == canonico('789A') == '789A'
    assert canonico(Decimal('35')) == canonico(35) == canonico(35.0) == 35
    assert canonico(Decimal('1.50')) == canonico(1.5) and canonico(1.5) != canonico(2)
    assert canonico(b'ABC ') == 'ABC'
    assert canonico('') is canonico('   ') is canonico(None) is None
    assert canonico(35) != canonico('35')  # número x texto é diferente, como em igual()
    assert canonico(True) is True
