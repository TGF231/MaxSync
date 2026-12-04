"""Destino UpSystem (Firebird 5) via firebird.driver."""
import re
import threading

from firebird.driver import TPB, DatabaseError, Isolation, TraAccessMode, connect, driver_config, fbapi

from . import ConflitoDeTrava, RegistroRecusado

FBCLIENT = r'C:/Program Files/Firebird/Firebird_5_0/fbclient.dll'
# O firebird-driver publica a API antes de terminar de montá-la (`api.util` só vem no gancho LOADED):
# threads que conectam juntas no primeiro uso veem `util` None. A carga é feita uma vez, sob trava.
_CARGA_CLIENTE = threading.Lock()
_IDENTIFICADOR = re.compile(r'[A-Z0-9_$]+')

_TIPOS = {7: 'SMALLINT', 8: 'INTEGER', 10: 'FLOAT', 12: 'DATE', 13: 'TIME',
          14: 'CHAR', 16: 'BIGINT', 23: 'BOOLEAN', 27: 'DOUBLE', 35: 'TIMESTAMP',
          37: 'VARCHAR', 261: 'BLOB'}
_SUBTIPO_NUMERICO = {1: 'NUMERIC', 2: 'DECIMAL'}
# Espera por um registro travado por outra transação (ex.: o usuário editando no UpSystem), em segundos; depois
# dela a gravação vira `ConflitoDeTrava` e a entidade tenta de novo no próximo ciclo.
ESPERA_TRAVA_S = 30
# isc_deadlock, isc_lock_conflict, isc_update_conflict, isc_lock_timeout
_GDS_TRAVA = {335544336, 335544345, 335544451, 335544510}


def _traduzir(exc: DatabaseError, tabela: str) -> Exception:
    """Trava → ConflitoDeTrava; recusa do registro (SQLSTATE 22 dado inválido, 23 restrição) → RegistroRecusado;
    o resto (conexão etc.) fica como veio."""
    motivo = (str(exc).strip().splitlines() or [type(exc).__name__])[0]
    if _GDS_TRAVA & set(exc.gds_codes or ()):
        return ConflitoDeTrava(f'Tabela {tabela} travada por outra transação por mais de {ESPERA_TRAVA_S} s; '
                               'tenta de novo no próximo ciclo.')
    if (exc.sqlstate or '')[:2] in ('22', '23'):
        return RegistroRecusado(f'{tabela} recusou o registro: {motivo}')
    return exc


def validar_identificador(nome: str) -> str:
    if not isinstance(nome, str) or not _IDENTIFICADOR.fullmatch(nome):
        raise ValueError(f'identificador inválido: {nome!r}')
    return nome


def _tipo(codigo, subtipo):
    if codigo == 261:
        return 'BLOB_TEXTO' if subtipo == 1 else 'BLOB'
    if codigo in (7, 8, 16) and subtipo in _SUBTIPO_NUMERICO:
        return _SUBTIPO_NUMERICO[subtipo]
    return _TIPOS.get(codigo, f'TIPO_{codigo}')


