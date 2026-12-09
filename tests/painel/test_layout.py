from PySide6.QtWidgets import QLabel, QScrollArea

from sincronizador.painel.janela import JanelaPrincipal
from sincronizador.painel.megui import tema
from sincronizador.painel.megui.tema_tokens import LAYOUT


def _janela(qtbot, criar_perfil):
    criar_perfil()
    j = JanelaPrincipal(servico=lambda: 'parado')
    qtbot.addWidget(j)
    j.resize(1200, 760)
    j.show()
    return j


def test_margens_laterais_alinham_com_titulo_e_abas(qtbot, criar_perfil):
    j = _janela(qtbot, criar_perfil)
    for pagina in j.paginas:
        m = pagina.lay.contentsMargins()
        assert (m.left(), m.right()) == (tema.esp(4), tema.esp(4)), type(pagina).__name__


def test_conexao_rola_e_reserva_espaco_da_acao(qtbot, criar_perfil):
    j = _janela(qtbot, criar_perfil)
    aba = next(p for p in j.paginas if p.rotulo == 'Conexão')
    rolagem = aba.findChild(QScrollArea)
    assert rolagem is not None
    assert rolagem.widget().layout().contentsMargins().bottom() == LAYOUT['acaoFlutuante']['reservaFim']


def test_rotulos_das_regras_nao_cortam(qtbot, criar_perfil):
    j = _janela(qtbot, criar_perfil)
    j.abas.setCurrentIndex(2)
    qtbot.wait(50)
    aba = j.paginas[2]
    rotulos = [w for w in aba.findChildren(QLabel) if w.property('role') == 'rotuloCampo']
    assert rotulos
    for r in rotulos:
        assert r.height() >= r.heightForWidth(r.width()), r.text()


def test_acao_primaria_compacta_no_canto_mesmo_em_janela_estreita(qtbot, criar_perfil):
    j = _janela(qtbot, criar_perfil)
    j.resize(750, 530)
    qtbot.wait(50)
    area, acao = j.area, j.acao_primaria
    margem = LAYOUT['acaoFlutuante']['margem']
    assert acao.width() < area.width() / 2
    assert acao.geometry().right() == area.width() - margem - 1


def test_combo_abre_lista_abaixo_com_cantos_transparentes(qtbot, criar_perfil):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QComboBox, QStyle
    j = _janela(qtbot, criar_perfil)
    combo = j.findChild(QComboBox)
    assert combo.style().styleHint(QStyle.StyleHint.SH_ComboBox_Popup, None, combo) == 0
    assert combo.view().window().testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
