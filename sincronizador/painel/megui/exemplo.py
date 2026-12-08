# -*- coding: utf-8 -*-
"""Galeria do kit MegUI para PySide6: todo controle que a folha cobre, numa janela só.

    python -m megui.exemplo            tema claro
    python -m megui.exemplo escuro     tema escuro

Serve de conferência visual depois de mexer em tema.py: cada controle aparece
em repouso, desabilitado e, quando faz sentido, marcado ou inválido.
"""

import sys

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDateEdit,
                               QDoubleSpinBox, QFrame, QGridLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QMenu, QPlainTextEdit, QProgressBar, QPushButton,
                               QRadioButton, QScrollArea, QSlider, QSpinBox,
                               QTableWidget, QTableWidgetItem, QToolButton,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from . import icones, tema
from .janela import JanelaMegUI
from .tema_tokens import LAYOUT


def _cartao(titulo):
    c = QFrame()
    c.setProperty("role", "cartao")
    lay = QVBoxLayout(c)
    m = tema.esp(4) + tema.esp(1)
    lay.setContentsMargins(m, m, m, m)
    lay.setSpacing(tema.esp(3))
    t = QLabel(titulo)
    t.setProperty("role", "tituloCartao")
    lay.addWidget(t)
    return c, lay


def _rotulado(rotulo, widget):
    caixa = QWidget()
    caixa.setProperty("role", "campo")
    lay = QVBoxLayout(caixa)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(tema.esp(1))
    r = QLabel(rotulo)
    r.setProperty("role", "rotuloCampo")
    lay.addWidget(r)
    lay.addWidget(widget)
    return caixa


def _linha(*widgets):
    h = QHBoxLayout()
    h.setSpacing(tema.esp(2))
    for w in widgets:
        h.addWidget(w)
    h.addStretch(1)
    return h


