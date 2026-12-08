from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from dbfread import DBF

from sincronizador.motor.origem.dbf import OrigemDbf
from sincronizador.motor.valores import texto_dbf
from tests.util_dbf import alterar_registro, gravar_dbf

CAMPOS = [('CODIGO', 'N', 6), ('NOME', 'C', 20), ('PRECO', 'N', 10, 2), ('NASC', 'D', 8),
          ('ATIVO', 'L', 1), ('DT_UPGRADE', 'C', 14)]


def _tres(tmp_path, **kw):
    regs = [
        {'CODIGO': 1, 'NOME': 'A', 'DT_UPGRADE': '20261201100000'},
        {'CODIGO': 2, 'NOME': 'B', 'DT_UPGRADE': '20261203100000'},
        {'CODIGO': 3, 'NOME': 'C', 'DT_UPGRADE': ''},
    ]
    return gravar_dbf(tmp_path / 'T.DBF', CAMPOS, regs, **kw)


def test_filtro_por_alteracao(tmp_path):
    _tres(tmp_path)
    r = list(OrigemDbf(tmp_path).ler('T', 'DT_UPGRADE', desde='20261202000000'))
    assert [x['CODIGO'] for x in r] == [2, 3]


def test_formato_invalido_sempre_candidato(tmp_path):
    regs = [{'CODIGO': 1, 'DT_UPGRADE': '2026-12-01'}, {'CODIGO': 2, 'DT_UPGRADE': '20261101000000'}]
    gravar_dbf(tmp_path / 'T.DBF', CAMPOS, regs)
    r = list(OrigemDbf(tmp_path).ler('T', 'DT_UPGRADE', desde='20261202000000'))
    assert [x['CODIGO'] for x in r] == [1]


def test_registro_incompleto_no_fim(tmp_path):
    _tres(tmp_path, cortar_bytes=10, eof=False)
    assert [x['CODIGO'] for x in OrigemDbf(tmp_path).ler('T')] == [1, 2]


def test_eof_nao_e_registro(tmp_path):
    gravar_dbf(tmp_path / 'T.DBF', CAMPOS, [{'CODIGO': 1}, {'CODIGO': 2}])
    assert [x['CODIGO'] for x in OrigemDbf(tmp_path).ler('T')] == [1, 2]


def test_excluido_e_campos(tmp_path):
    gravar_dbf(tmp_path / 'T.DBF', CAMPOS, [{'CODIGO': 1}, {'CODIGO': 2}], excluidos=(1,))
    assert list(OrigemDbf(tmp_path).ler('T', campos=['CODIGO'])) == [{'CODIGO': 1}]


def test_tipos(tmp_path):
    gravar_dbf(tmp_path / 'T.DBF', CAMPOS, [
        {'CODIGO': 7, 'NOME': 'Açúcar', 'PRECO': Decimal('12.50'), 'NASC': date(2020, 1, 31), 'ATIVO': True},
        {},
    ])
    a, b = list(OrigemDbf(tmp_path).ler('T'))
    assert a['CODIGO'] == 7 and isinstance(a['CODIGO'], int)
    assert a['NOME'] == 'Açúcar'
    assert a['PRECO'] == Decimal('12.50') and isinstance(a['PRECO'], Decimal)
    assert a['NASC'] == date(2020, 1, 31) and a['ATIVO'] is True
    assert b['CODIGO'] is None and b['NOME'] == '' and b['PRECO'] is None
    assert b['NASC'] is None and b['ATIVO'] is None


def test_assinatura_e_campos(tmp_path):
    caminho = _tres(tmp_path)
    o = OrigemDbf(tmp_path)
    mtime, tam = o.assinatura('T')
    assert tam == caminho.stat().st_size and mtime == caminho.stat().st_mtime
    assert o.campos('T') == [c[0] for c in CAMPOS]


def test_nao_escreve_nem_altera(tmp_path):
    caminho = _tres(tmp_path)
    antes = (caminho.read_bytes(), caminho.stat().st_mtime_ns)
    list(OrigemDbf(tmp_path).ler('T'))
    assert (caminho.read_bytes(), caminho.stat().st_mtime_ns) == antes


REAL = Path(r'C:\Users\User\Desktop\99-MIGRACAO\99.01-EM ANDAMENTO\MIRANTE\DBF_2026-12-03\MARCAS.DBF')


@pytest.mark.skipif(not REAL.exists(), reason='DBF real ausente')
def test_igual_ao_dbfread_no_dbf_real():
    lidos = list(OrigemDbf(REAL.parent).ler('MARCAS'))
    ref = []
    for r in DBF(str(REAL), encoding='latin-1'):
        ref.append({k: (texto_dbf(v.encode('latin-1')) if isinstance(v, str) else v) for k, v in r.items()})
    assert len(lidos) == len(ref) > 0

    def norm(v):
        return Decimal(str(v)) if isinstance(v, float) else v
    assert [{k: norm(v) for k, v in r.items()} for r in lidos] == [{k: norm(v) for k, v in r.items()} for r in ref]


def test_util_alterar_registro_no_lugar(tmp_path):
    """Ajudante de teste: muda campos de um registro na largura fixa, sem mexer nos outros (excluído é pulado)."""
    regs = [{'CODIGO': 7, 'NOME': 'X', 'PRECO': Decimal('1.00'), 'DT_UPGRADE': '20261201100000'},
            {'CODIGO': 7, 'NOME': 'A', 'PRECO': Decimal('1.00'), 'DT_UPGRADE': '20261201100000'},
            {'CODIGO': 8, 'NOME': 'B', 'PRECO': Decimal('2.50'), 'DT_UPGRADE': '20261201100000'}]
    caminho = gravar_dbf(tmp_path / 'T.DBF', CAMPOS, regs, excluidos=(0,))
    tamanho = caminho.stat().st_size
    assert alterar_registro(caminho, 'CODIGO', 7, {'PRECO': Decimal('3.21'), 'DT_UPGRADE': '20261203120000'}) == 1
    assert caminho.stat().st_size == tamanho
    lidos = [(r['CODIGO'], r['NOME'], r['PRECO'], r['DT_UPGRADE']) for r in OrigemDbf(tmp_path).ler('T')]
    assert lidos == [(7, 'A', Decimal('3.21'), '20261203120000'), (8, 'B', Decimal('2.50'), '20261201100000')]
    with pytest.raises(KeyError):
        alterar_registro(caminho, 'CODIGO', 9, {'PRECO': 1})


def test_numero_nao_finito_vira_vazio_com_aviso(tmp_path):
    gravar_dbf(tmp_path / 'T.DBF', CAMPOS, [{'CODIGO': 1, 'PRECO': 'NaN'}, {'CODIGO': 2, 'PRECO': 'Infinity'},
                                            {'CODIGO': 3, 'PRECO': Decimal('1.50')}])
    avisos = []
    lidos = list(OrigemDbf(tmp_path).ler('T', avisos=avisos))
    assert [r['PRECO'] for r in lidos] == [None, None, Decimal('1.50')]
    assert avisos == ['T: 2 valores numéricos inválidos (NaN ou infinito) em PRECO, lidos como vazios']
