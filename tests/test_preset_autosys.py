"""Preset Autosys Autopeças contra dados reais: DBFs de DBF_2026-12-03 numa cópia gbak de DADOS_LIMPO.

O resultado é comparado com MIRANTE_ALVO_2026-12-03.FDB, que o migrador gerou da mesma origem. O alvo é
aberto só para leitura (`ler` e `fechar`).
"""
import os
import shutil
import time
from collections import Counter
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from sincronizador.motor.agendador import executar_ciclo
from sincronizador.motor.destino.upsystem import UpSystem
from sincronizador.motor.estado import Estado
from sincronizador.motor.mapeamento import carregar_preset
from sincronizador.motor.origem.dbf import OrigemDbf

PASTA_DBF = Path(r'C:\Users\User\Desktop\99-MIGRACAO\99.01-EM ANDAMENTO\MIRANTE\DBF_2026-12-03')
ALVO = r'C:\UpSystem\Dados\MIRANTE_ALVO_2026-12-03.FDB'
PRESET = Path(__file__).resolve().parents[1] / 'presets' / 'autosys_autopecas'
APOIO = ('unidades', 'marcas', 'grupos', 'enderecos')

pytestmark = [pytest.mark.integracao,
              pytest.mark.skipif(not PASTA_DBF.is_dir(), reason=f'pasta de DBFs ausente: {PASTA_DBF}')]


def _cadastros(sessao) -> dict[str, set]:
    un = sessao.ler('TB_UNIDADE_MEDIDA', ['UN_SIGLA'], ['UN_DESCRICAO'])
    marcas = sessao.ler('TB_PROD_MARCA', ['PMAR_EMPRESA', 'PMAR_ID'], ['PMAR_DESCRICAO'])
    grupos = sessao.ler('TB_PROD_GRUPO', ['PGRU_EMPRESA', 'PGRU_ID'], ['PGRU_DESCRICAO'])
    ends = sessao.ler('TB_ENDERECO_ESTOQUE', ['END_ID'],
                      ['END_LOCAL', 'END_DESCRICAO', 'END_MONTAR_DESCRICAO', 'END_STATUS'])
    return {
        'unidades': {(k[0], l['UN_DESCRICAO']) for k, l in un.items()},
        'marcas': {(l['PMAR_EMPRESA'], l['PMAR_ID'], l['PMAR_DESCRICAO']) for l in marcas.values()},
        'grupos': {(l['PGRU_EMPRESA'], l['PGRU_ID'], l['PGRU_DESCRICAO']) for l in grupos.values()},
        'enderecos': {(l['END_ID'], l['END_LOCAL'], l['END_DESCRICAO'], l['END_MONTAR_DESCRICAO'],
                       l['END_STATUS']) for l in ends.values()},
    }


def _ler_alvo() -> dict[str, set]:
    sessao = UpSystem('localhost', 3050, ALVO, os.environ['SINC_FB_USUARIO'], os.environ['SINC_FB_SENHA']).abrir(
        somente_leitura=True)
    try:
        return _cadastros(sessao)
    finally:
        sessao.fechar()


def _preset_apoio():
    preset = carregar_preset(PRESET)
    return replace(preset, entidades={n: preset.entidades[n] for n in APOIO})


@pytest.fixture(scope='module')
def carga(banco_limpo, tmp_path_factory):
    """Três ciclos dos cadastros de apoio no banco limpo: o primeiro, um normal e um completo."""
    preset = _preset_apoio()
    estado = Estado(tmp_path_factory.mktemp('autosys') / 'estado.sqlite')
    upsystem = UpSystem(**banco_limpo)
    origem = OrigemDbf(PASTA_DBF)
    try:
        ciclos = [executar_ciclo(preset, origem, upsystem.abrir, estado),
                  executar_ciclo(preset, origem, upsystem.abrir, estado),
                  executar_ciclo(preset, origem, upsystem.abrir, estado, completa=True)]
        sessao = upsystem.abrir()
        try:
            banco = _cadastros(sessao)
        finally:
            sessao.fechar()
        yield [{r.entidade: r for r in c} for c in ciclos], banco
    finally:
        estado.close()


def test_apoio_num_banco_limpo(carga):
    ciclos, banco = carga
    primeiro = ciclos[0]
    assert {n: r.erro for n, r in primeiro.items()} == dict.fromkeys(APOIO)
    assert {n: r.avisos for n, r in primeiro.items()} == {
        **dict.fromkeys(APOIO, []),
        # repetições reais da origem; nas unidades, as quatro já existem no banco limpo (descrição só na
        # inclusão), então valer o último registro, e não o primeiro como no migrador, não muda nada
        'unidades': ['unidades: 4 códigos repetidos na origem (JG, CX, PC, UN); vale o último registro'],
        'grupos': ['grupos: 1 código repetido na origem (001); vale o último registro']}
    alvo = _ler_alvo()

    # siglas e descrições; as unidades que o banco limpo já tinha (UN etc.) mantêm a descrição
    assert banco['unidades'] == alvo['unidades'] and len(banco['unidades']) == 25 + 6
    assert {n: r.inseridos for n, r in primeiro.items()} == {
        'unidades': 6, 'marcas': 781, 'grupos': 75, 'enderecos': 1413}
    assert banco['enderecos'] == alvo['enderecos'] and len(banco['enderecos']) == 1413

    # o alvo tem uma marca a mais: CIAMEDE, que o migrador cria ao carregar o produto 5522 (marca só
    # em texto no ESTOQUE.DBF, fora de MARCAS.DBF); é trabalho do preset de produtos, não do de apoio
    assert banco['marcas'] <= alvo['marcas']
    assert alvo['marcas'] - banco['marcas'] == {(1, 782, 'CIAMEDE')}
    assert len(banco['marcas']) == 781

    # GRUPOS.DBF repete o código '001' em três registros (GERAL, BALANCA e sem descrição). O migrador
    # cria os três (IDs 2, 3 e 4) e liga os produtos de '001' ao último; com a identidade = CODIGO
    # (decisão 7 do controlador) o motor cria um só grupo por código, o último lido. Os dois grupos
    # órfãos do alvo não existem aqui e os IDs seguintes ficam 2 abaixo dos do alvo.
    codigos = Counter(r['CODIGO'] for r in OrigemDbf(PASTA_DBF).ler('GRUPOS', campos=['CODIGO']))
    assert {c: n for c, n in codigos.items() if n > 1} == {'001': 3}
    orfaos = {(1, 2, 'GERAL'), (1, 3, 'BALANCA')}
    assert orfaos <= alvo['grupos']
    esperado = {(e, i if i < 2 else i - 2, d) for e, i, d in alvo['grupos'] - orfaos}
    assert banco['grupos'] == esperado
    assert len(banco['grupos']) == 1 + 75  # GERAL do banco limpo + um por código


