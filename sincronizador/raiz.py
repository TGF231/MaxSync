r"""Onde o MaxSync guarda perfis e presets: `C:\MaxSync` (ou MAXSYNC_RAIZ)."""
import json
import os
from pathlib import Path

PROJETO = Path(__file__).resolve().parents[1]
RAIZ_PADRAO = Path(r'C:\MaxSync')


def raiz() -> Path:
    return Path(os.environ.get('MAXSYNC_RAIZ') or RAIZ_PADRAO)


def pasta_perfis() -> Path:
    return raiz() / 'perfis'


def pastas_presets() -> list[Path]:
    r"""Presets instalados (`<raiz>\presets`) e, em desenvolvimento, os do projeto; a primeira que tiver vence."""
    return [raiz() / 'presets', PROJETO / 'presets']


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
