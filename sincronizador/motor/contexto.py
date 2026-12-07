"""Contexto entregue às regras do preset durante o ciclo de uma entidade."""
import sqlite3

from .destino import ConflitoDeTrava, RegistroRecusado, Sessao
from .estado import Estado, Lote
from .origem.dbf import OrigemDbf
from .valores import canonico

# Acima deste número de identidades num ciclo, cada tabela do destino é lida uma vez só e consultada em
# memória (em vez de uma leitura por identidade); o resultado é o mesmo.
LIMITE_EM_BLOCO = 500
# Avisos "registro ignorado" um a um por entidade e ciclo; o resto vira uma linha só (`fechar_avisos`).
MAX_AVISOS_IGNORADOS = 20


def isolavel(exc: BaseException) -> bool:
    """Erro de uma identidade só (dado da origem, regra do preset, registro recusado pelo banco), que a deixa de fora
    do ciclo, com aviso; o resto (conexão, trava, disco, estado local) derruba a entidade."""
    if isinstance(exc, RegistroRecusado):
        return True
    if not isinstance(exc, Exception) or isinstance(exc, (ConflitoDeTrava, OSError, sqlite3.Error, MemoryError)):
        return False
    return type(exc).__module__.split('.')[0] != 'firebird'  # erro do driver que não virou RegistroRecusado


def texto_chave(chave: tuple) -> str:
    return str(chave[0]) if len(chave) == 1 else ' / '.join(str(v) for v in chave)


def sugerido_da_chave(chave: tuple) -> int | None:
    """ID sugerido de uma identidade: o seu valor quando ela é um único inteiro."""
    v = chave[0] if len(chave) == 1 else None
    return v if isinstance(v, int) and not isinstance(v, bool) else None


