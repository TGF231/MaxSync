"""Adotar um banco já migrado: as identidades do preset são ligadas aos registros que o banco já tem, sem gravar
no destino, para que o primeiro ciclo atualize em vez de duplicar.

Unitários em memória (`SessaoMemoria` + DBFs em `tmp_path`); `test_adotar_dados_copia` usa uma cópia gbak de
`MIRANTE\\DADOS - Copia.FDB` com os DBFs de `DBF_2026-12-03`."""
import re
from collections import Counter
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from sincronizador.motor.adotar import adotar
from sincronizador.motor.agendador import executar_ciclo
from sincronizador.motor.ciclo import sincronizar_entidade
from sincronizador.motor.destino.memoria import SessaoMemoria
from sincronizador.motor.estado import Estado
from sincronizador.motor.mapeamento import carregar_preset
from sincronizador.motor.origem.dbf import OrigemDbf
from tests.test_preset_listas import BARRAS, CAMPOS_XML, CHAVES_LISTAS, ENDERECO, SIMILAR, XML
from tests.util_dbf import campos_estoque, gravar_dbf

PRESET = Path(__file__).resolve().parents[1] / 'presets' / 'autosys_autopecas'
PASTA_DBF = Path(r'C:\Users\User\Desktop\99-MIGRACAO\99.01-EM ANDAMENTO\MIRANTE\DBF_2026-12-03')
SUP = 'Suplente do produto (Autosys)'


# ---------------------------------------------------------------- unitários
class Amb:
    """DBFs mínimos e um destino em memória para `adotar`."""

    def __init__(self, tmp_path):
        self.pasta = tmp_path / 'dbf'
        self.pasta.mkdir()
        self.preset = carregar_preset(PRESET)
        self.origem = OrigemDbf(self.pasta)
        self.estado = Estado(tmp_path / 'estado.db')
        self.sessao = SessaoMemoria()
        self.avisos: list[str] = []
        self.dbf(estoque=[])

    def dbf(self, estoque=None, grupos=(), marcas=(), fornecedores=(), clientes=()):
        if estoque is not None:
            gravar_dbf(self.pasta / 'ESTOQUE.DBF', campos_estoque(['CODIGO', 'GRUPO', 'MARCA']), list(estoque))
        gravar_dbf(self.pasta / 'GRUPOS.DBF', [('CODIGO', 'C', 3), ('DESCRICAO', 'C', 30)],
                   [{'CODIGO': c, 'DESCRICAO': d} for c, d in grupos])
        gravar_dbf(self.pasta / 'MARCAS.DBF', [('ID_MARCA', 'N', 5), ('DESCRICAO', 'C', 30)],
                   [{'ID_MARCA': i, 'DESCRICAO': d} for i, d in marcas])
        gravar_dbf(self.pasta / 'FORNECED.DBF', [('CODIGO', 'N', 5)], [{'CODIGO': c} for c in fornecedores])
        gravar_dbf(self.pasta / 'CLIENTES.DBF', [('CODIGO', 'N', 6)], [{'CODIGO': c} for c in clientes])

    def tabela(self, nome, *linhas):
        self.sessao.tabelas.setdefault(nome, []).extend(dict(l) for l in linhas)
        self.sessao.commit()

    def adotar(self):
        return adotar(self.preset, self.origem, self.sessao, self.estado, self.avisos)

    def ids(self, tipo):
        return self.estado.ids(tipo)


@pytest.fixture
def amb(tmp_path):
    a = Amb(tmp_path)
    yield a
    a.estado.close()


def _produto(pid, codigo, ref=None, obs=None, empresa=1, grupo=None):
    return {'PRD_EMPRESA': empresa, 'PRD_ID': pid, 'PRD_CODIGO': codigo, 'PRD_REFERENCIA': ref,
            'PRD_OBSERVACAO': obs, 'PRD_GRUPO': grupo}


