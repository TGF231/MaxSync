"""Listas do produto do preset Autosys Autopeças em memória: códigos de barras (e a regra do código igual ao
código interno de outro produto), localização, similares em estrela e códigos por fornecedor (PROD_XML). A
comparação com o migrador está em test_preset_autosys.py."""
import os
from dataclasses import replace
from datetime import date

import pytest

from sincronizador.motor.ciclo import sincronizar_entidade
from sincronizador.motor.destino.memoria import SessaoMemoria
from sincronizador.motor.estado import Estado
from sincronizador.motor.mapeamento import carregar_preset
from sincronizador.motor.origem.dbf import OrigemDbf
from tests.test_preset_produtos import CHAVES, PRESET
from tests.util_dbf import campos_estoque, gravar_dbf

BARRAS, ENDERECO, SIMILAR, XML = 'TB_PROD_CODIGO_BARRAS', 'TB_PRODUTO_ENDERECO', 'TB_PRODUTO_SIMILAR', \
    'TB_PROD_XML_IMPORTADO'
CHAVES_LISTAS = {**CHAVES, BARRAS: ['PRDC_PRODUTO', 'PRDC_COD_BARRAS'], ENDERECO: ['PEND_ID'], SIMILAR: ['PRDS_ID'],
                 XML: ['PXI_EMITENTE', 'PXI_COD_PROD_EMIT', 'PXI_UN_EMIT', 'PXI_PRODUTO'],
                 'TB_ENDERECO_ESTOQUE': ['END_ID']}
CAMPOS_XML = [('FORNECEDOR', 'N', 5), ('PROD_SIST', 'N', 6), ('PROD_FORN', 'C', 20), ('DT_UPGRADE', 'C', 14),
              ('CODIGO', 'N', 8)]
ENTIDADES = ('enderecos', 'produtos', 'codigos_barras', 'localizacao', 'similares', 'codigos_fornecedor')


@pytest.fixture
def amb(tmp_path):
    preset = carregar_preset(PRESET)
    preset = replace(preset, entidades={n: preset.entidades[n] for n in ENTIDADES})
    nomes = preset.regras.campos_lidos(preset.entidades['produtos']) + ['ESTOQUE', 'PCO_M_CUS', 'ULT_MOVIM']
    (tmp_path / 'dbf').mkdir()

    class Amb:
        preset_ = preset
        origem = OrigemDbf(tmp_path / 'dbf')
        estado = Estado(tmp_path / 'estado.db')
        sessao = SessaoMemoria(chaves=CHAVES_LISTAS)
        _mtime = 1_700_000_000

        def _carimbar(self, caminho):
            Amb._mtime += 10
            os.utime(caminho, (Amb._mtime, Amb._mtime))

        def gravar(self, registros, xml=()):
            regs = [{'PRODUTO': f"PECA {r['CODIGO']}", 'UNIDADE': 'un', 'PCO_VENDA': 10, 'INATIVO': False,
                     'DT_UPGRADE': '20261201100000', 'ESTOQUE': 1, 'PCO_M_CUS': 5, 'ULT_MOVIM': date(2026, 11, 1),
                     **r} for r in registros]
            self._carimbar(gravar_dbf(tmp_path / 'dbf' / 'ESTOQUE.DBF', campos_estoque(nomes), regs))
            regs = [{'DT_UPGRADE': '20261201100000', **x} for x in xml]
            self._carimbar(gravar_dbf(tmp_path / 'dbf' / 'PROD_XML.DBF', CAMPOS_XML, regs))

        def ciclo(self, nome, **kw):
            r = sincronizar_entidade(preset, nome, self.origem, self.sessao, self.estado, margem_s=0, **kw)
            assert r.erro is None, r.erro
            return r

        def sincronizar(self, **kw):
            return {n: self.ciclo(n, **kw) for n in ENTIDADES}

        def ligar_fornecedor(self, codigo, pid):
            lote = self.estado.novo_lote('fornecedores')
            lote.ligar_id('fornecedores', (codigo,), pid)
            self.estado.aplicar(lote)

        def linhas(self, tabela, *colunas):
            return sorted(tuple(l.get(c) for c in colunas) for l in self.sessao.tabelas.get(tabela, []))

        def ids(self):
            return self.estado.ids('produtos')

        def produtos(self):
            return {l['PRD_ID']: l for l in self.sessao.tabelas['TB_PRODUTO'] if l['PRD_EMPRESA'] == 1}

        def a_mao(self, tabela, *linhas):
            for linha in linhas:
                self.sessao.inserir(tabela, linha)
            self.sessao.commit()
            self.sessao.comandos.clear()

    a = Amb()
    yield a
    a.estado.close()