def test_apoio_segunda_vez_nao_grava(carga):
    ciclos, _ = carga
    for ciclo in ciclos[1:]:
        assert {n: (r.erro, r.inseridos, r.atualizados, r.excluidos) for n, r in ciclo.items()} == \
            dict.fromkeys(APOIO, (None, 0, 0, 0))
    # o ciclo completo relê tudo e compara com o banco, sem gravar nada
    assert all(r.lidos > 0 for r in ciclos[2].values())


def test_apoio_assinatura_nova_sem_mudanca_nao_grava(banco_proprio, tmp_path):
    """DBFs tocados (assinatura nova, mesmos dados): o ciclo relê e não grava nada. Em GRUPOS, o código
    '001' repetido não pode alternar a descrição entre o registro mais novo (GERAL) e o último ('')."""
    pasta = tmp_path / 'dbf'
    shutil.copytree(PASTA_DBF, pasta)  # cópia: a pasta de origem nunca é tocada
    preset = _preset_apoio()
    estado = Estado(tmp_path / 'estado.sqlite')
    upsystem = UpSystem(**banco_proprio)
    origem = OrigemDbf(pasta)
    try:
        primeiro = executar_ciclo(preset, origem, upsystem.abrir, estado)
        assert all(r.erro is None for r in primeiro)
        for arq in pasta.iterdir():
            st = arq.stat()
            os.utime(arq, (st.st_atime, st.st_mtime + 60))
        segundo = {r.entidade: r for r in executar_ciclo(preset, origem, upsystem.abrir, estado)}
    finally:
        estado.close()
    assert {n: (r.erro, r.inseridos, r.atualizados, r.excluidos) for n, r in segundo.items()} ==         dict.fromkeys(APOIO, (None, 0, 0, 0))
    assert segundo['grupos'].lidos == 75  # leitura completa: todos os códigos, não só o mais novo


# ---------------------------------------------------------------- pessoas (fornecedores e clientes)
PESSOAS = APOIO + ('fornecedores', 'clientes')
TABELAS_PESSOA = {'TB_PESSOA': ['PES_ID'], 'TB_FORNECEDOR': ['FOR_EMPRESA', 'FOR_PESSOA'],
                  'TB_CLIENTE': ['CLI_EMPRESA', 'CLI_PESSOA']}
# não podem ser iguais ao alvo: o GUID é aleatório e as datas de cadastro sem origem são "hoje" (HOJE do
# migrador); PES_ULTIMA_ALTERACAO é o instante da gravação (gatilho do UpSystem)
SEMPRE_DIFERENTES = {'TB_PESSOA': {'PES_GUID', 'PES_ULTIMA_ALTERACAO'}, 'TB_FORNECEDOR': {'FOR_DT_CADASTRO'},
                     'TB_CLIENTE': set()}


def _preset(nomes):
    preset = carregar_preset(PRESET)
    return replace(preset, entidades={n: preset.entidades[n] for n in nomes})


def _pessoas(sessao) -> dict[str, dict]:
    return {t: {k[-1]: l for k, l in sessao.ler(t, chave).items()} for t, chave in TABELAS_PESSOA.items()}


def _ler_pessoas_alvo() -> dict[str, dict]:
    sessao = UpSystem('localhost', 3050, ALVO, os.environ['SINC_FB_USUARIO'], os.environ['SINC_FB_SENHA']).abrir(
        somente_leitura=True)
    try:
        return _pessoas(sessao)
    finally:
        sessao.fechar()


@pytest.fixture(scope='module')
def carga_pessoas(banco_pessoas, tmp_path_factory):
    """Apoio + fornecedores + clientes no banco limpo: o primeiro ciclo, um normal e um completo."""
    preset = _preset(PESSOAS)
    estado = Estado(tmp_path_factory.mktemp('pessoas') / 'estado.sqlite')
    upsystem = UpSystem(**banco_pessoas)
    origem = OrigemDbf(PASTA_DBF)
    try:
        ciclos = [executar_ciclo(preset, origem, upsystem.abrir, estado),
                  executar_ciclo(preset, origem, upsystem.abrir, estado),
                  executar_ciclo(preset, origem, upsystem.abrir, estado, completa=True)]
        sessao = upsystem.abrir()
        try:
            banco = _pessoas(sessao)
        finally:
            sessao.fechar()
        ids = {t: estado.ids(t) for t in ('fornecedores', 'clientes', 'clientes_unidos')}
        yield [{r.entidade: r for r in c} for c in ciclos], banco, ids
    finally:
        estado.close()


