from datetime import datetime
from pathlib import Path

from PySide6.QtWidgets import QMessageBox

from sincronizador.motor.agendador import carregar_perfil
from sincronizador.motor.ciclo import Resultado
from sincronizador.motor.estado import Estado
from sincronizador.painel.janela import JanelaPrincipal


class SincFalso:
    chamadas = []

    def __init__(self, perfil, raiz=None):
        self.perfil = perfil
        self.estado = Estado(Path(raiz) / perfil.nome / 'estado.sqlite')

    def ciclo(self, simular=False, completa=False, ao_terminar=None):
        SincFalso.chamadas.append((simular, completa))
        return [Resultado('produtos', lidos=9, atualizados=2, simulado=simular)]

    def fechar(self):
        self.estado.close()


def _aba(qtbot, servico='rodando'):
    j = JanelaPrincipal(servico=lambda: servico)
    qtbot.addWidget(j)
    return j, j.paginas[0]


def test_cartoes_dos_resultados(qtbot, criar_perfil):
    criar_perfil()
    j, aba = _aba(qtbot)
    j.estado().registrar_resultados('agendado', datetime(2026, 12, 7, 14, 25), [
        Resultado('produtos', lidos=1234, inseridos=1, atualizados=2, avisos=[f'aviso {i}' for i in range(7)]),
        Resultado('marcas', erro='Banco fora do ar')])
    aba.atualizar()
    assert set(aba.cartoes) == {'produtos', 'marcas'}
    produtos = aba.cartoes['produtos']
    assert '1.234 lidos' in produtos.resumo.text() and '1 incluído' in produtos.resumo.text()
    assert '07/12 14:25' in produtos.resumo.text()
    assert len(produtos.avisos) == 5 and produtos.ver_todos.text() == 'Ver todos os avisos (7)'
    assert aba.cartoes['marcas'].erro.text() == 'Banco fora do ar'


def test_sincronizar_agora_grava_pedido(qtbot, criar_perfil):
    criar_perfil()
    j, aba = _aba(qtbot)
    assert aba.acao == 'Sincronizar agora'
    aba.executar_acao()
    assert [p['tipo'] for p in j.estado().pedidos_abertos()] == ['sincronizar']
    aba.simular()
    aba.completa()
    assert [p['tipo'] for p in j.estado().pedidos_abertos()] == ['sincronizar', 'simular', 'completa']
    assert aba.mensagem.text() == 'Aguardando o serviço: 3 pedidos.'


def test_servico_parado_roda_no_painel(qtbot, criar_perfil):
    criar_perfil()
    SincFalso.chamadas = []
    j, aba = _aba(qtbot, servico='parado')
    aba.fabrica = SincFalso
    aba.executar_acao()
    qtbot.waitUntil(lambda: 'produtos' in aba.cartoes, timeout=5000)
    assert SincFalso.chamadas == [(False, False)]
    assert j.estado().pedidos_abertos() == []
    assert '9 lidos' in aba.cartoes['produtos'].resumo.text()


def test_automatico_desligado_grava_perfil(qtbot, criar_perfil):
    criar_perfil()
    j, aba = _aba(qtbot)
    aba.automatico.setChecked(False)
    aba.intervalo.setValue(15)
    p = carregar_perfil('loja')
    assert (p.ativo, p.intervalo_min) == (False, 15)
    assert {x['tipo'] for x in j.estado().pedidos_abertos()} == {'recarregar'}


def test_religar_pede_confirmacao(qtbot, criar_perfil, monkeypatch):
    criar_perfil()
    j, aba = _aba(qtbot)
    j.estado().marcar_gravando('produtos', {'produtos'})
    aba.atualizar()
    cartao = aba.cartoes['produtos']
    assert cartao.religar.isVisible() or not cartao.religar.isHidden()
    monkeypatch.setattr(QMessageBox, 'question', lambda *a, **k: QMessageBox.StandardButton.No)
    cartao.religar.click()
    assert 'produtos' in j.estado().gravando()
    monkeypatch.setattr(QMessageBox, 'question', lambda *a, **k: QMessageBox.StandardButton.Yes)
    cartao.religar.click()
    assert 'produtos' not in j.estado().gravando()
