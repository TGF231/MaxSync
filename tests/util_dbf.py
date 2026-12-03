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