class Contexto:
    def __init__(self, origem: OrigemDbf, sessao: Sessao, parametros: dict, estado: Estado, lote: Lote,
                 ent_nome: str, registros: dict[tuple, dict], lidos: dict[tuple, dict],
                 sumidos: set[tuple] = frozenset()):
        """`registros`: registros da entidade lidos neste ciclo; `lidos`: seus valores de `campos_lidos`;
        `sumidos`: chaves do espelho que a leitura completa não achou mais na origem."""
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
        self._sumidos = set(sumidos)
        self._ignorados = 0  # registros que `pular` deixou de fora (avisos um a um só até MAX_AVISOS_IGNORADOS)
        self.adiados: set[tuple] = set()  # chaves de origem que ficam para o próximo ciclo
        self._origens: dict[tuple, set[tuple]] = {}  # identidade -> chaves de origem de que ela vem
        self._espelhos: dict[str, dict[tuple, dict]] = {}
        self._dados: dict[tuple[str, tuple], int] = {}  # (tipo, chave) -> id dado neste ciclo
        self._ligados: dict[tuple[str, tuple], int] = {}  # (tipo, chave) -> id existente ligado neste ciclo
        self._reservados: dict[tuple[str, str], set[int]] = {}  # (tabela, coluna) -> ids dados
        self._ids_estado: dict[str, dict[tuple, int]] = {}  # o estado não muda durante o ciclo
        self._usados_estado: dict[str, set[int]] = {}
        self._ocupados: dict[tuple[str, str], set] = {}  # (tabela, coluna) -> IDs do destino, lidos em bloco
        # linhas e campos gravados fora da diferença do motor (`garantir`, regras como `depois_das_listas`),
        # somados ao resultado do ciclo
        self.inseridos = 0
        self.atualizados = 0
        self.excluidos = 0
        self.campos = 0

    def registros(self, ent_nome: str) -> dict[tuple, dict]:
        """Registros lidos neste ciclo (só os da entidade em sincronização)."""
        return self._registros if ent_nome == self._ent_nome else {}

    def espelho(self, ent_nome: str) -> dict[tuple, dict]:
        """Espelho persistido, mais o que foi lido neste ciclo para a entidade em sincronização."""
        if ent_nome not in self._espelhos:
            esp = self._estado.espelho(ent_nome)
            if ent_nome == self._ent_nome:
                for chave in self._sumidos:
                    esp.pop(chave, None)
                esp.update(self._lidos)
            self._espelhos[ent_nome] = esp
        return self._espelhos[ent_nome]

    def espelho_anterior(self, ent_nome: str) -> dict[tuple, dict]:
        """Espelho persistido, como estava antes deste ciclo (sem o que foi lido agora)."""
        return self._estado.espelho(ent_nome)

    def historico(self, tabela: str, chave: tuple, campo: str, antes, depois) -> None:
        """Registra no histórico do ciclo uma gravação feita pelas regras (vale só se o ciclo for aplicado)."""
        self._lote.alteracao(tabela, chave, campo, antes, depois)

    def proprios(self, lista: str) -> set[tuple]:
        """Itens da lista incluídos (ou assumidos) pelo motor, como estavam antes deste ciclo."""
        return self._estado.proprios(lista)

    def remover_proprio(self, lista: str, item: tuple) -> None:
        """O item deixa de ser próprio (ex.: excluído pelas regras); vale só se o ciclo for aplicado."""
        self._lote.remover_proprio(lista, item)

    def _do_estado(self, tipo: str) -> dict[tuple, int]:
        if tipo not in self._ids_estado:
            self._ids_estado[tipo] = self._estado.ids(tipo)
        return self._ids_estado[tipo]

    def id_conhecido(self, tipo: str, chave: tuple) -> int | None:
        """ID ligado à identidade no estado (de ciclos anteriores) ou por `ligar` neste ciclo, sem gerar um novo."""
        existente = self._do_estado(tipo).get(chave)
        return existente if existente is not None else self._ligados.get((tipo, chave))

    def ids_do_estado(self, tipo: str) -> dict[tuple, int]:
        """Identidades do tipo já ligadas a um ID em ciclos anteriores (o estado não muda durante o ciclo)."""
        return dict(self._do_estado(tipo))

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

    def ids_em_ordem(self, tipo: str, chaves, tabela: str, coluna: str, sugerir: bool = True) -> dict[tuple, int]:
        """ID de cada identidade, na ordem dada. Com `sugerir`, primeiro reserva todo sugerido livre e só
        depois dá maior+1 aos demais, para que código = ID não dependa da ordem dos registros; sem ele, todo
        ID novo é maior+1, na ordem. Muitas identidades: os IDs ocupados no destino são lidos de uma vez."""
        chaves = list(chaves)
        if sugerir and len(chaves) > LIMITE_EM_BLOCO:
            self._ler_ocupados(tabela, coluna)
        if sugerir:
            for chave in chaves:
                s = sugerido_da_chave(chave)
                if s is not None:
                    self.reservar_sugerido(tipo, chave, s, tabela, coluna)
        return {chave: self.id(tipo, chave, sugerido_da_chave(chave) if sugerir else None, tabela, coluna)
                for chave in chaves}

    def garantir(self, tipo: str, chave: tuple, tabela: str, chave_destino: list[str], linha: dict) -> int:
        """Registro auxiliar (ex.: a marca que só existe como texto no produto): devolve o ID da identidade
        se já for conhecido (estado ou este ciclo); senão dá maior+1, inclui `linha` com o ID na última
        coluna de `chave_destino`, registra no histórico e conta como inclusão do ciclo. Linha recusada pelo banco:
        o ID dado é desfeito e o `RegistroRecusado` sobe (a identidade que pediu fica de fora do ciclo)."""
        existente = self._ja_ligado(tipo, chave)
        if existente is not None:
            return existente
        col_id = chave_destino[-1]
        novo = self.id(tipo, chave, None, tabela, col_id)
        gravar = {**linha, col_id: novo}
        faltam = [c for c in chave_destino if c not in gravar]
        if faltam:
            raise ValueError(f'Registro auxiliar {tipo} {chave} sem a coluna da chave {", ".join(faltam)}.')
        try:
            self.sessao.inserir(tabela, gravar)
        except RegistroRecusado:  # sem a linha, o ID não vale: nada fica ligado nem reservado
            self._dados.pop((tipo, chave), None)
            self._reservados.get((tabela, col_id), set()).discard(novo)
            self._lote.desligar_id(tipo, chave)
            raise
        for campo, valor in gravar.items():
            self._lote.alteracao(tabela, chave, campo, None, valor)
        self.inseridos += 1
        self.campos += len(gravar)
        return novo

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

    def _ler_ocupados(self, tabela: str, coluna: str) -> None:
        if tabela and coluna and (tabela, coluna) not in self._ocupados:
            self._ocupados[(tabela, coluna)] = {canonico(k[0]) for k in self.sessao.ler(tabela, [coluna], [coluna])}

    def _livre(self, tabela: str, coluna: str, valor: int) -> bool:
        if not (tabela and coluna):
            return True
        ocupados = self._ocupados.get((tabela, coluna))
        if ocupados is not None:
            # lidos antes das inclusões do ciclo; o que o ciclo deu está em `_reservados`
            return canonico(valor) not in ocupados
        return not self.sessao.ler(tabela, [coluna], [coluna], {coluna: valor})

    def aviso(self, texto: str) -> None:
        self.avisos.append(texto)

    # ---------------------------------------------------------------- o que fica para o próximo ciclo
    def adiar(self, *chaves: tuple) -> None:
        """Registros da origem (chaves da entidade em sincronização) que ficam para o próximo ciclo: não vão para o
        espelho e a marca d'água não passa deles. Ex.: o dono, ou um item que ele cita, ainda sem ID no UpSystem."""
        self.adiados.update(chaves)

    def origem_de(self, identidade: tuple, *chaves: tuple) -> None:
        """Chaves de origem de uma identidade que não é ela mesma uma chave da origem (o suplente vem do produto que
        o cita; o dono de PROD_XML vem dos registros dele): `pular` adia essas chaves."""
        self._origens.setdefault(identidade, set()).update(chaves)

    def fechar_avisos(self) -> None:
        """Fim da entidade: os registros ignorados além dos que tiveram aviso próprio viram uma linha."""
        extra = self._ignorados - MAX_AVISOS_IGNORADOS
        if extra > 0:
            self.aviso(f'… e mais {extra} registro ignorado' if extra == 1 else f'… e mais {extra} registros ignorados')
            self._ignorados = MAX_AVISOS_IGNORADOS

    def origens(self, identidade: tuple) -> set[tuple]:
        """Chaves de origem registradas por `origem_de` (vazio se não houver)."""
        return set(self._origens.get(identidade, ()))

    def pular(self, identidade: tuple, motivo) -> None:
        """A identidade fica de fora deste ciclo: aviso com a chave e o motivo, as chaves de origem dela adiadas e os
        IDs dados ou ligados a ela neste ciclo desfeitos (para que o próximo ciclo a inclua de novo)."""
        texto = str(motivo).strip().splitlines()[0] if str(motivo).strip() else type(motivo).__name__
        if self._ignorados < MAX_AVISOS_IGNORADOS:
            self.aviso(f'Registro {texto_chave(identidade)} ignorado neste ciclo: {texto}')
        self._ignorados += 1
        self.adiar(*self._origens.get(identidade, {identidade}))
        for (tipo, chave) in [*self._dados, *self._ligados]:
            if chave == identidade and (tipo == self._ent_nome or tipo.startswith(self._ent_nome + '_')):
                self._dados.pop((tipo, chave), None)
                self._ligados.pop((tipo, chave), None)
                self._lote.desligar_id(tipo, chave)
