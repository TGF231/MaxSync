"""Gravador mínimo de DBF dBase III para os testes (campos C, N, D, L)."""
import struct
from datetime import date
from decimal import Decimal
from pathlib import Path


def _campo(nome: str, tipo: str, tam: int, dec: int = 0) -> bytes:
    return nome.encode('ascii').ljust(11, b'\0') + tipo.encode('ascii') + b'\0' * 4 + bytes([tam, dec]) + b'\0' * 14


def _valor(tipo: str, tam: int, dec: int, v) -> bytes:
    if tipo == 'C':
        return ('' if v is None else str(v)).encode('cp1252').ljust(tam)[:tam]
    if tipo == 'N':
        if v is None:
            return b' ' * tam
        return (f'{Decimal(str(v)):.{dec}f}').encode('ascii').rjust(tam)
    if tipo == 'D':
        return b' ' * 8 if v is None else v.strftime('%Y%m%d').encode('ascii')
    if tipo == 'L':
        return b'?' if v is None else (b'T' if v else b'F')
    raise ValueError(tipo)


def gravar_dbf(caminho: Path, campos: list[tuple], registros: list[dict], excluidos: tuple[int, ...] = (),
               cortar_bytes: int = 0, eof: bool = True) -> Path:
    """campos: (nome, tipo, tamanho[, decimais]). `excluidos`: índices marcados '*'.
    `cortar_bytes` remove bytes do fim (simula arquivo em gravação)."""
    campos = [(c + (0,))[:4] for c in campos]
    tam_reg = 1 + sum(c[2] for c in campos)
    tam_cab = 32 + 32 * len(campos) + 1
    hoje = date.today()
    cab = struct.pack('<BBBBLHH20x', 3, hoje.year - 1900, hoje.month, hoje.day, len(registros), tam_cab, tam_reg)
    corpo = b''.join(_campo(n, t, tm, d) for n, t, tm, d in campos) + b'\r'
    dados = b''
    for i, r in enumerate(registros):
        dados += b'*' if i in excluidos else b' '
        for n, t, tm, d in campos:
            dados += _valor(t, tm, d, r.get(n))
    if eof:
        dados += b'\x1a'
    bruto = cab + corpo + dados
    if cortar_bytes:
        bruto = bruto[:-cortar_bytes]
    caminho.write_bytes(bruto)
    return caminho


_NUMEROS_ESTOQUE = {
    'CODIGO': (6, 0), 'COD_MARCA': (5, 0), 'PCO_CUSTO': (14, 4), 'PCO_VENDA': (14, 3), 'PCO_COMPRA': (14, 4),
    'REAL_CUSTO': (14, 4), 'LUCRO': (5, 2), 'MARGEM_MIN': (5, 2), 'COMISSAO': (5, 2), 'MINIMO': (11, 3),
    'COD_NCM': (8, 0), 'PESO': (12, 3), 'TIPOITEM': (2, 0), 'ORIGEM': (1, 0), 'CST': (3, 0), 'ICMS': (5, 2),
    'ICMSPERCBC': (16, 2), 'FCP_ALIQ': (8, 4), 'IPI': (12, 4), 'CST_IPI': (2, 0), 'CSTIPIENT': (2, 0),
    'CST_PIS': (2, 0), 'ALIQPIS': (8, 4), 'CSTCOFINS': (2, 0), 'ALIQCOFINS': (8, 4), 'CSTPISENT': (2, 0),
    'ALIQPISENT': (8, 4), 'CSTCOFINSE': (2, 0), 'ALICOFINSE': (8, 4), 'CEST': (7, 0), 'ULT_FCOMP': (5, 0),
    'ESTOQUE': (11, 3), 'PCO_M_CUS': (14, 4)}


def campos_estoque(nomes: list[str]) -> list[tuple]:
    """Campos de um ESTOQUE.DBF de teste com os nomes dados, nos tipos e tamanhos do Autosys."""
    saida = []
    for n in nomes:
        if n in _NUMEROS_ESTOQUE:
            saida.append((n, 'N', *_NUMEROS_ESTOQUE[n]))
        elif n == 'INATIVO':
            saida.append((n, 'L', 1))
        elif n == 'ULT_MOVIM':
            saida.append((n, 'D', 8))
        else:
            saida.append((n, 'C', 60))
    return saida


def alterar_registro(caminho: Path, campo_chave: str, valor_chave, novos: dict) -> int:
    """Grava, no lugar e na largura fixa de cada campo, os valores `novos` do registro (não excluído) cujo
    `campo_chave` vale `valor_chave`. Só para cópias de teste. Devolve o índice do registro alterado."""
    with open(caminho, 'r+b') as f:
        cab = f.read(32)
        n_reg, tam_cab, tam_reg = struct.unpack('<LHH', cab[4:12])
        campos, pos = {}, 1
        f.seek(32)
        while True:
            d = f.read(32)
            if d[:1] == b'\r':
                break
            nome = d[:11].split(b'\0')[0].decode('ascii')
            campos[nome] = (chr(d[11]), pos, d[16], d[17])
            pos += d[16]
        tipo, pc, tc, dc = campos[campo_chave]
        alvo = _valor(tipo, tc, dc, valor_chave)
        for i in range(n_reg):
            f.seek(tam_cab + i * tam_reg)
            reg = f.read(tam_reg)
            if reg[:1] != b'*' and reg[pc:pc + tc] == alvo:
                for nome, v in novos.items():
                    t, p, tm, dec = campos[nome]
                    f.seek(tam_cab + i * tam_reg + p)
                    f.write(_valor(t, tm, dec, v))
                return i
    raise KeyError(f'{campo_chave}={valor_chave!r} não encontrado em {caminho}')
