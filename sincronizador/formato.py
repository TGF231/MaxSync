"""Números e contagens no formato brasileiro (linha de comando e painel)."""


def numero(v, casas: int = 0) -> str:
    """Número no formato brasileiro: ponto nos milhares, vírgula nos decimais."""
    texto = f'{v:,.{casas}f}'
    return texto.replace(',', '\0').replace('.', ',').replace('\0', '.')


def qtd(n: int, singular: str, plural: str) -> str:
    return f'{numero(n)} {singular if n == 1 else plural}'