class _SessaoFirebird:
    def __init__(self, conexao, somente_leitura: bool = False):
        self._con = conexao
        self._tra = conexao.transaction_manager(TPB(
            isolation=Isolation.READ_COMMITTED_RECORD_VERSION,
            access_mode=TraAccessMode.READ if somente_leitura else TraAccessMode.WRITE,
            lock_timeout=ESPERA_TRAVA_S).get_buffer())
        self._tra.begin()
        self._cur = self._tra.cursor()

    def _executar(self, sql, parametros=(), tabela=''):
        try:
            self._cur.execute(sql, list(parametros))
        except DatabaseError as exc:
            traduzido = _traduzir(exc, tabela)
            if traduzido is exc:
                raise
            raise traduzido from exc
        return self._cur

    @staticmethod
    def _valor(v):
        # BLOB de texto (sub_type 1) já chega como str do driver (WIN1252);
        # BLOB binário e OCTETS ficam como bytes, sem decodificar.
        if hasattr(v, 'read'):
            v = v.read()
        return v

    def ler(self, tabela, chave, colunas=None, filtro=None):
        validar_identificador(tabela)
        for c in chave:
            validar_identificador(c)
        if colunas is None:
            lista = '*'
        else:
            nomes = list(dict.fromkeys(list(chave) + list(colunas)))
            lista = ', '.join(validar_identificador(c) for c in nomes)
        sql = f'SELECT {lista} FROM {tabela}'
        parametros = []
        if filtro:
            condicoes = []
            for coluna, valor in filtro.items():
                validar_identificador(coluna)
                if valor is None:
                    condicoes.append(f'{coluna} IS NULL')
                else:
                    condicoes.append(f'{coluna} = ?')
                    parametros.append(valor)
            sql += ' WHERE ' + ' AND '.join(condicoes)
        cur = self._executar(sql, parametros, tabela)
        nomes_saida = [d[0].upper() for d in cur.description]
        resultado = {}
        for registro in cur.fetchall():
            linha = {n: self._valor(v) for n, v in zip(nomes_saida, registro)}
            resultado[tuple(linha[c] for c in chave)] = linha
        return resultado

    def inserir(self, tabela, linha):
        validar_identificador(tabela)
        if not linha:
            raise ValueError('linha vazia')
        nomes = [validar_identificador(c) for c in linha]
        sql = (f'INSERT INTO {tabela} ({", ".join(nomes)}) '
               f'VALUES ({", ".join("?" for _ in nomes)})')
        self._executar(sql, linha.values(), tabela)

    def atualizar(self, tabela, chave, campos):
        if not campos:
            return
        validar_identificador(tabela)
        sets = ', '.join(f'{validar_identificador(c)} = ?' for c in campos)
        cond = ' AND '.join(f'{validar_identificador(c)} = ?' for c in chave)
        self._executar(f'UPDATE {tabela} SET {sets} WHERE {cond}',
                       [*campos.values(), *chave.values()], tabela)

    def excluir(self, tabela, chave):
        validar_identificador(tabela)
        cond = ' AND '.join(f'{validar_identificador(c)} = ?' for c in chave)
        self._executar(f'DELETE FROM {tabela} WHERE {cond}', chave.values(), tabela)

    def maior(self, tabela, coluna):
        validar_identificador(tabela)
        validar_identificador(coluna)
        valor = self._executar(f'SELECT MAX({coluna}) FROM {tabela}').fetchone()[0]
        return int(valor) if valor is not None else 0

    def colunas(self, tabela):
        validar_identificador(tabela)
        cur = self._executar(
            'SELECT TRIM(rf.RDB$FIELD_NAME), f.RDB$FIELD_TYPE, f.RDB$FIELD_SUB_TYPE '
            'FROM RDB$RELATION_FIELDS rf '
            'JOIN RDB$FIELDS f ON f.RDB$FIELD_NAME = rf.RDB$FIELD_SOURCE '
            'WHERE rf.RDB$RELATION_NAME = ? ORDER BY rf.RDB$FIELD_POSITION', [tabela])
        return {nome: _tipo(codigo, subtipo or 0) for nome, codigo, subtipo in cur.fetchall()}

    def savepoint(self, nome):
        # fora do cursor, para não desfazer o preparo do comando que o cursor repete (INSERT da mesma tabela)
        self._tra.execute_immediate(f'SAVEPOINT {validar_identificador(nome)}')

    def rollback_to(self, nome):
        self._tra.execute_immediate(f'ROLLBACK TO SAVEPOINT {validar_identificador(nome)}')

    def commit(self):
        self._tra.commit()
        self._tra.begin()
        self._cur = self._tra.cursor()

    def rollback(self):
        self._tra.rollback()
        self._tra.begin()
        self._cur = self._tra.cursor()

    def fechar(self):
        try:
            self._tra.rollback()
        finally:
            self._con.close()



class UpSystem:
    def __init__(self, servidor: str, porta: int, banco: str, usuario: str, senha: str):
        self.servidor, self.porta, self.banco = servidor, porta, banco
        self._usuario, self._senha = usuario, senha
        driver_config.fb_client_library.value = FBCLIENT

    def _conectar(self):
        with _CARGA_CLIENTE:
            fbapi.get_api()
        return connect(f'{self.servidor}/{self.porta}:{self.banco}',
                       user=self._usuario, password=self._senha, charset='WIN1252')

    def testar(self) -> str:
        con = self._conectar()
        try:
            return str(con.info.version)
        finally:
            con.close()

    def abrir(self, somente_leitura: bool = False) -> _SessaoFirebird:
        """Sessão com transação própria; `somente_leitura`: transação READ ONLY (o banco recusa qualquer gravação)."""
        return _SessaoFirebird(self._conectar(), somente_leitura)
