import os
import subprocess
import sys

import pytest

from sincronizador.motor.destino.memoria import ChaveDuplicadaError, SessaoMemoria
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
                      filtro={'PMAR_ID': codigo})
    assert lido[(1, codigo)]['PMAR_DESCRICAO'] == nome
    sessao.atualizar('TB_PROD_MARCA', {'PMAR_EMPRESA': 1, 'PMAR_ID': codigo},
                     {'PMAR_DESCRICAO': 'OUTRO'})
    assert sessao.ler('TB_PROD_MARCA', ['PMAR_EMPRESA', 'PMAR_ID'],
                      ['PMAR_DESCRICAO'])[(1, codigo)]['PMAR_DESCRICAO'] == 'OUTRO'
    sessao.rollback()
    assert (1, codigo) not in sessao.ler('TB_PROD_MARCA', ['PMAR_EMPRESA', 'PMAR_ID'])


@pytest.mark.integracao
def test_texto_com_aspas_e_ponto_e_virgula_volta_igual(sessao):
    nome = "O'BRIEN; DROP TABLE TB_PROD_MARCA; --"
    codigo = sessao.maior('TB_PROD_MARCA', 'PMAR_ID') + 1
    sessao.inserir('TB_PROD_MARCA', {'PMAR_EMPRESA': 1, 'PMAR_ID': codigo,
                                     'PMAR_DESCRICAO': nome})
    lido = sessao.ler('TB_PROD_MARCA', ['PMAR_ID'], filtro={'PMAR_DESCRICAO': nome})
    assert lido[(codigo,)]['PMAR_DESCRICAO'] == nome
    assert sessao.colunas('TB_PROD_MARCA')  # tabela segue existindo


@pytest.mark.integracao
def test_inserir_tabela_invalida_levanta_valueerror(sessao):
    with pytest.raises(ValueError):
        sessao.inserir('T; DROP', {})
    with pytest.raises(ValueError):
        sessao.inserir('TB_PROD_MARCA', {'X; DROP': 1})
    with pytest.raises(ValueError):
        sessao.ler('TB_PROD_MARCA', ['PMAR_ID'], filtro={'A OR 1=1': 1})


@pytest.mark.integracao
def test_blob_texto_volta_como_str_e_binario_como_bytes(sessao):
    tipos = sessao.colunas('TB_ATUALIZAR_DADOS')
    assert tipos['ATT_ERRO'] == 'BLOB_TEXTO'
    assert sessao.colunas('TB_PROD_MARCA')['PMAR_IMAGEM'] == 'BLOB'
    texto = 'Erro nº 5: Ação Ç inválida ' * 50
    codigo = sessao.maior('TB_ATUALIZAR_DADOS', 'ATT_ID') + 1
    sessao.inserir('TB_ATUALIZAR_DADOS', {'ATT_ID': codigo, 'ATT_ERRO': texto})
    lido = sessao.ler('TB_ATUALIZAR_DADOS', ['ATT_ID'], ['ATT_ERRO'],
                      filtro={'ATT_ID': codigo})[(codigo,)]
    assert isinstance(lido['ATT_ERRO'], str)
    assert lido['ATT_ERRO'] == texto
    binario = bytes(range(256))
    marca = sessao.maior('TB_PROD_MARCA', 'PMAR_ID') + 1
    sessao.inserir('TB_PROD_MARCA', {'PMAR_EMPRESA': 1, 'PMAR_ID': marca,
                                     'PMAR_IMAGEM': binario})
    img = sessao.ler('TB_PROD_MARCA', ['PMAR_ID'], ['PMAR_IMAGEM'],
                     filtro={'PMAR_ID': marca})[(marca,)]['PMAR_IMAGEM']
    assert img == binario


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


def test_memoria_filtro_igualdade():
    s = SessaoMemoria({'T': [{'ID': 1, 'N': "a'b;"}, {'ID': 2, 'N': 'c'}]})
    assert list(s.ler('T', ['ID'], filtro={'N': "a'b;"})) == [(1,)]
    assert list(s.ler('T', ['ID'], filtro={'N': 'x'})) == []


def test_memoria_chave_duplicada_recusada():
    s = SessaoMemoria({'T': [{'ID': 1}]}, chaves={'T': ['ID']})
    with pytest.raises(ChaveDuplicadaError):
        s.inserir('T', {'ID': 1})
    s.inserir('T', {'ID': 2})
    assert len(s.comandos) == 1


def test_memoria_falhar_em():
    s = SessaoMemoria({'T': []}, falhar_em=lambda op, t, d: op == 'inserir')
    with pytest.raises(RuntimeError):
        s.inserir('T', {'ID': 1})


