"""Regras de pessoas do preset Autosys Autopeças em memória: união de cadastros entre ciclos e com
pessoas cadastradas à mão no UpSystem. A comparação com o migrador está em test_preset_autosys.py."""
import os
from dataclasses import replace
from pathlib import Path

import pytest

from sincronizador.motor.ciclo import sincronizar_entidade
from sincronizador.motor.destino.memoria import SessaoMemoria
from sincronizador.motor.estado import Estado
from sincronizador.motor.mapeamento import carregar_preset
from sincronizador.motor.origem.dbf import OrigemDbf
from tests.util_dbf import gravar_dbf

PRESET = Path(__file__).resolve().parents[1] / 'presets' / 'autosys_autopecas'
_TIPOS = {'CODIGO': ('N', 5), 'NUM_END': ('N', 6), 'TIPO_IE': ('N', 1), 'COD_FORN': ('N', 5),
          'CARENCIA1': ('N', 4), 'CARENCIA2': ('N', 4), 'PAGAMENTO': ('N', 1), 'PRAZOPAG': ('N', 3),
          'OPC_PGTO': ('N', 1), 'TIPOBOLETO': ('N', 1), 'REC_ATRASO': ('N', 6), 'LIMITE_CR1': ('N', 9, 2),
          'LIMITE_CR2': ('N', 9, 2), 'REC_ABERTO': ('N', 12, 2), 'ULT_VRPAGO': ('N', 8, 2),
          'CRED_ICMS': ('L', 1), 'FORPROPRIO': ('L', 1), 'INATIVO': ('L', 1), 'PROPRIO': ('L', 1),
          'DATA_NASC': ('D', 8), 'CADASTRO': ('D', 8), 'DT_ULTVRPG': ('D', 8), 'DT_UPGRADE': ('C', 14)}
CHAVES = {'TB_PESSOA': ['PES_ID'], 'TB_FORNECEDOR': ['FOR_EMPRESA', 'FOR_PESSOA'],
          'TB_CLIENTE': ['CLI_EMPRESA', 'CLI_PESSOA']}
CNPJ = '12.345.678/0001-95'
CNPJ_D = '12345678000195'


def _campos(nomes):
    return [(n, *_TIPOS.get(n, ('C', 40))) for n in nomes]


@pytest.fixture
def amb(tmp_path):
    preset = carregar_preset(PRESET)
    preset = replace(preset, entidades={n: preset.entidades[n] for n in ('fornecedores', 'clientes')})
    regras = preset.regras
    (tmp_path / 'dbf').mkdir()

    class Amb:
        origem = OrigemDbf(tmp_path / 'dbf')
        estado = Estado(tmp_path / 'estado.db')
        sessao = SessaoMemoria(chaves=CHAVES, tabelas={
            'TB_PESSOA': [{'PES_ID': 1, 'PES_RSOCIAL_NOME': 'CONSUMIDOR FINAL', 'PES_CLIENTE': 'S',
                           'PES_CONTA_RECEBER': 10, 'PES_CONTA_PAGAR': 11, 'PES_CONTA_CHEQUES_REC': 12,
                           'PES_CONTA_CREDITO_REC': 13, 'PES_CONTA_CREDITO_PAG': 14}],
            'TB_ESTADO': [{'EST_ID': 1, 'EST_SIGLA': 'SP'}],
            'TB_CIDADE': [{'CID_ID': 1, 'CID_NOME': 'MARILIA', 'CID_ESTADO': 1, 'CID_CODIGO_MUNICIPIO': '3529005'}]})
        _mtime = 1_700_000_000

        def gravar(self, tabela, registros):
            nomes = regras.campos_lidos(preset.entidades['fornecedores' if tabela == 'FORNECED' else 'clientes'])
            regs = [{'CIDADE': 'MARILIA', 'UF': 'SP', 'DT_UPGRADE': '20261201100000', **r} for r in registros]
            caminho = gravar_dbf(tmp_path / 'dbf' / f'{tabela}.DBF', _campos(nomes), regs)
            Amb._mtime += 10
            os.utime(caminho, (Amb._mtime, Amb._mtime))

        def ciclo(self, *nomes, **kw):
            res = {n: sincronizar_entidade(preset, n, self.origem, self.sessao, self.estado, **kw) for n in nomes}
            assert {n: r.erro for n, r in res.items()} == dict.fromkeys(nomes)
            return res

        def pessoas(self, **filtro):
            return [l for l in self.sessao.tabelas['TB_PESSOA'] if all(l.get(c) == v for c, v in filtro.items())]

        def pessoa(self, pid):
            return next(l for l in self.sessao.tabelas['TB_PESSOA'] if l['PES_ID'] == pid)

    a = Amb()
    a.gravar('FORNECED', [])
    a.gravar('CLIENTES', [])
    yield a
    a.estado.close()


