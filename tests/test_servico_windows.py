import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.windows


def test_debug_roda_um_passo(tmp_path):
    (tmp_path / 'perfis' / 'ruim').mkdir(parents=True)
    (tmp_path / 'perfis' / 'ruim' / 'perfil.json').write_text('{quebrado', encoding='utf-8')
    env = {**os.environ, 'MAXSYNC_RAIZ': str(tmp_path)}
    r = subprocess.run([sys.executable, '-m', 'sincronizador.servico', 'debug', '--uma-vez'], env=env,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    log = (tmp_path / 'logs' / 'servico.log').read_text(encoding='utf-8')
    assert 'Serviço iniciado' in log and 'Perfil "ruim"' in log and 'Serviço parado' in log


def test_estado_do_servico_nao_instalado():
    from sincronizador.servico import windows
    assert windows.estado_servico() in {'não instalado', 'parado', 'rodando'}