def test_codigos_de_barras_sequencia_e_codigo_interno_de_outro_produto(amb):
    """Como o migrador: um item por valor, PRINCIPAL no primeiro campo, sequência 1..n; o valor igual ao código
    interno de outro produto fica fora (vai para a referência). Item novo: a maior sequência do produto + 1."""
    amb.gravar([{'CODIGO': 100, 'CODBARRA': '7891', 'NUM_FABRIC': 'F1', 'NORIGINAL': '101'}, {'CODIGO': 101}])
    amb.sincronizar()
    assert amb.linhas(BARRAS, 'PRDC_PRODUTO', 'PRDC_COD_BARRAS', 'PRDC_SEQUENCIA', 'PRDC_PRINCIPAL') == [
        (100, '7891', 1, 'S'), (100, 'F1', 2, 'N')]
    produtos = {l['PRD_ID']: l for l in amb.sessao.tabelas['TB_PRODUTO']}
    assert produtos[100]['PRD_REFERENCIA'] == '101'
    amb.sessao.inserir(BARRAS, {'PRDC_PRODUTO': 100, 'PRDC_COD_BARRAS': 'DO USUARIO', 'PRDC_SEQUENCIA': 7,
                                'PRDC_PRINCIPAL': 'N'})
    amb.sessao.commit()
    # o primeiro código sai; um novo entra depois da maior sequência; os outros não são renumerados
    amb.gravar([{'CODIGO': 100, 'NUM_FABRIC': 'F1', 'NORIGINAL': '101', 'CONTROLE1': 'C9',
                 'DT_UPGRADE': '20261203100000'}, {'CODIGO': 101}])
    r = amb.ciclo('codigos_barras')
    assert (r.inseridos, r.atualizados, r.excluidos) == (1, 0, 1)
    assert amb.linhas(BARRAS, 'PRDC_PRODUTO', 'PRDC_COD_BARRAS', 'PRDC_SEQUENCIA', 'PRDC_PRINCIPAL') == [
        (100, 'C9', 8, 'N'), (100, 'DO USUARIO', 7, 'N'), (100, 'F1', 2, 'N')]