def test_pessoas_iguais_ao_migrador(carga_pessoas):
    ciclos, banco, ids = carga_pessoas
    primeiro = ciclos[0]
    assert {n: r.erro for n, r in primeiro.items()} == dict.fromkeys(PESSOAS)
    # os mesmos avisos de cidade do migrador (conferencia_simulacao_2026-12-03.txt: 1 fornecedor, 21 clientes)
    assert primeiro['fornecedores'].avisos == ["fornecedor 85: cidade ''/ (IBGE ) não encontrada"]
    assert len(primeiro['clientes'].avisos) == 21
    assert all(' não encontrada' in a for a in primeiro['clientes'].avisos)
    alvo = _ler_pessoas_alvo()
    origem = OrigemDbf(PASTA_DBF)
    clientes = {r['CODIGO']: r for r in origem.ler('CLIENTES', campos=['CODIGO', 'CADASTRO'])}

    assert len(ids['fornecedores']) == 405 and len(ids['clientes']) == 1382
    # 50 com os DBFs de 03/12 (o brief cita 49, a conferência do migrador de 30/11; a simulação do
    # migrador de 03/12 e o alvo dão 50 pessoas que são fornecedor e cliente)
    assert len(ids['clientes_unidos']) == 50
    assert set(ids['clientes_unidos'].items()) <= set(ids['clientes'].items())
    assert set(ids['clientes_unidos'].values()) <= set(ids['fornecedores'].values())
    alvo_unidos = {i for i, l in alvo['TB_PESSOA'].items() if l['PES_CLIENTE'] == 'S' and l['PES_FORNECEDOR'] == 'S'}
    assert alvo_unidos == set(ids['clientes_unidos'].values())
    assert {n: r.inseridos for n, r in primeiro.items() if n in ('fornecedores', 'clientes')} == {
        'fornecedores': 2 * 405, 'clientes': 1382 + (1382 - 50)}
    assert primeiro['clientes'].atualizados == 50  # a pessoa do fornecedor vira cliente

    # mesmos IDs do alvo (fornecedores e depois os clientes novos, por CODIGO, a partir de maior+1)
    for tabela in TABELAS_PESSOA:
        assert set(banco[tabela]) == set(alvo[tabela]), tabela

    # campo a campo, por ID, menos o que não pode ser igual
    hoje_cli = {ids['clientes'][(c,)] for c, r in clientes.items() if r['CADASTRO'] is None}
    diferencas = []
    for tabela, linhas in alvo.items():
        for pid, esperado in linhas.items():
            obtido = banco[tabela][pid]
            fora = set(SEMPRE_DIFERENTES[tabela])
            if tabela == 'TB_PESSOA' and (pid in ids['fornecedores'].values() or pid in hoje_cli):
                fora.add('PES_DT_CADASTRO')
            if tabela == 'TB_CLIENTE' and pid in hoje_cli:
                fora.add('CLI_DT_CADASTRO')
            diferencas += [(tabela, pid, c, obtido[c], v) for c, v in esperado.items()
                           if c not in fora and obtido[c] != v]
    assert diferencas == []

    # por identidade, independente do ID: código interno e observação do cliente
    alvo_cli = {int(l['CLI_OBSERVACAO'].split('\n')[0].rsplit(' ', 1)[1]): l['CLI_OBSERVACAO']
                for pid, l in alvo['TB_CLIENTE'].items() if pid != 1}
    assert {c: banco['TB_CLIENTE'][i]['CLI_OBSERVACAO'] for (c,), i in ids['clientes'].items()} == alvo_cli
    alvo_forn = {l['PES_CODIGO_INTERNO']: i for i, l in alvo['TB_PESSOA'].items() if l['PES_FORNECEDOR'] == 'S'}
    assert {str(c): banco['TB_PESSOA'][i]['PES_CODIGO_INTERNO'] for (c,), i in ids['fornecedores'].items()} == \
        {c: c for c in alvo_forn}
    unidos = set(ids['clientes_unidos'])
    assert all(banco['TB_PESSOA'][i]['PES_CODIGO_INTERNO'] == str(c)
               for (c,), i in ids['clientes'].items() if (c,) not in unidos)


def test_pessoas_segunda_vez_nao_grava(carga_pessoas):
    ciclos, _, _ = carga_pessoas
    for ciclo in ciclos[1:]:
        assert {n: (r.erro, r.inseridos, r.atualizados, r.excluidos) for n, r in ciclo.items()} == \
            dict.fromkeys(PESSOAS, (None, 0, 0, 0))
    assert ciclos[2]['clientes'].lidos == 1382  # o ciclo completo relê e compara, sem gravar


