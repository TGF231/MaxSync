"""Aba Correspondência: de qual campo da origem vem cada campo do destino, com que conversão e regra, e três
exemplos reais (origem → convertido → destino atual). Cada mudança vira um ajuste no perfil."""
import copy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QHBoxLayout, QLabel, QPushButton, QTableWidget,
                               QTableWidgetItem)

from sincronizador.motor import credencial
from sincronizador.motor.agendador import conexao_de
from sincronizador.motor.conversoes import CONVERSOES
from sincronizador.motor.destino import TIPOS
from sincronizador.motor.exemplos import exemplos
from sincronizador.motor.mapeamento import Regra, carregar_preset
from sincronizador.motor.origem.dbf import OrigemDbf
from sincronizador.painel.aba import Aba
from sincronizador.painel.aba_historico import texto_valor
from sincronizador.painel.megui import tema
from sincronizador.painel.trabalho import Tarefa
from sincronizador.raiz import localizar_preset

REGRAS = {Regra.PREVALECE: 'Origem prevalece', Regra.PREENCHE_VAZIO: 'Só preenche vazio',
          Regra.SO_INCLUSAO: 'Só na inclusão'}
COLUNAS = ['Destino', 'Origem', 'Conversão', 'Regra', 'Ligado']
N_EXEMPLOS = 3


def buscar_exemplos_reais(perfil, ent: str) -> list[dict]:
    """Abre a origem e o destino (só leitura) do perfil e monta os exemplos do cadastro."""
    from sincronizador.motor.estado import Estado
    from sincronizador.raiz import pasta_perfis
    preset = carregar_preset(localizar_preset(perfil.preset), perfil.ajustes)
    sessao = TIPOS[preset.destino_tipo].conectar(conexao_de(perfil), credencial.revelar(perfil.senha_protegida)
                                                 ).abrir(somente_leitura=True)
    estado = Estado(pasta_perfis() / perfil.nome / 'estado.sqlite')
    try:
        return exemplos(preset, ent, OrigemDbf(perfil.pasta_origem), sessao, estado, N_EXEMPLOS)
    finally:
        sessao.fechar()
        estado.close()


