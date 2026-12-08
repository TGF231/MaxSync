from PySide6.QtWidgets import QCheckBox, QLineEdit, QPlainTextEdit

from sincronizador.motor.agendador import carregar_perfil
from sincronizador.painel.janela import JanelaPrincipal


def _aba(qtbot, criar_perfil, **extra):
    criar_perfil(**extra)
    j = JanelaPrincipal(servico=lambda: 'rodando')
    qtbot.addWidget(j)
    j.abas.setCurrentIndex(2)
    return j, j.paginas[2]


def test_formulario_dos_parametros_tela(qtbot, criar_perfil):
    j, aba = _aba(qtbot, criar_perfil)
    assert aba.rotulo == 'Regras' and aba.acao == 'Salvar'
    assert isinstance(aba.campos['barras_ignorar_zeros'], QCheckBox)
    assert not aba.campos['barras_ignorar_zeros'].isChecked()
    assert isinstance(aba.campos['separador_referencia'], QLineEdit)
    assert aba.campos['separador_referencia'].text() == ' / '
    assert isinstance(aba.campos['codigos_nao_similar'], QPlainTextEdit)
    assert aba.campos['codigos_nao_similar'].toPlainText().splitlines() == ['SEM GTIN', '12345']


def test_salvar_grava_ajuste(qtbot, criar_perfil):
    j, aba = _aba(qtbot, criar_perfil, ajustes={'parametros': {'separador_referencia': ' - '}})
    assert aba.campos['separador_referencia'].text() == ' - '
    aba.campos['barras_ignorar_zeros'].setChecked(True)
    aba.campos['separador_referencia'].setText(' / ')          # igual ao padrão: sai dos ajustes
    aba.executar_acao()
    assert carregar_perfil('loja').ajustes == {'parametros': {'barras_ignorar_zeros': True}}
    assert [x['tipo'] for x in j.estado().pedidos_abertos()] == ['recarregar']
    assert aba.mensagem.text() == 'Regras salvas.'


def test_parametro_sem_descricao_nao_aparece(qtbot, criar_perfil):
    j, aba = _aba(qtbot, criar_perfil)
    assert 'empresa' not in aba.campos and 'marca_por_produto' not in aba.campos
