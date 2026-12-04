"""Aceitação (spec §8), tudo pela linha de comando (`main([...])`), em cópias gbak `SINC_TESTE_*`.

1. Banco limpo + DBFs de 03/12 → igual ao MIRANTE_ALVO (migrador) nas tabelas de cadastro.
2. Banco em uso (DADOS - Copia) com --adotar → mesmo efeito do atualizacao_2026-12-03.sql (estoque fora).
3. Segundo ciclo sem mudança → nada gravado.
4. Preço alterado numa cópia do ESTOQUE.DBF → só aquele produto e campo.
5. Campo so_inclusao alterado no UpSystem → continua com o valor do UpSystem.

O MIRANTE_ALVO, o DADOS - Copia, a pasta de DBFs e o .sql só são lidos.
"""
import contextlib
import io
import os
import re
import shutil
import subprocess
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

import sincronizador.__main__ as cli
from sincronizador.motor.agendador import carregar_perfil, pasta_perfil, salvar_perfil
from sincronizador.motor.destino.upsystem import UpSystem
from sincronizador.motor.estado import Estado
from sincronizador.motor.mapeamento import carregar_preset
from sincronizador.motor.origem.dbf import OrigemDbf
from sincronizador.motor.valores import vazio
from tests import comparacao
from tests.util_dbf import alterar_registro

MIRANTE = Path(r'C:\Users\User\Desktop\99-MIGRACAO\99.01-EM ANDAMENTO\MIRANTE')
PASTA_DBF = MIRANTE / 'DBF_2026-12-03'
ALVO = r'C:\UpSystem\Dados\MIRANTE_ALVO_2026-12-03.FDB'
SQL = MIRANTE / 'atualizacao_2026-12-03.sql'
PRESET = Path(__file__).resolve().parents[1] / 'presets' / 'autosys_autopecas'
ISQL = 'C:/Program Files/Firebird/Firebird_5_0/isql.exe'
DIA_GERADO = date(2026, 12, 3)  # dia em que o migrador gerou o alvo e o .sql (as datas "de hoje" deles)
PRODUTO_PRECO = 100  # produto do Autosys sem suplentes (CONTROLE1..5 vazios)
TOTAL_SEM_GRAVAR = '0 incluídos · 0 atualizados · 0 excluídos'

pytestmark = [pytest.mark.integracao,
              pytest.mark.skipif(not PASTA_DBF.is_dir(), reason=f'pasta de DBFs ausente: {PASTA_DBF}')]


def rodar(*args) -> tuple[int, str]:
    saida = io.StringIO()
    with contextlib.redirect_stdout(saida):
        codigo = cli.main(list(args))
    return codigo, saida.getvalue()


def criar_perfil(nome: str, banco: dict, origem: Path = PASTA_DBF) -> None:
    codigo, saida = rodar('perfil', 'criar', nome, '--origem', str(origem), '--banco', banco['banco'],
                          '--preset', 'autosys_autopecas', '--usuario', banco['usuario'])
    assert codigo == 0, saida


def _abrir(banco: str, somente_leitura: bool = True):
    """Sessão de leitura (transação READ ONLY: o MIRANTE_ALVO nunca é gravado); `somente_leitura=False` só nas cópias."""
    return UpSystem('localhost', 3050, banco, os.environ['SINC_FB_USUARIO'], os.environ['SINC_FB_SENHA']).abrir(
        somente_leitura=somente_leitura)


def ler_banco(banco: str, tabelas=comparacao.TABELAS) -> dict:
    sessao = _abrir(banco)
    try:
        return comparacao.ler(sessao, tabelas)
    finally:
        sessao.fechar()


@pytest.fixture(scope='module')
def ambiente(tmp_path_factory):
    """Perfis numa pasta temporária (SINC_PERFIS) e a senha do getpass vinda do ambiente."""
    mp = pytest.MonkeyPatch()
    mp.setenv('SINC_PERFIS', str(tmp_path_factory.mktemp('perfis')))
    mp.setattr(cli.getpass, 'getpass', lambda prompt='': os.environ['SINC_FB_SENHA'])
    yield
    mp.undo()


