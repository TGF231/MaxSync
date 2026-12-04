from datetime import date, datetime
from decimal import Decimal

from sincronizador.motor.conversoes import CONVERSOES, converter


def test_conversoes():
    assert converter('texto', '  ABC  ') == 'ABC' and converter('texto', '   ') is None
    assert converter('numero', 12.5) == Decimal('12.5') and converter('numero', None) is None
    assert converter('codigo_zeros', 60, {'n': 2}) == '60' and converter('codigo_zeros', 0, {'n': 2}) == '00'
    assert converter('so_digitos', '12.345.678/0001-90') == '12345678000190'
    assert converter('data_hora', '20261203102315') == datetime(2026, 12, 3, 10, 23, 15)
    assert converter('data_hora', 'xx') is None
    assert converter('sim_nao', True) == 'S' and converter('sim_nao', None) == 'N'
    assert converter('depara', 7, {'tabela': {'7': 'U'}, 'padrao': 'N'}) == 'U'
    assert converter('depara', 99, {'tabela': {'7': 'U'}, 'padrao': 'N'}) == 'N'
    assert converter('constante', 'qualquer', {'valor': 'S'}) == 'S'


def test_chaves():
    assert set(CONVERSOES) == {'texto', 'numero', 'inteiro', 'codigo_zeros', 'so_digitos',
                               'data', 'data_hora', 'sim_nao', 'depara', 'constante'}


def test_numero_inteiro_data():
    assert converter('numero', '  ') is None and converter('numero', 'abc') is None
    assert converter('inteiro', '7') == 7 and converter('inteiro', None) is None
    assert converter('data', date(2026, 12, 3)) == date(2026, 12, 3)
    assert converter('data', '20261203') == date(2026, 12, 3)
    assert converter('data', 'xx') is None and converter('data', None) is None
    assert converter('so_digitos', None) is None


def test_conversao_desconhecida():
    import pytest
    with pytest.raises(KeyError):
        converter('nao_existe', 1)


def test_texto_bytes_sem_perda():
    assert converter('texto', b'a\x81b ') == 'a\x81b'


def test_numero_nao_finito_e_vazio():
    for v in ('NaN', 'nan', 'Infinity', '-inf', Decimal('NaN'), Decimal('Infinity'), float('nan')):
        assert converter('numero', v) is None
        assert converter('inteiro', v) is None


def test_inteiro_com_casas_arredonda_meio_para_cima():
    assert converter('inteiro', Decimal('2.5')) == 3
    assert converter('inteiro', Decimal('2.499')) == 2
    assert converter('inteiro', '-2.5') == -3
    assert converter('inteiro', Decimal('7.000')) == 7
