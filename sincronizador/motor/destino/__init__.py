from dataclasses import dataclass
from typing import Any, Callable, Protocol


class RegistroRecusado(RuntimeError):
    """O banco recusou um registro (valor fora da faixa, restrição): só a identidade dele fica de fora do ciclo."""


class ConflitoDeTrava(RuntimeError):
    """Registro travado por outra transação além da espera configurada: a entidade falha e tenta no próximo ciclo."""


class Sessao(Protocol):
    """Uma conexão com transação própria; uma por entidade/thread.

    Gravação que o banco recusa por causa do registro levanta `RegistroRecusado`; trava de outra transação que não
    se desfaz na espera, `ConflitoDeTrava`; qualquer outra falha (conexão) sobe como veio."""

    def ler(self, tabela: str, chave: list[str], colunas: list[str] | None = None,
            filtro: dict | None = None) -> dict[tuple, dict]: ...

    def inserir(self, tabela: str, linha: dict) -> None: ...

    def atualizar(self, tabela: str, chave: dict, campos: dict) -> None: ...

    def excluir(self, tabela: str, chave: dict) -> None: ...

    def maior(self, tabela: str, coluna: str) -> int: ...

    def colunas(self, tabela: str) -> dict[str, str]: ...

    def savepoint(self, nome: str) -> None:
        """Marca um ponto da transação (o mesmo nome de novo troca o ponto)."""

    def rollback_to(self, nome: str) -> None:
        """Desfaz o que veio depois do ponto `nome`; a transação continua."""

    def commit(self) -> None: ...

    def rollback(self) -> None: ...

    def fechar(self) -> None: ...


@dataclass(frozen=True)
class CampoConexao:
    nome: str
    rotulo: str
    padrao: str = ''


@dataclass(frozen=True)
class TipoDestino:
    """Um tipo de destino: os campos de conexão que a tela pede e como conectar.

    `conectar(conexao, senha)` devolve um objeto com `abrir(somente_leitura=False) -> Sessao` e `testar() -> str`."""
    nome: str
    rotulo: str
    campos: list[CampoConexao]
    conectar: Callable[[dict, str], Any]


def _upsystem(conexao: dict, senha: str):
    from .upsystem import UpSystem
    return UpSystem(conexao['servidor'], int(conexao['porta']), conexao['banco'], conexao['usuario'], senha)


TIPOS: dict[str, TipoDestino] = {
    'upsystem_fb5': TipoDestino('upsystem_fb5', 'UpSystem (Firebird 5)', [
        CampoConexao('servidor', 'Servidor', 'localhost'), CampoConexao('porta', 'Porta', '3050'),
        CampoConexao('banco', 'Banco de dados'), CampoConexao('usuario', 'Usuário', 'SYSDBA')], _upsystem),
}
