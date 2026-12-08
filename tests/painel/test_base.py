from datetime import date, datetime

from PySide6.QtWidgets import QDialog

from sincronizador.motor.agendador import carregar_perfil
from sincronizador.painel.bandeja import estado_bandeja
from sincronizador.painel.janela import JanelaPrincipal, textos_rodape
from sincronizador.painel.login import DialogoSenha


def test_senha_errada_nao_abre(qtbot, raiz_maxsync):
    d = DialogoSenha(date(2026, 12, 7))
    qtbot.addWidget(d)
    d.campo.setText('123')
    d.confirmar()
    assert d.result() != QDialog.DialogCode.Accepted
    assert d.erro.text() == 'Senha incorreta.'


def test_senha_do_dia_abre(qtbot, raiz_maxsync):
    d = DialogoSenha(date(2026, 12, 7))
    qtbot.addWidget(d)
    d.campo.setText('2578810')
    d.confirmar()
    assert d.result() == QDialog.DialogCode.Accepted


def test_estado_da_bandeja():
    ok = {'produtos': {'erro': None, 'avisos': []}}
    aviso = {**ok, 'marcas': {'erro': None, 'avisos': ['x']}}
    erro = {**aviso, 'pessoas': {'erro': 'falhou', 'avisos': []}}
    assert estado_bandeja([ok], 'rodando') == 'ok'
    assert estado_bandeja([ok, aviso], 'rodando') == 'aviso'
    assert estado_bandeja([erro, ok], 'rodando') == 'erro'
    assert estado_bandeja([ok], 'parado') == 'parado'
    assert estado_bandeja([], 'rodando') == 'ok'


def test_rodape_com_proxima_execucao(criar_perfil):
    criar_perfil(intervalo_min=5)
    perfil = carregar_perfil('loja')
    resultados = {
        'produtos': {'quando': datetime(2026, 12, 7, 14, 25), 'inseridos': 1, 'atualizados': 2, 'excluidos': 0},
        'marcas': {'quando': datetime(2026, 12, 7, 14, 25), 'inseridos': 0, 'atualizados': 0, 'excluidos': 0},
        'velho': {'quando': datetime(2026, 12, 7, 9, 0), 'inseridos': 9, 'atualizados': 0, 'excluidos': 0}}
    assert textos_rodape(resultados, perfil) == (
        'Próxima sincronização às 14:30', '3 cadastros alterados no último ciclo')
    perfil.ativo = False
    assert textos_rodape({}, perfil) == ('Sincronização automática desligada', 'Nenhum ciclo registrado')


def test_janela_com_perfil(qtbot, criar_perfil):
    criar_perfil('loja')
    criar_perfil('matriz')
    j = JanelaPrincipal(servico=lambda: 'rodando')
    qtbot.addWidget(j)
    assert j.perfil_atual() == 'loja'
    assert j.windowTitle() == 'MaxSync · loja'
    with qtbot.waitSignal(j.perfil_trocado):
        j.seletor.setCurrentText('matriz')
    assert j.windowTitle() == 'MaxSync · matriz'
    assert [j.abas.tabText(i) for i in range(j.abas.count())] == [
        'Sincronização', 'Correspondência', 'Regras', 'Histórico', 'Conexão']


def test_janela_sem_perfil_abre_na_conexao(qtbot, raiz_maxsync):
    j = JanelaPrincipal(servico=lambda: 'não instalado')
    qtbot.addWidget(j)
    assert j.perfil_atual() is None
    assert j.abas.tabText(j.abas.currentIndex()) == 'Conexão'