def test_depois_das_listas_leva_codigo_de_barras_igual_a_codigo_interno_para_a_referencia(amb):
    """No banco inteiro, como o EXECUTE BLOCK da atualização: o código de barras igual ao PRD_CODIGO de outro
    produto (mesmo incluído à mão) vai para a referência do produto, sem repetir, e é excluído."""
    amb.gravar([{'CODIGO': 100, 'CODBARRA': '7891', 'REFERENCIA': 'R1'}, {'CODIGO': 101, 'REFERENCIA': 'R2'},
                {'CODIGO': 102}])
    amb.sincronizar()
    for produto, codigo in ((101, '100'), (101, 'LIVRE'), (102, '101'), (102, '102')):
        amb.sessao.inserir(BARRAS, {'PRDC_PRODUTO': produto, 'PRDC_COD_BARRAS': codigo, 'PRDC_SEQUENCIA': 9})
    for linha in amb.sessao.tabelas['TB_PRODUTO']:
        if linha['PRD_ID'] == 102:
            linha['PRD_REFERENCIA'] = 'X / 101'  # já está na referência: não repete
    amb.sessao.commit()
    amb.sessao.comandos.clear()
    r = amb.ciclo('codigos_barras', completa=True)
    assert r.avisos == ['2 códigos de barras iguais ao código interno de outro produto foram para a referência']
    assert (r.inseridos, r.atualizados, r.excluidos) == (0, 1, 2)
    produtos = {l['PRD_ID']: l for l in amb.sessao.tabelas['TB_PRODUTO']}
    assert (produtos[101]['PRD_REFERENCIA'], produtos[102]['PRD_REFERENCIA']) == ('R2 / 100', 'X / 101')
    # o código do próprio produto não é de outro: fica
    assert amb.linhas(BARRAS, 'PRDC_PRODUTO', 'PRDC_COD_BARRAS') == [(100, '7891'), (101, 'LIVRE'), (102, '102')]
    assert [c for c in amb.sessao.comandos if c[1] == 'TB_PRODUTO'] == [
        ('atualizar', 'TB_PRODUTO', {'chave': {'PRD_EMPRESA': 1, 'PRD_ID': 101},
                                     'campos': {'PRD_REFERENCIA': 'R2 / 100'}})]
    hist = {(h['tabela'], h['chave'], h['campo'], h['antes'], h['depois']) for h in amb.estado.historico()}
    assert ('TB_PRODUTO', (101,), 'PRD_REFERENCIA', 'R2', 'R2 / 100') in hist
    assert (BARRAS, (101, '100'), '<item>', '100', None) in hist
    assert (BARRAS, (102, '101'), '<item>', '101', None) in hist
    # nada mais a corrigir
    r = amb.ciclo('codigos_barras', completa=True)
    assert (r.inseridos, r.atualizados, r.excluidos, r.avisos) == (0, 0, 0, [])


def test_localizacao_do_produto_e_do_suplente(amb):
    amb.gravar([{'CODIGO': 100, 'LOCALIZA': 'A1', 'CONTROLE1': '5000'}, {'CODIGO': 101, 'LOCALIZA': 'B2'},
                {'CODIGO': 102}])
    amb.sincronizar()
    ids, ends = amb.ids(), amb.estado.ids('enderecos')
    sup = ids[('S', '5000')]
    assert amb.linhas(ENDERECO, 'PEND_ID', 'PEND_PRODUTO', 'PEND_ENDERECO', 'PEND_PRINCIPAL', 'PEND_EMPRESA',
                      'PEND_VARIACAO') == [(1, 100, ends[('A1',)], 'S', 1, 0), (2, 101, ends[('B2',)], 'S', 1, 0),
                                           (3, sup, ends[('A1',)], 'S', 1, 0)]
    # o 101 muda de lugar e o 102 cita o mesmo suplente (que continua réplica do 100): só o 101 é regravado
    amb.gravar([{'CODIGO': 100, 'LOCALIZA': 'A1', 'CONTROLE1': '5000'},
                {'CODIGO': 101, 'LOCALIZA': 'A1', 'DT_UPGRADE': '20261203100000'}, {'CODIGO': 102}])
    for n in ('enderecos', 'produtos'):
        amb.ciclo(n)
    r = amb.ciclo('localizacao')
    assert (r.inseridos, r.excluidos) == (1, 1)
    # a própria B2 sai no mesmo ciclo: a nova continua principal
    assert amb.linhas(ENDERECO, 'PEND_ID', 'PEND_PRODUTO', 'PEND_ENDERECO', 'PEND_PRINCIPAL') == [
        (1, 100, ends[('A1',)], 'S'), (3, sup, ends[('A1',)], 'S'), (4, 101, ends[('A1',)], 'S')]