@pytest.fixture(scope='module')
def migrado(ambiente, banco_limpo):
    """O primeiro ciclo pela linha de comando num banco limpo com os DBFs de 03/12."""
    criar_perfil('aceite', banco_limpo)
    inicio = time.perf_counter()
    codigo, saida = rodar('ciclo', 'aceite')
    print(f'\nprimeiro ciclo (CLI, banco limpo): {time.perf_counter() - inicio:.1f} s\n{saida}')
    return {'banco': banco_limpo['banco'], 'codigo': codigo, 'saida': saida}


def _total(saida: str) -> str:
    return next(l for l in saida.splitlines() if l.startswith('total: '))


def _historico(nome: str) -> list[dict]:
    estado = Estado(pasta_perfil(nome) / 'estado.sqlite')
    try:
        return estado.historico(limite=10 ** 7)
    finally:
        estado.close()


# ---------------------------------------------------------------- 1. banco limpo = migrador
def test_migracao_inicial_igual_ao_migrador(migrado):
    assert migrado['codigo'] == 0, migrado['saida']
    assert 'erro:' not in migrado['saida']
    obtido = comparacao.normalizar(ler_banco(migrado['banco']))
    # GRUPOS.DBF repete o código '001': o migrador cria três grupos (2 GERAL e 3 BALANCA órfãos, 4 o último) e o
    # motor um só; os IDs de grupo do motor são os do alvo menos 2 (ledger), e os dois órfãos ficam fora
    esperado = comparacao.normalizar(ler_banco(ALVO), grupo=lambda i: None if i in (2, 3) else (i - 2 if i > 3 else i))
    # saldo: o preset grava a linha de estoque só na inclusão, com saldo 0 (o saldo inicial é outra tarefa, como em
    # test_produtos_iguais_ao_migrador); o migrador carregou o saldo do Autosys. O resto da linha é comparado.
    saldos = ('PRDE_ESTOQUE', 'PRDE_ESTOQUE_NF')
    assert {tuple(l[c] for c in saldos) for l in obtido['TB_PRODUTO_ESTOQUE'].values()} == {(0, 0)}
    for lado in (obtido, esperado):
        for linha in lado['TB_PRODUTO_ESTOQUE'].values():
            for c in saldos:
                del linha[c]
    difs = comparacao.diferencas(obtido, esperado, DIA_GERADO)
    print('\ndiferenças por tabela e coluna:', dict(comparacao.resumo(difs)))
    assert difs == [], difs[:30]
    assert len(obtido['TB_PRODUTO']) == 18234


# ---------------------------------------------------------------- 3. segundo ciclo não grava
def test_segundo_ciclo_nao_grava(migrado):
    vistos = len(_historico('aceite'))
    codigo, saida = rodar('ciclo', 'aceite')
    print('\n' + saida)
    assert codigo == 0, saida
    assert TOTAL_SEM_GRAVAR in _total(saida)
    assert len(_historico('aceite')) == vistos


# ---------------------------------------------------------------- 4. preço no ciclo seguinte
def test_preco_no_ciclo_seguinte(migrado, tmp_path):
    pasta = tmp_path / 'dbf'
    shutil.copytree(PASTA_DBF, pasta)  # copy2: mesma data de modificação, só o ESTOQUE.DBF muda de assinatura
    campos = ['CODIGO', 'PCO_VENDA', 'DT_UPGRADE', *(f'CONTROLE{i}' for i in range(1, 6))]
    antes = next(r for r in OrigemDbf(pasta).ler('ESTOQUE', campos=campos) if r['CODIGO'] == PRODUTO_PRECO)
    assert not any(antes[f'CONTROLE{i}'] for i in range(1, 6))
    novo = antes['PCO_VENDA'] + Decimal('1.111')
    alterar_registro(pasta / 'ESTOQUE.DBF', 'CODIGO', PRODUTO_PRECO,
                     {'PCO_VENDA': novo, 'DT_UPGRADE': datetime.now().strftime('%Y%m%d%H%M%S')})
    perfil = carregar_perfil('aceite')
    perfil.pasta_origem = pasta
    salvar_perfil(perfil)

    vistos = len(_historico('aceite'))
    codigo, saida = rodar('ciclo', 'aceite')
    print('\n' + saida)
    assert codigo == 0, saida
    assert '0 incluídos · 1 atualizado · 0 excluídos' in _total(saida)
    novos = _historico('aceite')[:len(_historico('aceite')) - vistos]
    assert [(h['entidade'], h['tabela'], h['chave'], h['campo'], h['antes'], h['depois']) for h in novos] == [
        ('produtos', 'TB_PRODUTO', (PRODUTO_PRECO,), 'PRD_PRECO_VENDA', antes['PCO_VENDA'], novo)]
    codigo, saida = rodar('historico', 'aceite', '--limite', '1')
    assert codigo == 0 and 'PRD_PRECO_VENDA' in saida and str(novo).replace('.', ',') in saida

    sessao = _abrir(migrado['banco'])
    try:
        linha, = sessao.ler('TB_PRODUTO', ['PRD_ID'], ['PRD_PRECO_VENDA'], {'PRD_ID': PRODUTO_PRECO}).values()
    finally:
        sessao.fechar()
    assert linha['PRD_PRECO_VENDA'] == novo


