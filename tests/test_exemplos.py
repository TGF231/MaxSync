from sincronizador.motor.exemplos import exemplos
from tests.test_ciclo import amb  # noqa: F401  (fixture)


def test_exemplos_de_cadastro(amb):
    amb.gravar([{'CODIGO': i, 'DESCRICAO': f'marca {i}', 'DT_UPGRADE': '20261201120000'} for i in range(1, 6)])
    amb.ciclo()
    linha = next(l for l in amb.sessao.tabelas['TB_PROD_MARCA'] if l['PMAR_DESCRICAO'] == 'marca 2')
    linha['PMAR_DESCRICAO'] = 'mudada no destino'
    gravados = len(amb.sessao.comandos)
    ex = exemplos(amb.preset, 'marcas', amb.origem, amb.sessao, amb.estado, n=3)
    assert [e['chave'] for e in ex] == [(1,), (2,), (3,)]
    segundo = ex[1]
    assert segundo['origem'] == {'PMAR_DESCRICAO': 'marca 2'}
    assert segundo['convertido'] == {'PMAR_DESCRICAO': 'marca 2', 'PMAR_ATIVO': 'S'}
    assert segundo['destino']['PMAR_DESCRICAO'] == 'mudada no destino'
    assert len(amb.sessao.comandos) == gravados  # só leu


def test_exemplos_sem_estado_lista_vazia(amb):
    amb.gravar([{'CODIGO': 1, 'DESCRICAO': 'x', 'DT_UPGRADE': '20261201120000'}])
    assert exemplos(amb.preset, 'marcas', amb.origem, amb.sessao, amb.estado) == []