class Galeria(JanelaMegUI):
    def __init__(self):
        super().__init__("Galeria MegUI", "2.0.0", escotilha="MEGUI_BARRA_NATIVA")
        self.adicionar_aba("Controles", self._controles(), busca="Buscar na galeria")
        self.adicionar_aba("Dados", self._dados())
        self.adicionar_aba("Desabilitada", QWidget())
        self.abas.setTabEnabled(2, False)
        self.barra.definir_contexto("Conferência visual do tema", ["normal"])
        self.acao_primaria.setText("Ação primária")
        self.rodape.estado.setText("Pronto")
        self.rodape.contagem.setText("14 controles")

    def ao_trocar_tema(self):
        for c in self.findChildren(QFrame):
            if c.property("role") == "cartao":
                tema.sombra(c)

    def _pagina(self):
        conteudo = QWidget()
        lay = QVBoxLayout(conteudo)
        lay.setContentsMargins(tema.esp(6), tema.esp(2), tema.esp(6), LAYOUT["acaoFlutuante"]["reservaFim"])
        lay.setSpacing(tema.esp(4))
        rolavel = QScrollArea()
        rolavel.setWidgetResizable(True)
        rolavel.setWidget(conteudo)
        return rolavel, lay

    def _controles(self):
        rolavel, lay = self._pagina()

        c, cl = _cartao("Botões")
        menu = QMenu(self)
        menu.addAction("Exportar CSV")
        a = menu.addAction("Incluir cabeçalho")
        a.setCheckable(True)
        a.setChecked(True)
        sub = menu.addMenu("Formato")
        sub.addAction("Texto")
        menu.addSeparator()
        menu.addAction("Indisponível").setEnabled(False)
        com_menu = QPushButton("Com menu")
        com_menu.setMenu(menu)
        alternar = QPushButton("Alternar")
        alternar.setCheckable(True)
        alternar.setChecked(True)
        perigo = QPushButton("Excluir")
        perigo.setProperty("role", "perigo")
        desab = QPushButton("Desabilitado")
        desab.setEnabled(False)
        ferramenta = QToolButton()
        ferramenta.setText("Ferramenta")
        ferramenta.setMenu(menu)
        ferramenta.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        cl.addLayout(_linha(QPushButton("Secundário"), com_menu, alternar, perigo, desab, ferramenta))
        lay.addWidget(c)

        c, cl = _cartao("Campos")
        g = QGridLayout()
        g.setHorizontalSpacing(tema.esp(4))
        g.setVerticalSpacing(tema.esp(3))
        texto = QLineEdit()
        texto.setPlaceholderText("Texto de exemplo")
        mono = QLineEdit("4512-0098-77")
        mono.setProperty("mono", True)
        invalido = QLineEdit("060")
        invalido.setProperty("invalido", True)
        leitura = QLineEdit("Valor derivado")
        leitura.setReadOnly(True)
        combo = QComboBox()
        combo.addItems(["Primeira opção", "Segunda opção", "Terceira opção"])
        combo_off = QComboBox()
        combo_off.addItem("Desabilitado")
        combo_off.setEnabled(False)
        inteiro = QSpinBox()
        inteiro.setRange(1, 64)
        inteiro.setValue(8)
        inteiro.setSuffix(" threads")
        decimal = QDoubleSpinBox()
        decimal.setRange(0, 1e6)
        decimal.setValue(1248.0)
        decimal.setProperty("mono", True)
        data = QDateEdit(QDate(2026, 3, 31))
        data_cal = QDateEdit(QDate(2026, 3, 31))
        data_cal.setCalendarPopup(True)
        spin_off = QSpinBox()
        spin_off.setEnabled(False)
        texto_off = QLineEdit("Desabilitado")
        texto_off.setEnabled(False)
        for i, (r, w) in enumerate((("Texto", texto), ("Mono", mono), ("Inválido", invalido),
                                    ("Somente leitura", leitura), ("Seleção", combo),
                                    ("Seleção desabilitada", combo_off), ("Inteiro", inteiro),
                                    ("Decimal", decimal), ("Data", data), ("Data com calendário", data_cal),
                                    ("Inteiro desabilitado", spin_off), ("Texto desabilitado", texto_off))):
            g.addWidget(_rotulado(r, w), i // 4, i % 4)
        for col in range(4):
            g.setColumnStretch(col, 1)
        cl.addLayout(g)
        varias = QPlainTextEdit("Campo de várias linhas mantém o contorno.")
        varias.setFixedHeight(tema.LINHA * 3)
        cl.addWidget(_rotulado("Várias linhas", varias))
        lay.addWidget(c)

        c, cl = _cartao("Marcação")
        marcada = QCheckBox("Marcada")
        marcada.setChecked(True)
        marcada_off = QCheckBox("Marcada desabilitada")
        marcada_off.setChecked(True)
        marcada_off.setEnabled(False)
        op1 = QRadioButton("Opção escolhida")
        op1.setChecked(True)
        op2 = QRadioButton("Outra opção")
        cl.addLayout(_linha(QCheckBox("Desmarcada"), marcada, marcada_off, op1, op2))
        barra = QProgressBar()
        barra.setValue(62)
        deslizante = QSlider(Qt.Orientation.Horizontal)
        deslizante.setValue(40)
        cl.addWidget(_rotulado("Progresso", barra))
        cl.addWidget(_rotulado("Deslizante", deslizante))
        lay.addWidget(c)

        grupo = QGroupBox("QGroupBox vira cartão")
        gl = QVBoxLayout(grupo)
        gl.addWidget(QLabel("Título dentro, em cima, em peso forte."))
        lay.addWidget(grupo)

        c, cl = _cartao("Tipografia")
        for papel, texto_ in (("destaque", "14.812 registros"), ("titulo", "Título de diálogo"),
                              ("secao", "SEÇÃO"), ("info", "Texto secundário"),
                              ("dica", "Dica, nunca dado"), ("mono", "1.248,00"),
                              ("ok", "Concluído"), ("aviso", "Atenção"), ("erro", "Erro no item 3")):
            rot = QLabel(texto_)
            rot.setProperty("role", papel)
            cl.addWidget(rot)
        lay.addWidget(c)
        lay.addStretch(1)
        return rolavel

    def _dados(self):
        rolavel, lay = self._pagina()
        tabela = QTableWidget(6, 3)
        tabela.setHorizontalHeaderLabels(["Código", "Descrição", "Valor"])
        tema.preparar_tabela(tabela)
        tabela.verticalHeader().hide()
        tabela.setAlternatingRowColors(True)
        tabela.setShowGrid(False)
        tabela.horizontalHeader().setStretchLastSection(True)
        for i in range(6):
            for j, v in enumerate(("%03d" % (i + 1), "Item %d" % (i + 1), "%d,00" % ((i + 1) * 125))):
                it = QTableWidgetItem(v)
                if j != 1:
                    it.setFont(tema.fonte_mono())
                tabela.setItem(i, j, it)
        tabela.setSortingEnabled(True)
        tabela.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        tabela.resizeColumnsToContents()
        tabela.selectRow(1)
        tabela.setFixedHeight(tema.LINHA * 8)
        lay.addWidget(tabela)

        h = QHBoxLayout()
        arvore = QTreeWidget()
        arvore.setHeaderLabels(["Nível"])
        tema.preparar_tabela(arvore)
        raiz = QTreeWidgetItem(["Grupo aberto"])
        raiz.addChildren([QTreeWidgetItem(["Filho"]), QTreeWidgetItem(["Outro filho"])])
        fechado = QTreeWidgetItem(["Grupo fechado"])
        fechado.addChild(QTreeWidgetItem(["Escondido"]))
        arvore.addTopLevelItems([raiz, fechado])
        raiz.setExpanded(True)
        lista = QListWidget()
        lista.addItems(["Primeiro", "Segundo selecionado", "Terceiro"])
        lista.setCurrentRow(1)
        h.addWidget(arvore)
        h.addWidget(lista)
        lay.addLayout(h)
        lay.addStretch(1)
        return rolavel


def main():
    app = QApplication(sys.argv)
    icones.definir_prefixo("megui_galeria_icones")
    escuro = len(sys.argv) > 1 and sys.argv[1] == "escuro"
    tema.iniciar(app, escuro)
    janela = Galeria()
    janela.aplicar_tema(escuro)
    janela.resize(1180, 820)
    janela.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
