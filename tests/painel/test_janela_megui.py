from PySide6.QtCore import QSettings

from sincronizador.painel.megui import tema
from sincronizador.painel.megui.janela import JanelaMegUI


def _janela(qtbot, qapp):
    tema.iniciar(qapp)
    j = JanelaMegUI('MaxSync', '0.1.0')
    qtbot.addWidget(j)
    return j


def test_botao_tema_vem_antes_do_minimizar(qtbot, qapp, monkeypatch):
    monkeypatch.delenv('MEGUI_BARRA_NATIVA', raising=False)
    j = _janela(qtbot, qapp)
    assert [b.tipo for b in j.barra.botoes] == ['tema', 'minimizar', 'maximizar', 'fechar']


def test_alternar_tema_troca_e_avisa(qtbot, qapp):
    j = _janela(qtbot, qapp)
    assert j.barra.botoes[0].toolTip() == 'Tema escuro'
    with qtbot.waitSignal(j.tema_trocado) as s:
        j.barra.botoes[0].click()
    assert s.args == [True] and tema.e_escuro()
    assert j.barra.botoes[0].toolTip() == 'Tema claro'
    j.alternar_tema()
    assert not tema.e_escuro()


def test_botao_tema_existe_com_barra_nativa(qtbot, qapp, monkeypatch):
    monkeypatch.setenv('MEGUI_BARRA_NATIVA', '1')
    j = _janela(qtbot, qapp)
    assert [b.tipo for b in j.barra.botoes] == ['tema']


def test_tema_salvo_volta_na_abertura(qtbot, qapp, tmp_path, monkeypatch):
    from sincronizador.painel import app as modulo
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    monkeypatch.setattr(modulo, 'FORMATO_PREFERENCIAS', QSettings.Format.IniFormat)
    tema.iniciar(qapp)
    modulo.salvar_tema(True)
    assert modulo.tema_salvo() is True
    modulo.salvar_tema(False)
    assert modulo.tema_salvo() is False
