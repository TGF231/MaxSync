from pathlib import Path

import pytest

from sincronizador.motor.agendador import Perfil, salvar_perfil
from sincronizador.painel.megui import tema


@pytest.fixture
def raiz_maxsync(tmp_path, monkeypatch, qapp):
    tema.iniciar(qapp)
    monkeypatch.setenv('MAXSYNC_RAIZ', str(tmp_path))
    monkeypatch.delenv('SINC_PERFIS', raising=False)
    return tmp_path


@pytest.fixture
def criar_perfil(raiz_maxsync):
    def criar(nome='loja', **extra):
        (raiz_maxsync / 'dbf').mkdir(exist_ok=True)
        dados = dict(nome=nome, pasta_origem=raiz_maxsync / 'dbf', servidor='localhost', porta=3050,
                     banco=r'C:\Dados\X.FDB', usuario='SYSDBA', senha_protegida='m1:x',
                     preset='autosys_autopecas')
        dados.update(extra)
        salvar_perfil(Perfil(**dados), raiz_maxsync / 'perfis')
        return raiz_maxsync / 'perfis' / nome
    return criar
