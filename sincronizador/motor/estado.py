"""Estado do perfil em SQLite: marcas, assinaturas, espelho da origem, ids e histórico (com a entidade).

Concorrência: uma conexão sqlite3 por thread (`threading.local`), com `timeout` e WAL.
Cada thread do motor grava lotes de entidades diferentes; o WAL deixa as leituras
livres e o `timeout` (busy) serializa os escritores, sem uma trava global em Python.
"""
import json
import sqlite3
import threading
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS assinatura(ent TEXT PRIMARY KEY, mtime REAL NOT NULL, tamanho INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS marca(ent TEXT PRIMARY KEY, valor TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS espelho(ent TEXT NOT NULL, chave TEXT NOT NULL, valores TEXT NOT NULL,
    PRIMARY KEY(ent, chave));
CREATE TABLE IF NOT EXISTS ident(tipo TEXT NOT NULL, chave TEXT NOT NULL, id INTEGER NOT NULL,
    PRIMARY KEY(tipo, chave));
CREATE TABLE IF NOT EXISTS proprio(lista TEXT NOT NULL, item TEXT NOT NULL, PRIMARY KEY(lista, item));
CREATE TABLE IF NOT EXISTS historico(seq INTEGER PRIMARY KEY AUTOINCREMENT, quando TEXT NOT NULL,
    ciclo TEXT, tabela TEXT NOT NULL, chave TEXT NOT NULL, campo TEXT NOT NULL, antes TEXT, depois TEXT, ent TEXT);
"""


def _preparar(v: Any) -> Any:
    """Troca tipos sem equivalente JSON por objetos marcados (`$tipo`), sem perda."""
    if isinstance(v, Decimal):
        return {'$dec': str(v)}
    if isinstance(v, datetime):  # antes de date: datetime é subclasse
        return {'$dt': v.isoformat()}
    if isinstance(v, date):
        return {'$d': v.isoformat()}
    if isinstance(v, (bytes, bytearray)):
        return {'$b': bytes(v).hex()}
    if isinstance(v, tuple):
        return {'$t': [_preparar(x) for x in v]}
    if isinstance(v, list):
        return [_preparar(x) for x in v]
    if isinstance(v, dict):
        return {k: _preparar(x) for k, x in v.items()}
    return v


def _restaurar(v: Any) -> Any:
    if isinstance(v, list):
        return [_restaurar(x) for x in v]
    if isinstance(v, dict):
        if len(v) == 1:
            (k, x), = v.items()
            if k == '$dec':
                return Decimal(x)
            if k == '$dt':
                return datetime.fromisoformat(x)
            if k == '$d':
                return date.fromisoformat(x)
            if k == '$b':
                return bytes.fromhex(x)
            if k == '$t':
                return tuple(_restaurar(i) for i in x)
        return {k: _restaurar(x) for k, x in v.items()}
    return v


def _dump(v: Any) -> str:
    return json.dumps(_preparar(v), ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _load(s: str) -> Any:
    return _restaurar(json.loads(s))


def _chave_json(chave: tuple) -> str:
    """Chave canônica (tupla -> lista JSON)."""
    return _dump(list(chave))


def _tupla(s: str) -> tuple:
    def para_tupla(v):
        return tuple(para_tupla(x) for x in v) if isinstance(v, list) else v
    return para_tupla(_load(s))


class Lote:
    """Mudanças de uma entidade; só valem depois de `Estado.aplicar`."""

    def __init__(self, ent: str):
        self.ent = ent
        self.assinatura: tuple[float, int] | None = None
        self.marca: str | None = None
        self.ciclo: str | None = None
        self._espelho: dict[str, str] = {}
        self._ids: list[tuple[str, str, int]] = []
        self._proprios: list[tuple[bool, str, str]] = []  # (incluir?, lista, item), em ordem
        self._alteracoes: list[tuple[str, str, str, str | None, str | None]] = []

    def espelhar(self, chave: tuple, valores: dict) -> None:
        self._espelho[_chave_json(chave)] = _dump(valores)

    def ligar_id(self, tipo: str, chave: tuple, id: int) -> None:
        self._ids.append((tipo, _chave_json(chave), int(id)))

    def incluir_proprio(self, lista: str, item: tuple) -> None:
        self._proprios.append((True, lista, _chave_json(item)))

    def remover_proprio(self, lista: str, item: tuple) -> None:
        self._proprios.append((False, lista, _chave_json(item)))

    def alteracao(self, tabela: str, chave: tuple, campo: str, antes: Any, depois: Any) -> None:
        self._alteracoes.append((tabela, _chave_json(chave), campo, _dump(antes), _dump(depois)))


class Estado:
    def __init__(self, caminho: Path):
        self.caminho = Path(caminho)
        self._local = threading.local()
        self._conexoes: list[sqlite3.Connection] = []
        self._trava = threading.Lock()
        con = self._con()
        con.executescript(_ESQUEMA)
        if 'ent' not in {r[1] for r in con.execute('PRAGMA table_info(historico)')}:  # estado anterior à coluna
            con.execute('ALTER TABLE historico ADD COLUMN ent TEXT')

    def _con(self) -> sqlite3.Connection:
        con = getattr(self._local, 'con', None)
        if con is None:
            con = sqlite3.connect(self.caminho, timeout=60, isolation_level=None, check_same_thread=False)
            con.execute('PRAGMA journal_mode=WAL')
            con.execute('PRAGMA synchronous=NORMAL')
            con.execute('PRAGMA busy_timeout=60000')
            self._local.con = con
            with self._trava:
                self._conexoes.append(con)
        return con

    def close(self) -> None:
        with self._trava:
            for c in self._conexoes:
                c.close()
            self._conexoes.clear()
        self._local = threading.local()

    # leitura
    def assinatura(self, ent: str) -> tuple[float, int] | None:
        r = self._con().execute('SELECT mtime, tamanho FROM assinatura WHERE ent=?', (ent,)).fetchone()
        return (r[0], r[1]) if r else None

    def marca(self, ent: str) -> str | None:
        r = self._con().execute('SELECT valor FROM marca WHERE ent=?', (ent,)).fetchone()
        return r[0] if r else None

    def espelho(self, ent: str) -> dict[tuple, dict]:
        rows = self._con().execute('SELECT chave, valores FROM espelho WHERE ent=?', (ent,)).fetchall()
        return {_tupla(c): _load(v) for c, v in rows}

    def id_de(self, tipo: str, chave: tuple) -> int | None:
        r = self._con().execute('SELECT id FROM ident WHERE tipo=? AND chave=?',
                                (tipo, _chave_json(chave))).fetchone()
        return r[0] if r else None

    def ids(self, tipo: str) -> dict[tuple, int]:
        rows = self._con().execute('SELECT chave, id FROM ident WHERE tipo=?', (tipo,)).fetchall()
        return {_tupla(c): i for c, i in rows}

    def proprios(self, lista: str) -> set[tuple]:
        rows = self._con().execute('SELECT item FROM proprio WHERE lista=?', (lista,)).fetchall()
        return {_tupla(i) for (i,) in rows}

    def historico(self, limite: int = 500, filtro: str | None = None) -> list[dict]:
        sql = 'SELECT quando, ciclo, ent, tabela, chave, campo, antes, depois FROM historico'
        args: list = []
        if filtro:
            sql += (" WHERE tabela LIKE ? ESCAPE '\\' OR chave LIKE ? ESCAPE '\\' OR campo LIKE ? ESCAPE '\\'")
            padrao = '%' + filtro.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
            args += [padrao] * 3
        sql += ' ORDER BY seq DESC LIMIT ?'
        args.append(limite)
        return [{'quando': q, 'ciclo': c, 'entidade': e, 'tabela': t, 'chave': _tupla(k), 'campo': f,
                 'antes': _load(a) if a is not None else None,
                 'depois': _load(d) if d is not None else None}
                for q, c, e, t, k, f, a, d in self._con().execute(sql, args)]

    def tem_identidades(self) -> bool:
        return self._con().execute('SELECT 1 FROM ident LIMIT 1').fetchone() is not None

    # escrita
    def novo_lote(self, ent: str) -> Lote:
        return Lote(ent)

    def aplicar(self, lote: Lote) -> None:
        con = self._con()
        quando = datetime.now().isoformat(timespec='seconds')
        con.execute('BEGIN IMMEDIATE')
        try:
            if lote.assinatura is not None:
                con.execute('INSERT OR REPLACE INTO assinatura VALUES(?,?,?)',
                            (lote.ent, float(lote.assinatura[0]), int(lote.assinatura[1])))
            if lote.marca is not None:
                con.execute('INSERT OR REPLACE INTO marca VALUES(?,?)', (lote.ent, lote.marca))
            con.executemany('INSERT OR REPLACE INTO espelho VALUES(?,?,?)',
                            [(lote.ent, c, v) for c, v in lote._espelho.items()])
            con.executemany('INSERT OR REPLACE INTO ident VALUES(?,?,?)', lote._ids)
            for incluir, lista, item in lote._proprios:
                if incluir:
                    con.execute('INSERT OR IGNORE INTO proprio VALUES(?,?)', (lista, item))
                else:
                    con.execute('DELETE FROM proprio WHERE lista=? AND item=?', (lista, item))
            con.executemany('INSERT INTO historico(quando, ciclo, ent, tabela, chave, campo, antes, depois) '
                            'VALUES(?,?,?,?,?,?,?,?)',
                            [(quando, lote.ciclo, lote.ent, *a) for a in lote._alteracoes])
            con.execute('COMMIT')
        except BaseException:
            con.execute('ROLLBACK')
            raise
