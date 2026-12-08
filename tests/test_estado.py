import threading
from datetime import date, datetime
from decimal import Decimal

from sincronizador.motor.estado import Estado
from sincronizador.motor.valores import igual


def test_lote_so_vale_depois_de_aplicar(tmp_path):
    e = Estado(tmp_path / 'e.db')
    lote = e.novo_lote('produto')
    lote.marca = 'M1'
    lote.assinatura = (123.5, 10)
    lote.espelhar(('001',), {'nome': 'A'})
    assert e.marca('produto') is None and e.assinatura('produto') is None
    assert e.espelho('produto') == {}
    e.aplicar(lote)
    assert e.marca('produto') == 'M1' and e.assinatura('produto') == (123.5, 10)
    assert e.espelho('produto') == {('001',): {'nome': 'A'}}
    assert e.marca('outro') is None
    e.close()


def test_espelho_e_ids_persistem(tmp_path):
    caminho = tmp_path / 'e.db'
    e = Estado(caminho)
    lote = e.novo_lote('produto')
    valores = {'preco': Decimal('10.50'), 'dt': date(2026, 1, 2), 'hora': datetime(2026, 1, 2, 3, 4, 5),
               'bin': b'\x00\xe7', 'txt': 'açúcar', 'n': 3, 'f': 1.5, 'nulo': None, 'ok': True}
    lote.espelhar(('a', 1), valores)
    lote.ligar_id('produto', ('a', 1), 77)
    lote.incluir_proprio('grupos', ('G', 1))
    lote.incluir_proprio('grupos', ('G', 2))
    lote.remover_proprio('grupos', ('G', 2))
    e.aplicar(lote)
    e.close()

    e = Estado(caminho)
    esp = e.espelho('produto')
    assert list(esp) == [('a', 1)]
    lido = esp[('a', 1)]
    assert lido == valores
    for k, v in valores.items():
        assert type(lido[k]) is type(v)
        assert igual(lido[k], v)
    assert e.id_de('produto', ('a', 1)) == 77 and e.id_de('produto', ('x',)) is None
    assert e.ids('produto') == {('a', 1): 77}
    assert e.proprios('grupos') == {('G', 1)}
    assert e.proprios('vazia') == set()
    e.close()


def test_lote_atualiza_so_as_chaves_tocadas(tmp_path):
    e = Estado(tmp_path / 'e.db')
    l1 = e.novo_lote('p')
    l1.espelhar(('1',), {'v': 1})
    l1.espelhar(('2',), {'v': 2})
    e.aplicar(l1)
    l2 = e.novo_lote('p')
    l2.espelhar(('2',), {'v': 3})
    e.aplicar(l2)
    assert e.espelho('p') == {('1',): {'v': 1}, ('2',): {'v': 3}}
    assert e.marca('p') is None
    e.close()


def test_historico_filtra(tmp_path):
    e = Estado(tmp_path / 'e.db')
    l1 = e.novo_lote('produto')
    l1.ciclo = 'c1'
    l1.alteracao('PRODUTO', ('001',), 'preco', Decimal('1'), Decimal('2'))
    e.aplicar(l1)
    l2 = e.novo_lote('cliente')
    l2.ciclo = 'c2'
    l2.alteracao('CLIENTE', ('ç9',), 'nome', 'A', 'B')
    e.aplicar(l2)
    todos = e.historico()
    assert [h['tabela'] for h in todos] == ['CLIENTE', 'PRODUTO']
    assert set(todos[0]) == {'quando', 'ciclo', 'entidade', 'tabela', 'chave', 'campo', 'antes', 'depois'}
    assert todos[0]['ciclo'] == 'c2' and todos[0]['chave'] == ('ç9',) and todos[0]['entidade'] == 'cliente'
    assert todos[1]['antes'] == Decimal('1') and todos[1]['depois'] == Decimal('2')
    assert [h['campo'] for h in e.historico(filtro='preco')] == ['preco']
    assert [h['tabela'] for h in e.historico(filtro='cliente')] == ['CLIENTE']
    assert [h['tabela'] for h in e.historico(filtro='ç9')] == ['CLIENTE']
    assert e.historico(filtro='nada') == []
    assert len(e.historico(limite=1)) == 1
    e.close()


def test_tem_identidades(tmp_path):
    e = Estado(tmp_path / 'e.db')
    assert not e.tem_identidades()
    lote = e.novo_lote('produtos')
    lote.ligar_id('produtos', (1,), 10)
    e.aplicar(lote)
    assert e.tem_identidades()
    e.close()


