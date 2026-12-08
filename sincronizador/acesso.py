"""Senha de acesso ao painel: a senha do dia, (30676 × mês × dia) + ano, pela data local."""
from datetime import date, timedelta


def senha_do_dia(d: date) -> int:
    return 30676 * d.month * d.day + d.year


def senha_valida(texto: str, hoje: date) -> bool:
    """Aceita a de ontem, a de hoje e a de amanhã (relógio do cliente adiantado ou atrasado, virada da meia-noite)."""
    texto = (texto or '').strip()
    return texto.isdigit() and int(texto) in {senha_do_dia(hoje + timedelta(days=n)) for n in (-1, 0, 1)}
