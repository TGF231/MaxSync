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
from sincronizador.motor.origem.dbf import OrigemDbf
from tests import comparacao
from tests.util_dbf import alterar_registro

MIRANTE = Path(r'C:\Users\User\Desktop\99-MIGRACAO\99.01-EM ANDAMENTO\MIRANTE')
PASTA_DBF = MIRANTE / 'DBF_2026-12-03'
ALVO = r'C:\UpSystem\Dados\MIRANTE_ALVO_2026-12-03.FDB'
SQL = MIRANTE / 'atualizacao_2026-12-03.sql'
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


def _abrir(banco: str):
    return UpSystem('localhost', 3050, banco, os.environ['SINC_FB_USUARIO'], os.environ['SINC_FB_SENHA']).abrir()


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
    sessao = _abrir(migrado['banco'])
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
    inicio = time.perf_counter()
    _rodar_sql(b)
    print(f'.sql pelo isql: {time.perf_counter() - inicio:.1f} s')

    dados_a, dados_b = ler_banco(a['banco'], tabelas), ler_banco(b['banco'], tabelas)
    ids = (prd_antes, pes_antes, pend_antes, prds_antes)
    obtido = comparacao.normalizar(dados_a, **_identidades(dados_a, *ids))
    esperado = comparacao.normalizar(dados_b, **_identidades(dados_b, *ids))
    difs = comparacao.diferencas(obtido, esperado, DIA_GERADO)
    _mostrar(difs, comparacao.normalizar(antes, **_identidades(antes, *ids)))
    assert difs == [], len(difs)


def _mostrar(difs: list[tuple], antes: dict) -> None:
    """Resumo das diferenças A × B com o valor de antes (DADOS - Copia): quem gravou o quê, e até 5 exemplos."""
    print('diferenças A (motor) x B (.sql) por tabela e coluna:', dict(comparacao.resumo(difs)))
    quem: dict = {}
    exemplos: dict = {}
    for d in difs:
        tipo = (d[0], d[2])
        if len(d) == 5:
            v = antes.get(d[0], {}).get(d[1], {}).get(d[2], '(sem linha antes)')
            lado = 'só o .sql gravou' if d[3] == v else 'só o motor gravou' if d[4] == v else 'os dois gravaram'
            quem.setdefault(tipo, {}).setdefault(lado, 0)
            quem[tipo][lado] += 1
            d = (*d, v)
        else:
            lado = 'existia antes' if d[1] in antes.get(d[0], {}) else 'nova'
            quem.setdefault(tipo, {}).setdefault(lado, 0)
            quem[tipo][lado] += 1
        if len(exemplos.setdefault(tipo, [])) < 5:
            exemplos[tipo].append(d)
    for tipo, lados in quem.items():
        print(f'  {tipo}: {lados}')
        for d in exemplos[tipo]:
            print(f'      {d}'[:600])