# ---------------------------------------------------------------- 5. so_inclusao não volta
def test_so_inclusao_nao_volta(migrado):
    sessao = _abrir(migrado['banco'], somente_leitura=False)
    try:
        prd = sessao.ler('TB_PRODUTO', ['PRD_EMPRESA', 'PRD_ID'], ['PRD_TIPO_PRODUTO'], {'PRD_ID': 101})
        trib = sessao.ler('TB_PRODUTO_TRIBUTO', ['PRDT_EMPRESA', 'PRDT_PRODUTO'], ['PRDT_ICMS_CSOSN'],
                          {'PRDT_PRODUTO': 101})
        (k_prd, l_prd), = prd.items()
        (k_trib, l_trib), = trib.items()
        tipos = {l['PRD_TIPO_PRODUTO'] for l in
                 sessao.ler('TB_PRODUTO', ['PRD_EMPRESA', 'PRD_ID'], ['PRD_TIPO_PRODUTO']).values()}
        tipo = sorted(t for t in tipos if t and t != l_prd['PRD_TIPO_PRODUTO'])[0]
        csosn = '900' if l_trib['PRDT_ICMS_CSOSN'] != '900' else '102'
        sessao.atualizar('TB_PRODUTO', dict(zip(['PRD_EMPRESA', 'PRD_ID'], k_prd)), {'PRD_TIPO_PRODUTO': tipo})
        sessao.atualizar('TB_PRODUTO_TRIBUTO', dict(zip(['PRDT_EMPRESA', 'PRDT_PRODUTO'], k_trib)),
                         {'PRDT_ICMS_CSOSN': csosn})
        sessao.commit()
    finally:
        sessao.fechar()

    vistos = len(_historico('aceite'))
    codigo, saida = rodar('ciclo', 'aceite', '--completa')
    print('\n' + saida)
    assert codigo == 0, saida
    assert TOTAL_SEM_GRAVAR in _total(saida)
    assert len(_historico('aceite')) == vistos
    sessao = _abrir(migrado['banco'])
    try:
        assert next(iter(sessao.ler('TB_PRODUTO', ['PRD_ID'], ['PRD_TIPO_PRODUTO'],
                                    {'PRD_ID': 101}).values()))['PRD_TIPO_PRODUTO'] == tipo
        assert next(iter(sessao.ler('TB_PRODUTO_TRIBUTO', ['PRDT_PRODUTO'], ['PRDT_ICMS_CSOSN'],
                                    {'PRDT_PRODUTO': 101}).values()))['PRDT_ICMS_CSOSN'] == csosn
    finally:
        sessao.fechar()


# ---------------------------------------------------------------- 2. banco em uso = .sql do migrador
def _rodar_sql(banco: dict) -> None:
    """O .sql do migrador numa cópia, pelo isql; a senha só pelo ambiente (ISC_USER/ISC_PASSWORD)."""
    env = dict(os.environ, ISC_USER=banco['usuario'], ISC_PASSWORD=banco['senha'])
    r = subprocess.run([ISQL, '-q', '-bail', '-ch', 'WIN1252', '-i', str(SQL), f'localhost/3050:{banco["banco"]}'],
                       env=env, capture_output=True, text=True, encoding='cp1252', errors='replace')
    assert r.returncode == 0, f'isql falhou ({r.returncode}): {(r.stdout + r.stderr)[-1500:]}'


