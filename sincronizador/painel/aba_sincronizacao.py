"""Aba Sincronização: um cartão por cadastro com o último resultado; intervalo, automático e os pedidos."""
from PySide6.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QScrollArea,
                               QSpinBox, QVBoxLayout, QWidget)

from sincronizador.formato import qtd
from sincronizador.motor.agendador import Sincronizador
from sincronizador.painel.aba import Aba
from sincronizador.painel.megui import tema
from sincronizador.painel.megui.tema_tokens import LAYOUT
from sincronizador.painel.trabalho import Tarefa, rodar_ciclo_no_painel
from sincronizador.raiz import pasta_perfis

AVISOS_NO_CARTAO = 5


def resumo(r: dict) -> str:
    partes = [f'Última execução {r["quando"]:%d/%m %H:%M}', qtd(r['lidos'], 'lido', 'lidos'),
              qtd(r['alterados_origem'], 'alterado na origem', 'alterados na origem')]
    for chave, s, p in (('inseridos', 'incluído', 'incluídos'), ('atualizados', 'atualizado', 'atualizados'),
                        ('excluidos', 'excluído', 'excluídos')):
        if r[chave]:
            partes.append(qtd(r[chave], s, p))
    if r.get('simulado'):
        partes.append('simulação')
    return ' · '.join(partes)


class Cartao(QFrame):
    def __init__(self, nome: str, ao_religar):
        super().__init__()
        self.setProperty('role', 'cartao')
        tema.sombra(self)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(tema.esp(4), tema.esp(3), tema.esp(4), tema.esp(3))
        lay.setSpacing(tema.esp(2))
        titulo = QLabel(nome.capitalize())
        titulo.setProperty('role', 'tituloCartao')
        self.resumo = QLabel()
        self.resumo.setProperty('role', 'dica')
        self.erro = QLabel()
        self.erro.setProperty('role', 'erro')
        self.erro.setWordWrap(True)
        self.lista_avisos = QVBoxLayout()
        self.avisos: list[QLabel] = []
        self.ver_todos = QPushButton()
        self.ver_todos.clicked.connect(self._ver_todos)
        self.religar = QPushButton('Religar sem recuperar')
        self.religar.clicked.connect(lambda: ao_religar(nome))
        self.interrompido = QLabel('Ciclo interrompido durante a gravação: o próximo ciclo recupera os vínculos.')
        self.interrompido.setProperty('role', 'aviso')
        self.interrompido.setWordWrap(True)
        for w in (titulo, self.resumo, self.erro):
            lay.addWidget(w)
        lay.addLayout(self.lista_avisos)
        linha = QHBoxLayout()
        linha.addWidget(self.ver_todos)
        linha.addStretch(1)
        linha.addWidget(self.religar)
        lay.addWidget(self.interrompido)
        lay.addLayout(linha)
        self._todos: list[str] = []

    def mostrar(self, r: dict | None, interrompido: bool) -> None:
        self.resumo.setText(resumo(r) if r else 'Ainda não sincronizado')
        self.erro.setText((r or {}).get('erro') or '')
        self.erro.setVisible(bool(self.erro.text()))
        self._todos = list((r or {}).get('avisos') or [])
        while self.lista_avisos.count():
            self.lista_avisos.takeAt(0).widget().deleteLater()
        self.avisos = []
        for texto in self._todos[:AVISOS_NO_CARTAO]:
            rotulo = QLabel(texto)
            rotulo.setProperty('role', 'aviso')
            rotulo.setWordWrap(True)
            self.avisos.append(rotulo)
            self.lista_avisos.addWidget(rotulo)
        self.ver_todos.setText(f'Ver todos os avisos ({len(self._todos)})')
        self.ver_todos.setVisible(len(self._todos) > AVISOS_NO_CARTAO)
        self.interrompido.setVisible(interrompido)
        self.religar.setVisible(interrompido)

    def _ver_todos(self) -> None:
        QMessageBox.information(self, 'Avisos', '\n'.join(self._todos))