def test_fornecedor_depois_do_cliente_usa_a_pessoa_do_cliente(amb):
    amb.gravar('CLIENTES', [{'CODIGO': 10, 'NOME': 'OFICINA DO ZE', 'TIPOPESSOA': 'J', 'CNPJ': CNPJ,
                             'TELEFONE': '1111', 'CELULAR': '9999'}])
    amb.ciclo('fornecedores', 'clientes')
    pid = amb.estado.id_de('clientes', (10,))
    amb.gravar('FORNECED', [{'CODIGO': 5, 'NOME': 'ZE', 'RAZAOSOC': 'JOSE OFICINA LTDA', 'CNPJ': CNPJ,
                             'TELEFONE': '2222', 'EMAIL': 'ze@x.com'}])
    r = amb.ciclo('fornecedores', 'clientes')['fornecedores']
    assert (r.inseridos, r.atualizados) == (1, 1) and r.avisos == []
    assert [l['PES_ID'] for l in amb.pessoas(PES_CNPJ_CPF=CNPJ_D)] == [pid]
    assert amb.estado.id_de('fornecedores', (5,)) == pid and amb.estado.id_de('fornecedores_unidos', (5,)) == pid
    p = amb.pessoa(pid)
    assert (p['PES_CLIENTE'], p['PES_FORNECEDOR']) == ('S', 'S')
    # o que o cliente tem fica; só o vazio vem do fornecedor
    assert (p['PES_RSOCIAL_NOME'], p['PES_TELEFONE'], p['PES_CELULAR'], p['PES_EMAIL']) == \
        ('OFICINA DO ZE', '1111', '9999', 'ze@x.com')
    assert (1, pid) in {(l['FOR_EMPRESA'], l['FOR_PESSOA']) for l in amb.sessao.tabelas['TB_FORNECEDOR']}
    amb.sessao.comandos.clear()
    amb.ciclo('fornecedores', 'clientes', completa=True)
    assert amb.sessao.comandos == []


def test_cliente_acha_fornecedor_com_documento_formatado(amb):
    amb.gravar('FORNECED', [{'CODIGO': 5, 'NOME': 'ZE', 'RAZAOSOC': 'JOSE OFICINA LTDA', 'CNPJ': CNPJ}])
    amb.ciclo('fornecedores')
    pid = amb.estado.id_de('fornecedores', (5,))
    amb.pessoa(pid)['PES_CNPJ_CPF'] = CNPJ  # o usuário formatou o documento no UpSystem
    amb.sessao.commit()
    amb.gravar('CLIENTES', [{'CODIGO': 10, 'NOME': 'OFICINA DO ZE', 'TIPOPESSOA': 'J', 'CNPJ': CNPJ}])
    amb.ciclo('clientes')
    assert amb.estado.id_de('clientes', (10,)) == pid and amb.estado.id_de('clientes_unidos', (10,)) == pid
    assert len(amb.pessoas()) == 2 and amb.pessoa(pid)['PES_CLIENTE'] == 'S'