def test_cliente_cadastrado_a_mao_nao_duplica(banco_proprio, tmp_path):
    """Pessoas cadastradas à mão no UpSystem com o CPF de um cliente e o CNPJ de um fornecedor: o motor
    liga o cliente e o fornecedor a elas, só preenche o vazio e não cria outra pessoa."""
    origem = OrigemDbf(PASTA_DBF)
    forn = {r['CODIGO']: r for r in origem.ler('FORNECED', campos=['CODIGO', 'CNPJ', 'ENDERECO'])}
    cli = {r['CODIGO']: r for r in origem.ler('CLIENTES', campos=['CODIGO', 'CPF', 'CNPJ', 'COD_FORN', 'ENDERECO',
                                                                  'TELEFONE'])}
    docs_forn = {''.join(ch for ch in r['CNPJ'] if ch.isdigit()) for r in forn.values()}

    def digitos(s):
        return ''.join(ch for ch in s if ch.isdigit())
    # cliente com CPF válido, sem fornecedor, com telefone e endereço no Autosys
    cod_cli, k = next((c, r) for c, r in sorted(cli.items())
                      if len(digitos(r['CPF'])) == 11 and len(set(digitos(r['CPF']))) > 1 and not r['CNPJ'].strip()
                      and not r['COD_FORN'] and digitos(r['CPF']) not in docs_forn and r['TELEFONE'] and r['ENDERECO']
                      and sum(digitos(x['CPF']) == digitos(r['CPF']) for x in cli.values()) == 1)
    cpf = digitos(k['CPF'])
    cod_forn, f = next((c, r) for c, r in sorted(forn.items())
                       if len(digitos(r['CNPJ'])) == 14 and r['ENDERECO']
                       and sum(digitos(x['CNPJ']) == digitos(r['CNPJ']) for x in forn.values()) == 1
                       and all(x['COD_FORN'] != c for x in cli.values())
                       and all(digitos(x['CPF']) != digitos(r['CNPJ']) and digitos(x['CNPJ']) != digitos(r['CNPJ'])
                               for x in cli.values()))
    cnpj = digitos(f['CNPJ'])

    upsystem = UpSystem(**banco_proprio)
    sessao = upsystem.abrir()
    try:
        base = sessao.maior('TB_PESSOA', 'PES_ID')
        a_mao = {base + 1: {'PES_TIPO_PESSOA': 'F', 'PES_RSOCIAL_NOME': 'CLIENTE DIGITADO', 'PES_CNPJ_CPF': cpf,
                            'PES_TELEFONE': '(00) 0000-0000', 'PES_STATUS': 'A'},
                 base + 2: {'PES_TIPO_PESSOA': 'J', 'PES_RSOCIAL_NOME': 'FORNECEDOR DIGITADO', 'PES_CNPJ_CPF': cnpj,
                            'PES_STATUS': 'A'}}
        for pid, linha in a_mao.items():
            sessao.inserir('TB_PESSOA', {'PES_ID': pid, **linha})
        sessao.commit()
    finally:
        sessao.fechar()

    estado = Estado(tmp_path / 'estado.sqlite')
    try:
        preset = _preset(('fornecedores', 'clientes'))
        res = {r.entidade: r for r in executar_ciclo(preset, origem, upsystem.abrir, estado)}
        # ciclo completo: relê tudo e compara com o banco; o que o usuário digitou continua lá
        completo = {r.entidade: r for r in executar_ciclo(preset, origem, upsystem.abrir, estado, completa=True)}
        ids = {t: estado.ids(t) for t in ('fornecedores', 'clientes')}
    finally:
        estado.close()
    assert {n: r.erro for n, r in res.items()} == {'fornecedores': None, 'clientes': None}
    assert f'cliente {cod_cli}: ligado à pessoa {base + 1} já cadastrada no UpSystem (por documento)' in         res['clientes'].avisos
    assert f'fornecedor {cod_forn}: ligado à pessoa {base + 2} já cadastrada no UpSystem (por documento)' in         res['fornecedores'].avisos
    assert {n: (r.erro, r.inseridos, r.atualizados) for n, r in completo.items()} ==         {'fornecedores': (None, 0, 0), 'clientes': (None, 0, 0)}
    assert ids['clientes'][(cod_cli,)] == base + 1 and ids['fornecedores'][(cod_forn,)] == base + 2

    sessao = upsystem.abrir()
    try:
        pessoas = sessao.ler('TB_PESSOA', ['PES_ID'])
        clientes = sessao.ler('TB_CLIENTE', ['CLI_EMPRESA', 'CLI_PESSOA'])
        fornecedores = sessao.ler('TB_FORNECEDOR', ['FOR_EMPRESA', 'FOR_PESSOA'])
    finally:
        sessao.fechar()
    assert [i for (i,), l in pessoas.items() if l['PES_CNPJ_CPF'] == cpf] == [base + 1]
    assert [i for (i,), l in pessoas.items() if l['PES_CNPJ_CPF'] == cnpj] == [base + 2]
    p = pessoas[(base + 1,)]
    assert p['PES_CLIENTE'] == 'S' and (1, base + 1) in clientes
    # o que o usuário preencheu fica; o vazio é preenchido com o Autosys
    assert (p['PES_RSOCIAL_NOME'], p['PES_TELEFONE']) == ('CLIENTE DIGITADO', '(00) 0000-0000')
    assert p['PES_ENDERECO'] == k['ENDERECO'] and p['PES_CODIGO_INTERNO'] is None
    p = pessoas[(base + 2,)]
    assert p['PES_FORNECEDOR'] == 'S' and (1, base + 2) in fornecedores
    assert p['PES_RSOCIAL_NOME'] == 'FORNECEDOR DIGITADO' and p['PES_ENDERECO'] == f['ENDERECO']
    # 3 do banco limpo + 2 à mão + fornecedores e clientes novos (menos os ligados às pessoas à mão)
    assert len(pessoas) == 3 + 2 + (405 - 1) + (1382 - 50 - 1)


# ---------------------------------------------------------------- produtos, tributação e suplentes
TODAS = PESSOAS + ('produtos',)
LISTAS = ('codigos_barras', 'localizacao', 'similares', 'codigos_fornecedor')
ESTOQUE_30_11 = PASTA_DBF.parent / 'ESTOQUE.DBF'  # 30/11 10:40, só leitura (copiado, nunca alterado)
TABELAS_PRODUTO = {'TB_PRODUTO': ['PRD_EMPRESA', 'PRD_ID'], 'TB_PRODUTO_TRIBUTO': ['PRDT_EMPRESA', 'PRDT_PRODUTO']}
# não podem ser iguais ao alvo: a data de cadastro é "hoje" (HOJE do migrador) e PRD_ULTIMA_ALTERACAO é o
# instante da gravação (padrão current_timestamp do UpSystem)
PRODUTO_SEMPRE_DIFERENTES = {'TB_PRODUTO': {'PRD_DT_CADASTRO', 'PRD_ULTIMA_ALTERACAO'}, 'TB_PRODUTO_TRIBUTO': set()}