def test_mesclar_acrescenta_o_que_falta_e_preserva_o_conflito(amb):
    """Recuperação de ciclo interrompido: o que o estado não tem é religado; chave que ele já liga a outro ID
    fica com o do estado, com aviso (o modo normal recusaria tudo com ValueError)."""
    amb.dbf(estoque=[{'CODIGO': 1}, {'CODIGO': 2}])
    amb.tabela('TB_PRODUTO', _produto(11, '1'), _produto(12, '2'))
    lote = amb.estado.novo_lote('teste')
    lote.ligar_id('produtos', (1,), 99)
    amb.estado.aplicar(lote)

    contagem = adotar(amb.preset, amb.origem, amb.sessao, amb.estado, amb.avisos, mesclar=True, tipos={'produtos'})
    assert contagem == {'produtos': 1}
    assert amb.estado.id_de('produtos', (1,)) == 99  # conflito: fica o do estado
    assert amb.estado.id_de('produtos', (2,)) == 12  # o que faltava foi religado
    assert any('mantido o do estado' in a for a in amb.avisos)

    contagem = adotar(amb.preset, amb.origem, amb.sessao, amb.estado, amb.avisos, mesclar=True, tipos={'produtos'})
    assert contagem == {'produtos': 0}  # idempotente, sem erro


def test_produtos_do_autosys_suplentes_e_cadastrados_a_mao(amb):
    """Código numérico que existe no ESTOQUE: (CODIGO,), mesmo com PRD_ID ≠ código (veio pela atualização).
    Marca de suplente na observação: ('S', 1ª parte da referência), qualquer que seja o PRD_CODIGO (pode ser
    'S<ID>'). O resto (código fora do ESTOQUE, código não numérico, outra empresa) fica sem identidade."""
    amb.dbf(estoque=[{'CODIGO': 1}, {'CODIGO': 7}, {'CODIGO': 8}])
    amb.tabela('TB_PRODUTO',
               _produto(1, '1', ref='REF1'),
               _produto(50, '7'),
               _produto(60, 'S60', ref='ABC / 99', obs=f'Aplicação: X\n{SUP}: 1'.encode('cp1252')),
               _produto(61, 'XYZ1', ref='XYZ1', obs=f'{SUP}: 7'),
               _produto(70, '70'),  # cadastrado à mão: código numérico que o ESTOQUE não tem
               _produto(71, 'PECA'),
               _produto(8, '8', empresa=2))
    assert amb.adotar()['produtos'] == 4
    assert amb.ids('produtos') == {(1,): 1, (7,): 50, ('S', 'ABC'): 60, ('S', 'XYZ1'): 61}


def test_identidade_reclamada_por_dois_ids_fica_com_o_menor(amb):
    amb.dbf(estoque=[{'CODIGO': 5}])
    amb.tabela('TB_PRODUTO', _produto(9, '5'), _produto(4, '5'))
    amb.adotar()
    assert amb.ids('produtos') == {(5,): 4}
    assert any('5' in a and '4' in a and '9' in a for a in amb.avisos), amb.avisos


