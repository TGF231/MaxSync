from decimal import Decimal

from PySide6.QtCore import Qt

from sincronizador.motor.estado import Lote
from sincronizador.painel.aba_historico import ModeloHistorico, texto_valor
from sincronizador.painel.janela import JanelaPrincipal


def _estado_com(j, n):
    lote = Lote('produtos')
    for i in range(n):
        lote.alteracao('PRODUTO', (i,), 'PRECO' if i % 2 else 'NOME', Decimal('1234.5'), Decimal(i))
    j.estado().aplicar(lote)


def _janela(qtbot, criar_perfil):
    criar_perfil()
    j = JanelaPrincipal(servico=lambda: 'rodando')
    qtbot.addWidget(j)
    return j, j.paginas[3]


def test_primeira_pagina(qtbot, criar_perfil):
    j, aba = _janela(qtbot, criar_perfil)
    _estado_com(j, 500)
    modelo = ModeloHistorico(j.estado(), tamanho_pagina=200)
    assert modelo.rowCount() == 200 and modelo.columnCount() == 8
    assert [modelo.headerData(c, Qt.Orientation.Horizontal) for c in range(8)] == [
        'Quando', 'Ciclo', 'Cadastro', 'Tabela', 'Registro', 'Campo', 'Antes', 'Depois']


def test_rolar_busca_mais(qtbot, criar_perfil):
    j, aba = _janela(qtbot, criar_perfil)
    _estado_com(j, 450)
    modelo = ModeloHistorico(j.estado(), tamanho_pagina=200)
    assert modelo.canFetchMore()
    modelo.fetchMore()
    modelo.fetchMore()
    assert modelo.rowCount() == 450 and not modelo.canFetchMore()


def test_busca_filtra_no_sql(qtbot, criar_perfil):
    j, aba = _janela(qtbot, criar_perfil)
    _estado_com(j, 100)
    modelo = ModeloHistorico(j.estado(), tamanho_pagina=200)
    modelo.filtrar('preco')
    assert modelo.rowCount() == 50
    assert all(modelo.index(r, 5).data() == 'PRECO' for r in range(50))
    aba.atualizar()  # histórico novo chega pelo relógio da janela
    assert aba.total.text() == '100 alterações'
    j.abas.setCurrentIndex(3)
    j.barra.busca.setText('preco')
    qtbot.waitUntil(lambda: aba.total.text() == '50 alterações', timeout=3000)


def test_decimal_formatado():
    assert texto_valor(Decimal('1234.5')) == '1.234,50'
    assert texto_valor(None) == ''
    assert texto_valor('A') == 'A'
