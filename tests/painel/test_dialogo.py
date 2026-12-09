from datetime import date

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QPushButton

from sincronizador.painel.login import DialogoSenha
from sincronizador.painel.megui import tema
from sincronizador.painel.megui.dialogo import DialogoMegUI, avisar, perguntar


def _sem_moldura(w):
    return bool(w.windowFlags() & Qt.WindowType.FramelessWindowHint)


def test_dialogo_de_senha_sem_moldura_nativa(qtbot, qapp):
    tema.iniciar(qapp)
    d = DialogoSenha(date(2026, 12, 8)); qtbot.addWidget(d)
    assert isinstance(d, DialogoMegUI) and _sem_moldura(d)
    assert d.barra_titulo.text() == 'Acesso ao painel'


def _clicar_quando_abrir(rotulo):
    def clicar():
        for w in QApplication.topLevelWidgets():
            if isinstance(w, DialogoMegUI) and w.isVisible():
                assert _sem_moldura(w)
                next(b for b in w.findChildren(QPushButton) if b.text() == rotulo).click()
                return
        QTimer.singleShot(20, clicar)
    QTimer.singleShot(20, clicar)


def test_perguntar_devolve_a_resposta(qtbot, qapp):
    tema.iniciar(qapp)
    _clicar_quando_abrir('Sim')
    assert perguntar(None, 'Adotar banco em uso', 'Continuar?') is True
    _clicar_quando_abrir('Não')
    assert perguntar(None, 'Adotar banco em uso', 'Continuar?') is False


def test_avisar_fecha_no_ok(qtbot, qapp):
    tema.iniciar(qapp)
    _clicar_quando_abrir('OK')
    avisar(None, 'Avisos', 'linha 1\nlinha 2')


def test_abas_nao_usam_caixa_nativa():
    from pathlib import Path
    pasta = Path(__file__).resolve().parents[2] / 'sincronizador' / 'painel'
    assert not [p.name for p in pasta.glob('*.py') if 'QMessageBox' in p.read_text(encoding='utf-8')]


def test_dialogo_fundo_transparente_fora_do_cartao(qtbot, qapp):
    tema.iniciar(qapp)
    d = DialogoMegUI('Teste'); qtbot.addWidget(d)
    assert d.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)


def test_pergunta_perigosa_tem_nao_como_padrao(qtbot, qapp):
    from sincronizador.painel.megui.dialogo import montar_pergunta
    tema.iniciar(qapp)
    d = montar_pergunta(None, 'Religar', 'Continuar?', perigoso=True); qtbot.addWidget(d)
    padrao = [b.text() for b in d.findChildren(QPushButton) if b.isDefault()]
    assert padrao == ['Não']


def test_aviso_longo_cabe_na_tela(qtbot, qapp):
    from sincronizador.painel.megui.dialogo import montar_aviso
    tema.iniciar(qapp)
    d = montar_aviso(None, 'Avisos', '\n'.join(f'aviso {i}' for i in range(300))); qtbot.addWidget(d)
    assert d.sizeHint().height() <= qapp.primaryScreen().availableGeometry().height()


def test_barra_do_dialogo_respeita_canto_arredondado(qtbot, qapp):
    tema.iniciar(qapp)
    for d in (DialogoMegUI('Teste'), DialogoSenha(date(2026, 12, 9))):
        qtbot.addWidget(d)
        d.resize(360, 200); d.show(); qtbot.wait(50)
        imagem = d.grab().toImage()
        for x in (1, 3, imagem.width() - 2, imagem.width() - 4):
            assert imagem.pixelColor(x, 1).alpha() < 128, (type(d).__name__, x)
