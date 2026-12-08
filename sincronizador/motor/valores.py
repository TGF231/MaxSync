"""Igualdade de valores e decodificação de texto do Autosys (DBF)."""
from decimal import Decimal, InvalidOperation
from typing import Any

_INDEFINIDOS_CP1252 = (0x81, 0x8D, 0x8F, 0x90, 0x9D)


def decodificar(bruto: bytes) -> str:
    """cp1252 sem perda: os 5 bytes indefinidos viram o ponto de código de mesmo valor."""
    return ''.join(chr(x) if x in _INDEFINIDOS_CP1252 else bytes([x]).decode('cp1252') for x in bytes(bruto))


def texto_dbf(bruto: bytes) -> str:
    """Texto do DBF: cp1252; campos gravados em UTF-8 (mojibake) são recuperados.

    Porta de `txt()` do migrador: remove espaços nas duas pontas (padding do DBF).
    """
    b = bytes(bruto).strip()
    if any(x > 127 for x in b):
        try:
            return b.decode('utf-8')
        except UnicodeDecodeError:
            pass
    return decodificar(b)


def vazio(v: Any) -> bool:
    if v is None:
        return True
    if isinstance(v, (bytes, bytearray)):
        v = decodificar(v)
    return isinstance(v, str) and v.strip() == ''


def _como_decimal(v: Any) -> Decimal | None:
    if isinstance(v, bool) or not isinstance(v, (int, float, Decimal)):
        return None
    try:
        return v if isinstance(v, Decimal) else Decimal(str(v))
    except InvalidOperation:
        return None


def canonico(v: Any) -> Any:
    """Forma canônica para comparar chaves (ex.: em dicionários), coerente com `igual`:
    vazio → None, bytes → texto, texto sem espaços à direita, número integral → int,
    demais números → Decimal normalizado. Número e texto continuam diferentes."""
    if vazio(v):
        return None
    if isinstance(v, (bytes, bytearray)):
        v = decodificar(v)
    n = _como_decimal(v)
    if n is not None:
        if not n.is_finite():
            return n
        return int(n) if n == n.to_integral_value() else n.normalize()
    if isinstance(v, str):
        return v.rstrip()
    return v


def igual(a: Any, b: Any) -> bool:
    """Compara valores de origem e destino. Número x texto é diferente."""
    if vazio(a) or vazio(b):
        return vazio(a) and vazio(b)
    if isinstance(a, (bytes, bytearray)) and isinstance(b, (bytes, bytearray)):
        return bytes(a) == bytes(b)
    if isinstance(a, (bytes, bytearray)):
        a = decodificar(a)
    if isinstance(b, (bytes, bytearray)):
        b = decodificar(b)
    na, nb = _como_decimal(a), _como_decimal(b)
    if na is not None or nb is not None:
        return na is not None and nb is not None and na == nb
    if isinstance(a, str) and isinstance(b, str):
        return a.rstrip() == b.rstrip()
    return a == b