def test_localizacao_nova_nao_e_principal_quando_o_usuario_ja_tem_uma(amb):
    """Produto com localização principal incluída à mão (não própria) recebe a do Autosys como 'N'; o ciclo
    seguinte, normal ou completo, não grava nada."""
    amb.gravar([{'CODIGO': 100}, {'CODIGO': 101}])
    amb.sincronizar()
    amb.a_mao(ENDERECO, {'PEND_ID': 900, 'PEND_PRODUTO': 100, 'PEND_ENDERECO': 77, 'PEND_PRINCIPAL': 'S',
                         'PEND_EMPRESA': 1, 'PEND_VARIACAO': 0})
    amb.gravar([{'CODIGO': 100, 'LOCALIZA': 'A1', 'DT_UPGRADE': '20261203100000'},
                {'CODIGO': 101, 'LOCALIZA': 'A1', 'DT_UPGRADE': '20261203100000'}])
    assert _sem_gravacao(amb.sincronizar()) == {'enderecos': (1, 0, 0), 'localizacao': (2, 0, 0)}
    a1 = amb.estado.ids('enderecos')[('A1',)]
    assert amb.linhas(ENDERECO, 'PEND_PRODUTO', 'PEND_ENDERECO', 'PEND_PRINCIPAL') == [
        (100, a1, 'N'), (100, 77, 'S'), (101, a1, 'S')]
    amb.sessao.comandos.clear()
    assert _sem_gravacao(amb.sincronizar()) == {}
    assert _sem_gravacao(amb.sincronizar(completa=True)) == {}
    assert amb.sessao.comandos == []


def test_similares_em_estrela_e_raiz_que_muda(amb):
    """O grupo é gravado em estrela: o primeiro do grupo com cada um dos outros, nunca nos dois sentidos. Quando o
    primeiro sai do grupo, as linhas dele saem e as do novo primeiro entram."""
    amb.gravar([{'CODIGO': 100, 'CONTROLE1': '5000'}, {'CODIGO': 101, 'CONTROLE1': '5000'}, {'CODIGO': 102}])
    amb.sincronizar()
    sup = amb.ids()[('S', '5000')]
    assert amb.linhas(SIMILAR, 'PRDS_ID', 'PRDS_PRODUTO', 'PRDS_SIMILAR') == [(1, 100, 101), (2, 100, sup)]
    amb.gravar([{'CODIGO': 100, 'DT_UPGRADE': '20261203100000'}, {'CODIGO': 101, 'CONTROLE1': '5000'},
                {'CODIGO': 102}])
    amb.ciclo('produtos')
    r = amb.ciclo('similares')
    assert (r.inseridos, r.excluidos) == (1, 2)
    assert amb.linhas(SIMILAR, 'PRDS_ID', 'PRDS_PRODUTO', 'PRDS_SIMILAR') == [(3, 101, sup)]
    pares = amb.linhas(SIMILAR, 'PRDS_PRODUTO', 'PRDS_SIMILAR')
    assert not {(b, a) for a, b in pares} & set(pares)
    r = amb.ciclo('similares', completa=True)
    assert (r.inseridos, r.atualizados, r.excluidos) == (0, 0, 0)


