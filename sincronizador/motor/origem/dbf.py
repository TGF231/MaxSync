"""Leitor de DBF (dBase III/Autosys) somente leitura, tolerante a arquivo em gravação.

O arquivo é aberto com `open(..., 'rb')` (compartilhado), nunca com escrita nem lock.
"""
import re
import struct
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterator, NamedTuple

from sincronizador.motor.valores import texto_dbf

_FORMATO_ALTERACAO = re.compile(r'\d{14}')


class _Campo(NamedTuple):
    nome: str
    tipo: str
    deslocamento: int  # dentro do registro (o byte 0 é a marca de exclusão)
    tamanho: int
    decimais: int


class _Cabecalho(NamedTuple):
    registros: int
    tam_cabecalho: int
    tam_registro: int
    campos: list[_Campo]


class _NaoFinito(Exception):
    """Número NaN ou infinito no campo N/F: lido como vazio, com aviso."""


def _numero(bruto: bytes, decimais: int) -> int | Decimal | None:
    s = bruto.decode('ascii', errors='replace').strip()
    if not s or s.startswith('*'):
        return None
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    if not d.is_finite():
        raise _NaoFinito
    if decimais == 0 and d == d.to_integral_value() and '.' not in s:
        return int(d)
    return d


def _data(bruto: bytes) -> date | None:
    s = bruto.decode('ascii', errors='replace').strip()
    if len(s) != 8 or not s.isdigit():
        return None
    try:
        return date(int(s[:4]), int(s[4:6]), int(s[6:]))
    except ValueError:
        return None


def _logico(bruto: bytes) -> bool | None:
    c = bruto.decode('ascii', errors='replace').strip().upper()
    if c in ('T', 'Y'):
        return True
    if c in ('F', 'N'):
        return False
    return None


def _converter(campo: _Campo, bruto: bytes) -> Any:
    t = campo.tipo
    if t == 'C':
        return texto_dbf(bruto.rstrip(b'\0'))
    if t in ('N', 'F'):
        return _numero(bruto, campo.decimais)
    if t == 'D':
        return _data(bruto)
    if t == 'L':
        return _logico(bruto)
    if t == 'M':
        return None  # memo não é lido: o .FPT/.DBT nunca é aberto
    raise ValueError(f'tipo de campo DBF não suportado: {t} ({campo.nome})')


class OrigemDbf:
    def __init__(self, pasta: Path):
        self.pasta = Path(pasta)

    def _caminho(self, tabela: str) -> Path:
        arq = self.pasta / (tabela if '.' in tabela else tabela + '.DBF')
        if arq.exists():
            return arq
        for p in self.pasta.glob('*'):  # o Windows ignora caixa; outros sistemas não
            if p.name.upper() == arq.name.upper():
                return p
        return arq

    def assinatura(self, tabela: str) -> tuple[float, int]:
        st = self._caminho(tabela).stat()
        return st.st_mtime, st.st_size

    def _cabecalho(self, f) -> _Cabecalho:
        cab = f.read(32)
        if len(cab) < 32:
            raise ValueError('arquivo DBF truncado no cabeçalho')
        registros, tam_cab, tam_reg = struct.unpack('<LHH', cab[4:12])
        campos: list[_Campo] = []
        desloc = 1
        while True:
            desc = f.read(32)
            if len(desc) < 32 or desc[0] == 0x0D:
                break
            nome = desc[:11].split(b'\0')[0].decode('ascii', errors='replace').upper()
            tam, dec = desc[16], desc[17]
            campos.append(_Campo(nome, chr(desc[11]), desloc, tam, dec))
            desloc += tam
        return _Cabecalho(registros, tam_cab, tam_reg, campos)

    def campos(self, tabela: str) -> list[str]:
        with open(self._caminho(tabela), 'rb') as f:
            return [c.nome for c in self._cabecalho(f).campos]

    def ler(self, tabela: str, campo_alteracao: str | None = None, desde: str | None = None,
            campos: list[str] | None = None, avisos: list[str] | None = None,
            sinais: dict | None = None) -> Iterator[dict]:
        """Registros não excluídos, em dicionários com nomes em maiúsculas.

        Com `desde`, só decodifica o registro se o campo de alteração (AAAAMMDDhhmmss) for
        >= `desde`, ou estiver vazio/fora do formato (nesses casos o registro é sempre candidato).
        `campos` limita o que é decodificado; chave e alteração não são acrescentadas sozinhas.
        Número NaN ou infinito é lido como vazio; ao fim da leitura, um aviso por campo vai para `avisos`.
        `sinais['curta'] = True` quando o arquivo tem menos registros que o cabeçalho indica (gravação em andamento
        ou arquivo truncado): a leitura não viu tudo.
        """
        nao_finitos: dict[str, int] = {}
        try:
            yield from self._ler(tabela, campo_alteracao, desde, campos, nao_finitos,
                                 {} if sinais is None else sinais)
        finally:
            if avisos is not None:
                for nome, n in nao_finitos.items():
                    qtd = '1 valor numérico inválido' if n == 1 else f'{n} valores numéricos inválidos'
                    avisos.append(f'{tabela}: {qtd} (NaN ou infinito) em {nome}, lidos como vazios')

    def _ler(self, tabela, campo_alteracao, desde, campos, nao_finitos: dict[str, int],
             sinais: dict) -> Iterator[dict]:
        with open(self._caminho(tabela), 'rb') as f:
            cab = self._cabecalho(f)
            por_nome = {c.nome: c for c in cab.campos}
            if campos is None:
                pedidos = cab.campos
            else:
                faltam = [n for n in campos if n.upper() not in por_nome]
                if faltam:
                    raise KeyError(f'campos inexistentes em {tabela}: {", ".join(faltam)}')
                pedidos = [por_nome[n.upper()] for n in campos]
            filtro = None
            if desde is not None and campo_alteracao is not None:
                filtro = por_nome.get(campo_alteracao.upper())
                if filtro is None:
                    raise KeyError(f'campo de alteração inexistente em {tabela}: {campo_alteracao}')
            f.seek(0, 2)
            tamanho = f.tell()
            if cab.tam_registro <= 0:
                return
            total = min(cab.registros, max(0, (tamanho - cab.tam_cabecalho) // cab.tam_registro))
            sinais['curta'] = total < cab.registros
            for i in range(total):
                inicio = cab.tam_cabecalho + i * cab.tam_registro
                f.seek(inicio)
                if f.read(1) == b'*':
                    continue
                if filtro is not None:
                    f.seek(inicio + filtro.deslocamento)
                    valor = texto_dbf(f.read(filtro.tamanho).rstrip(b'\0'))
                    if _FORMATO_ALTERACAO.fullmatch(valor) and valor < desde:
                        continue
                f.seek(inicio)
                reg = f.read(cab.tam_registro)
                if len(reg) < cab.tam_registro:
                    sinais['curta'] = True
                    return
                saida = {}
                for c in pedidos:
                    try:
                        saida[c.nome] = _converter(c, reg[c.deslocamento:c.deslocamento + c.tamanho])
                    except _NaoFinito:
                        saida[c.nome] = None
                        nao_finitos[c.nome] = nao_finitos.get(c.nome, 0) + 1
                yield saida