def test_fornecedores_e_clientes(amb):
    """Fornecedor: PES_FORNECEDOR='S' com PES_CODIGO_INTERNO numérico que existe no FORNECED. Cliente: a marca
    'Código cliente Autosys' na observação, com o ID = CLI_PESSOA. Cliente unido ao fornecedor: a mesma pessoa
    nas duas identidades, e a ligação em `clientes_unidos` (como o ciclo a faria). A pessoa 1 nunca é ligada."""
    amb.dbf(fornecedores=[3, 4], clientes=[5, 6, 7])
    amb.tabela('TB_PESSOA',
               {'PES_ID': 1, 'PES_FORNECEDOR': 'S', 'PES_CODIGO_INTERNO': '4'},
               {'PES_ID': 10, 'PES_FORNECEDOR': 'S', 'PES_CODIGO_INTERNO': '3'},
               {'PES_ID': 11, 'PES_FORNECEDOR': 'S', 'PES_CODIGO_INTERNO': '99'},  # fora do FORNECED
               {'PES_ID': 12, 'PES_FORNECEDOR': 'S', 'PES_CODIGO_INTERNO': 'A1'},
               {'PES_ID': 13, 'PES_FORNECEDOR': 'N', 'PES_CODIGO_INTERNO': '4'},
               {'PES_ID': 20}, {'PES_ID': 21})
    amb.tabela('TB_CLIENTE',
               {'CLI_EMPRESA': 1, 'CLI_PESSOA': 10, 'CLI_OBSERVACAO': 'Código cliente Autosys: 5\nObs'},
               {'CLI_EMPRESA': 1, 'CLI_PESSOA': 20, 'CLI_OBSERVACAO': 'Código cliente Autosys: 6'.encode('cp1252')},
               {'CLI_EMPRESA': 1, 'CLI_PESSOA': 1, 'CLI_OBSERVACAO': 'Código cliente Autosys: 7'},
               {'CLI_EMPRESA': 1, 'CLI_PESSOA': 21, 'CLI_OBSERVACAO': 'digitado à mão'},
               {'CLI_EMPRESA': 2, 'CLI_PESSOA': 21, 'CLI_OBSERVACAO': 'Código cliente Autosys: 7'})
    contagem = amb.adotar()
    assert amb.ids('fornecedores') == {(3,): 10}
    assert amb.ids('clientes') == {(5,): 10, (6,): 20}
    assert amb.ids('clientes_unidos') == {(5,): 10}
    assert (contagem['fornecedores'], contagem['clientes']) == (1, 2)


def test_marcas_pela_descricao_e_marca_so_do_estoque(amb):
    """Descrição de MARCAS.DBF: (ID_MARCA,); descrição repetida lá: a de ID_MARCA = PMAR_ID, senão a menor. A que
    só existe como texto MARCA do ESTOQUE: ('T', texto), a chave de `ctx.garantir`. Nenhuma das duas: sem
    identidade."""
    amb.dbf(estoque=[{'CODIGO': 1, 'MARCA': 'CIAMEDE'}],
            marcas=[(1, 'BOSCH'), (2, 'ELRING'), (5, 'ELRING'), (9, 'SKF'), (10, 'SKF')])
    amb.tabela('TB_PROD_MARCA',
               {'PMAR_EMPRESA': 1, 'PMAR_ID': 1, 'PMAR_DESCRICAO': 'BOSCH  '},
               {'PMAR_EMPRESA': 1, 'PMAR_ID': 5, 'PMAR_DESCRICAO': 'ELRING'},
               {'PMAR_EMPRESA': 1, 'PMAR_ID': 3, 'PMAR_DESCRICAO': 'SKF'},
               {'PMAR_EMPRESA': 1, 'PMAR_ID': 777, 'PMAR_DESCRICAO': 'CIAMEDE'},
               {'PMAR_EMPRESA': 1, 'PMAR_ID': 778, 'PMAR_DESCRICAO': 'DIGITADA'},
               {'PMAR_EMPRESA': 2, 'PMAR_ID': 9, 'PMAR_DESCRICAO': 'SKF'})
    amb.adotar()
    assert amb.ids('marcas') == {(1,): 1, (5,): 5, (9,): 3, ('T', 'CIAMEDE'): 777}


def test_grupos_pela_descricao_e_codigo_repetido_pelos_produtos(amb):
    """Descrição de GRUPOS.DBF: (CODIGO,). O código repetido em GRUPOS.DBF ('001') vai para o grupo que mais
    produtos migrados com ESTOQUE.GRUPO='001' usam; os outros grupos que só batem com as linhas repetidas ficam
    sem identidade, com aviso. Descrição de dois códigos (VALVULA): decide o grupo que os produtos usam."""
    amb.dbf(estoque=[{'CODIGO': 1, 'GRUPO': '001'}, {'CODIGO': 2, 'GRUPO': '001'}, {'CODIGO': 3, 'GRUPO': '001'},
                     {'CODIGO': 4, 'GRUPO': '003'}, {'CODIGO': 5, 'GRUPO': '014'}, {'CODIGO': 6, 'GRUPO': '030'}],
            grupos=[('001', 'GERAL'), ('001', 'BALANCA'), ('001', ''), ('002', 'PARAFUSOS'), ('003', 'VALVULA'),
                    ('014', 'VALVULA'), ('030', 'BALANCA')])
    amb.tabela('TB_PROD_GRUPO', *({'PGRU_EMPRESA': 1, 'PGRU_ID': i, 'PGRU_DESCRICAO': d} for i, d in (
        (1, 'GERAL'), (2, 'GERAL'), (3, 'BALANCA'), (4, ''), (5, 'PARAFUSOS'), (6, 'VALVULA'), (16, 'VALVULA'),
        (32, 'BALANCA'))))
    amb.tabela('TB_PRODUTO', _produto(1, '1', grupo=2), _produto(2, '2', grupo=2), _produto(3, '3', grupo=1),
               _produto(4, '4', grupo=16), _produto(5, '5', grupo=6), _produto(6, '6', grupo=32))
    amb.adotar()
    assert amb.ids('grupos') == {('001',): 2, ('002',): 5, ('003',): 16, ('014',): 6, ('030',): 32}
    aviso = next(a for a in amb.avisos if '001' in a)
    assert all(str(i) in aviso for i in (1, 3, 4)), aviso


