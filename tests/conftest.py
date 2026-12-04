import os
import subprocess
import uuid
from pathlib import Path

import pytest

GBAK = 'C:/Program Files/Firebird/Firebird_5_0/gbak.exe'
BANCO_ORIGEM = r'C:\UpSystem\Dados\DADOS_LIMPO.FDB'
# banco já migrado: só o gbak o lê (backup), nunca é aberto de outra forma
BANCO_MIGRADO = r'C:\Users\User\Desktop\99-MIGRACAO\99.01-EM ANDAMENTO\MIRANTE\DADOS - Copia.FDB'
SERVICO = 'localhost/3050:service_mgr'
PASTA_DADOS = Path(r'C:\UpSystem\Dados')


def _credencial():
    return os.environ.get('SINC_FB_USUARIO'), os.environ.get('SINC_FB_SENHA')


def pytest_collection_modifyitems(config, items):
    usuario, senha = _credencial()
    if usuario and senha:
        return
    pular = pytest.mark.skip(reason='SINC_FB_USUARIO/SINC_FB_SENHA ausentes')
    for item in items:
        if 'integracao' in item.keywords:
            item.add_marker(pular)


def _gbak(env, *args):
    r = subprocess.run([GBAK, *args], env=env, capture_output=True, text=True,
                       encoding='cp1252', errors='replace')
    if r.returncode:
        raise RuntimeError(f'gbak falhou ({r.returncode}): {(r.stdout + r.stderr)[-800:]}')


def _copia_banco(origem: str = BANCO_ORIGEM):
    """Cópia gbak de `origem` (por padrão DADOS_LIMPO.FDB), apagada no fim. Gera o dict de conexão."""
    usuario, senha = _credencial()
    if not (usuario and senha):
        pytest.skip('SINC_FB_USUARIO/SINC_FB_SENHA ausentes')
    sufixo = uuid.uuid4().hex
    fdb = PASTA_DADOS / f'SINC_TESTE_{sufixo}.FDB'
    fbk = PASTA_DADOS / f'SINC_TESTE_{sufixo}.fbk'
    # senha só pelo ambiente do gbak, nunca na linha de comando
    env = dict(os.environ, ISC_USER=usuario, ISC_PASSWORD=senha)
    try:
        # via service manager: caminhos são do servidor
        _gbak(env, '-b', '-g', '-se', SERVICO, origem, str(fbk))
        _gbak(env, '-c', '-se', SERVICO, str(fbk), str(fdb))
        yield {'servidor': 'localhost', 'porta': 3050, 'banco': str(fdb),
               'usuario': usuario, 'senha': senha}
    finally:
        for caminho in (fdb, fbk):
            try:
                caminho.unlink(missing_ok=True)
            except OSError:
                pass


@pytest.fixture(scope='session')
def banco_teste():
    """Cópia gbak de DADOS_LIMPO.FDB compartilhada pela sessão de testes."""
    yield from _copia_banco()


@pytest.fixture(scope='module')
def banco_limpo():
    """Cópia gbak de DADOS_LIMPO.FDB só deste módulo: nenhum outro teste grava nela antes."""
    yield from _copia_banco()


@pytest.fixture(scope='module')
def banco_pessoas():
    """Outra cópia gbak de DADOS_LIMPO.FDB só deste módulo, para a carga de pessoas (com estado próprio)."""
    yield from _copia_banco()


@pytest.fixture
def banco_proprio():
    """Cópia gbak de DADOS_LIMPO.FDB só deste teste."""
    yield from _copia_banco()


@pytest.fixture(scope='module')
def banco_produtos():
    """Outra cópia gbak de DADOS_LIMPO.FDB só deste módulo, para a carga de produtos (com estado próprio)."""
    yield from _copia_banco()


@pytest.fixture
def banco_copia():
    """Cópia gbak do banco já migrado (MIRANTE, DADOS - Copia.FDB) só deste teste."""
    if not Path(BANCO_MIGRADO).is_file():
        pytest.skip(f'banco migrado ausente: {BANCO_MIGRADO}')
    yield from _copia_banco(BANCO_MIGRADO)


@pytest.fixture
def bancos_copia_ab():
    """Duas cópias gbak do banco já migrado (DADOS - Copia.FDB) só deste teste, apagadas no fim."""
    if not Path(BANCO_MIGRADO).is_file():
        pytest.skip(f'banco migrado ausente: {BANCO_MIGRADO}')
    a, b = _copia_banco(BANCO_MIGRADO), _copia_banco(BANCO_MIGRADO)
    try:
        yield next(a), next(b)
    finally:
        a.close()
        b.close()