def test_codigo_por_fornecedor_que_muda_de_produto(amb, tmp_path):
    gravar_dbf(tmp_path / 'dbf' / 'FORNECED.DBF', [('CODIGO', 'N', 5)], [{'CODIGO': 7}])  # o 8 não existe
    amb.ligar_fornecedor(7, 70)
    xml = [{'CODIGO': 1, 'FORNECEDOR': 7, 'PROD_SIST': 100, 'PROD_FORN': 'ABC'},
           {'CODIGO': 2, 'FORNECEDOR': 7, 'PROD_SIST': 100, 'PROD_FORN': 'ABC'},  # repetido: um só
           {'CODIGO': 3, 'FORNECEDOR': 8, 'PROD_SIST': 101, 'PROD_FORN': 'XYZ'},  # fornecedor sem cadastro
           {'CODIGO': 4}]  # em branco
    amb.gravar([{'CODIGO': 100}, {'CODIGO': 101, 'UNIDADE': 'cx'}], xml)
    r = amb.sincronizar()['codigos_fornecedor']
    assert sorted(r.avisos) == ['PROD_XML 3: fornecedor 8 / produto 101 / código "XYZ" sem correspondente; '
                                'não migrado',
                                'PROD_XML: registro em branco ignorado']
    colunas = ('PXI_PRODUTO', 'PXI_EMITENTE', 'PXI_COD_PROD_EMIT', 'PXI_UN_EMIT', 'PXI_UN', 'PXI_EMPRESA')
    assert amb.linhas(XML, *colunas) == [(100, 70, 'ABC', 'UN', 'UN', 1)]
    xml[0] = {**xml[0], 'PROD_SIST': 101, 'DT_UPGRADE': '20261203100000'}
    xml[1] = {**xml[1], 'PROD_SIST': 101, 'DT_UPGRADE': '20261203100000'}
    amb.gravar([{'CODIGO': 100}, {'CODIGO': 101, 'UNIDADE': 'cx'}], xml)
    r = amb.ciclo('codigos_fornecedor')
    assert (r.inseridos, r.excluidos) == (1, 1)
    assert amb.linhas(XML, *colunas) == [(101, 70, 'ABC', 'CX', 'CX', 1)]


def _sem_gravacao(resultados) -> dict:
    return {n: (r.inseridos, r.atualizados, r.excluidos) for n, r in resultados.items()
            if (r.inseridos, r.atualizados, r.excluidos) != (0, 0, 0)}


def test_codigo_de_produto_cadastrado_a_mao_vai_para_a_referencia(amb):
    """Uma só regra de código interno (produto do Autosys, suplente e o cadastrado à mão): o código de barras igual
    ao código de um produto feito à mão no UpSystem fica fora dos códigos de barras e entra na referência."""
    amb.a_mao('TB_PRODUTO', {'PRD_EMPRESA': 1, 'PRD_ID': 500, 'PRD_CODIGO': 'X9'})
    amb.gravar([{'CODIGO': 100, 'CODBARRA': 'X9', 'NUM_FABRIC': 'F1', 'REFERENCIA': 'R'}])
    amb.sincronizar()
    assert amb.produtos()[100]['PRD_REFERENCIA'] == 'R / X9'
    assert amb.linhas(BARRAS, 'PRDC_PRODUTO', 'PRDC_COD_BARRAS') == [(100, 'F1')]
    assert _sem_gravacao(amb.sincronizar(completa=True)) == {}


def test_codigo_movido_pelo_gancho_fica_na_referencia(amb):
    """O código de barras do usuário igual ao código interno de outro produto é movido para a referência; o produto
    recalculado (ciclo completo, ou mudança no Autosys) o mantém lá, sem gravar de novo."""
    amb.gravar([{'CODIGO': 100, 'CODBARRA': '7891'}, {'CODIGO': 101, 'REFERENCIA': 'R2'}])
    amb.sincronizar()
    amb.a_mao(BARRAS, {'PRDC_PRODUTO': 101, 'PRDC_COD_BARRAS': '100', 'PRDC_SEQUENCIA': 9})
    r = amb.ciclo('codigos_barras', completa=True)
    assert (r.atualizados, r.excluidos) == (1, 1) and amb.produtos()[101]['PRD_REFERENCIA'] == 'R2 / 100'
    assert _sem_gravacao(amb.sincronizar(completa=True)) == {}
    assert amb.produtos()[101]['PRD_REFERENCIA'] == 'R2 / 100'
    amb.sessao.comandos.clear()
    amb.gravar([{'CODIGO': 100, 'CODBARRA': '7891'},
                {'CODIGO': 101, 'REFERENCIA': 'R2', 'PRODUTO': 'NOVA', 'DT_UPGRADE': '20261203100000'}])
    r = amb.sincronizar()
    assert _sem_gravacao(r) == {'produtos': (0, 1, 0)}
    assert [c[2]['campos'] for c in amb.sessao.comandos] == [{'PRD_DESCRICAO': 'NOVA'}]
    assert amb.produtos()[101]['PRD_REFERENCIA'] == 'R2 / 100'