def test_enderecos_do_local(amb):
    amb.tabela('TB_ENDERECO_ESTOQUE',
               {'END_ID': 1, 'END_LOCAL': 1, 'END_DESCRICAO': 'A1 '},
               {'END_ID': 2, 'END_LOCAL': 1, 'END_DESCRICAO': 'B2'},
               {'END_ID': 3, 'END_LOCAL': 2, 'END_DESCRICAO': 'C3'},
               {'END_ID': 4, 'END_LOCAL': 1, 'END_DESCRICAO': 'A1'},
               {'END_ID': 5, 'END_LOCAL': 1, 'END_DESCRICAO': ''})
    amb.adotar()
    assert amb.ids('enderecos') == {('A1',): 1, ('B2',): 2}
    assert any('A1' in a for a in amb.avisos)


def _banco_pequeno(amb):
    amb.dbf(estoque=[{'CODIGO': 1, 'MARCA': 'BOSCH', 'GRUPO': '002'}], marcas=[(1, 'BOSCH')],
            grupos=[('002', 'PARAFUSOS')], fornecedores=[3])
    amb.tabela('TB_PRODUTO', _produto(1, '1', grupo=5))
    amb.tabela('TB_PROD_MARCA', {'PMAR_EMPRESA': 1, 'PMAR_ID': 1, 'PMAR_DESCRICAO': 'BOSCH'})
    amb.tabela('TB_PROD_GRUPO', {'PGRU_EMPRESA': 1, 'PGRU_ID': 5, 'PGRU_DESCRICAO': 'PARAFUSOS'})
    amb.tabela('TB_PESSOA', {'PES_ID': 10, 'PES_FORNECEDOR': 'S', 'PES_CODIGO_INTERNO': '3'})


def test_idempotente_e_sem_gravar_no_destino(amb):
    _banco_pequeno(amb)
    primeiro = amb.adotar()
    antes = {t: amb.ids(t) for t in primeiro}
    segundo = amb.adotar()
    assert primeiro == segundo == {'produtos': 1, 'marcas': 1, 'grupos': 1, 'fornecedores': 1}
    assert {t: amb.ids(t) for t in primeiro} == antes
    assert amb.sessao.comandos == []  # só leitura
    assert amb.estado.espelho('produtos') == {} and amb.estado.assinatura('produtos') is None
    assert all(h['ciclo'] != 'adotar' for h in amb.estado.historico())


def test_recusa_estado_com_outras_identidades(amb):
    _banco_pequeno(amb)
    lote = amb.estado.novo_lote('produtos')
    lote.ligar_id('produtos', (1,), 99)
    amb.estado.aplicar(lote)
    with pytest.raises(ValueError, match='produtos'):
        amb.adotar()
    assert amb.ids('produtos') == {(1,): 99}
    assert amb.ids('marcas') == {}  # nada é ligado quando um tipo é recusado


# ---------------------------------------------------------------- banco sincronizado e depois adotado
ENTIDADES = ('enderecos', 'produtos', 'codigos_barras', 'localizacao', 'similares', 'codigos_fornecedor')


