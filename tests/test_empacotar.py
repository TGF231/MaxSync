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


def test_instalador_abre_painel_por_shellexec():
    # O painel pede elevação (requireAdministrator); CreateProcess falha com 740.
    from pathlib import Path
    iss = (Path(empacotar.__file__).parents[1] / 'instalador' / 'maxsync.iss').read_text(encoding='utf-8-sig')
    linhas = [l for l in iss.splitlines() if l.startswith('Filename: "{app}\MaxSync.exe"')]
    assert linhas and all('shellexec' in l for l in linhas)


def test_versao_unica_no_pacote_painel_e_instalador():
    import sincronizador
    from sincronizador.painel import janela
    assert sincronizador.__version__ == '0.2.1'
    assert janela.versao() == empacotar.versao() == sincronizador.__version__
