"""Janela do painel: esqueleto MegUI com o seletor de perfil, as cinco abas e o rodapé do último ciclo."""
from datetime import timedelta
from importlib.metadata import PackageNotFoundError, version

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QComboBox

from sincronizador.formato import qtd
from sincronizador.motor.agendador import Perfil, carregar_perfil, salvar_perfil
from sincronizador.motor.estado import Estado
from sincronizador.painel.aba import AbaSemPerfil
from sincronizador.painel.megui.janela import JanelaMegUI
from sincronizador.raiz import pasta_perfis
from sincronizador.servico.windows import estado_servico

ROTULOS = ('Sincronização', 'Correspondência', 'Regras', 'Histórico', 'Conexão')
ATUALIZAR_MS = 2000


def versao() -> str:
    try:
        return version('sincronizador')
    except PackageNotFoundError:
        return '0.1.0'


def textos_rodape(resultados: dict[str, dict], perfil: Perfil) -> tuple[str, str]:
    """(próxima execução, alterações do último ciclo) para o rodapé."""
    if not resultados:
        proxima = None
        contagem = 'Nenhum ciclo registrado'
    else:
        ultimo = max(r['quando'] for r in resultados.values())
        alterados = sum(r['inseridos'] + r['atualizados'] + r['excluidos']
                        for r in resultados.values() if r['quando'] == ultimo)
        proxima = ultimo + timedelta(minutes=perfil.intervalo_min)
        contagem = qtd(alterados, 'cadastro alterado', 'cadastros alterados') + ' no último ciclo'
    if not perfil.ativo:
        estado = 'Sincronização automática desligada'
    elif proxima is None:
        estado = 'Primeira sincronização ainda não feita'
    else:
        estado = f'Próxima sincronização às {proxima:%H:%M}'
    return estado, contagem


def fabricas_abas() -> dict:
    """Rótulo → fábrica da aba (`fabrica(janela)`); as abas prontas se registram aqui."""
    from sincronizador.painel import abas
    return abas.FABRICAS


class JanelaPrincipal(JanelaMegUI):
    perfil_trocado = Signal(str)

    def __init__(self, servico=estado_servico):
        super().__init__('MaxSync', versao())
        self.servico = servico
        self._estado: Estado | None = None
        self.seletor = QComboBox()
        self.seletor.setAccessibleName('Perfil')
        self.abas.parentWidget().layout().addWidget(self.seletor)
        fabricas = fabricas_abas()
        self.paginas = []
        for rotulo in ROTULOS:
            fabrica = fabricas.get(rotulo)
            pagina = fabrica(self) if fabrica else AbaSemPerfil(self, rotulo)
            self.paginas.append(pagina)
            self.adicionar_aba(rotulo, pagina, getattr(pagina, 'busca', None))
        self.acao_primaria.clicked.connect(lambda: self.pagina_atual().executar_acao())
        self.recarregar_perfis()
        self.seletor.currentTextChanged.connect(self._trocar_perfil)
        self._trocar_perfil(self.seletor.currentText())
        if self.perfil_atual() is None:
            self.abas.setCurrentIndex(ROTULOS.index('Conexão'))
        self._relogio = QTimer(self)
        self._relogio.timeout.connect(self.atualizar)
        self._relogio.start(ATUALIZAR_MS)

    # ------------------------------------------------------------- perfis
    def recarregar_perfis(self, escolher: str | None = None) -> None:
        pasta = pasta_perfis()
        nomes = sorted(p.name for p in pasta.iterdir() if (p / 'perfil.json').is_file()) if pasta.is_dir() else []
        atual = escolher or self.seletor.currentText()
        self.seletor.blockSignals(True)
        self.seletor.clear()
        self.seletor.addItems(nomes)
        self.seletor.setVisible(bool(nomes))
        if atual in nomes:
            self.seletor.setCurrentText(atual)
        self.seletor.blockSignals(False)
        if escolher:
            self._trocar_perfil(escolher)

    def perfil_atual(self) -> str | None:
        return self.seletor.currentText() or None

    def perfil(self) -> Perfil | None:
        nome = self.perfil_atual()
        return carregar_perfil(nome, pasta_perfis()) if nome else None

    def salvar_perfil(self, perfil: Perfil) -> None:
        salvar_perfil(perfil, pasta_perfis())

    def estado(self) -> Estado | None:
        nome = self.perfil_atual()
        if nome and self._estado is None:
            self._estado = Estado(pasta_perfis() / nome / 'estado.sqlite')
        return self._estado

    def _trocar_perfil(self, nome: str) -> None:
        if self._estado:
            self._estado.close()
            self._estado = None
        self.setWindowTitle(f'MaxSync · {nome}' if nome else 'MaxSync')
        self.barra.definir_contexto(nome or '')
        for pagina in self.paginas:
            pagina.carregar()
        self.atualizar()
        self.perfil_trocado.emit(nome or '')

    # ------------------------------------------------------------- abas e rodapé
    def pagina_atual(self):
        return self.paginas[self.abas.currentIndex()]

    def ao_trocar_aba(self, indice):
        pagina = self.paginas[indice]
        self.acao_primaria.setVisible(pagina.acao is not None)
        if pagina.acao:
            self.acao_primaria.setText(pagina.acao)
            self.area.posicionar_acao()
        pagina.mostrar()

    def atualizar(self) -> None:
        perfil = self.perfil() if self.perfil_atual() else None
        if perfil is None:
            self.rodape.estado.setText('Nenhum perfil cadastrado')
            self.rodape.contagem.setText('')
        else:
            estado, contagem = textos_rodape(self.estado().ultimos_resultados(), perfil)
            self.rodape.estado.setText(estado)
            self.rodape.contagem.setText(contagem)
        self.pagina_atual().atualizar()

    def closeEvent(self, evento):
        self._relogio.stop()
        if self._estado:
            self._estado.close()
            self._estado = None
        super().closeEvent(evento)
