from datetime import date

from sincronizador.acesso import senha_do_dia, senha_valida


def test_senha_do_dia():
    assert senha_do_dia(date(2026, 12, 7)) == 2578810
    assert senha_do_dia(date(2026, 1, 1)) == 32702


def test_aceita_ontem_e_amanha():
    hoje = date(2026, 12, 7)
    for d in (date(2026, 12, 6), hoje, date(2026, 12, 8)):
        assert senha_valida(str(senha_do_dia(d)), hoje)
    assert senha_valida(' 2578810 ', hoje)


def test_recusa_anteontem_e_texto():
    hoje = date(2026, 12, 7)
    assert not senha_valida(str(senha_do_dia(date(2026, 12, 5))), hoje)
    assert not senha_valida('abc', hoje)
    assert not senha_valida('', hoje)
