"""Preset Autosys Autopeças contra dados reais: DBFs de DBF_2026-12-03 numa cópia gbak de DADOS_LIMPO.

O resultado é comparado com MIRANTE_ALVO_2026-12-03.FDB, que o migrador gerou da mesma origem. O alvo é
aberto só para leitura (`ler` e `fechar`).
"""
import os
import shutil
from collections import Counter
from dataclasses import replace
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
    sessao = UpSystem('localhost', 3050, ALVO, os.environ['SINC_FB_USUARIO'], os.environ['SINC_FB_SENHA']).abrir()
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
