import ast

from ferramentas import empacotar


def test_chave_build_gerada_e_diferente(tmp_path):
    a, b = tmp_path / 'a.py', tmp_path / 'b.py'
    ka, kb = empacotar.gerar_chave(a), empacotar.gerar_chave(b)
    lidas = [ast.literal_eval(f.read_text(encoding='ascii').split('=', 1)[1].strip()) for f in (a, b)]
    assert lidas == [ka, kb]
    assert len(ka) == len(kb) == 32 and ka != kb


def test_comando_do_inno_leva_versao_e_pastas(tmp_path):
    cmd = empacotar.comando_iscc(r'C:\ISCC.exe', '0.1.0', tmp_path / 'dist')
    assert cmd[0] == r'C:\ISCC.exe'
    assert '/DVersao=0.1.0' in cmd and f'/DDist={tmp_path / "dist"}' in cmd
    assert cmd[-1].endswith('maxsync.iss')