def _digitos(s) -> str:
    return re.sub(r'\D', '', s or '')


def _identidades(dados: dict, prd_antes: set, pes_antes: set, pend_antes: set, prds_antes: set):
    """Funções de identidade de um lado: ID que já existia fica o mesmo; ID novo vira o código do produto ou o
    documento (CPF/CNPJ com mais de um dígito distinto) ou o código interno da pessoa."""
    codigo = {k[-1]: (l['PRD_CODIGO'] or '').strip() for k, l in dados['TB_PRODUTO'].items()}
    pessoa = {}
    for (pid,), l in dados['TB_PESSOA'].items():
        doc = _digitos(l['PES_CNPJ_CPF'])
        pessoa[pid] = ('doc', doc) if len(set(doc)) > 1 else ('cod', (l['PES_CODIGO_INTERNO'] or '').strip())
    return dict(produto=lambda i: i if i in prd_antes else ('novo', codigo.get(i, i)),
                pessoa=lambda i: i if i in pes_antes else ('nova', pessoa.get(i, i)),
                substituto=lambda i: i if i in pend_antes | prds_antes else 'novo')


def test_sobre_banco_em_uso_igual_ao_sql(ambiente, bancos_copia_ab):
    """O .sql do migrador compara três estados (BASE, ALVO, ATUAL); o motor aplica regras por campo, sem BASE. Cada
    diferença A (motor) × B (.sql) tem de cair numa das classes aceitas pelo controlador (`classificar`); sobrou
    alguma, o teste falha."""
    a, b = bancos_copia_ab
    tabelas = {t: c for t, c in comparacao.TABELAS.items() if t != 'TB_PRODUTO_ESTOQUE'}  # estoque fora
    antes = ler_banco(a['banco'], tabelas)
    prd_antes = {k[-1] for k in antes['TB_PRODUTO']}
    pes_antes = {k[0] for k in antes['TB_PESSOA']}
    pend_antes = {k[0] for k in antes[comparacao.ENDERECO]}
    prds_antes = {k[0] for k in antes[comparacao.SIMILAR]}

    criar_perfil('aceite_a', a)
    inicio = time.perf_counter()
    codigo, saida = rodar('ciclo', 'aceite_a', '--adotar')
    print(f'\nadotar + ciclo (CLI, DADOS - Copia): {time.perf_counter() - inicio:.1f} s\n{saida}')
    assert codigo == 0, saida
    # A = o desejado do Autosys: um ciclo completo relê tudo e não tem o que gravar
    codigo, saida = rodar('ciclo', 'aceite_a', '--completa')
    assert codigo == 0 and TOTAL_SEM_GRAVAR in _total(saida), saida
    inicio = time.perf_counter()
    _rodar_sql(b)
    print(f'.sql pelo isql: {time.perf_counter() - inicio:.1f} s')

    dados_a, dados_b = ler_banco(a['banco'], tabelas), ler_banco(b['banco'], tabelas)
    ids = (prd_antes, pes_antes, pend_antes, prds_antes)
    ident_a = _identidades(dados_a, *ids)
    obtido = comparacao.normalizar(dados_a, **ident_a)
    esperado = comparacao.normalizar(dados_b, **_identidades(dados_b, *ids))
    antes_n = comparacao.normalizar(antes, **_identidades(antes, *ids))
    difs = comparacao.diferencas(obtido, esperado, DIA_GERADO)

    preset = carregar_preset(PRESET)
    estado = Estado(pasta_perfil('aceite_a') / 'estado.sqlite')
    try:
        funcoes = comparacao.funcoes_por_coluna(**ident_a)
        proprios = {}
        for ent in preset.entidades.values():
            if ent.tipo == 'lista':
                proprios[ent.nome] = {tuple(funcoes[c](v) if c in funcoes and v is not None else v
                                            for c, v in zip(ent.chave_destino, item))
                                      for item in estado.proprios(ent.nome)}
    finally:
        estado.close()
    codigos_autosys = {r['CODIGO'] for r in OrigemDbf(PASTA_DBF).ler('ESTOQUE', campos=['CODIGO'])}
    codigos_alvo = {(l['PRD_CODIGO'] or '').strip()
                    for l in ler_banco(ALVO, {'TB_PRODUTO': comparacao.TABELAS['TB_PRODUTO']})['TB_PRODUTO'].values()}
    classes = classificar(difs, obtido, esperado, antes_n, preset, proprios, pes_antes, codigos_autosys,
                          codigos_alvo)
    _mostrar_classes(classes)
    assert classes['fora'] == [], f"{len(classes['fora'])} diferenças fora das classes aceitas"