class AbaSincronizacao(Aba):
    rotulo = 'Sincronização'
    acao = 'Sincronizar agora'

    def __init__(self, janela):
        super().__init__(janela)
        self.fabrica = Sincronizador
        self._tarefa = None
        topo = QHBoxLayout()
        self.automatico = QCheckBox('Sincronização automática')
        rotulo = QLabel('Intervalo')
        rotulo.setProperty('role', 'rotuloCampo')
        self.intervalo = QSpinBox()
        self.intervalo.setRange(1, 1440)
        self.intervalo.setSuffix(' min')
        self.intervalo.setAccessibleName('Intervalo em minutos')
        botao_simular = QPushButton('Simular')
        botao_simular.clicked.connect(self.simular)
        botao_completa = QPushButton('Conferência completa')
        botao_completa.clicked.connect(self.completa)
        for w in (self.automatico, rotulo, self.intervalo):
            topo.addWidget(w)
        topo.addStretch(1)
        topo.addWidget(botao_simular)
        topo.addWidget(botao_completa)
        self.lay.addLayout(topo)
        self.mensagem = QLabel()
        self.mensagem.setProperty('role', 'info')
        self.lay.addWidget(self.mensagem)

        self.grade = QVBoxLayout()
        self.grade.setSpacing(tema.esp(3))
        corpo = QWidget()
        lay_corpo = QVBoxLayout(corpo)
        lay_corpo.setContentsMargins(0, 0, 0, LAYOUT['acaoFlutuante']['reservaFim'])
        lay_corpo.addLayout(self.grade)
        lay_corpo.addStretch(1)
        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        rolagem.setFrameShape(QFrame.Shape.NoFrame)
        rolagem.setWidget(corpo)
        self.lay.addWidget(rolagem, 1)
        self.vazio = QLabel('Nenhum ciclo registrado neste perfil. Use Sincronizar agora ou aguarde o serviço.')
        self.vazio.setProperty('role', 'dica')
        self.grade.addWidget(self.vazio)
        self.cartoes: dict[str, Cartao] = {}
        self.automatico.toggled.connect(self._gravar_agenda)
        self.intervalo.valueChanged.connect(self._gravar_agenda)

    # ------------------------------------------------------------- dados
    def carregar(self) -> None:
        for cartao in self.cartoes.values():
            cartao.deleteLater()
        self.cartoes = {}
        perfil = self.janela.perfil()
        for w in (self.automatico, self.intervalo):
            w.blockSignals(True)
        self.automatico.setChecked(bool(perfil and perfil.ativo))
        self.intervalo.setValue(perfil.intervalo_min if perfil else 5)
        for w in (self.automatico, self.intervalo):
            w.blockSignals(False)
            w.setEnabled(perfil is not None)
        self.mensagem.clear()

    def atualizar(self) -> None:
        estado = self.janela.estado()
        if estado is None:
            return
        resultados, gravando = estado.ultimos_resultados(), estado.gravando()
        for nome in sorted(set(resultados) | set(gravando)):
            if nome not in self.cartoes:
                self.cartoes[nome] = Cartao(nome, self._religar)
                self.grade.addWidget(self.cartoes[nome])
            self.cartoes[nome].mostrar(resultados.get(nome), nome in gravando)
        self.vazio.setVisible(not self.cartoes)
        abertos = estado.pedidos_abertos()
        if abertos:
            self.mensagem.setText('Aguardando o serviço: ' + qtd(len(abertos), 'pedido', 'pedidos') + '.')
        elif self.mensagem.text().startswith('Aguardando'):
            self.mensagem.clear()

    def _gravar_agenda(self) -> None:
        perfil = self.janela.perfil()
        if perfil is None:
            return
        perfil.ativo = self.automatico.isChecked()
        perfil.intervalo_min = self.intervalo.value()
        self.janela.salvar_perfil(perfil)
        if not any(p['tipo'] == 'recarregar' for p in self.janela.estado().pedidos_abertos()):
            self.janela.estado().pedir('recarregar')
        self.janela.atualizar()

    # ------------------------------------------------------------- pedidos
    def _pedir(self, tipo: str, **opcoes) -> None:
        perfil = self.janela.perfil()
        if perfil is None:
            return
        if self.janela.servico() == 'rodando':
            self.janela.estado().pedir(tipo)
            self.atualizar()
            return
        if self._tarefa is not None:
            self.mensagem.setText('Já há um ciclo rodando pelo painel.')
            return
        self.mensagem.setText('Serviço parado: sincronizando pelo painel…')
        self._tarefa = Tarefa(lambda: rodar_ciclo_no_painel(perfil, pasta_perfis(), self.fabrica, **opcoes), self)
        self._tarefa.terminou.connect(lambda _r: self._fim('Ciclo concluído pelo painel.'))
        self._tarefa.falhou.connect(lambda texto: self._fim('Falha no ciclo: ' + texto))
        self._tarefa.iniciar()

    def _fim(self, texto: str) -> None:
        self._tarefa = None
        self.mensagem.setText(texto)
        self.janela.atualizar()

    def executar_acao(self) -> None:
        self._pedir('sincronizar')

    def simular(self) -> None:
        self._pedir('simular', simular=True)

    def completa(self) -> None:
        self._pedir('completa', completa=True)

    def _religar(self, nome: str) -> None:
        resposta = QMessageBox.question(
            self, 'Religar sem recuperar',
            f'O ciclo de {nome} foi interrompido durante a gravação. Religar sem recuperar pode duplicar cadastros '
            'que já foram gravados no destino. Continuar?')
        if resposta == QMessageBox.StandardButton.Yes:
            self.janela.estado().limpar_gravando(nome)
            self.atualizar()
