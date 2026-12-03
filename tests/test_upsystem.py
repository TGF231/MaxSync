import pytest

from sincronizador.motor.destino.memoria import SessaoMemoria
from sincronizador.motor.destino.upsystem import UpSystem


@pytest.fixture
def upsystem(banco_teste):
    return UpSystem(**banco_teste)


@pytest.fixture
def sessao(upsystem):
    s = upsystem.abrir()
    yield s
    s.fechar()


@pytest.mark.integracao
def test_testar_devolve_versao(upsystem):
    assert upsystem.testar()


@pytest.mark.integracao
def test_colunas_do_ddl(sessao):
    tipos = sessao.colunas('TB_PRODUTO')
    assert tipos['PRD_PRECO_VENDA'] in ('NUMERIC', 'DECIMAL', 'DOUBLE', 'BIGINT')


@pytest.mark.integracao
def test_maior_devolve_inteiro(sessao):
    assert isinstance(sessao.maior('TB_PROD_MARCA', 'PMAR_ID'), int)


@pytest.mark.integracao
def test_upsystem_ida_e_volta(sessao):
    nome = 'TESTE º Ç SINC'
    codigo = sessao.maior('TB_PROD_MARCA', 'PMAR_ID') + 1
    sessao.inserir('TB_PROD_MARCA', {'PMAR_EMPRESA': 1, 'PMAR_ID': codigo,
                                     'PMAR_DESCRICAO': nome})
    lido = sessao.ler('TB_PROD_MARCA', ['PMAR_EMPRESA', 'PMAR_ID'],
                      onde='PMAR_ID = %d' % codigo)
    assert lido[(1, codigo)]['PMAR_DESCRICAO'] == nome
    sessao.atualizar('TB_PROD_MARCA', {'PMAR_EMPRESA': 1, 'PMAR_ID': codigo},
                     {'PMAR_DESCRICAO': 'OUTRO'})
    assert sessao.ler('TB_PROD_MARCA', ['PMAR_EMPRESA', 'PMAR_ID'],
                      ['PMAR_DESCRICAO'])[(1, codigo)]['PMAR_DESCRICAO'] == 'OUTRO'
    sessao.rollback()
    assert (1, codigo) not in sessao.ler('TB_PROD_MARCA', ['PMAR_EMPRESA', 'PMAR_ID'])


def test_identificador_invalido_recusado():
    from sincronizador.motor.destino.upsystem import validar_identificador
    with pytest.raises(ValueError):
        validar_identificador('TB; DROP TABLE X')
    assert validar_identificador('TB_PRODUTO') == 'TB_PRODUTO'


def test_memoria_registra_commit_rollback():
    s = SessaoMemoria({'T': [{'ID': 1, 'N': 'a'}]}, {'T': {'ID': 'INTEGER'}})
    s.inserir('T', {'ID': 2, 'N': 'b'})
    s.atualizar('T', {'ID': 1}, {'N': 'z'})
    assert s.ler('T', ['ID'])[(1,)]['N'] == 'z'
    assert s.maior('T', 'ID') == 2
    s.rollback()
    assert list(s.ler('T', ['ID'])) == [(1,)]
    assert s.ler('T', ['ID'])[(1,)]['N'] == 'a'
    s.inserir('T', {'ID': 3, 'N': 'c'})
    s.commit()
    s.rollback()
    assert (3,) in s.ler('T', ['ID'])
    s.excluir('T', {'ID': 3})
    assert (3,) not in s.ler('T', ['ID'])
    assert s.comandos[0] == ('inserir', 'T', {'ID': 2, 'N': 'b'})
    assert s.comandos[1] == ('atualizar', 'T', {'chave': {'ID': 1}, 'campos': {'N': 'z'}})
    assert s.colunas('T') == {'ID': 'INTEGER'}
    assert SessaoMemoria().maior('X', 'ID') == 0


def test_memoria_falhar_em():
    s = SessaoMemoria({'T': []}, falhar_em=lambda op, t, d: op == 'inserir')
    with pytest.raises(RuntimeError):
        s.inserir('T', {'ID': 1})