def _produtos(sessao) -> dict[str, dict]:
    saida = {t: {k[-1]: l for k, l in sessao.ler(t, chave).items()} for t, chave in TABELAS_PRODUTO.items()}
    saida['grupos'] = {k[-1]: l['PGRU_DESCRICAO'] for k, l in
                       sessao.ler('TB_PROD_GRUPO', ['PGRU_EMPRESA', 'PGRU_ID'], ['PGRU_DESCRICAO']).items()}
    saida['marcas'] = {k[-1]: l['PMAR_DESCRICAO'] for k, l in
                       sessao.ler('TB_PROD_MARCA', ['PMAR_EMPRESA', 'PMAR_ID'], ['PMAR_DESCRICAO']).items()}
    saida['estoque'] = sessao.ler('TB_PRODUTO_ESTOQUE', ['PRDE_EMPRESA', 'PRDE_LOCAL', 'PRDE_VARIACAO', 'PRDE_PRODUTO'])
    saida['listas'] = _listas(sessao)
    return saida


def _listas(sessao) -> dict[str, dict]:
    """As listas do produto, comparáveis entre bancos: endereço pela descrição, fornecedor pelo código do Autosys,
    similar como par sem ordem; com os IDs substitutos (PEND_ID, PRDS_ID) à parte."""
    ends = {k[0]: l['END_DESCRICAO'] for k, l in sessao.ler('TB_ENDERECO_ESTOQUE', ['END_ID'], ['END_DESCRICAO']).items()}
    forn = {k[0]: l['PES_CODIGO_INTERNO'] for k, l in sessao.ler('TB_PESSOA', ['PES_ID'], ['PES_CODIGO_INTERNO'],
                                                                {'PES_FORNECEDOR': 'S'}).items()}
    barras = sessao.ler('TB_PROD_CODIGO_BARRAS', ['PRDC_PRODUTO', 'PRDC_COD_BARRAS'], ['PRDC_SEQUENCIA', 'PRDC_PRINCIPAL'])
    pend = sessao.ler('TB_PRODUTO_ENDERECO', ['PEND_ID'], ['PEND_PRODUTO', 'PEND_ENDERECO'])
    prds = sessao.ler('TB_PRODUTO_SIMILAR', ['PRDS_ID'], ['PRDS_PRODUTO', 'PRDS_SIMILAR'])
    pxi = sessao.ler('TB_PROD_XML_IMPORTADO', ['PXI_EMITENTE', 'PXI_COD_PROD_EMIT', 'PXI_UN_EMIT', 'PXI_PRODUTO'],
                     ['PXI_UN', 'PXI_EMPRESA'])
    return {
        'barras': {(k[0], k[1], l['PRDC_PRINCIPAL']): l['PRDC_SEQUENCIA'] for k, l in barras.items()},
        'enderecos': Counter((l['PEND_PRODUTO'], ends.get(l['PEND_ENDERECO'])) for l in pend.values()),
        'pend_id': {k[0]: (l['PEND_PRODUTO'], ends.get(l['PEND_ENDERECO'])) for k, l in pend.items()},
        'similares': Counter(frozenset((l['PRDS_PRODUTO'], l['PRDS_SIMILAR'])) for l in prds.values()),
        'prds_id': {k[0]: (l['PRDS_PRODUTO'], l['PRDS_SIMILAR']) for k, l in prds.items()},
        'sentidos': {(l['PRDS_PRODUTO'], l['PRDS_SIMILAR']) for l in prds.values()},
        'xml': {(forn.get(k[0]), k[1], k[2], k[3], l['PXI_UN'], l['PXI_EMPRESA']) for k, l in pxi.items()},
    }


def _ler_produtos_alvo() -> dict[str, dict]:
    sessao = UpSystem('localhost', 3050, ALVO, os.environ['SINC_FB_USUARIO'], os.environ['SINC_FB_SENHA']).abrir(
        somente_leitura=True)
    try:
        return _produtos(sessao)
    finally:
        sessao.fechar()


@pytest.fixture(scope='module')
def carga_produtos(banco_produtos, tmp_path_factory):
    """Todas as entidades no banco limpo: o primeiro ciclo (cronometrado), um normal e um completo."""
    preset = _preset(TODAS + LISTAS)
    estado = Estado(tmp_path_factory.mktemp('produtos') / 'estado.sqlite')
    upsystem = UpSystem(**banco_produtos)
    origem = OrigemDbf(PASTA_DBF)
    try:
        inicio = time.perf_counter()
        ciclos = [executar_ciclo(preset, origem, upsystem.abrir, estado)]
        duracao = time.perf_counter() - inicio
        ciclos += [executar_ciclo(preset, origem, upsystem.abrir, estado),
                   executar_ciclo(preset, origem, upsystem.abrir, estado, completa=True)]
        sessao = upsystem.abrir()
        try:
            banco = _produtos(sessao)
        finally:
            sessao.fechar()
        print(f'\nprimeiro ciclo (banco limpo, todas as entidades): {duracao:.1f} s')
        yield [{r.entidade: r for r in c} for c in ciclos], banco, estado.ids('produtos'), duracao
    finally:
        estado.close()