def test_gancho_tira_dos_proprios_o_item_que_exclui(amb):
    amb.gravar([{'CODIGO': 100, 'CODBARRA': '7891'}, {'CODIGO': 101}])
    amb.sincronizar()
    assert (100, '7891') in amb.estado.proprios('codigos_barras')
    # um produto feito à mão passa a ter o código 7891; só o 101 muda no Autosys (o 100 não é revisto pela lista)
    amb.a_mao('TB_PRODUTO', {'PRD_EMPRESA': 1, 'PRD_ID': 600, 'PRD_CODIGO': '7891'})
    amb.gravar([{'CODIGO': 100, 'CODBARRA': '7891'},
                {'CODIGO': 101, 'CODBARRA': '555', 'DT_UPGRADE': '20261203100000'}])
    amb.ciclo('produtos')
    r = amb.ciclo('codigos_barras')
    assert r.excluidos == 1 and (100, '7891') not in amb.estado.proprios('codigos_barras')
    assert amb.produtos()[100]['PRD_REFERENCIA'] == '7891'
    assert _sem_gravacao(amb.sincronizar(completa=True)) == {}


def test_mesmo_codigo_em_outra_empresa_nao_conta(amb):
    """Código interno é o da empresa sincronizada: o produto de outra empresa com o mesmo código não tira o código
    de barras (nem o gancho o exclui), e o ciclo completo seguinte não grava."""
    amb.a_mao('TB_PRODUTO', {'PRD_EMPRESA': 2, 'PRD_ID': 900, 'PRD_CODIGO': '7891'})
    amb.gravar([{'CODIGO': 100, 'CODBARRA': '7891'}])
    amb.sincronizar()
    assert amb.linhas(BARRAS, 'PRDC_PRODUTO', 'PRDC_COD_BARRAS') == [(100, '7891')]
    assert amb.produtos()[100].get('PRD_REFERENCIA') is None
    assert _sem_gravacao(amb.sincronizar(completa=True)) == {}
    assert _sem_gravacao(amb.sincronizar(completa=True)) == {}
    assert amb.linhas(BARRAS, 'PRDC_PRODUTO', 'PRDC_COD_BARRAS') == [(100, '7891')]


def test_codigo_com_zeros_a_esquerda_com_barras_ignorar_zeros(amb):
    amb.preset_.parametros['barras_ignorar_zeros'] = True
    amb.gravar([{'CODIGO': 100, 'CODBARRA': '000101'}, {'CODIGO': 101}])
    amb.sincronizar()
    assert amb.linhas(BARRAS, 'PRDC_PRODUTO', 'PRDC_COD_BARRAS') == []
    assert amb.produtos()[100]['PRD_REFERENCIA'] == '000101'
    amb.a_mao(BARRAS, {'PRDC_PRODUTO': 101, 'PRDC_COD_BARRAS': '0100', 'PRDC_SEQUENCIA': 9})
    r = amb.ciclo('codigos_barras', completa=True)
    assert (r.atualizados, r.excluidos) == (1, 1) and amb.produtos()[101]['PRD_REFERENCIA'] == '0100'
    assert _sem_gravacao(amb.sincronizar(completa=True)) == {}