def test_estado_antigo_ganha_a_entidade_no_historico(tmp_path):
    import sqlite3
    con = sqlite3.connect(tmp_path / 'e.db')
    con.execute('CREATE TABLE historico(seq INTEGER PRIMARY KEY AUTOINCREMENT, quando TEXT NOT NULL, ciclo TEXT, '
                'tabela TEXT NOT NULL, chave TEXT NOT NULL, campo TEXT NOT NULL, antes TEXT, depois TEXT)')
    con.execute("INSERT INTO historico(quando, ciclo, tabela, chave, campo, antes, depois) "
                "VALUES('2026-12-01T10:00:00', 'c0', 'T', '[1]', 'X', '1', '2')")
    con.commit()
    con.close()
    e = Estado(tmp_path / 'e.db')
    lote = e.novo_lote('produtos')
    lote.alteracao('T', (2,), 'X', 1, 3)
    e.aplicar(lote)
    assert [(h['entidade'], h['chave']) for h in e.historico()] == [('produtos', (2,)), (None, (1,))]
    e.close()


def test_aplicar_em_threads(tmp_path):
    e = Estado(tmp_path / 'e.db')
    erros = []

    def trabalho(i):
        try:
            ent = f'ent{i}'
            for j in range(10):
                lote = e.novo_lote(ent)
                lote.marca = f'm{j}'
                lote.espelhar((j,), {'v': j})
                lote.ligar_id('t', (ent, j), j)
                lote.alteracao('T', (j,), 'c', j, j + 1)
                e.aplicar(lote)
        except Exception as ex:  # noqa: BLE001
            erros.append(ex)

    ts = [threading.Thread(target=trabalho, args=(i,)) for i in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not erros
    for i in range(8):
        assert e.marca(f'ent{i}') == 'm9'
        assert len(e.espelho(f'ent{i}')) == 10
    assert len(e.ids('t')) == 80
    assert len(e.historico(limite=1000)) == 80
    e.close()


# ---------------------------------------------------------------- pedidos e resultados (MaxSync)
def test_pedido_vai_e_volta(tmp_path):
    e = Estado(tmp_path / 'e.sqlite')
    n = e.pedir('sincronizar')
    assert [p['tipo'] for p in e.pedidos_abertos()] == ['sincronizar']
    p = e.proximo_pedido()
    assert (p['id'], p['tipo']) == (n, 'sincronizar') and p['criado']
    e.concluir_pedido(n, None)
    assert e.pedidos_abertos() == [] and e.proximo_pedido() is None


def test_pedido_aberto_nao_sai_duas_vezes(tmp_path):
    e = Estado(tmp_path / 'e.sqlite')
    e.pedir('simular')
    outro = Estado(tmp_path / 'e.sqlite')  # o painel e o serviço abrem o mesmo arquivo
    assert e.proximo_pedido()['tipo'] == 'simular'
    assert outro.proximo_pedido() is None
    assert len(outro.pedidos_abertos()) == 1  # iniciado, ainda não concluído


def test_pedido_devolvido_sai_de_novo(tmp_path):
    e = Estado(tmp_path / 'e.sqlite')
    n = e.pedir('completa')
    e.proximo_pedido()
    e.devolver_pedido(n)
    assert e.proximo_pedido()['id'] == n
    e.reabrir_pedidos()  # serviço reiniciado com pedido em curso
    assert e.proximo_pedido()['id'] == n


def test_pedido_desconhecido_recusado(tmp_path):
    import pytest
    with pytest.raises(ValueError):
        Estado(tmp_path / 'e.sqlite').pedir('apagar')


def test_ultimos_resultados_por_entidade(tmp_path):
    from sincronizador.motor.ciclo import Resultado
    e = Estado(tmp_path / 'e.sqlite')
    e.registrar_resultados('c1', datetime(2026, 12, 7, 10), [Resultado('produtos', lidos=5, inseridos=1),
                                                             Resultado('marcas', erro='falhou')])
    e.registrar_resultados('c2', datetime(2026, 12, 7, 10, 5), [Resultado('produtos', lidos=7, avisos=['x'])])
    r = e.ultimos_resultados()
    assert r['produtos']['lidos'] == 7 and r['produtos']['avisos'] == ['x'] and r['produtos']['ciclo'] == 'c2'
    assert r['produtos']['quando'] == datetime(2026, 12, 7, 10, 5)
    assert r['marcas']['erro'] == 'falhou' and r['marcas']['ciclo'] == 'c1'


def test_historico_paginado_no_sql(tmp_path):
    from sincronizador.motor.estado import Lote
    e = Estado(tmp_path / 'e.sqlite')
    lote = Lote('produtos')
    for i in range(10_000):
        lote.alteracao('PRODUTO', (i,), 'PRECO' if i % 2 else 'NOME', i, i + 1)
    e.aplicar(lote)
    assert e.contar_historico() == 10_000
    assert e.contar_historico('preco') == 5_000
    sqls = []
    e._con().set_trace_callback(sqls.append)
    pagina = e.historico(limite=50, filtro='preco', deslocamento=50)
    e._con().set_trace_callback(None)
    assert len(pagina) == 50 and all(h['campo'] == 'PRECO' for h in pagina)
    assert pagina[0]['chave'] == (9999 - 100,)
    assert any('LIMIT' in s and 'OFFSET' in s for s in sqls)
    assert [h['entidade'] for h in e.historico(limite=1, filtro='produtos')] == ['produtos']
