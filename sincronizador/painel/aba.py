"""Base das abas do painel."""
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from sincronizador.painel.megui import tema


class Aba(QWidget):
    """Uma aba: `carregar()` quando o perfil muda, `atualizar()` a cada 2 s; `acao` é o texto da ação primária
    (None: a aba não tem) e `executar_acao()` o que ela faz."""
    rotulo = ''
    acao: str | None = None

    def __init__(self, janela):
        super().__init__()
        self.janela = janela
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(tema.esp(6), tema.esp(4), tema.esp(6), tema.esp(4))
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
