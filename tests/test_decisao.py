from decimal import Decimal

from sincronizador.motor.decisao import decidir
from sincronizador.motor.mapeamento import Campo, Regra

PREVALECE, PREENCHE_VAZIO, SO_INCLUSAO = Regra.PREVALECE, Regra.PREENCHE_VAZIO, Regra.SO_INCLUSAO


def c(destino, regra, ligado=True):
    return Campo(destino=destino, origem=None, conversao='texto', params={}, ligado=ligado, regra=regra)


def test_decidir_inclusao_grava_tudo_ligado():
    assert decidir([c('A', PREVALECE), c('B', SO_INCLUSAO), c('C', PREVALECE, ligado=False)],
                   {'A': 1, 'B': 2, 'C': 3}, None) == {'A': 1, 'B': 2}


def test_decidir_alteracao():
    campos = [c('A', PREVALECE), c('B', SO_INCLUSAO), c('V', PREENCHE_VAZIO), c('W', PREENCHE_VAZIO)]
    assert decidir(campos, {'A': 2, 'B': 9, 'V': 'x', 'W': 'y'},
                   {'A': 1, 'B': 1, 'V': None, 'W': 'z'}) == {'A': 2, 'V': 'x'}
    assert decidir([c('A', PREVALECE)], {'A': Decimal('35.00')}, {'A': 35}) == {}


def test_decidir_preenche_vazio_nao_grava_vazio_e_desligado_nao_grava():
    campos = [c('V', PREENCHE_VAZIO), c('A', PREVALECE, ligado=False)]
    assert decidir(campos, {'V': '  ', 'A': 5}, {'V': '', 'A': 1}) == {}


def test_decidir_inclusao_omite_campo_ausente_do_desejado():
    assert decidir([c('A', PREVALECE), c('B', PREVALECE)], {'A': 1}, None) == {'A': 1}