def test_gancho_mantem_o_codigo_que_nao_cabe_na_referencia(amb):
    amb.gravar([{'CODIGO': 100}, {'CODIGO': 101}])
    amb.sincronizar()
    for linha in amb.sessao.tabelas['TB_PRODUTO']:
        if linha['PRD_ID'] == 101:
            linha['PRD_REFERENCIA'] = 'R' * 98
    amb.a_mao(BARRAS, {'PRDC_PRODUTO': 101, 'PRDC_COD_BARRAS': '100', 'PRDC_SEQUENCIA': 9})
    for _ in range(2):
        r = amb.ciclo('codigos_barras', completa=True)
        assert (r.inseridos, r.atualizados, r.excluidos) == (0, 0, 0)
        assert r.avisos == ['Código de barras igual ao código interno de outro produto mantido (não cabe na '
                            'referência): 100 (produto 101)']
    assert amb.linhas(BARRAS, 'PRDC_PRODUTO', 'PRDC_COD_BARRAS') == [(101, '100')]
    assert amb.produtos()[101]['PRD_REFERENCIA'] == 'R' * 98


def test_codigo_por_fornecedor_que_sumiu_da_origem_sai_da_lista(amb):
    """Leitura completa: o registro de PROD_XML que sumiu (1 de 11, abaixo de 10%) sai do espelho e o item que o
    motor incluiu por ele sai da lista (o cadastro do produto fica)."""
    amb.ligar_fornecedor(7, 70)
    xml = [{'CODIGO': i, 'FORNECEDOR': 7, 'PROD_SIST': 100, 'PROD_FORN': f'C{i:02}'} for i in range(1, 12)]
    amb.gravar([{'CODIGO': 100}], xml)
    amb.sincronizar()
    assert len(amb.linhas(XML, 'PXI_PRODUTO', 'PXI_COD_PROD_EMIT')) == 11
    amb.gravar([{'CODIGO': 100}], xml[:-1])
    r = amb.ciclo('codigos_fornecedor', completa=True)
    assert r.avisos == ['1 registro sumiu da origem'] and r.excluidos == 1
    assert (100, 'C11') not in amb.linhas(XML, 'PXI_PRODUTO', 'PXI_COD_PROD_EMIT')
    assert set(amb.estado.espelho('codigos_fornecedor')) == {(i,) for i in range(1, 11)}
    assert 100 in amb.produtos()


def test_codigo_por_fornecedor_com_fornecedor_ainda_sem_cadastro_volta_no_ciclo_seguinte(amb, tmp_path):
    """Fornecedor que já está no FORNECED.DBF mas ainda não tem cadastro no UpSystem (criado durante o ciclo): o
    registro de PROD_XML fica para o próximo ciclo (fora do espelho, marca d'água antes dele)."""
    gravar_dbf(tmp_path / 'dbf' / 'FORNECED.DBF', [('CODIGO', 'N', 5)], [{'CODIGO': 7}, {'CODIGO': 8}])
    amb.ligar_fornecedor(7, 70)
    xml = [{'CODIGO': 1, 'FORNECEDOR': 7, 'PROD_SIST': 100, 'PROD_FORN': 'ABC', 'DT_UPGRADE': '20261203100000'},
           {'CODIGO': 2, 'FORNECEDOR': 8, 'PROD_SIST': 100, 'PROD_FORN': 'XYZ', 'DT_UPGRADE': '20261202100000'},
           {'CODIGO': 3, 'FORNECEDOR': 9, 'PROD_SIST': 100, 'PROD_FORN': 'QQQ', 'DT_UPGRADE': '20261202090000'}]
    amb.gravar([{'CODIGO': 100}], xml)
    r = amb.sincronizar()['codigos_fornecedor']
    assert sorted(r.avisos) == [
        'PROD_XML 2: fornecedor 8 ainda sem cadastro no UpSystem; fica para o próximo ciclo',
        'PROD_XML 3: fornecedor 9 / produto 100 / código "QQQ" sem correspondente; não migrado']
    assert set(amb.estado.espelho('codigos_fornecedor')) == {(1,), (3,)}  # o 9 não existe no Autosys
    assert amb.estado.marca('codigos_fornecedor') == '20261202100000'
    amb.ligar_fornecedor(8, 80)
    r = amb.ciclo('codigos_fornecedor')
    assert r.inseridos == 1 and r.avisos == []
    assert amb.linhas(XML, 'PXI_PRODUTO', 'PXI_EMITENTE', 'PXI_COD_PROD_EMIT') == [(100, 70, 'ABC'), (100, 80, 'XYZ')]
    assert amb.estado.marca('codigos_fornecedor') == '20261203100000'