def test_banco_do_sincronizador_adotado_por_estado_novo(tmp_path):
    """Um banco que o próprio sincronizador gravou, adotado por um estado vazio: as mesmas identidades, e o
    primeiro ciclo não inclui nem exclui nada (os itens de lista iguais aos desejados viram próprios)."""
    preset = carregar_preset(PRESET)
    preset = replace(preset, entidades={n: preset.entidades[n] for n in ENTIDADES})
    pasta = tmp_path / 'dbf'
    pasta.mkdir()
    nomes = preset.regras.campos_lidos(preset.entidades['produtos']) + ['ESTOQUE', 'PCO_M_CUS', 'ULT_MOVIM']
    regs = [{'CODIGO': 100, 'CODBARRA': '7891', 'NUM_FABRIC': 'F1', 'NORIGINAL': '101', 'LOCALIZA': 'A1',
             'CONTROLE1': '5000'},
            {'CODIGO': 101, 'LOCALIZA': 'B2', 'CONTROLE1': '5000'},
            {'CODIGO': 102, 'CONTROLE1': '101'}]
    regs = [{'PRODUTO': f"PECA {r['CODIGO']}", 'UNIDADE': 'UN', 'PCO_VENDA': 10, 'INATIVO': False,
             'DT_UPGRADE': '20261201100000', 'ESTOQUE': 1, 'PCO_M_CUS': 5, 'ULT_MOVIM': date(2026, 11, 1), **r}
            for r in regs]
    gravar_dbf(pasta / 'ESTOQUE.DBF', campos_estoque(nomes), regs)
    gravar_dbf(pasta / 'PROD_XML.DBF', CAMPOS_XML, [{'CODIGO': 1, 'FORNECEDOR': 7, 'PROD_SIST': 100,
                                                     'PROD_FORN': 'X-1', 'DT_UPGRADE': '20261201100000'}])
    gravar_dbf(pasta / 'GRUPOS.DBF', [('CODIGO', 'C', 3), ('DESCRICAO', 'C', 30)], [])
    gravar_dbf(pasta / 'MARCAS.DBF', [('ID_MARCA', 'N', 5), ('DESCRICAO', 'C', 30)], [])
    gravar_dbf(pasta / 'FORNECED.DBF', [('CODIGO', 'N', 5)], [{'CODIGO': 7}])
    gravar_dbf(pasta / 'CLIENTES.DBF', [('CODIGO', 'N', 6)], [])
    origem = OrigemDbf(pasta)
    sessao = SessaoMemoria(chaves=CHAVES_LISTAS)
    sessao.tabelas['TB_PESSOA'] = [{'PES_ID': 70, 'PES_FORNECEDOR': 'S', 'PES_CODIGO_INTERNO': '7'}]
    sessao.commit()

    def ciclo(estado):
        res = {n: sincronizar_entidade(preset, n, origem, sessao, estado, margem_s=0) for n in ENTIDADES}
        assert {n: r.erro for n, r in res.items()} == dict.fromkeys(ENTIDADES), res
        return res

    original = Estado(tmp_path / 'original.db')
    novo = Estado(tmp_path / 'novo.db')
    try:
        lote = original.novo_lote('fornecedores')
        lote.ligar_id('fornecedores', (7,), 70)
        original.aplicar(lote)
        ciclo(original)
        tabelas = {t: [dict(l) for l in sessao.tabelas.get(t, [])] for t in (BARRAS, ENDERECO, SIMILAR, XML)}
        assert all(tabelas.values()), tabelas
        sessao.comandos.clear()

        adotar(preset, origem, sessao, novo)
        for tipo in ('produtos', 'enderecos', 'fornecedores'):
            assert novo.ids(tipo) == original.ids(tipo), tipo
        res = ciclo(novo)
        assert {n: (r.inseridos, r.excluidos) for n, r in res.items()} == dict.fromkeys(ENTIDADES, (0, 0))
        assert [c for c in sessao.comandos if c[0] != 'atualizar'] == []
        assert {t: [dict(l) for l in sessao.tabelas.get(t, [])] for t in tabelas} == tabelas
        for lista in ('codigos_barras', 'localizacao', 'similares', 'codigos_fornecedor'):
            assert novo.proprios(lista) == original.proprios(lista), lista
    finally:
        original.close()
        novo.close()


