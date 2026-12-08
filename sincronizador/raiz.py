r"""Onde o MaxSync guarda perfis e presets: `C:\MaxSync` (ou MAXSYNC_RAIZ)."""
import json
import os
import sys
from pathlib import Path

PROJETO = Path(__file__).resolve().parents[1]
RAIZ_PADRAO = Path(r'C:\MaxSync')


def raiz() -> Path:
    return Path(os.environ.get('MAXSYNC_RAIZ') or RAIZ_PADRAO)


def pasta_perfis() -> Path:
    return raiz() / 'perfis'


def pastas_presets() -> list[Path]:
    r"""Presets instalados (`<raiz>\presets`) e os que vêm com o programa (ao lado do executável, ou os do
    projeto em desenvolvimento); a primeira que tiver vence."""
    programa = Path(sys.executable).parent if getattr(sys, 'frozen', False) else PROJETO
    return [raiz() / 'presets', programa / 'presets']


def _destino(pasta: Path) -> str:
    meta = json.loads((pasta / 'preset.json').read_text(encoding='utf-8'))
    return meta.get('destino', {}).get('tipo', '')


def localizar_preset(nome: str) -> Path:
    """Pasta do preset pelo nome da pasta, ou por `<origem>__<destino>` (pasta `<origem>` cujo destino declarado
    começa por `<destino>`, ex.: `autosys_autopecas__upsystem` → destino `upsystem_fb5`)."""
    origem, _, destino = nome.partition('__')
    for base in pastas_presets():
        if (base / nome / 'preset.json').is_file():
            return base / nome
        pasta = base / origem
        if destino and (pasta / 'preset.json').is_file() and _destino(pasta).split('_')[0] == destino:
            return pasta
    raise ValueError(f'Preset "{nome}" não encontrado em {", ".join(map(str, pastas_presets()))}.')


def presets_disponiveis() -> list[tuple[str, str]]:
    """(pasta, nome para a tela) de cada preset instalado, sem repetir a mesma pasta."""
    vistos: dict[str, str] = {}
    for base in pastas_presets():
        if not base.is_dir():
            continue
        for pasta in sorted(base.iterdir()):
            arquivo = pasta / 'preset.json'
            if pasta.name not in vistos and arquivo.is_file():
                vistos[pasta.name] = json.loads(arquivo.read_text(encoding='utf-8')).get('nome', pasta.name)
    return list(vistos.items())