class AbaCorrespondencia(Aba):
    rotulo = 'Correspondência'

    def __init__(self, janela):
        super().__init__(janela)
        self.buscar_exemplos = buscar_exemplos_reais
        self._tarefa = None
        self._padrao = None
        self._exemplos_de = None
        topo = QHBoxLayout()
        rotulo = QLabel('Cadastro')
        rotulo.setProperty('role', 'rotuloCampo')
        self.cadastro = QComboBox()
        self.cadastro.setAccessibleName('Cadastro')
        self.cadastro.currentTextChanged.connect(lambda _t: self._montar())
        restaurar_campo = QPushButton('Restaurar campo')
        restaurar_campo.clicked.connect(self.restaurar_campo)
        restaurar_cadastro = QPushButton('Restaurar cadastro')
        restaurar_cadastro.clicked.connect(self.restaurar_cadastro)
        for w in (rotulo, self.cadastro):
            topo.addWidget(w)
        topo.addStretch(1)
        topo.addWidget(restaurar_campo)
        topo.addWidget(restaurar_cadastro)
        self.lay.addLayout(topo)
        self.mensagem = QLabel()
        self.mensagem.setProperty('role', 'dica')
        self.mensagem.setWordWrap(True)
        self.lay.addWidget(self.mensagem)
        self.grade = QTableWidget(0, len(COLUNAS) + N_EXEMPLOS)
        self.grade.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.grade.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.grade.verticalHeader().hide()
        self.grade.itemChanged.connect(self._ao_marcar)
        tema.preparar_tabela(self.grade)
        self.lay.addWidget(self.grade, 1)
        self._cabecalho([])

    # ------------------------------------------------------------- montagem
    def _cabecalho(self, ex: list[dict]) -> None:
        rotulos = COLUNAS + [f'Registro {" / ".join(map(str, e["chave"]))}' if i < len(ex) else f'Exemplo {i + 1}'
                             for i, e in enumerate(ex + [None] * (N_EXEMPLOS - len(ex)))]
        self.grade.setHorizontalHeaderLabels(rotulos)

    def carregar(self) -> None:
        perfil = self.janela.perfil()
        self._padrao = carregar_preset(localizar_preset(perfil.preset)) if perfil else None
        self.cadastro.blockSignals(True)
        self.cadastro.clear()
        if self._padrao:
            self.cadastro.addItems([n for n, e in self._padrao.entidades.items() if e.campos])
        self.cadastro.blockSignals(False)
        self._montar()

    def _montar(self) -> None:
        perfil = self.janela.perfil()
        ent = self.cadastro.currentText()
        self.grade.blockSignals(True)
        self.grade.setRowCount(0)
        if not perfil or not ent:
            self.mensagem.setText('Cadastre um perfil na aba Conexão para ver a correspondência.')
            self.grade.blockSignals(False)
            return
        try:
            atual = carregar_preset(localizar_preset(perfil.preset), perfil.ajustes)
        except ValueError as erro:
            self.mensagem.setText(f'Ajustes do perfil inválidos: {erro}')
            self.grade.blockSignals(False)
            return
        for c in atual.entidades[ent].campos:
            r = self.grade.rowCount()
            self.grade.insertRow(r)
            destino = QTableWidgetItem(c.destino)
            destino.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
            origem = QTableWidgetItem('calculado pelo preset' if c.calculado or not c.origem else c.origem)
            origem.setFlags(destino.flags())
            if c.origem:
                origem.setToolTip(f'Lê {c.origem} da origem')
            self.grade.setItem(r, 0, destino)
            self.grade.setItem(r, 1, origem)
            conversao = QComboBox()
            conversao.addItems(sorted(CONVERSOES))
            conversao.setCurrentText(c.conversao)
            conversao.setEnabled(not c.calculado and bool(c.origem))
            if c.params:
                conversao.setToolTip(f'Parâmetros: {c.params}')
            conversao.currentTextChanged.connect(lambda v, d=c.destino: self._ajustar(d, 'conversao', v))
            self.grade.setCellWidget(r, 2, conversao)
            regra = QComboBox()
            for valor, texto in REGRAS.items():
                regra.addItem(texto, valor.value)
            regra.setCurrentIndex(regra.findData(c.regra.value))
            regra.currentIndexChanged.connect(lambda _i, d=c.destino, w=regra: self._ajustar(d, 'regra', w.currentData()))
            self.grade.setCellWidget(r, 3, regra)
            ligado = QTableWidgetItem()
            ligado.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsSelectable)
            ligado.setCheckState(Qt.CheckState.Checked if c.ligado else Qt.CheckState.Unchecked)
            self.grade.setItem(r, 4, ligado)
        self.grade.blockSignals(False)
        self._cabecalho([])
        self._exemplos_de = None
        self.mostrar()

    def mostrar(self) -> None:
        """Exemplos só com a aba à vista: abrir a origem e o destino custa uma conexão."""
        perfil, ent = self.janela.perfil(), self.cadastro.currentText()
        if (perfil and ent and self.janela.pagina_atual() is self
                and self._exemplos_de != (perfil.nome, ent)):
            self._exemplos_de = (perfil.nome, ent)
            self.mensagem.setText('Buscando exemplos na origem e no destino…')
            self._carregar_exemplos(perfil, ent)

    def _carregar_exemplos(self, perfil, ent: str) -> None:
        tarefa = Tarefa(lambda: self.buscar_exemplos(perfil, ent), self)
        self._tarefa = tarefa
        tarefa.terminou.connect(lambda ex, e=ent, t=tarefa: self._mostrar_exemplos(ex, e, t))
        tarefa.falhou.connect(lambda texto, t=tarefa: t is self._tarefa and self.mensagem.setText(
            f'Não foi possível buscar exemplos: {texto}'))
        tarefa.iniciar()

    def _mostrar_exemplos(self, ex: list[dict], ent: str, tarefa) -> None:
        if tarefa is not self._tarefa or ent != self.cadastro.currentText():
            return  # o usuário já trocou de cadastro
        self._cabecalho(ex)
        if not ex:
            self.mensagem.setText('Sem exemplos: nenhum registro deste cadastro foi sincronizado ainda.')
        else:
            self.mensagem.setText('Exemplos: valor na origem → valor convertido → valor atual no destino.')
        for r in range(self.grade.rowCount()):
            destino = self.grade.item(r, 0).text()
            for i, e in enumerate(ex[:N_EXEMPLOS]):
                partes = [texto_valor(e['origem'].get(destino)) if destino in e['origem'] else '—',
                          texto_valor(e['convertido'].get(destino)), texto_valor(e['destino'].get(destino))]
                item = QTableWidgetItem(' → '.join(partes))
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                self.grade.setItem(r, len(COLUNAS) + i, item)

    # ------------------------------------------------------------- ajustes
    def _padrao_do_campo(self, ent: str, destino: str):
        return next(c for c in self._padrao.entidades[ent].campos if c.destino == destino)

    def _gravar(self, ajustes: dict) -> None:
        perfil = self.janela.perfil()
        try:
            carregar_preset(localizar_preset(perfil.preset), ajustes)
        except ValueError as erro:
            self.mensagem.setText(f'Ajuste recusado: {erro}')
            return
        perfil.ajustes = ajustes
        self.janela.salvar_perfil(perfil)
        if not any(p['tipo'] == 'recarregar' for p in self.janela.estado().pedidos_abertos()):
            self.janela.estado().pedir('recarregar')

    @staticmethod
    def _podar(ajustes: dict) -> dict:
        entidades = ajustes.get('entidades', {})
        for nome in list(entidades):
            campos = entidades[nome].get('campos', {})
            for destino in [d for d, m in campos.items() if not m]:
                del campos[destino]
            if not campos:
                entidades[nome].pop('campos', None)
            if not entidades[nome]:
                del entidades[nome]
        if not entidades:
            ajustes.pop('entidades', None)
        return ajustes

    def _ajustar(self, destino: str, chave: str, valor) -> None:
        """Grava o ajuste do campo; valor igual ao do preset tira o ajuste (fica o padrão)."""
        ent = self.cadastro.currentText()
        padrao = self._padrao_do_campo(ent, destino)
        valor_padrao = {'regra': padrao.regra.value, 'ligado': padrao.ligado, 'conversao': padrao.conversao}[chave]
        ajustes = copy.deepcopy(self.janela.perfil().ajustes)
        campo = ajustes.setdefault('entidades', {}).setdefault(ent, {}).setdefault('campos', {}).setdefault(destino, {})
        if valor == valor_padrao:
            campo.pop(chave, None)
        else:
            campo[chave] = valor
        self._gravar(self._podar(ajustes))

    def _ao_marcar(self, item: QTableWidgetItem) -> None:
        if item.column() == 4:
            self._ajustar(self.grade.item(item.row(), 0).text(), 'ligado',
                          item.checkState() == Qt.CheckState.Checked)

    def restaurar_campo(self) -> None:
        linhas = self.grade.selectionModel().selectedRows()
        if not linhas:
            self.mensagem.setText('Escolha o campo a restaurar.')
            return
        destino = self.grade.item(linhas[0].row(), 0).text()
        ajustes = copy.deepcopy(self.janela.perfil().ajustes)
        ajustes.get('entidades', {}).get(self.cadastro.currentText(), {}).get('campos', {}).pop(destino, None)
        self._gravar(self._podar(ajustes))
        self._montar()

    def restaurar_cadastro(self) -> None:
        ajustes = copy.deepcopy(self.janela.perfil().ajustes)
        ajustes.get('entidades', {}).pop(self.cadastro.currentText(), None)
        self._gravar(self._podar(ajustes))
        self._montar()