def test_fornecedor_compartilhado_nao_apaga_o_do_cliente_mesmo_com_pes_cliente_n(amb):
    amb.gravar('FORNECED', [{'CODIGO': 5, 'NOME': 'ZE', 'CNPJ': CNPJ}])
    amb.gravar('CLIENTES', [{'CODIGO': 10, 'NOME': 'ZE', 'COD_FORN': 5, 'TELEFONE': '1111'}])
    amb.ciclo('fornecedores', 'clientes')
    pid = amb.estado.id_de('fornecedores', (5,))
    assert amb.pessoa(pid)['PES_TELEFONE'] == '1111'
    amb.pessoa(pid)['PES_CLIENTE'] = 'N'  # o usuário desmarcou no UpSystem
    amb.sessao.commit()
    amb.ciclo('fornecedores', completa=True)
    assert amb.pessoa(pid)['PES_TELEFONE'] == '1111'


def test_liga_pessoa_a_mao_por_nome_com_aviso(amb):
    amb.sessao.tabelas['TB_PESSOA'].append({'PES_ID': 5, 'PES_RSOCIAL_NOME': 'José da Silva', 'PES_TELEFONE': '0000'})
    amb.sessao.commit()
    amb.gravar('CLIENTES', [{'CODIGO': 10, 'NOME': 'JOSE DA SILVA', 'CPF': '123.456.789-09', 'TELEFONE': '1111'}])
    r = amb.ciclo('clientes')['clientes']
    assert r.avisos == ['cliente 10: ligado à pessoa 5 já cadastrada no UpSystem (por nome)']
    assert amb.estado.id_de('clientes', (10,)) == 5 and len(amb.pessoas()) == 2
    p = amb.pessoa(5)
    assert (p['PES_RSOCIAL_NOME'], p['PES_TELEFONE'], p['PES_CNPJ_CPF'], p['PES_CLIENTE']) == \
        ('José da Silva', '0000', '12345678909', 'S')


def test_liga_pessoa_a_mao_por_documento_com_aviso(amb):
    amb.sessao.tabelas['TB_PESSOA'].append({'PES_ID': 5, 'PES_RSOCIAL_NOME': 'OUTRO NOME', 'PES_CNPJ_CPF': CNPJ})
    amb.sessao.commit()
    amb.gravar('FORNECED', [{'CODIGO': 7, 'NOME': 'ZE', 'CNPJ': CNPJ}])
    r = amb.ciclo('fornecedores')['fornecedores']
    assert r.avisos == ['fornecedor 7: ligado à pessoa 5 já cadastrada no UpSystem (por documento)']
    assert amb.estado.id_de('fornecedores', (7,)) == 5 and amb.pessoa(5)['PES_FORNECEDOR'] == 'S'


def test_nao_liga_por_nome_com_documento_valido_diferente(amb):
    amb.sessao.tabelas['TB_PESSOA'].append({'PES_ID': 5, 'PES_RSOCIAL_NOME': 'JOSE DA SILVA',
                                            'PES_CNPJ_CPF': '98765432100'})
    amb.sessao.commit()
    amb.gravar('CLIENTES', [{'CODIGO': 10, 'NOME': 'JOSE DA SILVA', 'CPF': '123.456.789-09'},
                            {'CODIGO': 11, 'NOME': 'JOSE DA SILVA'}])  # sem documento: idem
    r = amb.ciclo('clientes')['clientes']
    assert r.avisos == [] and len(amb.pessoas()) == 4
    assert {amb.estado.id_de('clientes', (10,)), amb.estado.id_de('clientes', (11,))} == {6, 7}


def test_nao_liga_a_pessoa_1(amb):
    amb.gravar('CLIENTES', [{'CODIGO': 10, 'NOME': 'CONSUMIDOR FINAL'}])
    r = amb.ciclo('clientes')['clientes']
    assert r.avisos == [] and amb.estado.id_de('clientes', (10,)) == 2
