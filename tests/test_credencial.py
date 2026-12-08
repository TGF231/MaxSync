from sincronizador.motor.credencial import proteger, revelar


def test_proteger_revelar():
    texto = 'sen\u00e7a-Secreta 123 \u00ba'
    protegido = proteger(texto)
    assert 'Secreta' not in protegido
    assert protegido != texto
    assert revelar(protegido) == texto


def test_revelar_de_outro_usuario_explica_em_portugues():
    import base64

    import pytest
    from sincronizador.motor.credencial import SenhaIlegivel
    with pytest.raises(SenhaIlegivel) as exc:
        revelar(base64.b64encode(b'nao e um blob dpapi').decode('ascii'))
    texto = str(exc.value)
    assert 'outro usuário do Windows' in texto and 'perfil criar' in texto and 'Errno' not in texto


def test_protege_em_escopo_de_maquina():
    from sincronizador.motor.credencial import antiga
    protegida = proteger('segredo-123')
    assert protegida.startswith('m1:')
    assert not antiga(protegida)
    assert revelar(protegida) == 'segredo-123'


def test_converte_senha_antiga():
    import base64
    from sincronizador.motor import credencial
    velha = base64.b64encode(credencial._aplicar(credencial._crypt32.CryptProtectData, b'segredo-velho')).decode()
    assert credencial.antiga(velha)
    assert revelar(velha) == 'segredo-velho'


def test_chave_do_build_e_entropia(monkeypatch):
    from sincronizador.motor import credencial
    protegida = proteger('segredo-123')
    monkeypatch.setattr(credencial, 'CHAVE_BUILD', b'outra-chave-de-outro-instalador')
    import pytest
    with pytest.raises(credencial.SenhaIlegivel):
        revelar(protegida)