def test_produtos_iguais_ao_migrador(carga_produtos):
    ciclos, banco, ids, _ = carga_produtos
    primeiro = ciclos[0]
    assert {n: r.erro for n, r in primeiro.items()} == dict.fromkeys(TODAS + LISTAS)
    alvo = _ler_produtos_alvo()

    suplentes = {k: i for k, i in ids.items() if k[0] == 'S'}
    assert len(ids) == 18234 and len(suplentes) == 1764
    assert len(banco['TB_PRODUTO']) == len(banco['TB_PRODUTO_TRIBUTO']) == len(banco['estoque']) == 18234
    assert all(ids[(i,)] == i for i in (k[0] for k in ids if k[0] != 'S'))  # PRD_ID = código do Autosys
    assert sum(banco['TB_PRODUTO'][i]['PRD_CODIGO'] == str(i) for i in suplentes.values()) == 42
    assert sum(l['PRD_PRECO_VENDA'] or 0 for l in banco['TB_PRODUTO'].values()) == Decimal('7390059.721')
    assert sum(l['PRD_PRECO_CUSTO'] or 0 for l in banco['TB_PRODUTO'].values()) == Decimal('4479687.5447')
    # a marca que só existe como texto no ESTOQUE.DBF (produto 5522) é criada pelo produto, como no migrador
    assert banco['marcas'][782] == alvo['marcas'][782] == 'CIAMEDE'
    assert "produto 5522: marca 'CIAMEDE' não existia em MARCAS.DBF; criada com id 782" in primeiro['produtos'].avisos
    # estoque só na inclusão, com saldo 0 (o saldo inicial é outra tarefa)
    assert {(l['PRDE_ESTOQUE'], l['PRDE_ESTOQUE_NF']) for l in banco['estoque'].values()} == {(0, 0)}

    for tabela in TABELAS_PRODUTO:
        assert set(banco[tabela]) == set(alvo[tabela]), tabela
    diferencas = []
    for tabela in TABELAS_PRODUTO:
        for pid, esperado in alvo[tabela].items():
            obtido = banco[tabela][pid]
            for c, v in esperado.items():
                if c in PRODUTO_SEMPRE_DIFERENTES[tabela]:
                    continue
                w = obtido[c]
                if c == 'PRD_GRUPO':  # IDs de grupo 2 abaixo do alvo (código '001' repetido): pela descrição
                    v, w = alvo['grupos'].get(v), banco['grupos'].get(w)
                if w != v:
                    diferencas.append((tabela, pid, c, w, v))
    assert diferencas == []


def test_produtos_segunda_vez_nao_grava(carga_produtos):
    ciclos, _, _, _ = carga_produtos
    for ciclo in ciclos[1:]:
        assert {n: (r.erro, r.inseridos, r.atualizados, r.excluidos) for n, r in ciclo.items() if n in TODAS} == \
            dict.fromkeys(TODAS, (None, 0, 0, 0))
    assert ciclos[2]['produtos'].lidos == 16470  # o ciclo completo relê e compara, sem gravar


def test_listas_iguais_ao_migrador(carga_produtos):
    """Códigos de barras, localização, similares e códigos por fornecedor iguais aos do MIRANTE_ALVO, por
    identidade (os IDs de produto são os mesmos; endereço pela descrição, fornecedor pelo código do Autosys)."""
    ciclos, banco, _, _ = carga_produtos
    primeiro = ciclos[0]
    assert {n: primeiro[n].erro for n in LISTAS} == dict.fromkeys(LISTAS)
    obtido, esperado = banco['listas'], _ler_produtos_alvo()['listas']
    quantos = {n: (sum(obtido[n].values()) if isinstance(obtido[n], Counter) else len(obtido[n]),
                   sum(esperado[n].values()) if isinstance(esperado[n], Counter) else len(esperado[n]))
               for n in ('barras', 'enderecos', 'similares', 'xml')}
    print(f'\nlistas (motor, alvo): {quantos}')
    assert obtido['barras'] == esperado['barras']  # (produto, código, principal) -> sequência
    assert obtido['enderecos'] == esperado['enderecos']
    assert obtido['similares'] == esperado['similares']
    assert obtido['xml'] == esperado['xml']
    # estrela: nenhuma linha nos dois sentidos
    assert not {(b, a) for a, b in obtido['sentidos']} & obtido['sentidos']
    # nenhum código de barras igual ao código interno de outro produto
    codigos = {}
    for pid, l in banco['TB_PRODUTO'].items():
        codigos.setdefault(l['PRD_CODIGO'].rstrip(), set()).add(pid)
    assert [(p, v) for p, v, _ in obtido['barras'] if codigos.get(v.rstrip(), set()) - {p}] == []
    # IDs substitutos: iguais aos do migrador quando a numeração coincide (só informativo)
    print(f"PEND_ID iguais: {obtido['pend_id'] == esperado['pend_id']}; "
          f"PRDS_ID iguais: {obtido['prds_id'] == esperado['prds_id']}")
    avisos = primeiro['codigos_fornecedor'].avisos
    print(f'avisos de codigos_fornecedor: {len(avisos)}')


def test_listas_segunda_vez_nao_grava(carga_produtos):
    ciclos, _, _, _ = carga_produtos
    for ciclo in ciclos[1:]:
        assert {n: (ciclo[n].erro, ciclo[n].inseridos, ciclo[n].atualizados, ciclo[n].excluidos) for n in LISTAS} == \
            dict.fromkeys(LISTAS, (None, 0, 0, 0))
    assert ciclos[1]['codigos_barras'].lidos == 0  # assinatura igual: nem abre o DBF
    assert ciclos[2]['codigos_barras'].lidos == 16470  # o completo relê e compara, sem gravar


def test_codigo_de_barras_do_usuario_fica(banco_proprio, tmp_path):
    """Código de barras incluído à mão que não é código interno de outro produto continua depois de um ciclo
    completo; o que é igual ao código interno de outro produto vai para a referência (regra do banco inteiro)."""
    preset = _preset(APOIO + ('fornecedores', 'produtos', 'codigos_barras'))
    estado = Estado(tmp_path / 'estado.sqlite')
    upsystem = UpSystem(**banco_proprio)
    origem = OrigemDbf(PASTA_DBF)

    def ler():
        sessao = upsystem.abrir()
        try:
            barras = set(sessao.ler('TB_PROD_CODIGO_BARRAS', ['PRDC_PRODUTO', 'PRDC_COD_BARRAS'], []))
            ref = sessao.ler('TB_PRODUTO', ['PRD_EMPRESA', 'PRD_ID'], ['PRD_REFERENCIA'], {'PRD_ID': 2})
            return {(p, v.rstrip()) for p, v in barras}, next(iter(ref.values()))['PRD_REFERENCIA']
        finally:
            sessao.fechar()
    try:
        assert all(r.erro is None for r in executar_ciclo(preset, origem, upsystem.abrir, estado))
        antes, ref_antes = ler()
        assert (2, 'DIGITADO 123') not in antes and (2, '3') not in antes
        sessao = upsystem.abrir()
        try:
            for codigo in ('DIGITADO 123', '3'):  # '3' é o código interno do produto 3
                sessao.inserir('TB_PROD_CODIGO_BARRAS', {'PRDC_PRODUTO': 2, 'PRDC_COD_BARRAS': codigo,
                                                         'PRDC_SEQUENCIA': 99, 'PRDC_PRINCIPAL': 'N'})
            sessao.commit()
        finally:
            sessao.fechar()
        completo = {r.entidade: r for r in executar_ciclo(preset, origem, upsystem.abrir, estado, completa=True)}
        depois, ref_depois = ler()
    finally:
        estado.close()
    r = completo['codigos_barras']
    assert (r.erro, r.inseridos, r.atualizados, r.excluidos) == (None, 0, 1, 1)
    assert r.avisos == ['1 código de barras igual ao código interno de outro produto foi para a referência']
    assert depois == antes | {(2, 'DIGITADO 123')}
    assert ref_depois == ' / '.join(x for x in (ref_antes, '3') if x)


