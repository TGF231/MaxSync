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