CLASSES = {
    'a': 'preenche_vazio: A manteve o valor (não vazio) de antes',
    'b': 'so_inclusao: A manteve o valor de antes (ou sequência de código de barras novo)',
    'c': 'origem_prevalece: A = desejado do Autosys, B diferente',
    'd': 'item de lista do usuário, que já estava antes, mantido em A e não em B',
    'e': 'apagado no UpSystem depois da migração, ainda no Autosys, recriado em A (produto, tributo, códigos de barras)',
    'f': 'pessoa reaproveitada em A, documento repetido em B',
    'g': 'código de barras igual só a um código interno do MIRANTE_ALVO, que este banco não tem',
    'fora': 'fora das classes',
}


def _regras(preset) -> tuple[dict, dict]:
    """(tabela, coluna) -> regras do mapeamento; tabela -> entidade das listas."""
    regras: dict = {}
    listas = {}
    for ent in preset.entidades.values():
        if ent.tipo == 'lista':
            listas[ent.tabela_destino] = ent
        for c in ent.campos:
            tabela, coluna = ((ent.tabela_destino, c.destino) if isinstance(ent.tabela_destino, str)
                              else c.destino.split('.', 1))
            regras.setdefault((tabela, coluna), set()).add(str(c.regra))
    return regras, listas