# ---------------------------------------------------------------- integração: DADOS - Copia
def _produtos(sessao) -> dict[int, dict]:
    return {k[-1]: l for k, l in sessao.ler('TB_PRODUTO', ['PRD_EMPRESA', 'PRD_ID'], None, {'PRD_EMPRESA': 1}).items()}


def _digitos(s) -> str:
    return re.sub(r'\D', '', s or '')


def _partes_referencia(ref) -> list[str]:
    return [x.strip() for x in (ref or '').split(' / ')]


def _listas(sessao) -> dict[str, Counter]:
    return {
        'codigos_barras': Counter(sessao.ler(BARRAS, ['PRDC_PRODUTO', 'PRDC_COD_BARRAS'], []).keys()),
        'localizacao': Counter((l['PEND_PRODUTO'], l['PEND_ENDERECO'])
                               for l in sessao.ler(ENDERECO, ['PEND_ID'], ['PEND_PRODUTO', 'PEND_ENDERECO']).values()),
        'similares': Counter((l['PRDS_PRODUTO'], l['PRDS_SIMILAR'])
                             for l in sessao.ler(SIMILAR, ['PRDS_ID'], ['PRDS_PRODUTO', 'PRDS_SIMILAR']).values()),
        'codigos_fornecedor': Counter(sessao.ler(XML, ['PXI_EMITENTE', 'PXI_COD_PROD_EMIT', 'PXI_UN_EMIT',
                                                       'PXI_PRODUTO'], []).keys()),
    }


