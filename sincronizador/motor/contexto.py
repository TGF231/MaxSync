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
        self.cache: dict = {}  # livre para as regras, só durante este ciclo (ex.: tabelas de apoio do destino)
        self._estado = estado
        self._lote = lote
        self._ent_nome = ent_nome
        self._registros = registros
        self._lidos = lidos
        self._espelhos: dict[str, dict[tuple, dict]] = {}
        self._dados: dict[tuple[str, tuple], int] = {}  # (tipo, chave) -> id dado neste ciclo
        self._ligados: dict[tuple[str, tuple], int] = {}  # (tipo, chave) -> id existente ligado neste ciclo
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
        """ID ligado à identidade no estado (de ciclos anteriores) ou por `ligar` neste ciclo, sem gerar um novo."""
        existente = self._do_estado(tipo).get(chave)
        return existente if existente is not None else self._ligados.get((tipo, chave))

    def ligar(self, tipo: str, chave: tuple, id: int) -> None:
        """Liga a identidade a um ID que já existe no destino (ex.: a pessoa do fornecedor para o cliente,
        ou uma pessoa cadastrada à mão). Vale para `id_conhecido` e `id` neste ciclo e vai para o lote."""
        self._ligados[(tipo, chave)] = id
        self._lote.ligar_id(tipo, chave, id)

    def ids_ligados(self, tipo: str) -> set[int]:
        """IDs que alguma identidade do tipo já usa: do estado, ligados ou dados neste ciclo."""
        return (set(self._do_estado(tipo).values())
                | {i for (t, _), i in self._ligados.items() if t == tipo}
                | {i for (t, _), i in self._dados.items() if t == tipo})

    def id(self, tipo: str, chave: tuple, sugerido: int | None = None, tabela: str = '', coluna: str = '') -> int:
        """ID da identidade: do estado; senão o dado neste ciclo; senão o sugerido se livre; senão maior+1."""
        existente = self._ja_ligado(tipo, chave)
        if existente is not None:
            return existente
        if sugerido is not None and self._sugerido_livre(tipo, sugerido, tabela, coluna):
            return self._dar(tipo, chave, sugerido, tabela, coluna)
        maior = self.sessao.maior(tabela, coluna) if tabela and coluna else 0
        usados = [maior, *self._reservados.get((tabela, coluna), ()), *self._usados(tipo)]
        return self._dar(tipo, chave, max(usados) + 1, tabela, coluna)

    def reservar_sugerido(self, tipo: str, chave: tuple, sugerido: int, tabela: str = '',
                          coluna: str = '') -> int | None:
        """Dá o sugerido à identidade só se estiver livre; nunca cai em maior+1.

        Feito para todas as identidades novas antes de qualquer maior+1, para que um
        maior+1 não tome o código de um registro que vem depois."""
        existente = self._ja_ligado(tipo, chave)
        if existente is not None:
            return existente
        if self._sugerido_livre(tipo, sugerido, tabela, coluna):
            return self._dar(tipo, chave, sugerido, tabela, coluna)
        return None

    def _ja_ligado(self, tipo: str, chave: tuple) -> int | None:
        existente = self.id_conhecido(tipo, chave)
        return existente if existente is not None else self._dados.get((tipo, chave))

    def _usados(self, tipo: str) -> set[int]:
        # IDs que o estado já liga a outras identidades não são reaproveitados, mesmo
        # que a linha tenha sido apagada no UpSystem.
        if tipo not in self._usados_estado:
            self._usados_estado[tipo] = set(self._do_estado(tipo).values())
        return self._usados_estado[tipo]

    def _sugerido_livre(self, tipo: str, sugerido: int, tabela: str, coluna: str) -> bool:
        return (sugerido not in self._reservados.get((tabela, coluna), ())
                and sugerido not in self._usados(tipo) and self._livre(tabela, coluna, sugerido))

    def _dar(self, tipo: str, chave: tuple, novo: int, tabela: str, coluna: str) -> int:
        self._reservados.setdefault((tabela, coluna), set()).add(novo)
        self._dados[(tipo, chave)] = novo
        self._lote.ligar_id(tipo, chave, novo)
        return novo

    def _livre(self, tabela: str, coluna: str, valor: int) -> bool:
        if not (tabela and coluna):
            return True
        return not self.sessao.ler(tabela, [coluna], [coluna], {coluna: valor})

    def aviso(self, texto: str) -> None:
        self.avisos.append(texto)
