from pathlib import Path

import pytest

from sincronizador.motor.mapeamento import Regra, carregar_preset

PRESETS = Path(__file__).parent / 'presets'


def test_preset_base():
    p = carregar_preset(PRESETS / 'teste')
    e = p.entidades['marcas']
    assert e.tabela_destino == 'TB_PROD_MARCA' and e.chave_destino == ['ID_MARCA']
    assert e.campo_alteracao == 'DT_UPGRADE' and e.campos[0].destino == 'PMAR_DESCRICAO'
    assert e.campos[1].calculado is True and e.campos[0].calculado is False
    assert p.regras.pmar_ativo({}, {}) == 'S'


def test_preset_heranca_e_ajustes():
    p = carregar_preset(PRESETS / 'teste_filho',
                        {'entidades': {'marcas': {'campos': {'PMAR_DESCRICAO': {'regra': 'so_inclusao'}}}}})
    assert p.parametros['separador'] == ' / '
    assert p.entidades['marcas'].campos[0].regra is Regra.SO_INCLUSAO
    assert p.regras.__name__.endswith('teste.regras')


def test_ajustes_nao_alteram_o_preset_seguinte():
    carregar_preset(PRESETS / 'teste', {'entidades': {'marcas': {'campos': {'PMAR_DESCRICAO': {'ligado': False}}}}})
    assert carregar_preset(PRESETS / 'teste').entidades['marcas'].campos[0].ligado is True


def test_ajustes_parametros_e_novos_campos():
    novo = {'destino': 'PMAR_X', 'origem': 'X', 'conversao': 'texto', 'regra': 'preenche_vazio'}
    p = carregar_preset(PRESETS / 'teste', {'parametros': {'separador': '-'},
                                            'entidades': {'marcas': {'novos_campos': [novo]}}})
    assert p.parametros['separador'] == '-'
    assert p.entidades['marcas'].campos[-1].regra is Regra.PREENCHE_VAZIO


@pytest.mark.parametrize('ajustes', [
    {'xyz': {}},
    {'entidades': {'nada': {}}},
    {'entidades': {'marcas': {'xyz': 1}}},
    {'entidades': {'marcas': {'campos': {'NADA': {'ligado': False}}}}},
    {'entidades': {'marcas': {'campos': {'PMAR_DESCRICAO': {'xyz': 1}}}}},
])
def test_ajustes_invalidos(ajustes):
    with pytest.raises(ValueError):
        carregar_preset(PRESETS / 'teste', ajustes)
