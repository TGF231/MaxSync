"""Gera a chave deste build do instalador em `sincronizador/_chave_build.py` (fora do git).

A chave entra como entropia da DPAPI de máquina: a senha do banco gravada num perfil só abre nesta máquina e com o
MaxSync deste instalador."""
import secrets
from pathlib import Path

ARQUIVO = Path(__file__).resolve().parents[1] / 'sincronizador' / '_chave_build.py'


def gerar(destino: Path = ARQUIVO) -> bytes:
    chave = secrets.token_bytes(32)
    destino.write_text(f'CHAVE = {chave!r}\n', encoding='ascii')
    return chave


if __name__ == '__main__':
    gerar()
    print(f'Chave gerada em {ARQUIVO}.')