def _venda(pasta: Path) -> dict[int, Decimal]:
    return {r['CODIGO']: r['PCO_VENDA'] for r in OrigemDbf(pasta).ler('ESTOQUE', campos=['CODIGO', 'PCO_VENDA'])}


@pytest.mark.parametrize('regra_preco', ['origem_prevalece', 'so_inclusao'])
def test_preco_alterado_grava_so_o_preco(regra_preco, banco_proprio, tmp_path):
    """ESTOQUE.DBF de 30/11 e depois o de 03/12. Entre os dois, o produto 15018 mudou de preço (35 → 40), de
    COD_MARCA (125 → 181) e de campos que o produto não lê (DATA_REAJ, DTESTOQUE, hashes). A marca vem do texto
    MARCA ('REI', igual nos dois), que prevalece sobre COD_MARCA, então PRD_MARCA não muda. Com a regra padrão
    o segundo ciclo grava só PRD_PRECO_VENDA no 15018, e o preço só nos produtos cujo PCO_VENDA mudou; com o
    perfil marcando PRD_PRECO_VENDA como so_inclusao, o preço antigo fica e o 15018 não é gravado."""
    pasta = tmp_path / 'dbf'
    shutil.copytree(PASTA_DBF, pasta)  # cópias: as pastas de origem nunca são tocadas
    shutil.copyfile(ESTOQUE_30_11, pasta / 'ESTOQUE.DBF')
    antes, depois = _venda(pasta), _venda(PASTA_DBF)
    assert (antes[15018], depois[15018]) == (Decimal('35.000'), Decimal('40.000'))
    mudaram = {c for c in antes if c in depois and antes[c] != depois[c]}

    ajustes = {'entidades': {'produtos': {'campos': {'TB_PRODUTO.PRD_PRECO_VENDA': {'regra': regra_preco}}}}}
    preset = carregar_preset(PRESET, ajustes)
    preset = replace(preset, entidades={n: preset.entidades[n] for n in APOIO + ('fornecedores', 'produtos')})
    estado = Estado(tmp_path / 'estado.sqlite')
    upsystem = UpSystem(**banco_proprio)
    origem = OrigemDbf(pasta)
    try:
        primeiro = executar_ciclo(preset, origem, upsystem.abrir, estado)
        assert all(r.erro is None for r in primeiro)
        vistos = len(estado.historico(limite=10 ** 7))
        ids_antes = estado.ids('produtos')
        shutil.copyfile(PASTA_DBF / 'ESTOQUE.DBF', pasta / 'ESTOQUE.DBF')
        segundo = {r.entidade: r for r in executar_ciclo(preset, origem, upsystem.abrir, estado)}
        historico = estado.historico(limite=10 ** 7)[:-vistos or None]
        ids = estado.ids('produtos')
    finally:
        estado.close()
    assert {n: r.erro for n, r in segundo.items()} == dict.fromkeys(segundo)
    sessao = upsystem.abrir()
    try:
        produto = sessao.ler('TB_PRODUTO', ['PRD_EMPRESA', 'PRD_ID'], ['PRD_PRECO_VENDA'], {'PRD_ID': ids[(15018,)]})
    finally:
        sessao.fechar()

    atualizados: dict[tuple, set] = {}  # identidade do primeiro ciclo -> (tabela, campo) gravados no segundo
    for h in historico:
        if h['chave'] in ids_antes:
            atualizados.setdefault(h['chave'], set()).add((h['tabela'], h['campo']))
    preco_gravado = {k for k, cs in atualizados.items() if ('TB_PRODUTO', 'PRD_PRECO_VENDA') in cs and k[0] != 'S'}
    campos_15018 = atualizados.get((15018,), set())
    # suplente com cadastro próprio é réplica de quem o cita: o preço só muda junto com o dele
    regras = preset.regras
    registros = list(OrigemDbf(PASTA_DBF).ler('ESTOQUE', campos=regras.campos_lidos(preset.entidades['produtos'])))
    suplente_de = {n['IDENT']: n['SUPLENTE_DE'] for n in regras.suplentes_e_similares(registros, preset.parametros)[0]}
    precos_suplentes = {k for k, cs in atualizados.items() if k[0] == 'S' and ('TB_PRODUTO', 'PRD_PRECO_VENDA') in cs}
    assert {suplente_de[k] for k in precos_suplentes} <= mudaram
    print(f'\n{regra_preco}: campos gravados no segundo ciclo em produtos que já existiam:',
          dict(Counter(c for cs in atualizados.values() for c in cs).most_common()),
          f'({len(preco_gravado)} produtos e {len(precos_suplentes)} suplentes com preço gravado)')
    venda_15018 = next(iter(produto.values()))['PRD_PRECO_VENDA']
    if regra_preco == 'origem_prevalece':
        assert preco_gravado == {(c,) for c in mudaram}
        assert campos_15018 == {('TB_PRODUTO', 'PRD_PRECO_VENDA')}
        assert venda_15018 == Decimal('40')
    else:
        assert preco_gravado == set()
        assert campos_15018 == set()
        assert venda_15018 == Decimal('35')


