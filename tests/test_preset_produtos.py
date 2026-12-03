"""Regras de produtos do preset Autosys Autopeças em memória: o que muda só com o movimento de estoque, código
do suplente que passa a ser de um produto do Autosys e suplente que ganha cadastro próprio. A comparação com o
migrador está em test_preset_autosys.py."""
import os
from collections import Counter
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from sincronizador.motor.ciclo import sincronizar_entidade
from sincronizador.motor.destino.memoria import SessaoMemoria
from sincronizador.motor.estado import Estado
from sincronizador.motor.mapeamento import carregar_preset
from sincronizador.motor.origem.dbf import OrigemDbf
from tests.util_dbf import gravar_dbf

PRESET = Path(__file__).resolve().parents[1] / 'presets' / 'autosys_autopecas'
CHAVES = {'TB_PRODUTO': ['PRD_EMPRESA', 'PRD_ID'], 'TB_PRODUTO_TRIBUTO': ['PRDT_EMPRESA', 'PRDT_PRODUTO'],
          'TB_PRODUTO_ESTOQUE': ['PRDE_EMPRESA', 'PRDE_LOCAL', 'PRDE_VARIACAO', 'PRDE_PRODUTO']}
_NUMEROS = {'CODIGO': (6, 0), 'COD_MARCA': (5, 0), 'PCO_CUSTO': (14, 4), 'PCO_VENDA': (14, 3), 'PCO_COMPRA': (14, 4),
            'REAL_CUSTO': (14, 4), 'LUCRO': (5, 2), 'MARGEM_MIN': (5, 2), 'COMISSAO': (5, 2), 'MINIMO': (11, 3),
            'COD_NCM': (8, 0), 'PESO': (12, 3), 'TIPOITEM': (2, 0), 'ORIGEM': (1, 0), 'CST': (3, 0), 'ICMS': (5, 2),
            'ICMSPERCBC': (16, 2), 'FCP_ALIQ': (8, 4), 'IPI': (12, 4), 'CST_IPI': (2, 0), 'CSTIPIENT': (2, 0),
            'CST_PIS': (2, 0), 'ALIQPIS': (8, 4), 'CSTCOFINS': (2, 0), 'ALIQCOFINS': (8, 4), 'CSTPISENT': (2, 0),
            'ALIQPISENT': (8, 4), 'CSTCOFINSE': (2, 0), 'ALICOFINSE': (8, 4), 'CEST': (7, 0), 'ULT_FCOMP': (5, 0),
            'ESTOQUE': (11, 3), 'PCO_M_CUS': (14, 4)}


def _campos(nomes):
    saida = []
    for n in nomes:
        if n in _NUMEROS:
            saida.append((n, 'N', *_NUMEROS[n]))
        elif n == 'INATIVO':
            saida.append((n, 'L', 1))
        elif n == 'ULT_MOVIM':
            saida.append((n, 'D', 8))
        else:
            saida.append((n, 'C', 60))
    return saida


@pytest.fixture
def amb(tmp_path):
    preset = carregar_preset(PRESET)
    preset = replace(preset, entidades={'produtos': preset.entidades['produtos']})
    nomes = preset.regras.campos_lidos(preset.entidades['produtos']) + ['ESTOQUE', 'PCO_M_CUS', 'ULT_MOVIM']
    (tmp_path / 'dbf').mkdir()

    class Amb:
        origem = OrigemDbf(tmp_path / 'dbf')
        estado = Estado(tmp_path / 'estado.db')
        sessao = SessaoMemoria(chaves=CHAVES)
        _mtime = 1_700_000_000

        def gravar(self, registros):
            regs = [{'PRODUTO': f"PECA {r['CODIGO']}", 'UNIDADE': 'UN', 'PCO_VENDA': 10, 'INATIVO': False,
                     'DT_UPGRADE': '20261201100000', 'ESTOQUE': 1, 'PCO_M_CUS': 5, 'ULT_MOVIM': date(2026, 11, 1),
                     **r} for r in registros]
            caminho = gravar_dbf(tmp_path / 'dbf' / 'ESTOQUE.DBF', _campos(nomes), regs)
            Amb._mtime += 10
            os.utime(caminho, (Amb._mtime, Amb._mtime))

        def ciclo(self, **kw):
            return sincronizar_entidade(preset, 'produtos', self.origem, self.sessao, self.estado, margem_s=0, **kw)

        def produtos(self):
            return {l['PRD_ID']: l for l in self.sessao.tabelas.get('TB_PRODUTO', [])}

    a = Amb()
    yield a
    a.estado.close()


def test_so_movimento_de_estoque_nao_grava(amb):
    """DT_UPGRADE, ESTOQUE, ULT_MOVIM e PCO_M_CUS mudados (uma venda): nada é gravado. O produto conta como
    alterado só pelo DT_UPGRADE (que está em `campos_lidos`, resolução 3); a linha desejada é igual à atual."""
    amb.gravar([{'CODIGO': 1}, {'CODIGO': 2}])
    r = amb.ciclo()
    assert r.erro is None and r.inseridos == 6
    assert amb.produtos()[1]['PRD_DT_ULTIMO_LANCAMENTO'] == date(2026, 11, 1)
    estoque = {l['PRDE_PRODUTO']: l for l in amb.sessao.tabelas['TB_PRODUTO_ESTOQUE']}
    assert (estoque[1]['PRDE_ESTOQUE'], estoque[1]['PRDE_CUSTO_MEDIO']) == (0, 5)
    amb.sessao.comandos.clear()
    amb.gravar([{'CODIGO': 1, 'DT_UPGRADE': '20261203100000', 'ESTOQUE': 0, 'ULT_MOVIM': date(2026, 12, 3),
                 'PCO_M_CUS': 6}, {'CODIGO': 2}])
    r = amb.ciclo()
    assert r.erro is None and r.alterados_origem == 1
    assert (r.inseridos, r.atualizados, r.campos) == (0, 0, 0)
    assert amb.sessao.comandos == []


