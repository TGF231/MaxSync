"""Aba Regras: os parâmetros que o preset descreve em `parametros_tela`, num formulário gerado.

Grava só o que difere do preset em `perfil.ajustes['parametros']`; parâmetro sem descrição não aparece."""
import copy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFormLayout, QLabel, QLineEdit, QPlainTextEdit, QScrollArea,
                               QSpinBox, QVBoxLayout, QWidget)

from sincronizador.motor.mapeamento import carregar_preset
from sincronizador.painel.aba import Aba
from sincronizador.painel.megui import tema
from sincronizador.painel.megui.tema_tokens import LAYOUT
from sincronizador.raiz import localizar_preset


class AbaRegras(Aba):
    rotulo = 'Regras'
    acao = 'Salvar'

    def __init__(self, janela):
        super().__init__(janela)
        titulo = QLabel('Regras do preset')
        titulo.setProperty('role', 'titulo')
        self.lay.addWidget(titulo)
        dica = QLabel('Valores iguais aos do preset não ficam gravados no perfil.')
        dica.setProperty('role', 'dica')
        self.lay.addWidget(dica)
        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        rolagem.setFrameShape(QScrollArea.Shape.NoFrame)
        corpo = QWidget()
        miolo = QVBoxLayout(corpo)
        miolo.setContentsMargins(0, 0, 0, LAYOUT['acaoFlutuante']['reservaFim'])
        self.form = QFormLayout()
        self.form.setSpacing(tema.esp(3))
        self.form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        miolo.addLayout(self.form)
        self.mensagem = QLabel()
        self.mensagem.setProperty('role', 'info')
        self.mensagem.setWordWrap(True)
        miolo.addWidget(self.mensagem)
        miolo.addStretch(1)
        rolagem.setWidget(corpo)
        self.lay.addWidget(rolagem, 1)
        self.campos: dict[str, QWidget] = {}
        self._tela: dict = {}
        self._padrao: dict = {}

    def carregar(self) -> None:
        while self.form.rowCount():
            self.form.removeRow(0)
        self.campos.clear()
        self.mensagem.clear()
        perfil = self.janela.perfil()
        if not perfil:
            return
        preset = carregar_preset(localizar_preset(perfil.preset))
        self._tela, self._padrao = preset.parametros_tela, preset.parametros
        valores = {**self._padrao, **perfil.ajustes.get('parametros', {})}
        for nome, desc in self._tela.items():
            if not desc.get('rotulo'):
                continue
            campo = self._criar(desc, valores.get(nome))
            campo.setToolTip(desc.get('ajuda', ''))
            rotulo = QLabel(desc['rotulo'])
            rotulo.setProperty('role', 'rotuloCampo')
            rotulo.setWordWrap(True)
            largura = LAYOUT['painelContexto']['min']          # coluna de rótulos única; altura cabe o texto
            rotulo.setFixedWidth(largura)
            rotulo.ensurePolished()                         # mede com a fonte do papel, não a base
            rotulo.setMinimumHeight(rotulo.heightForWidth(largura))
            self.form.addRow(rotulo, campo)
            if desc.get('ajuda'):
                ajuda = QLabel(desc['ajuda'])
                ajuda.setProperty('role', 'dica')
                ajuda.setWordWrap(True)
                self.form.addRow('', ajuda)
            self.campos[nome] = campo

    @staticmethod
    def _criar(desc: dict, valor) -> QWidget:
        tipo = desc.get('tipo', 'texto')
        if tipo == 'sim_nao':
            w = QCheckBox()
            w.setChecked(bool(valor))
        elif tipo == 'numero':
            w = QSpinBox()
            w.setRange(-10**9, 10**9)
            w.setValue(int(valor or 0))
        elif tipo == 'lista':
            w = QPlainTextEdit('\n'.join(str(v) for v in valor or []))
            w.setFixedHeight(w.fontMetrics().lineSpacing() * 5 + tema.esp(4))
        elif desc.get('opcoes'):
            w = QComboBox()
            w.addItems([str(o) for o in desc['opcoes']])
            w.setCurrentText(str(valor or ''))
        else:
            w = QLineEdit('' if valor is None else str(valor))
        return w

    def _valor(self, nome: str):
        w = self.campos[nome]
        if isinstance(w, QCheckBox):
            return w.isChecked()
        if isinstance(w, QSpinBox):
            return w.value()
        if isinstance(w, QPlainTextEdit):
            return [linha.strip() for linha in w.toPlainText().splitlines() if linha.strip()]
        if isinstance(w, QComboBox):
            return w.currentText()
        return w.text()

    def executar_acao(self) -> None:
        perfil = self.janela.perfil()
        if not perfil:
            return
        ajustes = copy.deepcopy(perfil.ajustes)
        parametros = ajustes.get('parametros', {})
        for nome in self.campos:
            valor = self._valor(nome)
            padrao = self._padrao.get(nome, [] if isinstance(valor, list) else None)
            if valor == padrao:
                parametros.pop(nome, None)
            else:
                parametros[nome] = valor
        if parametros:
            ajustes['parametros'] = parametros
        else:
            ajustes.pop('parametros', None)
        try:
            carregar_preset(localizar_preset(perfil.preset), ajustes)
        except ValueError as e:
            self._avisar(str(e), 'erro')
            return
        perfil.ajustes = ajustes
        self.janela.salvar_perfil(perfil)
        estado = self.janela.estado()
        if not any(p['tipo'] == 'recarregar' for p in estado.pedidos_abertos()):
            estado.pedir('recarregar')
        self._avisar('Regras salvas.')

    def _avisar(self, texto: str, papel: str = 'info') -> None:
        self.mensagem.setText(texto)
        self.mensagem.setProperty('role', papel)
        self.mensagem.style().unpolish(self.mensagem)
        self.mensagem.style().polish(self.mensagem)