def classificar(difs, obtido, esperado, antes, preset, proprios, pes_antes, codigos_autosys,
                codigos_alvo) -> dict[str, list]:
    regras, listas = _regras(preset)
    # (f): pessoa nova de B cujo documento já era de uma pessoa que existia, reaproveitada em A
    por_doc = {}
    for (pid,), l in obtido['TB_PESSOA'].items():
        doc = _digitos(l['PES_CNPJ_CPF'])
        if pid in pes_antes and len(set(doc)) > 1:
            por_doc.setdefault(doc, set()).add(pid)
    pessoas_f = set()
    for (pid,), _ in esperado['TB_PESSOA'].items():
        if isinstance(pid, tuple) and pid[1][0] == 'doc' and pid[1][1] in por_doc and (pid,) not in obtido['TB_PESSOA']:
            pessoas_f |= {pid, *por_doc[pid[1][1]]}
    # (e): produto que A criou e que nem o banco de antes nem B têm, com código do Autosys que a migração criou (está
    # no MIRANTE_ALVO): foi apagado no UpSystem depois da migração
    so_em_a = obtido['TB_PRODUTO'].keys() - esperado['TB_PRODUTO'].keys() - antes['TB_PRODUTO'].keys()
    produtos_e = {k[-1] for k in so_em_a
                  if isinstance(k[-1], tuple) and k[-1][1].isdigit() and int(k[-1][1]) in codigos_autosys
                  and k[-1][1] in codigos_alvo}
    # (e) também: produto do Autosys que existia, cuja linha de tributo foi apagada no UpSystem depois da migração
    # (o banco de antes não a tem); A a recria, e com ela os códigos de barras do produto
    produto_autosys = {k[-1] for k in antes['TB_PRODUTO'] if isinstance(k[-1], int) and k[-1] in codigos_autosys}
    sem_tributo = produto_autosys - {k[-1] for k in antes['TB_PRODUTO_TRIBUTO']}
    partes_e = {'TB_PRODUTO_TRIBUTO', comparacao.BARRAS}
    # (g): códigos internos que A tem (um código de barras igual a um deles nunca fica na lista)
    codigos_a = {(l['PRD_CODIGO'] or '').strip() for l in obtido['TB_PRODUTO'].values()}
    print(f'(e) produtos recriados: {sorted(produtos_e)}; produtos do Autosys sem tributo antes: {sorted(sem_tributo)}')
    pessoa_cols = comparacao.COLUNAS_PESSOA
    produto_cols = comparacao.COLUNAS_PRODUTO

    def linha_de(d):
        return (obtido if d[2] == 'sobra' else esperado)[d[0]].get(d[1]) or {}


    classes: dict[str, list] = {c: [] for c in CLASSES}
    for d in difs:
        if len(d) == 3:  # linha inteira: qualquer coluna de pessoa ou produto
            linha = linha_de(d)
            valores = {'pessoa': [linha.get(c) for c in pessoa_cols], 'produto': [linha.get(c) for c in produto_cols]}
        else:  # coluna: a chave da linha e a própria coluna, se for de pessoa ou produto
            chave = dict(zip(comparacao.TABELAS[d[0]], d[1]))
            valores = {t: [v for c, v in chave.items() if c in cols] + ([d[3], d[4]] if d[2] in cols else [])
                       for t, cols in (('pessoa', pessoa_cols), ('produto', produto_cols))}
        if any(v in pessoas_f for v in valores['pessoa']):
            classes['f'].append(d)
            continue
        if any(v in produtos_e for v in valores['produto']):
            classes['e'].append(d)
            continue
        if d[2] == 'sobra' and d[0] in partes_e and any(v in sem_tributo for v in valores['produto']):
            classes['e'].append(d)
            continue
        if d[0] == comparacao.BARRAS and d[2] == 'sobra':
            codigo = (linha_de(d).get('PRDC_COD_BARRAS') or '').strip()
            if codigo in codigos_alvo and codigo not in codigos_a:
                classes['g'].append(d)
                continue
        if len(d) == 5:
            tabela, _, coluna, va, vb = d
            r = regras.get((tabela, coluna), set())
            linha_antes = antes.get(tabela, {}).get(d[1])
            # (a) e (b): A tem de manter o valor de antes do ciclo (o motor não gravou o campo); linha nova em A só nos
            # códigos de barras novos (a sequência é dada na inclusão)
            manteve = linha_antes is not None and va == linha_antes.get(coluna)
            if r == {'preenche_vazio'} and manteve and not vazio(linha_antes.get(coluna)):
                classes['a'].append(d)
            elif r == {'so_inclusao'} and (manteve or (linha_antes is None and tabela == comparacao.BARRAS
                                                         and coluna == 'PRDC_SEQUENCIA')):
                classes['b'].append(d)
            elif r == {'origem_prevalece'}:  # A = desejado (o ciclo completo seguinte não grava nada); B ≠ A
                v = antes.get(tabela, {}).get(d[1], {}).get(coluna, '(sem linha antes)')
                classes['c'].append((*d, 'B = antes' if vb == v else f'B ≠ antes ({v!r})'))
            else:
                classes['fora'].append(d)
        elif d[2] == 'sobra' and d[0] in listas:
            ent = listas[d[0]]
            item = tuple(linha.get(c) for c in ent.chave_destino)
            # (d): item do usuário que já estava no banco antes do ciclo e o motor manteve
            usuario = item not in proprios[ent.nome] and d[1] in antes.get(d[0], {})
            (classes['d'] if usuario else classes['fora']).append(d)
        else:
            classes['fora'].append(d)
    return classes


def _mostrar_classes(classes: dict[str, list]) -> None:
    print('diferenças A (motor) x B (.sql) por classe:', {c: len(v) for c, v in classes.items()})
    for c, lista in classes.items():
        if not lista:
            continue
        print(f'  ({c}) {CLASSES[c]}: {len(lista)}', dict(comparacao.resumo(lista)))
        if c == 'c':
            print('      B = antes:', sum(1 for d in lista if d[-1] == 'B = antes'), 'de', len(lista))
        for d in (lista if c == 'fora' else lista[:2]):
            print(f'      {d}'[:500])
