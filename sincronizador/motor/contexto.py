"""Contexto entregue às regras do preset durante o ciclo de uma entidade."""
from .destino import Sessao
from .estado import Estado, Lote
from .origem.dbf import OrigemDbf


class Contexto:
    def __init__(self, origem: OrigemDbf, sessao: Sessao, parametros: dict, estado: Estado, lote: Lote,
                 ent_nome: str, registros: dict[tuple, dict], lidos: dict[tuple, dict]):
        """`registros`: registros da entidade lidos neste ciclo; `lidos`: seus valores de `campos_lidos`."""
        self.origem = origem
        self.sessao = sessao
        self.parametros = parametros
        self.avisos: list[str] = []
        self._estado = estado
        self._lote = lote
        self._ent_nome = ent_nome
        self._registros = registros
        self._lidos = lidos
        self._espelhos: dict[str, dict[tuple, dict]] = {}
        self._dados: dict[tuple[str, tuple], int] = {}  # (tipo, chave) -> id dado neste ciclo
        self._reservados: dict[tuple[str, str], set[int]] = {}  # (tabela, coluna) -> ids dados
        self._ids_estado: dict[str, dict[tuple, int]] = {}  # o estado não muda durante o ciclo
        self._usados_estado: dict[str, set[int]] = {}

    def registros(self, ent_nome: str) -> dict[tuple, dict]:
        """Registros lidos neste ciclo (só os da entidade em sincronização)."""
        return self._registros if ent_nome == self._ent_nome else {}

    def espelho(self, ent_nome: str) -> dict[tuple, dict]:
        """Espelho persistido, mais o que foi lido neste ciclo para a entidade em sincronização."""
        if ent_nome not in self._espelhos:
            esp = self._estado.espelho(ent_nome)
            if ent_nome == self._ent_nome:
                esp.update(self._lidos)
            self._espelhos[ent_nome] = esp
        return self._espelhos[ent_nome]

    def _do_estado(self, tipo: str) -> dict[tuple, int]:
        if tipo not in self._ids_estado:
            self._ids_estado[tipo] = self._estado.ids(tipo)
        return self._ids_estado[tipo]

    def id_conhecido(self, tipo: str, chave: tuple) -> int | None:
        """ID ligado à identidade no estado (de ciclos anteriores), sem gerar um novo."""
        return self._do_estado(tipo).get(chave)

    def id(self, tipo: str, chave: tuple, sugerido: int | None = None, tabela: str = '', coluna: str = '') -> int:
        """ID da identidade: do estado; senão o dado neste ciclo; senão o sugerido se livre; senão maior+1."""
        existente = self.id_conhecido(tipo, chave)
        if existente is not None:
            return existente
        if (tipo, chave) in self._dados:
            return self._dados[(tipo, chave)]
        reservados = self._reservados.setdefault((tabela, coluna), set())
        # IDs que o estado já liga a outras identidades não são reaproveitados, mesmo
        # que a linha tenha sido apagada no UpSystem.
        if tipo not in self._usados_estado:
            self._usados_estado[tipo] = set(self._do_estado(tipo).values())
        do_estado = self._usados_estado[tipo]
        if sugerido is not None and sugerido not in reservados and sugerido not in do_estado \
                and self._livre(tabela, coluna, sugerido):
            novo = sugerido
        else:
            maior = self.sessao.maior(tabela, coluna) if tabela and coluna else 0
            novo = max([maior, *reservados, *do_estado]) + 1
        reservados.add(novo)
        self._dados[(tipo, chave)] = novo
        self._lote.ligar_id(tipo, chave, novo)
        return novo

    def _livre(self, tabela: str, coluna: str, valor: int) -> bool:
        if not (tabela and coluna):
            return True
        return not self.sessao.ler(tabela, [coluna], [coluna], {coluna: valor})

    def aviso(self, texto: str) -> None:
        self.avisos.append(texto)