def test_codigo_por_fornecedor_com_produto_ainda_sem_cadastro_volta_no_ciclo_seguinte(amb):
    """Produto que já está no ESTOQUE.DBF mas ainda não chegou ao UpSystem (criado durante o ciclo, ou pulado pelo
    ciclo de produtos): o registro de PROD_XML fica para o próximo ciclo, em vez de sair como sem correspondente."""
    amb.ligar_fornecedor(7, 70)
    amb.gravar([{'CODIGO': 100}])
    amb.sincronizar()
    amb.gravar([{'CODIGO': 100}, {'CODIGO': 200}],
               [{'CODIGO': 1, 'FORNECEDOR': 7, 'PROD_SIST': 200, 'PROD_FORN': 'ABC', 'DT_UPGRADE': '20261202100000'}])
    r = amb.ciclo('codigos_fornecedor')
    assert r.avisos == ['PROD_XML 1: produto 200 ainda sem cadastro no UpSystem; fica para o próximo ciclo']
    assert (1,) not in amb.estado.espelho('codigos_fornecedor')
    amb.ciclo('produtos')
    r = amb.ciclo('codigos_fornecedor')
    assert r.inseridos == 1 and r.avisos == []
    assert amb.linhas(XML, 'PXI_PRODUTO', 'PXI_COD_PROD_EMIT') == [(200, 'ABC')]


def test_codigo_por_fornecedor_com_dono_no_espelho_sem_id_volta_no_ciclo_seguinte(amb):
    """Produto no espelho mas sem ID (pulado no ciclo de produtos): o dono fica sem lista e os registros de
    PROD_XML dele ficam para o próximo ciclo."""
    amb.ligar_fornecedor(7, 70)
    amb.gravar([{'CODIGO': 100}])
    amb.sincronizar()
    lote = amb.estado.novo_lote('produtos')
    lote.espelhar((200,), amb.estado.espelho('produtos')[(100,)])
    amb.estado.aplicar(lote)
    amb.gravar([{'CODIGO': 100}],
               [{'CODIGO': 1, 'FORNECEDOR': 7, 'PROD_SIST': 200, 'PROD_FORN': 'ABC', 'DT_UPGRADE': '20261202100000'}])
    r = amb.ciclo('codigos_fornecedor')
    assert r.avisos == ['Dono 200 de codigos_fornecedor sem cadastro no UpSystem: lista não sincronizada']
    assert (1,) not in amb.estado.espelho('codigos_fornecedor')


def test_codigo_por_fornecedor_sem_ler_o_forneced_fica_para_o_proximo_ciclo(amb, tmp_path):
    """FORNECED.DBF ilegível (ausente aqui): o registro cujo fornecedor não tem cadastro não pode ser dado como
    sem correspondente; fica para o próximo ciclo, com um aviso só."""
    assert not (tmp_path / 'dbf' / 'FORNECED.DBF').exists()
    xml = [{'CODIGO': 1, 'FORNECEDOR': 8, 'PROD_SIST': 100, 'PROD_FORN': 'ABC'},
           {'CODIGO': 2, 'FORNECEDOR': 9, 'PROD_SIST': 100, 'PROD_FORN': 'DEF'}]
    amb.gravar([{'CODIGO': 100}], xml)
    r = amb.sincronizar()['codigos_fornecedor']
    assert len(r.avisos) == 1
    assert r.avisos == ['FORNECED.DBF não pôde ser lido (arquivo não encontrado); os registros de PROD_XML que '
                        'dependem dele ficam para o próximo ciclo']
    assert set(amb.estado.espelho('codigos_fornecedor')) == set()
