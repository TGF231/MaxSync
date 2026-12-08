"""Aba Histórico: cada campo gravado no destino, mais recente primeiro; busca e páginas vão para o SQL."""
from datetime import date, datetime
from decimal import Decimal

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, QTimer
from PySide6.QtWidgets import QAbstractItemView, QLabel, QTableView

from sincronizador.formato import numero, qtd
from sincronizador.painel.aba import Aba
from sincronizador.painel.megui import tema

COLUNAS = ('Quando', 'Ciclo', 'Cadastro', 'Tabela', 'Registro', 'Campo', 'Antes', 'Depois')
ESPERA_BUSCA_MS = 300


def texto_valor(v) -> str:
    if v is None:
        return ''
    if isinstance(v, Decimal):
        expoente = v.as_tuple().exponent
        return numero(v, max(2, -expoente) if isinstance(expoente, int) and expoente < 0 else 0)
    if isinstance(v, float):
        return numero(v, 2)
    if isinstance(v, datetime):
        return f'{v:%d/%m/%Y %H:%M}'
    if isinstance(v, date):
        return f'{v:%d/%m/%Y}'
    return str(v)


def _linha(h: dict) -> list[str]:
    quando = datetime.fromisoformat(h['quando'])
    return [f'{quando:%d/%m/%Y %H:%M}', h['ciclo'] or '', h['entidade'] or '', h['tabela'],
            ' / '.join(map(str, h['chave'])), h['campo'], texto_valor(h['antes']), texto_valor(h['depois'])]


class ModeloHistorico(QAbstractTableModel):
    def __init__(self, estado, tamanho_pagina: int = 200, parent=None):
        super().__init__(parent)
        self.estado, self.tamanho = estado, tamanho_pagina
        self.filtro: str | None = None
        self.linhas: list[list[str]] = []
        self.total = 0
        self.filtrar(None)

    def filtrar(self, filtro: str | None) -> None:
        self.beginResetModel()
        self.filtro = filtro or None
        self.total = self.estado.contar_historico(self.filtro) if self.estado else 0
        self.linhas = []
        self.endResetModel()
        self.fetchMore()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.linhas)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(COLUNAS)

    def headerData(self, secao, orientacao, papel=Qt.ItemDataRole.DisplayRole):
        if orientacao == Qt.Orientation.Horizontal and papel == Qt.ItemDataRole.DisplayRole:
            return COLUNAS[secao]
        return None

    def data(self, indice, papel=Qt.ItemDataRole.DisplayRole):
        if papel == Qt.ItemDataRole.DisplayRole and indice.isValid():
            return self.linhas[indice.row()][indice.column()]
        if papel == Qt.ItemDataRole.FontRole and indice.column() in (4, 6, 7):
            return tema.fonte_mono()
        return None

    def canFetchMore(self, parent=QModelIndex()):
        return not parent.isValid() and len(self.linhas) < self.total

    def fetchMore(self, parent=QModelIndex()):
        if not self.estado or not self.canFetchMore():
            return
        novas = [_linha(h) for h in self.estado.historico(self.tamanho, self.filtro, len(self.linhas))]
        if not novas:
            self.total = len(self.linhas)
            return
        self.beginInsertRows(QModelIndex(), len(self.linhas), len(self.linhas) + len(novas) - 1)
        self.linhas.extend(novas)
        self.endInsertRows()


class AbaHistorico(Aba):
    rotulo = 'Histórico'
    busca = 'Buscar no histórico'

    def __init__(self, janela):
        super().__init__(janela)
        self.total = QLabel()
        self.total.setProperty('role', 'dica')
        self.tabela = QTableView()
        self.tabela.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabela.setAlternatingRowColors(True)
        self.tabela.verticalHeader().hide()
        tema.preparar_tabela(self.tabela)
        self.lay.addWidget(self.total)
        self.lay.addWidget(self.tabela, 1)
        self.modelo: ModeloHistorico | None = None
        self._espera = QTimer(self)
        self._espera.setSingleShot(True)
        self._espera.setInterval(ESPERA_BUSCA_MS)
        self._espera.timeout.connect(self._buscar)
        janela.barra.busca.textChanged.connect(self._ao_digitar)

    def _ao_digitar(self, _texto: str) -> None:
        if self.janela.pagina_atual() is self:
            self._espera.start()

    def _buscar(self) -> None:
        if self.modelo:
            self.modelo.filtrar(self.janela.barra.busca.text().strip())
            self._mostrar_total()

    def _mostrar_total(self) -> None:
        n = self.modelo.total if self.modelo else 0
        self.total.setText(qtd(n, 'alteração', 'alterações') if n else 'Nenhuma alteração registrada')

    def carregar(self) -> None:
        self.modelo = ModeloHistorico(self.janela.estado(), parent=self)
        self.tabela.setModel(self.modelo)
        self._mostrar_total()

    def atualizar(self) -> None:
        """Alteração nova (ciclo do serviço) recarrega a primeira página, se a tabela está no topo."""
        if self.modelo and self.modelo.estado and self.tabela.verticalScrollBar().value() == 0:
            if self.modelo.estado.contar_historico(self.modelo.filtro) != self.modelo.total:
                self.modelo.filtrar(self.modelo.filtro)
                self._mostrar_total()
