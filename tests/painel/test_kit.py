from sincronizador.painel.megui import tema
from sincronizador.painel.megui.janela import JanelaMegUI


def test_kit_carrega(qtbot, qapp):
    tema.iniciar(qapp)
    janela = JanelaMegUI('MaxSync', '0.1.0')
    qtbot.addWidget(janela)
    janela.show()
    assert janela.isVisible()
    assert janela.acao_primaria.property('role') == 'acaoPrimaria'
