from PySide6.QtCore import Qt

from sincronizador.motor.agendador import carregar_perfil
from sincronizador.motor.mapeamento import Regra, carregar_preset
from sincronizador.painel.janela import JanelaPrincipal
from sincronizador.raiz import localizar_preset


def _aba(qtbot, criar_perfil, exemplos=None, **extra):
    criar_perfil(**extra)
    j = JanelaPrincipal(servico=lambda: 'rodando')
    qtbot.addWidget(j)
    aba = j.paginas[1]
    aba.buscar_exemplos = lambda perfil, ent: exemplos or []
    j.abas.setCurrentIndex(1)
    aba.cadastro.setCurrentText('marcas')
    return j, aba


def _linha(aba, destino):
    return next(r for r in range(aba.grade.rowCount()) if aba.grade.item(r, 0).text() == destino)


def test_editar_regra_grava_ajuste(qtbot, criar_perfil):
    j, aba = _aba(qtbot, criar_perfil)
    r = _linha(aba, 'PMAR_DESCRICAO')
    aba.grade.cellWidget(r, 3).setCurrentIndex(aba.grade.cellWidget(r, 3).findData('so_inclusao'))
    p = carregar_perfil('loja')
    assert p.ajustes == {'entidades': {'marcas': {'campos': {'PMAR_DESCRICAO': {'regra': 'so_inclusao'}}}}}
    assert [x['tipo'] for x in j.estado().pedidos_abertos()] == ['recarregar']


def test_restaurar_padrao_remove_ajuste(qtbot, criar_perfil):
    ajustes = {'entidades': {'marcas': {'campos': {'PMAR_DESCRICAO': {'ligado': False}}}}}
    j, aba = _aba(qtbot, criar_perfil, ajustes=ajustes)
    r = _linha(aba, 'PMAR_DESCRICAO')
    assert aba.grade.item(r, 4).checkState() == Qt.CheckState.Unchecked
    aba.grade.selectRow(r)
    aba.restaurar_campo()
    assert carregar_perfil('loja').ajustes == {}
    assert aba.grade.item(_linha(aba, 'PMAR_DESCRICAO'), 4).checkState() == Qt.CheckState.Checked


def test_desligar_e_religar_volta_ao_padrao(qtbot, criar_perfil):
    j, aba = _aba(qtbot, criar_perfil)
    r = _linha(aba, 'PMAR_DESCRICAO')
    aba.grade.item(r, 4).setCheckState(Qt.CheckState.Unchecked)
    assert carregar_perfil('loja').ajustes['entidades']['marcas']['campos']['PMAR_DESCRICAO'] == {'ligado': False}
    aba.grade.item(_linha(aba, 'PMAR_DESCRICAO'), 4).setCheckState(Qt.CheckState.Checked)
    assert carregar_perfil('loja').ajustes == {}


def test_campo_calculado_so_regra_e_ligado(qtbot, criar_perfil):
    j, aba = _aba(qtbot, criar_perfil)
    r = _linha(aba, 'PMAR_DESCRICAO')
    assert aba.grade.item(r, 1).text() == 'calculado pelo preset'
    assert not aba.grade.cellWidget(r, 2).isEnabled()
    assert aba.grade.cellWidget(r, 3).isEnabled()


def test_ajuste_muda_o_proximo_ciclo(qtbot, criar_perfil):
    j, aba = _aba(qtbot, criar_perfil)
    r = _linha(aba, 'PMAR_DESCRICAO')
    aba.grade.cellWidget(r, 3).setCurrentIndex(aba.grade.cellWidget(r, 3).findData('so_inclusao'))
    p = carregar_perfil('loja')
    campo = next(c for c in carregar_preset(localizar_preset(p.preset), p.ajustes).entidades['marcas'].campos
                 if c.destino == 'PMAR_DESCRICAO')
    assert campo.regra == Regra.SO_INCLUSAO


def test_exemplos_na_grade(qtbot, criar_perfil):
    ex = [{'chave': (2,), 'id': 7, 'origem': {'PMAR_DESCRICAO': 'bosch'},
           'convertido': {'PMAR_DESCRICAO': 'BOSCH'}, 'destino': {'PMAR_DESCRICAO': 'Bosch'}}]
    j, aba = _aba(qtbot, criar_perfil, exemplos=ex)
    qtbot.waitUntil(lambda: aba.grade.horizontalHeaderItem(5).text() == 'Registro 2', timeout=3000)
    assert aba.grade.item(_linha(aba, 'PMAR_DESCRICAO'), 5).text() == 'bosch → BOSCH → Bosch'
