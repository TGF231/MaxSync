"""Conversões nomeadas aplicadas ao valor de origem antes de gravar no destino."""
import re
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Callable

from .valores import decodificar, vazio


def _texto(v: Any, p: dict) -> str | None:
    if v is None:
        return None
    if isinstance(v, (bytes, bytearray)):
        v = decodificar(v)
    s = str(v).strip()
    return s or None


def _numero(v: Any, p: dict) -> Decimal | None:
    """Decimal do valor; vazio, texto que não é número, NaN e infinito: None."""
    if vazio(v) or isinstance(v, bool):
        return None
    try:
        d = v if isinstance(v, Decimal) else Decimal(str(v).strip())
    except InvalidOperation:
        return None
    return d if d.is_finite() else None


def _inteiro(v: Any, p: dict) -> int | None:
    """Inteiro do valor; com casas decimais, arredondado (meio para cima)."""
    d = _numero(v, p)
    return None if d is None else int(d.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _codigo_zeros(v: Any, p: dict) -> str | None:
    if vazio(v):
        return None
    d = _numero(v, p)
    s = str(int(d)) if d is not None and d.is_finite() else str(v).strip()
    return s.zfill(p.get('n', 0))


def _so_digitos(v: Any, p: dict) -> str | None:
    if v is None:
        return None
    s = re.sub(r'\D', '', str(v))
    return s or None


def _data(v: Any, p: dict) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = _so_digitos(v, p)
    if s is None or len(s) < 8:
        return None
    try:
        return datetime.strptime(s[:8], '%Y%m%d').date()
    except ValueError:
        return None


def _data_hora(v: Any, p: dict) -> datetime | None:
    if isinstance(v, datetime):
        return v
    s = _so_digitos(v, p)
    if s is None or len(s) != 14:
        return None
    try:
        return datetime.strptime(s, '%Y%m%d%H%M%S')
    except ValueError:
        return None


def _sim_nao(v: Any, p: dict) -> str:
    if isinstance(v, str):
        return 'S' if v.strip().upper() in ('S', 'T', '1', 'Y', 'SIM', 'TRUE', '.T.') else 'N'
    return 'S' if v else 'N'


def _depara(v: Any, p: dict) -> Any:
    return p.get('tabela', {}).get(str(v), p.get('padrao'))


def _constante(v: Any, p: dict) -> Any:
    return p.get('valor')


CONVERSOES: dict[str, Callable[[Any, dict], Any]] = {
    'texto': _texto,
    'numero': _numero,
    'inteiro': _inteiro,
    'codigo_zeros': _codigo_zeros,
    'so_digitos': _so_digitos,
    'data': _data,
    'data_hora': _data_hora,
    'sim_nao': _sim_nao,
    'depara': _depara,
    'constante': _constante,
}


def converter(nome: str, valor: Any, params: dict | None = None) -> Any:
    return CONVERSOES[nome](valor, params or {})