@pytest.mark.integracao
@pytest.mark.skipif(not PASTA_DBF.is_dir(), reason=f'pasta de DBFs ausente: {PASTA_DBF}')
def test_adotar_dados_copia(banco_copia, tmp_path):
    from sincronizador.motor.destino.upsystem import UpSystem

    preset = carregar_preset(PRESET)
    origem = OrigemDbf(PASTA_DBF)
    upsystem = UpSystem(**banco_copia)
    estado = Estado(tmp_path / 'estado.sqlite')
    avisos: list[str] = []
    try:
        sessao = upsystem.abrir()
        try:
            contagem = adotar(preset, origem, sessao, estado, avisos)
            produtos_antes = _produtos(sessao)
            pessoas_antes = sessao.ler('TB_PESSOA', ['PES_ID'], ['PES_CNPJ_CPF'])
            listas_antes = _listas(sessao)
        finally:
            sessao.fechar()
        ids = {t: estado.ids(t) for t in contagem}
        adotados = set(ids['produtos'])
        pessoas = set(ids['fornecedores'].values()) | set(ids['clientes'].values())
        print('\nadotar:', contagem, f'pessoas distintas: {len(pessoas)}')
        print('avisos de adotar:', *avisos, sep='\n  ')
        # 18.220 produtos na empresa, menos o 18221 (cadastrado à mão): 16.459 do Autosys + 1.760 suplentes
        assert contagem['produtos'] == 18219
        assert sum(1 for k in ids['produtos'] if k[0] == 'S') == 1760
        assert 18221 not in ids['produtos'].values()
        # 398 fornecedores e 1.373 clientes com a marca, 49 na mesma pessoa
        assert (contagem['fornecedores'], contagem['clientes'], len(pessoas)) == (398, 1373, 1722)
        assert 1 not in pessoas

        primeiro = {r.entidade: r for r in executar_ciclo(preset, origem, upsystem.abrir, estado)}
        assert {n: r.erro for n, r in primeiro.items()} == dict.fromkeys(preset.entidades), \
            {n: r.erro for n, r in primeiro.items() if r.erro}
        print('primeiro ciclo (inseridos, atualizados, excluídos):',
              {n: (r.inseridos, r.atualizados, r.excluidos) for n, r in primeiro.items()})
        campos = Counter((h['tabela'], h['campo']) for h in estado.historico(limite=10 ** 7)
                         if h['antes'] is not None and h['campo'] != '<item>')
        print('campos mais atualizados:', campos.most_common(15))

        sessao = upsystem.abrir()
        try:
            produtos = _produtos(sessao)
            pessoas_depois = sessao.ler('TB_PESSOA', ['PES_ID'], ['PES_CNPJ_CPF'])
            listas = _listas(sessao)
        finally:
            sessao.fechar()
        codigos = Counter((l['PRD_CODIGO'] or '').strip() for l in produtos.values())
        assert [c for c, n in codigos.items() if n > 1] == []
        # produto novo só para identidade que o banco não tinha
        novos = set(produtos) - set(produtos_antes)
        ident_de = {i: k for k, i in estado.ids('produtos').items()}
        assert all(ident_de[i] not in adotados for i in novos)
        assert produtos[18221] == produtos_antes[18221]
        # pessoa criada pelo ciclo não repete CPF/CNPJ válido de outra
        docs = Counter(_digitos(l['PES_CNPJ_CPF']) for l in pessoas_depois.values())
        criadas = set(pessoas_depois) - set(pessoas_antes)
        repetidos = [i for i in criadas if len(set(d := _digitos(pessoas_depois[i]['PES_CNPJ_CPF']))) > 1
                     and docs[d] > 1]
        assert repetidos == []
        # listas: nada que já existia é incluído de novo nem excluído, salvo o código de barras igual ao código
        # interno de outro produto, que a regra do gancho (`depois_das_listas`) leva para a referência do produto
        internos = {(l['PRD_CODIGO'] or '').strip(): pid for pid, l in produtos.items()}
        for nome, antes in listas_antes.items():
            assert [k for k, n in listas[nome].items() if n > 1] == [], nome
            saiu = antes - listas[nome]
            if nome == 'codigos_barras':
                fora_da_regra = [(pid, v) for pid, v in saiu if internos.get(v.strip(), pid) == pid
                                 or v.strip() not in _partes_referencia(produtos[pid]['PRD_REFERENCIA'])]
                assert fora_da_regra == [], fora_da_regra[:20]
            else:
                assert not saiu, nome
        print('itens de lista incluídos:', {n: sum((listas[n] - listas_antes[n]).values()) for n in listas})
        print('códigos de barras levados para a referência:',
              sum((listas_antes['codigos_barras'] - listas['codigos_barras']).values()))

        segundo = executar_ciclo(preset, origem, upsystem.abrir, estado)
        assert {r.entidade: (r.erro, r.inseridos, r.atualizados, r.excluidos) for r in segundo} == \
            dict.fromkeys(preset.entidades, (None, 0, 0, 0))
    finally:
        estado.close()


def test_mesclar_nao_liga_outra_chave_a_id_que_o_estado_ja_usa(amb):
    amb.dbf(estoque=[{'CODIGO': 1}, {'CODIGO': 2}])
    amb.tabela('TB_PRODUTO', _produto(12, '2'))
    lote = amb.estado.novo_lote('teste')
    lote.ligar_id('produtos', (1,), 12)
    amb.estado.aplicar(lote)
    contagem = adotar(amb.preset, amb.origem, amb.sessao, amb.estado, amb.avisos, mesclar=True, tipos={'produtos'})
    assert contagem == {'produtos': 0}
    assert amb.estado.id_de('produtos', (2,)) is None
    assert 'produtos 2 não religado: o ID 12 já é de 1' in amb.avisos


def test_mesclar_nao_liga_duas_chaves_ao_mesmo_id(amb, monkeypatch):
    monkeypatch.setattr(amb.preset.regras, 'identificar',
                        lambda s, o, p, avisos=None: [('produtos', (1,), 5), ('produtos', (2,), 5)])
    contagem = adotar(amb.preset, amb.origem, amb.sessao, amb.estado, amb.avisos, mesclar=True, tipos={'produtos'})
    assert contagem == {'produtos': 1}
    assert amb.estado.ids('produtos') == {(1,): 5}
    assert amb.avisos == ['produtos 2 não religado: o ID 5 já é de 1']
