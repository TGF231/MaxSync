"""Base das abas do painel."""
from PySide6.QtWidgets import QLabel, QScrollArea, QVBoxLayout, QWidget

from sincronizador.painel.megui import tema
from sincronizador.painel.megui.tema_tokens import LAYOUT


class Aba(QWidget):
    """Uma aba: `carregar()` quando o perfil muda, `atualizar()` a cada 2 s; `acao` é o texto da ação primária
    (None: a aba não tem) e `executar_acao()` o que ela faz. `rolar`: o conteúdo fica numa rolagem que deixa livre,
    no fim, o espaço da ação flutuante."""
    rotulo = ''
    acao: str | None = None
    rolar = False

    def __init__(self, janela):
        super().__init__()
        self.janela = janela
        lateral = tema.esp(4)                       # mesma margem da barra de título e da faixa de abas
        if self.rolar:
            externo = QVBoxLayout(self)
            externo.setContentsMargins(0, 0, 0, 0)
            rolagem = QScrollArea()
            rolagem.setWidgetResizable(True)
            rolagem.setFrameShape(QScrollArea.Shape.NoFrame)
            corpo = QWidget()
            rolagem.setWidget(corpo)
            externo.addWidget(rolagem)
            self.lay = QVBoxLayout(corpo)
            fim = LAYOUT['acaoFlutuante']['reservaFim'] if self.acao else lateral
            self.lay.setContentsMargins(lateral, lateral, lateral, fim)
        else:
            self.lay = QVBoxLayout(self)
            self.lay.setContentsMargins(lateral, lateral, lateral, lateral)
        self.lay.setSpacing(tema.esp(3))

    def carregar(self) -> None:
        pass

    def atualizar(self) -> None:
        pass

    def mostrar(self) -> None:
        """A aba ficou à vista."""

    def executar_acao(self) -> None:
        pass


class AbaSemPerfil(Aba):
    """Mensagem para quando não há perfil escolhido (não existe tela vazia)."""

    def __init__(self, janela, rotulo):
        super().__init__(janela)
        self.rotulo = rotulo
        aviso = QLabel('Nenhum perfil cadastrado. Cadastre um na aba Conexão.')
        aviso.setProperty('role', 'dica')
        self.lay.addWidget(aviso)
        self.lay.addStretch(1)
