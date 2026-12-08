from pathlib import Path

import pytest

from sincronizador import raiz
from sincronizador.motor.agendador import pasta_perfil
from sincronizador.motor.destino import TIPOS
from sincronizador.motor.mapeamento import carregar_preset

PROJETO = Path(__file__).resolve().parents[1]


def test_raiz_padrao_e_variavel(monkeypatch, tmp_path):
    monkeypatch.delenv('MAXSYNC_RAIZ', raising=False)
    monkeypatch.delenv('SINC_PERFIS', raising=False)
    assert raiz.raiz() == Path(r'C:\MaxSync')
    assert raiz.pasta_perfis() == Path(r'C:\MaxSync\perfis')
    monkeypatch.setenv('MAXSYNC_RAIZ', str(tmp_path))
    assert raiz.pasta_perfis() == tmp_path / 'perfis'
    assert raiz.pastas_presets() == [tmp_path / 'presets', PROJETO / 'presets']
    assert pasta_perfil('loja') == tmp_path / 'perfis' / 'loja'
    monkeypatch.setenv('SINC_PERFIS', str(tmp_path / 'outra'))
    assert pasta_perfil('loja') == tmp_path / 'outra' / 'loja'


def test_preset_por_par_origem_destino(monkeypatch, tmp_path):
    monkeypatch.setenv('MAXSYNC_RAIZ', str(tmp_path))
    pasta = raiz.localizar_preset('autosys_autopecas__upsystem')
    assert pasta == PROJETO / 'presets' / 'autosys_autopecas'
    assert raiz.localizar_preset('autosys_autopecas') == pasta
    preset = carregar_preset(pasta)
    assert preset.origem_tipo == 'autosys_dbf'
    assert preset.destino_tipo == 'upsystem_fb5'
    with pytest.raises(ValueError, match='não encontrado'):
        raiz.localizar_preset('autosys_autopecas__outro')


def test_tipo_de_destino_upsystem():
    tipo = TIPOS['upsystem_fb5']
    assert tipo.rotulo == 'UpSystem (Firebird 5)'
    assert [(c.nome, c.padrao) for c in tipo.campos] == [
        ('servidor', 'localhost'), ('porta', '3050'), ('banco', ''), ('usuario', 'SYSDBA')]


def test_congelado_procura_presets_ao_lado_do_executavel(monkeypatch, tmp_path):
    monkeypatch.setenv('MAXSYNC_RAIZ', str(tmp_path / 'raiz'))
    monkeypatch.setattr('sys.frozen', True, raising=False)
    monkeypatch.setattr('sys.executable', str(tmp_path / 'prog' / 'MaxSyncServico.exe'))
    assert raiz.pastas_presets() == [tmp_path / 'raiz' / 'presets', tmp_path / 'prog' / 'presets']
