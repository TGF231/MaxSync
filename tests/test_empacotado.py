"""O executável congelado do serviço (`dist/MaxSync/MaxSyncServico.exe`) roda um ciclo numa cópia `SINC_TESTE_`."""
import os
import subprocess
from pathlib import Path

import pytest

from sincronizador.motor.agendador import Perfil, salvar_perfil
from sincronizador.motor.credencial import proteger
from sincronizador.motor.estado import Estado
from tests.test_aceitacao import PASTA_DBF

EXE = Path(__file__).resolve().parents[1] / 'dist' / 'MaxSync' / 'MaxSyncServico.exe'

pytestmark = [pytest.mark.integracao,
              pytest.mark.skipif(not EXE.exists(), reason='rode ferramentas/empacotar.py antes'),
              pytest.mark.skipif(not PASTA_DBF.is_dir(), reason=f'pasta de DBFs ausente: {PASTA_DBF}')]


def test_servico_empacotado_sincroniza_copia(tmp_path, banco_proprio):
    salvar_perfil(Perfil(nome='loja', pasta_origem=PASTA_DBF, servidor='localhost', porta=3050,
                         banco=banco_proprio['banco'], usuario=banco_proprio['usuario'],
                         senha_protegida=proteger(banco_proprio['senha']), preset='autosys_autopecas'),
                  tmp_path / 'perfis')
    env = {k: v for k, v in os.environ.items() if not k.startswith(('SINC_', 'ISC_'))}
    env['MAXSYNC_RAIZ'] = str(tmp_path)
    r = subprocess.run([str(EXE), 'debug', '--uma-vez'], env=env, capture_output=True, timeout=1800)
    assert r.returncode == 0, r.stderr[-2000:]
    resultados = Estado(tmp_path / 'perfis' / 'loja' / 'estado.sqlite').ultimos_resultados()
    log = (tmp_path / 'logs' / 'servico.log').read_text(encoding='utf-8', errors='replace')
    assert resultados and not [e for e, x in resultados.items() if x.get('erro')], log[-3000:]
    senha = banco_proprio['senha'].encode()
    assert not [f for f in tmp_path.rglob('*') if f.is_file() and senha in f.read_bytes()]


def test_painel_pede_elevacao():
    r"""C:\MaxSync\perfis só abre para Administradores: o painel precisa do token elevado."""
    assert b'requireAdministrator' in (EXE.parent / 'MaxSync.exe').read_bytes()