def _acrescentar_produtos(origem: Path, destino: Path, codigos: list[int], dt_upgrade: str) -> None:
    """Cópia do ESTOQUE.DBF com produtos novos no fim: réplicas binárias do primeiro registro com outro CODIGO,
    DT_UPGRADE novo e sem códigos de barras, referência nem suplentes. A origem só é lida."""
    dados = bytearray(origem.read_bytes())
    leitor = OrigemDbf(origem.parent)
    with open(origem, 'rb') as f:
        cab = leitor._cabecalho(f)
    campos = {c.nome: c for c in cab.campos}
    modelo = bytes(dados[cab.tam_cabecalho:cab.tam_cabecalho + cab.tam_registro])
    fim = cab.tam_cabecalho + cab.registros * cab.tam_registro
    novos = bytearray()
    for codigo in codigos:
        reg = bytearray(modelo)
        valores = {'CODIGO': str(codigo).rjust(campos['CODIGO'].tamanho), 'DT_UPGRADE': dt_upgrade,
                   **{n: '' for n in ('CODBARRA', 'REFERENCIA', 'NUM_FABRIC', 'NORIGINAL', 'CONTROLE1', 'CONTROLE2',
                                      'CONTROLE3', 'CONTROLE4', 'CONTROLE5')}}
        for nome, texto in valores.items():
            c = campos[nome]
            reg[c.deslocamento:c.deslocamento + c.tamanho] = texto.encode('ascii').ljust(c.tamanho)
        novos += reg
    dados[4:8] = (cab.registros + len(codigos)).to_bytes(4, 'little')
    destino.write_bytes(bytes(dados[:fim]) + bytes(novos) + b'\x1a')


def test_codigo_de_suplente_tomado_por_produto_novo_do_autosys(banco_proprio, tmp_path):
    """O Autosys cadastra os produtos 16471 a 16502 e o de número igual ao código de um suplente: o produto do
    Autosys fica com PRD_CODIGO = CODIGO, e o suplente que usava esse código (o ID 16502 como código, ou o
    próprio código numérico) é recodificado para 'S' + ID, com aviso. Nenhum PRD_CODIGO repetido."""
    pasta = tmp_path / 'dbf'
    shutil.copytree(PASTA_DBF, pasta)
    preset = _preset(APOIO + ('fornecedores', 'produtos'))
    estado = Estado(tmp_path / 'estado.sqlite')
    upsystem = UpSystem(**banco_proprio)
    origem = OrigemDbf(pasta)

    def codigos():
        sessao = upsystem.abrir()
        try:
            return {k[-1]: l['PRD_CODIGO'] for k, l in
                    sessao.ler('TB_PRODUTO', ['PRD_EMPRESA', 'PRD_ID'], ['PRD_CODIGO']).items()}
        finally:
            sessao.fechar()
    try:
        assert all(r.erro is None for r in executar_ciclo(preset, origem, upsystem.abrir, estado))
        ids = estado.ids('produtos')
        antes = codigos()
        maior = max(k[0] for k in ids if k[0] != 'S')
        assert maior == 16470
        id_codigo = {k: i for k, i in ids.items() if k[0] == 'S' and antes[i] == str(i)}  # ID como código
        assert ids[('S', next(k[1] for k, i in id_codigo.items() if i == 16502))] == 16502
        numerico = min((k for k, i in ids.items() if k[0] == 'S' and antes[i] == k[1] and k[1].isdigit()
                        and int(k[1]) > 16502), key=lambda k: int(k[1]))
        novos = list(range(16471, 16503)) + [int(numerico[1])]
        _acrescentar_produtos(PASTA_DBF / 'ESTOQUE.DBF', pasta / 'ESTOQUE.DBF', novos, '20261231000000')
        segundo = {r.entidade: r for r in executar_ciclo(preset, origem, upsystem.abrir, estado)}
        terceiro = {r.entidade: r for r in executar_ciclo(preset, origem, upsystem.abrir, estado, completa=True)}
        ids = estado.ids('produtos')
    finally:
        estado.close()
    assert {n: r.erro for n, r in segundo.items()} == dict.fromkeys(segundo)
    depois = codigos()
    assert [c for c, n in Counter(depois.values()).items() if n > 1] == []
    assert all(depois[ids[(c,)]] == str(c) for c in novos)
    avisos = segundo['produtos'].avisos
    # suplentes que usavam o ID como código e cujo ID virou CODIGO de um produto novo
    tomados = {k: i for k, i in id_codigo.items() if i in novos}
    assert 16502 in tomados.values()
    for (_, v), i in tomados.items():
        assert depois[i] == f'S{i}'
        assert (f'suplente {v} (produto {i}) recodificado para S{i}: o código {i} passou a ser do produto {i} '
                'do Autosys') in avisos
    i = ids[numerico]
    assert depois[i] == f'S{i}'
    assert (f'suplente {numerico[1]} (produto {i}) recodificado para S{i}: o código {numerico[1]} passou a ser do '
            f'produto {numerico[1]} do Autosys') in avisos
    assert sum('recodificado' in a for a in avisos) == len(tomados) + 1
    # o resto não muda; o ciclo completo seguinte não grava nada
    assert {i: c for i, c in depois.items() if i in antes and c != antes[i]} == \
        {i: f'S{i}' for i in [*tomados.values(), ids[numerico]]}
    assert {n: (r.erro, r.inseridos, r.atualizados) for n, r in terceiro.items()} == \
        dict.fromkeys(terceiro, (None, 0, 0))
