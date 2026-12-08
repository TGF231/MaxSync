"""Gera o instalador do MaxSync: `python ferramentas/empacotar.py`.

1. chave nova deste build em `sincronizador/_chave_build.py` (fora do git);
2. PyInstaller com `ferramentas/MaxSync.spec` → `dist/MaxSync/` (MaxSync.exe, MaxSyncServico.exe, presets/);
3. Inno Setup (`ISCC`) com `instalador/maxsync.iss` → `dist/MaxSync-<versão>-instalador.exe`."""
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

PROJETO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJETO))

from ferramentas.chave_build import gerar as gerar_chave  # noqa: E402

ISCC_PADRAO = (r'C:\Program Files\Inno Setup 7\ISCC.exe', r'C:\Program Files (x86)\Inno Setup 6\ISCC.exe',
               r'C:\Program Files\Inno Setup 6\ISCC.exe')


def versao() -> str:
    return tomllib.loads((PROJETO / 'pyproject.toml').read_text(encoding='utf-8'))['project']['version']


def achar_iscc() -> str:
    for caminho in (os.environ.get('ISCC'), *ISCC_PADRAO):
        if caminho and Path(caminho).exists():
            return caminho
    achado = shutil.which('ISCC')
    if not achado:
        raise SystemExit('Inno Setup (ISCC.exe) não encontrado. Instale-o ou informe o caminho em ISCC.')
    return achado


def comando_iscc(iscc: str, ver: str, dist: Path) -> list[str]:
    return [iscc, f'/DVersao={ver}', f'/DDist={dist}', f'/O{dist}', str(PROJETO / 'instalador' / 'maxsync.iss')]


def main() -> None:
    dist = PROJETO / 'dist'
    gerar_chave()
    subprocess.run([sys.executable, '-m', 'ferramentas.gerar_icone', str(PROJETO / 'build' / 'maxsync.ico')],
                   check=True, cwd=PROJETO)
    subprocess.run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--distpath', str(dist),
                    '--workpath', str(PROJETO / 'build'), str(PROJETO / 'ferramentas' / 'MaxSync.spec')],
                   check=True, cwd=PROJETO)
    presets = dist / 'MaxSync' / 'presets'
    shutil.rmtree(presets, ignore_errors=True)
    shutil.copytree(PROJETO / 'presets', presets, ignore=shutil.ignore_patterns('__pycache__'))
    subprocess.run(comando_iscc(achar_iscc(), versao(), dist), check=True, cwd=PROJETO)
    print(f'Instalador: {dist / f"MaxSync-{versao()}-instalador.exe"}')


if __name__ == '__main__':
    main()