# Processo novo: a biblioteca cliente ainda não foi carregada e as threads conectam ao mesmo tempo.
_CONEXOES_SIMULTANEAS = """
import os, sys, threading
from sincronizador.motor.destino.upsystem import UpSystem
up = UpSystem('localhost', 3050, sys.argv[1], os.environ['SINC_FB_USUARIO'], os.environ['SINC_FB_SENHA'])
largada, erros = threading.Barrier(8), []
def abrir():
    largada.wait()
    try:
        up.abrir().fechar()
    except Exception as exc:
        erros.append(repr(exc))
threads = [threading.Thread(target=abrir) for _ in range(8)]
for t in threads: t.start()
for t in threads: t.join()
print(len(erros), erros[:1])
"""


@pytest.mark.integracao
def test_conexoes_simultaneas_no_primeiro_uso(banco_teste):
    """O firebird-driver publica a API antes de terminar de montá-la (`api.util` ainda None):
    threads que conectam juntas no primeiro uso não podem ver a API pela metade."""
    for _ in range(15):  # a corrida aparece em ~1 de 6 processos sem a trava
        r = subprocess.run([sys.executable, '-c', _CONEXOES_SIMULTANEAS, banco_teste['banco']],
                           capture_output=True, text=True, env=dict(os.environ), timeout=120,
                           cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        assert r.returncode == 0, r.stderr[-800:]
        assert r.stdout.split(' ', 1)[0] == '0', r.stdout


def test_identificador_com_quebra_de_linha_recusado():
    from sincronizador.motor.destino.upsystem import validar_identificador
    with pytest.raises(ValueError):
        validar_identificador('TB_PRODUTO\n')


@pytest.mark.integracao
def test_sessao_somente_leitura_nao_grava(upsystem):
    s = upsystem.abrir(somente_leitura=True)
    try:
        assert s.maior('TB_PROD_MARCA', 'PMAR_ID') >= 0
        with pytest.raises(Exception):
            s.inserir('TB_PROD_MARCA', {'PMAR_EMPRESA': 1, 'PMAR_ID': 999999, 'PMAR_DESCRICAO': 'X'})
    finally:
        s.fechar()


@pytest.mark.integracao
def test_trava_de_outra_transacao_vira_erro_da_tabela(upsystem, monkeypatch):
    """Registro travado por outra transação: espera `ESPERA_TRAVA_S` (30 s) e vira ConflitoDeTrava com o nome da
    tabela, em vez de esperar para sempre."""
    from sincronizador.motor.destino import ConflitoDeTrava
    from sincronizador.motor.destino import upsystem as modulo
    monkeypatch.setattr(modulo, 'ESPERA_TRAVA_S', 1)
    a, b = upsystem.abrir(), upsystem.abrir()
    try:
        a.inserir('TB_PROD_MARCA', {'PMAR_EMPRESA': 1, 'PMAR_ID': 990001, 'PMAR_DESCRICAO': 'TRAVA'})
        a.commit()
        a.atualizar('TB_PROD_MARCA', {'PMAR_EMPRESA': 1, 'PMAR_ID': 990001}, {'PMAR_DESCRICAO': 'A'})
        with pytest.raises(ConflitoDeTrava) as exc:
            b.atualizar('TB_PROD_MARCA', {'PMAR_EMPRESA': 1, 'PMAR_ID': 990001}, {'PMAR_DESCRICAO': 'B'})
        assert 'TB_PROD_MARCA' in str(exc.value)
    finally:
        a.rollback()
        b.fechar()
        a.excluir('TB_PROD_MARCA', {'PMAR_EMPRESA': 1, 'PMAR_ID': 990001})
        a.commit()
        a.fechar()


def test_espera_de_trava_padrao_e_30_s():
    from sincronizador.motor.destino import upsystem as modulo
    assert modulo.ESPERA_TRAVA_S == 30


def test_memoria_savepoint_desfaz_so_o_que_veio_depois():
    s = SessaoMemoria({'T': [{'ID': 1, 'N': 'a'}, {'ID': 2, 'N': 'b'}]}, chaves={'T': ['ID']})
    s.inserir('T', {'ID': 3, 'N': 'c'})
    s.savepoint('P')
    s.inserir('T', {'ID': 4, 'N': 'd'})
    s.atualizar('T', {'ID': 1}, {'N': 'z'})
    s.excluir('T', {'ID': 2})
    s.rollback_to('P')
    assert s.ler('T', ['ID']) == {(1,): {'ID': 1, 'N': 'a'}, (2,): {'ID': 2, 'N': 'b'}, (3,): {'ID': 3, 'N': 'c'}}
    assert [c[0] for c in s.comandos] == ['inserir']
    s.savepoint('P')  # o mesmo nome troca o ponto
    s.inserir('T', {'ID': 5})
    s.savepoint('P')
    s.inserir('T', {'ID': 6})
    s.rollback_to('P')
    assert sorted(k for (k,) in s.ler('T', ['ID'])) == [1, 2, 3, 5]


def test_memoria_recusar_em():
    from sincronizador.motor.destino import RegistroRecusado
    s = SessaoMemoria({'T': []}, recusar_em=lambda op, t, d: d.get('ID') == 2)
    s.inserir('T', {'ID': 1})
    with pytest.raises(RegistroRecusado):
        s.inserir('T', {'ID': 2})