def test_codigo_do_suplente_passa_a_ser_de_produto_do_autosys(amb):
    """O produto do Autosys fica sempre com PRD_CODIGO = CODIGO; o suplente cujo código (o próprio, ou o ID
    quando o próprio já era de um produto) passa a ser de um produto novo do Autosys vira 'S' + ID."""
    # 100 cita '101' (o código do produto 101): suplente com o ID como código; 101 cita '105'
    base = [{'CODIGO': 100, 'CONTROLE1': '101'}, {'CODIGO': 101, 'CONTROLE1': '105'}]
    amb.gravar(base)
    r = amb.ciclo()
    assert r.erro is None and r.avisos == []
    ids = amb.estado.ids('produtos')
    assert ids == {(100,): 100, (101,): 101, ('S', '101'): 102, ('S', '105'): 103}
    assert {i: l['PRD_CODIGO'] for i, l in amb.produtos().items()} == {100: '100', 101: '101', 102: '102', 103: '105'}

    # o Autosys cadastra os produtos 102 e 105
    amb.gravar(base + [{'CODIGO': 102, 'DT_UPGRADE': '20261203100000'},
                       {'CODIGO': 105, 'DT_UPGRADE': '20261203100000'}])
    r = amb.ciclo()
    assert r.erro is None
    assert sorted(r.avisos) == [
        'suplente 101 (produto 102) recodificado para S102: o código 102 passou a ser do produto 102 do Autosys',
        'suplente 105 (produto 103) recodificado para S103: o código 105 passou a ser do produto 105 do Autosys']
    ids = amb.estado.ids('produtos')
    codigos = {i: l['PRD_CODIGO'] for i, l in amb.produtos().items()}
    assert codigos[ids[(102,)]] == '102' and codigos[ids[(105,)]] == '105'
    assert (codigos[102], codigos[103]) == ('S102', 'S103')
    assert [c for c, n in Counter(codigos.values()).items() if n > 1] == []
    # o código interno do produto nunca vai para a própria referência
    assert all(l.get('PRD_REFERENCIA') in (None, '101', '105') for l in amb.produtos().values())

    # ciclo seguinte (completo): o suplente continua 'S' + ID, nada é gravado
    r = amb.ciclo(completa=True)
    assert r.erro is None and (r.inseridos, r.atualizados) == (0, 0) and r.avisos == []


def test_suplente_que_ganha_cadastro_proprio_fica_sem_origem(amb):
    amb.gravar([{'CODIGO': 100, 'CONTROLE1': '7777'}, {'CODIGO': 101}])
    amb.ciclo()
    assert amb.estado.ids('produtos')[('S', '7777')] == 102
    # o produto 101 passa a ter a referência 7777: o suplente deixa de existir no Autosys
    amb.gravar([{'CODIGO': 100, 'CONTROLE1': '7777'}, {'CODIGO': 101, 'REFERENCIA': '7777',
                                                         'DT_UPGRADE': '20261203100000'}])
    r = amb.ciclo()
    assert r.erro is None
    assert r.avisos == ['suplente 7777 (produto 102) agora tem cadastro próprio no Autosys (101); '
                        'o produto 102 ficou sem origem']
    assert 102 in amb.produtos()  # nada é excluído


def test_codigo_s_mais_id_e_reservado_ao_proprio_produto(amb):
    """'S<n>' é reservado ao produto de ID n: o suplente de código 'S103' (ID 102) não pode ficar com ele,
    e o suplente 103, recodificado quando o Autosys cadastra o produto 7777, fica com 'S103' sem repetir."""
    base = [{'CODIGO': 100, 'CONTROLE1': 'S103'}, {'CODIGO': 101, 'CONTROLE1': '7777'}]
    amb.gravar(base)
    r = amb.ciclo()
    assert r.erro is None
    assert amb.estado.ids('produtos') == {(100,): 100, (101,): 101, ('S', 'S103'): 102, ('S', '7777'): 103}
    assert r.avisos == ['suplente S103 (produto 102) recodificado para S102: o código S103 reservado ao produto 103']
    amb.gravar(base + [{'CODIGO': 7777, 'DT_UPGRADE': '20261203100000'}])
    r = amb.ciclo()
    assert r.erro is None
    assert r.avisos == ['suplente 7777 (produto 103) recodificado para S103: o código 7777 passou a ser do produto '
                        '7777 do Autosys']
    codigos = {i: l['PRD_CODIGO'] for i, l in amb.produtos().items()}
    assert [c for c, n in Counter(codigos.values()).items() if n > 1] == []
    assert (codigos[102], codigos[103]) == ('S102', 'S103')
    # 'S103' (código de barras do 100) passou a ser o código interno do 103: vai para a referência do 100 já
    # neste ciclo, mesmo sem o 100 ter mudado no Autosys
    assert amb.produtos()[100]['PRD_REFERENCIA'] == 'S103'
    amb.sessao.comandos.clear()
    r = amb.ciclo(completa=True)
    assert r.erro is None and (r.inseridos, r.atualizados, r.campos) == (0, 0, 0) and r.avisos == []
    assert amb.sessao.comandos == []
