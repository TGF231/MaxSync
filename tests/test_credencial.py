from sincronizador.motor.credencial import proteger, revelar


def test_proteger_revelar():
    texto = 'sen\u00e7a-Secreta 123 \u00ba'
    protegido = proteger(texto)
    assert 'Secreta' not in protegido
    assert protegido != texto
    assert revelar(protegido) == texto
