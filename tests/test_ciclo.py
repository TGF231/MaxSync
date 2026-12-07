import json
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

PRESETS = Path(__file__).parent / 'presets'
CAMPOS = [('CODIGO', 'N', 6), ('DESCRICAO', 'C', 30), ('DT_UPGRADE', 'C', 14)]
TABELA = 'TB_PROD_MARCA'


@pytest.fixture
def amb(tmp_path):
    class Amb:
        pasta = tmp_path / 'dbf'
        pasta.mkdir()
        preset = carregar_preset(PRESETS / 'teste')
        origem = OrigemDbf(pasta)
        estado = Estado(tmp_path / 'estado.db')
        sessao = SessaoMemoria(chaves={TABELA: ['ID_MARCA']})
        _mtime = 1_700_000_000

        def gravar(self, registros):
            caminho = gravar_dbf(self.pasta / 'MARCAS.DBF', CAMPOS, registros)
            # garante assinatura nova mesmo com o mesmo tamanho no mesmo instante
            Amb._mtime += 10
            os.utime(caminho, (Amb._mtime, Amb._mtime))

        def ciclo(self, **kw):
            return sincronizar_entidade(self.preset, 'marcas', self.origem, self.sessao, self.estado, **kw)

        def linhas(self):
            return sorted(self.sessao.tabelas.get(TABELA, []), key=lambda l: l['ID_MARCA'])

    a = Amb()
    yield a
    a.estado.close()


def _reg(codigo, descricao, dt):
    return {'CODIGO': codigo, 'DESCRICAO': descricao, 'DT_UPGRADE': dt}


def test_primeira_vez_insere_tudo(amb):
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261202100000')])
    r = amb.ciclo()
    assert r.erro is None and not r.simulado
    assert (r.lidos, r.alterados_origem, r.inseridos, r.atualizados) == (2, 2, 2, 0)
    assert r.campos == 4
    assert amb.linhas() == [{'ID_MARCA': 1, 'PMAR_DESCRICAO': 'ACME', 'PMAR_ATIVO': 'S'},
                            {'ID_MARCA': 2, 'PMAR_DESCRICAO': 'BETA', 'PMAR_ATIVO': 'S'}]
    assert amb.estado.id_de('marcas', (1,)) == 1 and amb.estado.id_de('marcas', (2,)) == 2
    assert amb.estado.marca('marcas') == '20261202100000'
    assert amb.estado.assinatura('marcas') == amb.origem.assinatura('MARCAS')
    assert set(amb.estado.espelho('marcas')) == {(1,), (2,)}
    hist = amb.estado.historico()
    assert len(hist) == 4 and all(h['antes'] is None for h in hist)
    assert {(h['chave'], h['campo'], h['depois']) for h in hist} >= {((1,), 'PMAR_DESCRICAO', 'ACME')}


def test_segundo_ciclo_sem_mudanca_nao_abre_dbf(amb, monkeypatch):
    amb.gravar([_reg(1, 'ACME', '20261201100000')])
    amb.ciclo()

    def proibido(*a, **k):
        raise AssertionError('o DBF não deveria ser lido')
    monkeypatch.setattr(OrigemDbf, 'ler', proibido)
    monkeypatch.setattr('builtins.open', proibido)
    r = amb.ciclo()
    assert r.erro is None
    assert (r.lidos, r.alterados_origem, r.inseridos, r.atualizados, r.campos) == (0, 0, 0, 0, 0)


def test_so_carimbo_mudou_nao_grava(amb):
    amb.gravar([_reg(1, 'ACME', '20261201100000')])
    amb.ciclo()
    amb.sessao.comandos.clear()
    amb.gravar([_reg(1, 'ACME', '20261203100000')])
    r = amb.ciclo()
    assert r.erro is None and r.lidos == 1
    assert (r.inseridos, r.atualizados, r.campos) == (0, 0, 0)
    assert amb.sessao.comandos == []
    assert amb.estado.marca('marcas') == '20261203100000'


def test_mudou_um_campo_grava_so_ele(amb):
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261201100000')])
    amb.ciclo()
    amb.sessao.comandos.clear()
    amb.gravar([_reg(1, 'ACME NOVA', '20261203100000'), _reg(2, 'BETA', '20261201100000')])
    r = amb.ciclo()
    assert r.erro is None
    assert (r.inseridos, r.atualizados, r.campos) == (0, 1, 1)
    assert amb.sessao.comandos == [
        ('atualizar', TABELA, {'chave': {'ID_MARCA': 1}, 'campos': {'PMAR_DESCRICAO': 'ACME NOVA'}})]
    ultimo = amb.estado.historico(limite=1)[0]
    assert (ultimo['tabela'], ultimo['chave'], ultimo['campo']) == (TABELA, (1,), 'PMAR_DESCRICAO')
    assert (ultimo['antes'], ultimo['depois']) == ('ACME', 'ACME NOVA')


def test_mesmo_segundo_da_marca_entra(amb):
    amb.gravar([_reg(1, 'ACME', '20261201100000')])
    amb.ciclo(margem_s=0)
    assert amb.estado.marca('marcas') == '20261201100000'
    # outro registro gravado no mesmo segundo da marca, depois do ciclo anterior
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261201100000')])
    r = amb.ciclo(margem_s=0)
    assert r.erro is None and r.inseridos == 1
    assert [l['PMAR_DESCRICAO'] for l in amb.linhas()] == ['ACME', 'BETA']


def test_margem_le_registros_pouco_anteriores_a_marca(amb):
    amb.gravar([_reg(1, 'ACME', '20261201100000')])
    amb.ciclo(margem_s=120)
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261201095900'),
                _reg(3, 'VELHA', '20261201000000')])
    r = amb.ciclo(margem_s=120)
    assert r.lidos == 2 and r.inseridos == 1
    assert [l['PMAR_DESCRICAO'] for l in amb.linhas()] == ['ACME', 'BETA']


def test_simular_nao_grava_nem_avanca(amb):
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261202100000')])
    r = amb.ciclo(simular=True)
    assert r.simulado and r.erro is None
    assert (r.inseridos, r.campos) == (2, 4)
    assert amb.linhas() == []
    assert amb.estado.marca('marcas') is None and amb.estado.assinatura('marcas') is None
    assert amb.estado.ids('marcas') == {} and amb.estado.espelho('marcas') == {}
    assert amb.estado.historico() == []


def test_erro_no_meio_desfaz(amb):
    inseridos = []

    def falhar(operacao, tabela, dados):
        if operacao == 'inserir':
            inseridos.append(dados)
            return len(inseridos) == 2
        return False
    amb.sessao.falhar_em = falhar
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261202100000')])
    r = amb.ciclo()
    assert r.erro and 'falha simulada' in r.erro
    assert amb.linhas() == []
    assert amb.estado.marca('marcas') is None and amb.estado.assinatura('marcas') is None
    assert amb.estado.ids('marcas') == {} and amb.estado.historico() == []


def test_apagado_no_upsystem_nao_volta(amb):
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261201100000')])
    amb.ciclo()
    amb.sessao.excluir(TABELA, {'ID_MARCA': 1})  # usuário apagou no UpSystem
    amb.sessao.commit()
    amb.sessao.comandos.clear()
    amb.gravar([_reg(1, 'ACME NOVA', '20261203100000'), _reg(2, 'BETA', '20261201100000')])
    r = amb.ciclo()
    assert r.erro is None
    assert (r.inseridos, r.atualizados) == (0, 0)
    assert r.avisos == ['Registro 1 apagado no UpSystem: não recriado']
    assert amb.sessao.comandos == []
    assert [l['ID_MARCA'] for l in amb.linhas()] == [2]
    # completa também não recria
    r = amb.ciclo(completa=True)
    assert r.inseridos == 0 and [l['ID_MARCA'] for l in amb.linhas()] == [2]


def test_completa_corrige_mudanca_feita_no_upsystem(amb):
    amb.gravar([_reg(1, 'ACME', '20261201100000')])
    amb.ciclo()
    amb.sessao.atualizar(TABELA, {'ID_MARCA': 1}, {'PMAR_DESCRICAO': 'MEXIDA'})
    amb.sessao.commit()
    assert amb.ciclo().lidos == 0  # assinatura igual
    r = amb.ciclo(completa=True)
    assert r.alterados_origem == 1 and r.atualizados == 1
    assert amb.linhas()[0]['PMAR_DESCRICAO'] == 'ACME'


def test_id_sugerido_ocupado_usa_maior_mais_um(amb):
    amb.sessao = SessaoMemoria(tabelas={TABELA: [{'ID_MARCA': 2, 'PMAR_DESCRICAO': 'DO CLIENTE'},
                                                 {'ID_MARCA': 5, 'PMAR_DESCRICAO': 'OUTRA'}]},
                               chaves={TABELA: ['ID_MARCA']})
    # o 2 (ocupado) vem antes do 6, cujo código é justamente o maior+1 (5+1): o 6 mantém código = ID
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261201100000'),
                _reg(6, 'GAMA', '20261201100000')])
    r = amb.ciclo()
    assert r.erro is None and r.inseridos == 3
    assert amb.estado.ids('marcas') == {(1,): 1, (2,): 7, (6,): 6}
    assert {l['ID_MARCA']: l['PMAR_DESCRICAO'] for l in amb.linhas()} == {
        1: 'ACME', 2: 'DO CLIENTE', 5: 'OUTRA', 6: 'GAMA', 7: 'BETA'}


def test_desejados_do_preset_pode_devolver_mais_chaves(amb, monkeypatch):
    regras = amb.preset.regras
    vistos = []

    def desejados(ent, ctx, alterados):
        vistos.append(set(alterados))
        regs = {**{k: {'CODIGO': k[0], 'DESCRICAO': v['DESCRICAO']} for k, v in ctx.espelho('marcas').items()},
                **ctx.registros('marcas')}
        return {k: {'PMAR_DESCRICAO': r['DESCRICAO'] + '*', 'PMAR_ATIVO': 'S'} for k, r in regs.items()}
    monkeypatch.setattr(regras, 'desejados', desejados, raising=False)
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261201100000')])
    amb.ciclo()
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261201100000'),
                _reg(3, 'GAMA', '20261203100000')])
    r = amb.ciclo(margem_s=0)
    assert vistos[-1] == {(3,)}
    assert r.inseridos == 1 and r.atualizados == 0  # chaves extras iguais não gravam
    assert [l['PMAR_DESCRICAO'] for l in amb.linhas()] == ['ACME*', 'BETA*', 'GAMA*']


def test_tabela_destino_lista_nao_implementada(amb):
    ent = amb.preset.entidades['marcas']
    ent.tabela_destino = [TABELA, 'OUTRA']
    amb.gravar([_reg(1, 'ACME', '20261201100000')])
    with pytest.raises(NotImplementedError):
        amb.ciclo()


def test_erro_na_assinatura_nao_propaga(amb, monkeypatch):
    def falhar(self, tabela):
        raise OSError('arquivo inacessível')
    monkeypatch.setattr(OrigemDbf, 'assinatura', falhar)
    r = amb.ciclo()
    assert r.erro == 'arquivo inacessível'
    assert (r.lidos, r.inseridos) == (0, 0)


def test_falha_no_estado_depois_do_commit(amb, monkeypatch):
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261202100000')])

    def falhar(lote):
        raise RuntimeError('disco cheio')
    monkeypatch.setattr(amb.estado, 'aplicar', falhar)
    r = amb.ciclo()
    assert r.erro == ('Destino gravado, mas o estado local não foi atualizado: disco cheio. '
                      'O próximo ciclo religa o que já foi gravado.')
    assert (r.inseridos, r.campos) == (2, 4)
    assert amb.estado.gravando() == {'marcas': {'marcas'}}  # o próximo ciclo sabe que pode haver registro sem estado
    amb.sessao.rollback()  # o commit já valeu
    assert [l['ID_MARCA'] for l in amb.linhas()] == [1, 2]
    assert amb.estado.marca('marcas') is None


def test_ciclo_seguinte_religa_o_que_o_destino_ja_tinha(amb, monkeypatch):
    """Sem ID sugerido (= código), o ciclo depois da falha daria MAX+1 e duplicaria; a recuperação liga as
    identidades que o banco já tem e só atualiza."""
    amb.preset = replace(amb.preset, entidades={
        'marcas': replace(amb.preset.entidades['marcas'], id_sugerido=False)})
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261202100000')])
    real = amb.estado.aplicar

    def falhar(lote):
        raise RuntimeError('disco cheio')
    monkeypatch.setattr(amb.estado, 'aplicar', falhar)
    assert amb.ciclo().erro is not None
    monkeypatch.setattr(amb.estado, 'aplicar', real)

    r = amb.ciclo()
    assert r.erro is None
    assert r.avisos == ['recuperando ciclo interrompido: 2 identidades religadas']
    assert (r.inseridos, r.atualizados) == (0, 0)
    assert [l['ID_MARCA'] for l in amb.linhas()] == [1, 2]  # nada duplicado
    assert amb.estado.id_de('marcas', (1,)) == 1 and amb.estado.id_de('marcas', (2,)) == 2
    assert amb.estado.gravando() == {}


def test_marcador_sem_commit_no_destino_so_e_limpo(amb):
    """Processo morto entre o marcador e o commit do destino: o banco não tem nada; a recuperação não religa
    nada, limpa o marcador e o ciclo grava normalmente, sem duplicar."""
    amb.preset = replace(amb.preset, entidades={
        'marcas': replace(amb.preset.entidades['marcas'], id_sugerido=False)})
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261202100000')])
    amb.estado.marcar_gravando('marcas', {'marcas'})
    r = amb.ciclo()
    assert r.erro is None and r.avisos == []
    assert r.inseridos == 2
    assert [l['ID_MARCA'] for l in amb.linhas()] == [1, 2]
    assert amb.estado.gravando() == {}
    assert amb.ciclo().inseridos == 0


def test_constante_preenche_coluna_da_chave_composta(amb):
    amb.preset = carregar_preset(PRESETS / 'teste', {'entidades': {'marcas': {'novos_campos': [
        {'destino': 'PMAR_EMPRESA', 'origem': None, 'conversao': 'constante', 'params': {'valor': 1},
         'regra': 'so_inclusao'}]}}})
    ent = amb.preset.entidades['marcas']
    ent.chave_destino = ['PMAR_EMPRESA', 'ID_MARCA']
    amb.sessao = SessaoMemoria(tabelas={TABELA: [{'PMAR_EMPRESA': 2, 'ID_MARCA': 1, 'PMAR_DESCRICAO': 'OUTRA'}]},
                               chaves={TABELA: ['PMAR_EMPRESA', 'ID_MARCA']})
    amb.gravar([_reg(1, 'ACME', '20261201100000')])
    r = amb.ciclo()
    assert r.erro is None and r.inseridos == 1
    assert {'PMAR_EMPRESA': 1, 'ID_MARCA': 2, 'PMAR_DESCRICAO': 'ACME', 'PMAR_ATIVO': 'S'} in amb.linhas()
    amb.sessao.comandos.clear()
    amb.gravar([_reg(1, 'ACME NOVA', '20261203100000')])
    r = amb.ciclo()
    assert r.erro is None and r.atualizados == 1
    assert amb.sessao.comandos == [('atualizar', TABELA, {'chave': {'PMAR_EMPRESA': 1, 'ID_MARCA': 2},
                                                          'campos': {'PMAR_DESCRICAO': 'ACME NOVA'}})]


def test_desejados_que_chama_ctx_id_ainda_insere(amb, monkeypatch):
    def desejados(ent, ctx, alterados):
        saida = {}
        for k in alterados:
            ident = ctx.id('marcas', k, k[0], TABELA, 'ID_MARCA')
            saida[k] = {'PMAR_DESCRICAO': f'{ctx.registros("marcas")[k]["DESCRICAO"]} #{ident}',
                        'PMAR_ATIVO': 'S'}
        return saida
    monkeypatch.setattr(amb.preset.regras, 'desejados', desejados, raising=False)
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261201100000')])
    r = amb.ciclo()
    assert r.erro is None and r.inseridos == 2 and r.avisos == []
    assert [(l['ID_MARCA'], l['PMAR_DESCRICAO']) for l in amb.linhas()] == [(1, 'ACME #1'), (2, 'BETA #2')]
    assert amb.estado.ids('marcas') == {(1,): 1, (2,): 2}


def _preset_chave_natural(pasta: Path):
    """Preset com uma entidade de chave natural (a sigla vem da origem, sem ID gerado)."""
    pasta.mkdir()
    (pasta / 'preset.json').write_text('{"nome": "chave natural"}', encoding='utf-8')
    (pasta / 'regras.py').write_text('', encoding='utf-8')
    (pasta / 'mapeamento.json').write_text(json.dumps({'unidades': {
        'tabela_origem': 'UNIDADES', 'chave_origem': ['SIMBOLO'], 'campo_alteracao': 'DT_UPGRADE',
        'tabela_destino': 'TB_UNIDADE_MEDIDA', 'chave_destino': ['UN_SIGLA'], 'id_gerado': False,
        'campos': [
            {'destino': 'UN_SIGLA', 'origem': 'SIMBOLO', 'regra': 'origem_prevalece'},
            {'destino': 'UN_DESCRICAO', 'origem': 'DESCRICAO', 'regra': 'so_inclusao'}]}}),
        encoding='utf-8')
    return carregar_preset(pasta)


def test_chave_natural_sem_id_gerado(tmp_path):
    preset = _preset_chave_natural(tmp_path / 'preset')
    assert preset.entidades['unidades'].id_gerado is False
    assert carregar_preset(PRESETS / 'teste').entidades['marcas'].id_gerado is True  # padrão
    pasta = tmp_path / 'dbf'
    pasta.mkdir()
    campos = [('SIMBOLO', 'C', 6), ('DESCRICAO', 'C', 30), ('DT_UPGRADE', 'C', 14)]
    gravar_dbf(pasta / 'UNIDADES.DBF', campos, [
        {'SIMBOLO': 'UN', 'DESCRICAO': 'UNIDADE AUTOSYS', 'DT_UPGRADE': '20261201100000'},
        {'SIMBOLO': 'KU', 'DESCRICAO': 'KIT USO', 'DT_UPGRADE': '20261201100000'}])
    tabela = 'TB_UNIDADE_MEDIDA'
    sessao = SessaoMemoria(tabelas={tabela: [{'UN_SIGLA': 'UN', 'UN_DESCRICAO': 'UNIDADE'}]},
                           chaves={tabela: ['UN_SIGLA']})
    estado = Estado(tmp_path / 'estado.db')
    try:
        r = sincronizar_entidade(preset, 'unidades', OrigemDbf(pasta), sessao, estado)
        assert r.erro is None and (r.inseridos, r.atualizados) == (1, 0)
        # a existente mantém a descrição (só na inclusão); a nova entra com a sigla da origem
        assert sorted(sessao.tabelas[tabela], key=lambda l: l['UN_SIGLA']) == [
            {'UN_SIGLA': 'KU', 'UN_DESCRICAO': 'KIT USO'}, {'UN_SIGLA': 'UN', 'UN_DESCRICAO': 'UNIDADE'}]
        assert estado.ids('unidades') == {}  # chave natural: nenhum ID ligado

        # apagada no UpSystem: com chave natural não há "apagado"; volta a ser incluída
        sessao.tabelas[tabela] = [l for l in sessao.tabelas[tabela] if l['UN_SIGLA'] != 'KU']
        sessao.commit()
        r = sincronizar_entidade(preset, 'unidades', OrigemDbf(pasta), sessao, estado, completa=True)
        assert r.erro is None and r.avisos == [] and (r.inseridos, r.atualizados) == (1, 0)
        assert {'UN_SIGLA': 'KU', 'UN_DESCRICAO': 'KIT USO'} in sessao.tabelas[tabela]
    finally:
        estado.close()



def test_chave_repetida_com_leitura_completa_fica_estavel(amb):
    """Chave repetida na origem: vale sempre o último registro do arquivo, mesmo que o primeiro seja o
    mais novo (a leitura pela marca d'água decodificaria só ele), e sai um aviso por entidade."""
    amb.preset.entidades['marcas'].leitura_completa = True
    registros = [_reg(1, 'GERAL', '20261203100000'), _reg(2, 'BETA', '20261201100000'),
                 _reg(1, 'BALANCA', '20261201100000'), _reg(1, 'VAZIO', '20261201100000')]
    amb.gravar(registros)
    r = amb.ciclo()
    assert r.erro is None and r.inseridos == 2
    assert r.avisos == ['marcas: 1 código repetido na origem (1); vale o último registro']
    assert [l['PMAR_DESCRICAO'] for l in amb.linhas()] == ['VAZIO', 'BETA']
    amb.gravar(registros)  # assinatura nova, mesmos dados
    r = amb.ciclo()
    assert r.erro is None and (r.inseridos, r.atualizados) == (0, 0)
    assert r.lidos == 2  # as duas chaves: a pela marca d'água leria só a 1 (GERAL)
    assert [l['PMAR_DESCRICAO'] for l in amb.linhas()] == ['VAZIO', 'BETA']


# ---------------------------------------------------------------- uma entidade, várias tabelas
_REGRAS_PESSOAS = '''
def campos_lidos(ent):
    return ['CODIGO', 'NOME', 'OBS', 'LIGAR', 'SO_P', 'DT_UPGRADE']


def desejados(ent, ctx, alterados):
    saida = {}
    for chave in sorted(alterados):
        r = ctx.registros(ent.nome)[chave]
        if r['LIGAR']:
            ctx.ligar(ent.nome, chave, r['LIGAR'])
        linhas = {'TB_P': {'P_NOME': r['NOME'], 'P_GUID': 'G%d' % chave[0]},
                  'TB_C': {'C_EMP': 1, 'C_OBS': r['OBS']}}
        if r['SO_P']:
            del linhas['TB_C']
        saida[chave] = linhas
    return saida
'''
CAMPOS_PESSOAS = [('CODIGO', 'N', 6), ('NOME', 'C', 30), ('OBS', 'C', 30), ('LIGAR', 'N', 6), ('SO_P', 'L', 1),
                  ('DT_UPGRADE', 'C', 14)]
CHAVES_PESSOAS = {'TB_P': ['P_ID'], 'TB_C': ['C_EMP', 'C_P']}


def _criar_pessoas(tmp_path):
    pasta = tmp_path / 'preset'
    pasta.mkdir()
    (pasta / 'preset.json').write_text('{"nome": "pessoas"}', encoding='utf-8')
    (pasta / 'regras.py').write_text(_REGRAS_PESSOAS, encoding='utf-8')
    (pasta / 'mapeamento.json').write_text(json.dumps({'pessoas': {
        'tabela_origem': 'PESSOAS', 'chave_origem': ['CODIGO'], 'campo_alteracao': 'DT_UPGRADE',
        'tabela_destino': ['TB_P', 'TB_C'], 'chave_destino': CHAVES_PESSOAS, 'id_sugerido': False,
        'campos': [
            {'destino': 'TB_P.P_NOME', 'origem': None, 'regra': 'origem_prevalece'},
            {'destino': 'TB_P.P_GUID', 'origem': None, 'regra': 'so_inclusao'},
            {'destino': 'TB_C.C_OBS', 'origem': None, 'regra': 'origem_prevalece'}]}}), encoding='utf-8')
    (tmp_path / 'dbf').mkdir()

    class Amb:
        preset = carregar_preset(pasta)
        origem = OrigemDbf(tmp_path / 'dbf')
        estado = Estado(tmp_path / 'estado.db')
        sessao = SessaoMemoria(tabelas={'TB_P': [{'P_ID': 7, 'P_NOME': 'DE ANTES'}]}, chaves=CHAVES_PESSOAS)
        _mtime = 1_700_000_000

        def gravar(self, registros):
            regs = [{'LIGAR': None, 'SO_P': False, 'OBS': '', 'DT_UPGRADE': '20261201100000', **r}
                    for r in registros]
            caminho = gravar_dbf(tmp_path / 'dbf' / 'PESSOAS.DBF', CAMPOS_PESSOAS, regs)
            Amb._mtime += 10
            os.utime(caminho, (Amb._mtime, Amb._mtime))

        def ciclo(self, **kw):
            return sincronizar_entidade(self.preset, 'pessoas', self.origem, self.sessao, self.estado, **kw)

        def tabela(self, nome):
            return sorted(self.sessao.tabelas.get(nome, []), key=lambda l: tuple(l[c] for c in CHAVES_PESSOAS[nome]))

    a = Amb()
    yield a
    a.estado.close()


@pytest.fixture
def pessoas(tmp_path):
    yield from _criar_pessoas(tmp_path)


def test_varias_tabelas_mapeamento():
    ent = carregar_preset(PRESETS / 'teste').entidades['marcas']
    assert ent.id_sugerido is True  # padrão


def test_varias_tabelas_inclui_nas_duas(pessoas):
    ent = pessoas.preset.entidades['pessoas']
    assert ent.chave_destino == CHAVES_PESSOAS and ent.id_sugerido is False
    pessoas.gravar([{'CODIGO': 2, 'NOME': 'ANA', 'OBS': 'X'}, {'CODIGO': 1, 'NOME': 'BIA', 'OBS': 'Y'}])
    r = pessoas.ciclo()
    assert r.erro is None and (r.inseridos, r.atualizados) == (4, 0)  # linhas nas duas tabelas
    assert r.campos == 6
    # sem sugerido: maior+1 (7) na ordem do dict de desejados (código 1 antes do 2)
    assert pessoas.tabela('TB_P') == [{'P_ID': 7, 'P_NOME': 'DE ANTES'}, {'P_ID': 8, 'P_NOME': 'BIA', 'P_GUID': 'G1'},
                                      {'P_ID': 9, 'P_NOME': 'ANA', 'P_GUID': 'G2'}]
    assert pessoas.tabela('TB_C') == [{'C_EMP': 1, 'C_P': 8, 'C_OBS': 'Y'}, {'C_EMP': 1, 'C_P': 9, 'C_OBS': 'X'}]
    assert pessoas.estado.ids('pessoas') == {(1,): 8, (2,): 9}
    assert {(h['tabela'], h['chave'], h['campo']) for h in pessoas.estado.historico()} == {
        ('TB_P', (1,), 'P_NOME'), ('TB_P', (1,), 'P_GUID'), ('TB_C', (1,), 'C_OBS'),
        ('TB_P', (2,), 'P_NOME'), ('TB_P', (2,), 'P_GUID'), ('TB_C', (2,), 'C_OBS')}


def test_varias_tabelas_atualiza_so_a_secundaria(pessoas):
    pessoas.gravar([{'CODIGO': 1, 'NOME': 'BIA', 'OBS': 'Y'}])
    pessoas.ciclo()
    pessoas.sessao.comandos.clear()
    pessoas.gravar([{'CODIGO': 1, 'NOME': 'BIA', 'OBS': 'NOVA', 'DT_UPGRADE': '20261203100000'}])
    r = pessoas.ciclo()
    assert r.erro is None and (r.inseridos, r.atualizados, r.campos) == (0, 1, 1)
    assert pessoas.sessao.comandos == [('atualizar', 'TB_C', {'chave': {'C_EMP': 1, 'C_P': 8},
                                                              'campos': {'C_OBS': 'NOVA'}})]


def test_varias_tabelas_secundaria_ausente_inclui(pessoas):
    pessoas.gravar([{'CODIGO': 1, 'NOME': 'BIA', 'OBS': 'Y'}])
    pessoas.ciclo()
    pessoas.sessao.tabelas['TB_C'] = []
    pessoas.sessao.commit()
    pessoas.sessao.comandos.clear()
    r = pessoas.ciclo(completa=True)
    assert r.erro is None and r.avisos == [] and (r.inseridos, r.atualizados) == (1, 0)
    assert pessoas.sessao.comandos == [('inserir', 'TB_C', {'C_EMP': 1, 'C_P': 8, 'C_OBS': 'Y'})]


def test_varias_tabelas_principal_apagada_nao_recria(pessoas):
    pessoas.gravar([{'CODIGO': 1, 'NOME': 'BIA', 'OBS': 'Y'}])
    pessoas.ciclo()
    pessoas.sessao.tabelas['TB_P'] = [l for l in pessoas.sessao.tabelas['TB_P'] if l['P_ID'] != 8]
    pessoas.sessao.commit()
    pessoas.sessao.comandos.clear()
    r = pessoas.ciclo(completa=True)
    assert r.erro is None and r.avisos == ['Registro 1 apagado no UpSystem: não recriado']
    assert pessoas.sessao.comandos == []


def test_varias_tabelas_tabela_fora_do_dict_nao_e_tocada(pessoas):
    pessoas.gravar([{'CODIGO': 1, 'NOME': 'BIA', 'SO_P': True}])
    r = pessoas.ciclo()
    assert r.erro is None and r.inseridos == 1 and pessoas.tabela('TB_C') == []


def test_ligar_reaproveita_id(pessoas):
    pessoas.gravar([{'CODIGO': 1, 'NOME': 'BIA', 'OBS': 'Y', 'LIGAR': 7}, {'CODIGO': 2, 'NOME': 'ANA'}])
    r = pessoas.ciclo()
    assert r.erro is None and (r.inseridos, r.atualizados) == (3, 1)
    # a pessoa 7 já existia: atualizada (só o que a regra permite) e ganha a linha secundária
    assert pessoas.tabela('TB_P') == [{'P_ID': 7, 'P_NOME': 'BIA'}, {'P_ID': 8, 'P_NOME': 'ANA', 'P_GUID': 'G2'}]
    assert pessoas.tabela('TB_C') == [{'C_EMP': 1, 'C_P': 7, 'C_OBS': 'Y'}, {'C_EMP': 1, 'C_P': 8, 'C_OBS': ''}]
    assert pessoas.estado.ids('pessoas') == {(1,): 7, (2,): 8}


def test_ligar_vale_para_id_conhecido_e_ids_ligados(tmp_path):
    from sincronizador.motor.contexto import Contexto
    estado = Estado(tmp_path / 'estado.db')
    try:
        lote = estado.novo_lote('x')
        lote.ligar_id('x', (9,), 3)
        estado.aplicar(lote)
        lote = estado.novo_lote('x')
        ctx = Contexto(None, SessaoMemoria(), {}, estado, lote, 'x', {}, {})
        ctx.ligar('x', (1,), 50)
        assert ctx.id_conhecido('x', (1,)) == 50 and ctx.id('x', (1,)) == 50
        assert ctx.ids_ligados('x') == {3, 50}
        ctx.cache['a'] = 1
        assert ctx.cache == {'a': 1}
        estado.aplicar(lote)
        assert estado.ids('x') == {(9,): 3, (1,): 50}
    finally:
        estado.close()


def test_varias_tabelas_sem_desejados_nao_implementada(pessoas, monkeypatch):
    monkeypatch.delattr(pessoas.preset.regras, 'desejados')
    pessoas.gravar([{'CODIGO': 1, 'NOME': 'BIA'}])
    with pytest.raises(NotImplementedError):
        pessoas.ciclo()


# ---------------------------------------------------------------- registro auxiliar (ctx.garantir)
def test_garantir_inclui_uma_vez_e_devolve_o_id(tmp_path):
    from sincronizador.motor.contexto import Contexto
    estado = Estado(tmp_path / 'estado.db')
    chave = ['PMAR_EMPRESA', 'PMAR_ID']
    sessao = SessaoMemoria(tabelas={'TB_PROD_MARCA': [{'PMAR_EMPRESA': 1, 'PMAR_ID': 781, 'PMAR_DESCRICAO': 'X'}]},
                           chaves={'TB_PROD_MARCA': chave})
    try:
        lote = estado.novo_lote('produtos')
        ctx = Contexto(None, sessao, {}, estado, lote, 'produtos', {}, {})
        linha = {'PMAR_EMPRESA': 1, 'PMAR_DESCRICAO': 'CIAMEDE'}
        assert ctx.garantir('marcas', ('T', 'CIAMEDE'), 'TB_PROD_MARCA', chave, linha) == 782
        # a mesma identidade no mesmo ciclo: o mesmo ID, sem incluir de novo
        assert ctx.garantir('marcas', ('T', 'CIAMEDE'), 'TB_PROD_MARCA', chave, linha) == 782
        assert sessao.comandos == [('inserir', 'TB_PROD_MARCA',
                                    {'PMAR_EMPRESA': 1, 'PMAR_DESCRICAO': 'CIAMEDE', 'PMAR_ID': 782})]
        assert (ctx.inseridos, ctx.campos) == (1, 3)
        assert linha == {'PMAR_EMPRESA': 1, 'PMAR_DESCRICAO': 'CIAMEDE'}  # a linha do chamador não muda
        estado.aplicar(lote)
        assert estado.ids('marcas') == {('T', 'CIAMEDE'): 782}
        assert {(h['tabela'], h['chave'], h['campo'], h['antes'], h['depois']) for h in estado.historico()} == {
            ('TB_PROD_MARCA', ('T', 'CIAMEDE'), 'PMAR_EMPRESA', None, 1),
            ('TB_PROD_MARCA', ('T', 'CIAMEDE'), 'PMAR_DESCRICAO', None, 'CIAMEDE'),
            ('TB_PROD_MARCA', ('T', 'CIAMEDE'), 'PMAR_ID', None, 782)}

        # ciclo seguinte: o ID vem do estado, nada é incluído
        sessao.comandos.clear()
        ctx = Contexto(None, sessao, {}, estado, estado.novo_lote('produtos'), 'produtos', {}, {})
        assert ctx.garantir('marcas', ('T', 'CIAMEDE'), 'TB_PROD_MARCA', chave, linha) == 782
        assert sessao.comandos == [] and ctx.inseridos == 0
    finally:
        estado.close()


def test_garantir_conta_no_resultado_do_ciclo(amb, monkeypatch):
    def desejados(ent, ctx, alterados):
        ctx.garantir('aux', ('T', 'NOVA'), 'TB_AUX', ['AUX_ID'], {'AUX_NOME': 'NOVA'})
        return {k: {'PMAR_DESCRICAO': r['DESCRICAO'], 'PMAR_ATIVO': 'S'}
                for k, r in ctx.registros('marcas').items() if k in alterados}
    monkeypatch.setattr(amb.preset.regras, 'desejados', desejados, raising=False)
    amb.gravar([_reg(1, 'ACME', '20261201100000')])
    r = amb.ciclo()
    assert r.erro is None and (r.inseridos, r.campos) == (2, 4)
    assert amb.sessao.tabelas['TB_AUX'] == [{'AUX_NOME': 'NOVA', 'AUX_ID': 1}]
    assert amb.estado.ids('aux') == {('T', 'NOVA'): 1}


# ---------------------------------------------------------------- leitura do destino em bloco
def _carga_pessoas(pessoas, limite, monkeypatch):
    """Três ciclos de 40 pessoas (inclusão, mudança com linhas apagadas no destino, completa) com o limite
    da leitura em bloco dado; devolve os resultados, as tabelas e as leituras feitas por ciclo."""
    import sincronizador.motor.contexto as contexto
    monkeypatch.setattr(contexto, 'LIMITE_EM_BLOCO', limite)
    leituras: list[list] = []
    ler = pessoas.sessao.ler

    def espiar(tabela, chave, colunas=None, filtro=None):
        leituras[-1].append((tabela, dict(filtro or {})))
        return ler(tabela, chave, colunas, filtro)
    pessoas.sessao.ler = espiar
    regs = [{'CODIGO': c, 'NOME': f'P{c}', 'OBS': f'O{c}'} for c in range(1, 41)]
    resultados = []
    leituras.append([])
    pessoas.gravar(regs)
    resultados.append(pessoas.ciclo())
    # linha secundária apagada (volta), principal apagada (não volta), nome mudado na origem
    pessoas.sessao.tabelas['TB_C'] = [l for l in pessoas.sessao.tabelas['TB_C'] if l['C_P'] != 10]
    pessoas.sessao.tabelas['TB_P'] = [l for l in pessoas.sessao.tabelas['TB_P'] if l['P_ID'] != 11]
    pessoas.sessao.commit()
    leituras.append([])
    pessoas.gravar([{**r, 'NOME': r['NOME'] + '*', 'DT_UPGRADE': '20261203100000'} if r['CODIGO'] % 3 == 0 else r
                    for r in regs])
    resultados.append(pessoas.ciclo(completa=True))
    leituras.append([])
    resultados.append(pessoas.ciclo(completa=True))
    resumo = [(r.erro, r.inseridos, r.atualizados, r.campos, r.avisos) for r in resultados]
    return resumo, (pessoas.tabela('TB_P'), pessoas.tabela('TB_C')), leituras


def test_leitura_em_bloco_da_o_mesmo_resultado(tmp_path, monkeypatch):
    """Acima do limite de identidades, cada tabela é lida uma vez e consultada em memória; o resultado
    (gravações, contadores, avisos) é o mesmo da leitura por identidade."""
    saidas = {}
    for nome, limite in (('por_identidade', 10_000), ('em_bloco', 5)):
        (tmp_path / nome).mkdir()
        gerador = _criar_pessoas(tmp_path / nome)
        try:
            saidas[nome] = _carga_pessoas(next(gerador), limite, monkeypatch)
        finally:
            next(gerador, None)
    resumo, tabelas, _ = saidas['por_identidade']
    assert saidas['em_bloco'][:2] == (resumo, tabelas)
    assert resumo[0][:3] == (None, 80, 0)
    assert resumo[1][:3] == (None, 1, 13) and resumo[1][4] == ['Registro 4 apagado no UpSystem: não recriado']
    assert resumo[2][:3] == (None, 0, 0)
    # por identidade: uma leitura por identidade e tabela; em bloco: cada tabela lida uma vez por ciclo,
    # com as colunas constantes da chave (C_EMP) no filtro
    por_ident = saidas['por_identidade'][2]
    em_bloco = saidas['em_bloco'][2]
    assert sum(t == 'TB_P' and 'P_ID' in f for t, f in por_ident[0]) == 40
    for leituras in em_bloco:
        tabelas_lidas = [(t, f) for t, f in leituras if 'P_ID' not in f and 'C_P' not in f]
        assert ('TB_P', {}) in tabelas_lidas and ('TB_C', {'C_EMP': 1}) in tabelas_lidas
        assert not any('C_P' in f for _, f in leituras)
        assert sum(t == 'TB_P' and f == {} for t, f in leituras) == 1



def _espiar_leituras(sessao) -> list:
    leituras: list = []
    ler = sessao.ler

    def espiar(tabela, chave, colunas=None, filtro=None):
        leituras.append((tabela, dict(filtro or {})))
        return ler(tabela, chave, colunas, filtro)
    sessao.ler = espiar
    return leituras


def test_leitura_em_bloco_cadastro_com_id_sugerido(tmp_path, monkeypatch):
    """Uma tabela, ID sugerido = código: os IDs ocupados são lidos de uma vez (`ids_em_ordem`) e o sugerido
    ocupado cai em maior+1 do mesmo jeito; gravações e IDs iguais aos da leitura por identidade."""
    import sincronizador.motor.contexto as contexto
    saidas = {}
    for nome, limite in (('por_identidade', 10_000), ('em_bloco', 5)):
        monkeypatch.setattr(contexto, 'LIMITE_EM_BLOCO', limite)
        pasta = tmp_path / nome
        pasta.mkdir()
        estado = Estado(pasta / 'estado.db')
        # IDs 3 e 7 ocupados por marcas do usuário: os códigos 3 e 7 vão para maior+1
        sessao = SessaoMemoria(tabelas={TABELA: [{'ID_MARCA': 3, 'PMAR_DESCRICAO': 'U3'},
                                                 {'ID_MARCA': 7, 'PMAR_DESCRICAO': 'U7'}]},
                               chaves={TABELA: ['ID_MARCA']})
        leituras = _espiar_leituras(sessao)
        preset = carregar_preset(PRESETS / 'teste')
        origem = OrigemDbf(pasta)
        try:
            regs = [_reg(c, f'M{c}', '20261201100000') for c in range(1, 21)]
            gravar_dbf(pasta / 'MARCAS.DBF', CAMPOS, regs)
            r1 = sincronizar_entidade(preset, 'marcas', origem, sessao, estado)
            regs[4] = _reg(5, 'M5 NOVA', '20261203100000')
            caminho = gravar_dbf(pasta / 'MARCAS.DBF', CAMPOS, regs)
            os.utime(caminho, (1_800_000_000, 1_800_000_000))
            r2 = sincronizar_entidade(preset, 'marcas', origem, sessao, estado, completa=True)
            saidas[nome] = ([(r.erro, r.inseridos, r.atualizados, r.campos, r.avisos) for r in (r1, r2)],
                            sorted(sessao.tabelas[TABELA], key=lambda l: l['ID_MARCA']), estado.ids('marcas'),
                            leituras)
        finally:
            estado.close()
    resumo, tabela, ids, _ = saidas['por_identidade']
    assert saidas['em_bloco'][:3] == (resumo, tabela, ids)
    assert resumo == [(None, 20, 0, 40, []), (None, 0, 1, 1, [])]
    assert ids[(3,)] == 21 and ids[(7,)] == 22 and ids[(5,)] == 5
    em_bloco = saidas['em_bloco'][3]
    # cada ciclo: uma leitura dos IDs ocupados e uma da tabela, nenhuma por identidade
    assert em_bloco.count((TABELA, {})) == 4 and len(em_bloco) == 4
    assert len(saidas['por_identidade'][3]) > 40


def test_leitura_em_bloco_chave_natural(tmp_path, monkeypatch):
    """Chave natural (`id_gerado=False`) em bloco: o mesmo resultado da leitura por identidade."""
    import sincronizador.motor.contexto as contexto
    tabela = 'TB_UNIDADE_MEDIDA'
    campos = [('SIMBOLO', 'C', 6), ('DESCRICAO', 'C', 30), ('DT_UPGRADE', 'C', 14)]
    saidas = {}
    for nome, limite in (('por_identidade', 10_000), ('em_bloco', 3)):
        monkeypatch.setattr(contexto, 'LIMITE_EM_BLOCO', limite)
        raiz = tmp_path / nome
        raiz.mkdir()
        preset = _preset_chave_natural(raiz / 'preset')
        pasta = raiz / 'dbf'
        pasta.mkdir()
        gravar_dbf(pasta / 'UNIDADES.DBF', campos, [
            {'SIMBOLO': s, 'DESCRICAO': f'D {s}', 'DT_UPGRADE': '20261201100000'}
            for s in ('UN', 'KG', 'CX', 'PC', 'JG', 'LT')])
        sessao = SessaoMemoria(tabelas={tabela: [{'UN_SIGLA': 'UN', 'UN_DESCRICAO': 'UNIDADE'}]},
                               chaves={tabela: ['UN_SIGLA']})
        leituras = _espiar_leituras(sessao)
        estado = Estado(raiz / 'estado.db')
        try:
            r = sincronizar_entidade(preset, 'unidades', OrigemDbf(pasta), sessao, estado)
            saidas[nome] = ((r.erro, r.inseridos, r.atualizados, r.avisos),
                            sorted(sessao.tabelas[tabela], key=lambda l: l['UN_SIGLA']), leituras)
        finally:
            estado.close()
    assert saidas['em_bloco'][:2] == saidas['por_identidade'][:2]
    assert saidas['por_identidade'][0] == (None, 5, 0, [])
    assert saidas['em_bloco'][2] == [(tabela, {})]
    assert len(saidas['por_identidade'][2]) == 6


def test_falha_no_desfazer_nao_esconde_o_erro(amb):
    class Sessao(SessaoMemoria):
        def rollback(self):
            raise RuntimeError('conexão caiu')
    amb.sessao = Sessao(chaves={TABELA: ['ID_MARCA']},
                        falhar_em=lambda op, t, d: op == 'inserir' and d['ID_MARCA'] == 2)
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261202100000'), _reg(2, 'BETA', '20261202100000')])
    r = amb.ciclo()
    assert r.erro == 'falha simulada em inserir TB_PROD_MARCA (o desfazer também falhou: conexão caiu)'
    assert r.avisos == ['marcas: 1 código repetido na origem (2); vale o último registro']
    assert amb.estado.marca('marcas') is None


# ---------------------------------------------------------------- marca d'água no futuro (I5)
def test_marca_dagua_nao_passa_da_hora_do_inicio_da_leitura(amb):
    from datetime import datetime
    amb.gravar([_reg(1, 'ACME', '20991231235959'), _reg(2, 'BETA', '20261203100400'),
                _reg(3, 'GAMA', '20261203100000')])
    r = amb.ciclo(relogio=lambda: datetime(2026, 12, 3, 10, 0, 0))
    assert r.erro is None and r.inseridos == 3
    assert amb.estado.marca('marcas') == '20261203100000'
    # o de 4 min no futuro não conta (margem de 5 min); o de 2099, sim
    assert r.avisos == ['1 registro com data de alteração no futuro — conferir o relógio das estações']
    # o ciclo seguinte ainda lê o registro novo de 10:02 (a marca não pulou para 2099)
    amb.gravar([_reg(1, 'ACME', '20991231235959'), _reg(2, 'BETA', '20261203100400'),
                _reg(3, 'GAMA', '20261203100000'), _reg(4, 'DELTA', '20261203100200')])
    r = amb.ciclo(margem_s=0, relogio=lambda: datetime(2026, 12, 3, 10, 5, 0))
    assert r.erro is None and r.inseridos == 1
    assert amb.estado.marca('marcas') == '20261203100500'  # de novo a hora do início da leitura


def test_varios_registros_no_futuro_um_aviso(amb):
    from datetime import datetime
    amb.gravar([_reg(1, 'ACME', '20991231235959'), _reg(2, 'BETA', '20990101000000')])
    r = amb.ciclo(relogio=lambda: datetime(2026, 12, 3, 10, 0, 0))
    assert r.avisos == ['2 registros com data de alteração no futuro — conferir o relógio das estações']


# ---------------------------------------------------------------- isolamento por identidade (I6)
def test_erro_ao_montar_uma_identidade_pula_so_ela(amb, monkeypatch):
    def pmar_ativo(registro, parametros):
        if registro['CODIGO'] == 2:
            raise ValueError('valor estranho')
        return 'S'
    monkeypatch.setattr(amb.preset.regras, 'pmar_ativo', pmar_ativo)
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261202100000'),
                _reg(3, 'GAMA', '20261203100000')])
    r = amb.ciclo(margem_s=0)
    assert r.erro is None and r.inseridos == 2
    assert r.avisos == ['Registro 2 ignorado neste ciclo: valor estranho']
    assert [l['ID_MARCA'] for l in amb.linhas()] == [1, 3]
    assert set(amb.estado.espelho('marcas')) == {(1,), (3,)} and amb.estado.id_de('marcas', (2,)) is None
    assert amb.estado.marca('marcas') == '20261202100000'  # não passa do 2 (de 02/12): ele volta no próximo ciclo
    monkeypatch.setattr(amb.preset.regras, 'pmar_ativo', lambda registro, parametros: 'S')
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261202100000'),
                _reg(3, 'GAMA', '20261203100000'), _reg(4, 'DELTA', '20261201000000')])
    r = amb.ciclo(margem_s=0)
    assert r.erro is None and r.inseridos == 1  # o 4 é anterior à marca: só o 2 volta
    assert [l['ID_MARCA'] for l in amb.linhas()] == [1, 2, 3]


def test_registro_recusado_pelo_banco_pula_so_ele(amb):
    amb.sessao.recusar_em = lambda op, tabela, dados: op == 'inserir' and dados['ID_MARCA'] == 2
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261202100000'),
                _reg(3, 'GAMA', '20261201100000')])
    r = amb.ciclo(margem_s=0)
    assert r.erro is None and (r.inseridos, r.campos) == (2, 4)
    assert r.avisos == ['Registro 2 ignorado neste ciclo: TB_PROD_MARCA recusou o registro (simulado)']
    assert [l['ID_MARCA'] for l in amb.linhas()] == [1, 3]
    assert amb.estado.id_de('marcas', (2,)) is None and (2,) not in amb.estado.espelho('marcas')
    assert {h['chave'] for h in amb.estado.historico()} == {(1,), (3,)}
    amb.sessao.recusar_em = None
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261202100000'),
                _reg(3, 'GAMA', '20261201100000')])
    r = amb.ciclo(margem_s=0)
    assert r.erro is None and r.inseridos == 1 and amb.estado.id_de('marcas', (2,)) == 2


def test_falha_de_conexao_ainda_derruba_a_entidade(amb):
    amb.sessao.falhar_em = lambda op, tabela, dados: op == 'inserir' and dados['ID_MARCA'] == 2
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261202100000')])
    r = amb.ciclo()
    assert r.erro and amb.linhas() == [] and amb.estado.ids('marcas') == {}


# ---------------------------------------------------------------- registro que some da origem (I7)
def test_leitura_completa_tira_do_espelho_o_que_sumiu(amb):
    """2 de 20 (10%, não mais): saem do espelho; o cadastro no UpSystem fica."""
    todos = [_reg(i, f'M{i}', '20261201100000') for i in range(1, 21)]
    amb.gravar(todos)
    amb.ciclo()
    amb.gravar([r for r in todos if r['CODIGO'] not in (2, 3)])
    r = amb.ciclo()  # incremental: não sabe o que sumiu
    assert r.avisos == [] and len(amb.estado.espelho('marcas')) == 20
    r = amb.ciclo(completa=True)
    assert r.erro is None and r.avisos == ['2 registros sumiram da origem']
    assert set(amb.estado.espelho('marcas')) == {(i,) for i in range(1, 21)} - {(2,), (3,)}
    assert len(amb.linhas()) == 20  # o cadastro no UpSystem nunca é apagado
    assert amb.estado.id_de('marcas', (2,)) == 2


# ---------------------------------------------------------------- segunda onda: recuperação (N1, N3, N4)
def _interromper(amb, monkeypatch):
    """Commit no destino e falha no `aplicar`: o marcador fica e o estado não sabe dos registros."""
    real = amb.estado.aplicar

    def falhar(lote):
        raise RuntimeError('disco cheio')
    monkeypatch.setattr(amb.estado, 'aplicar', falhar)
    assert amb.ciclo().erro is not None
    monkeypatch.setattr(amb.estado, 'aplicar', real)
    amb.sessao.comandos.clear()


def test_recuperacao_que_falha_mantem_o_marcador_e_nao_grava(amb, monkeypatch):
    amb.preset = replace(amb.preset, entidades={
        'marcas': replace(amb.preset.entidades['marcas'], id_sugerido=False)})
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261202100000')])
    _interromper(amb, monkeypatch)
    original = amb.preset.regras.identificar

    def quebrar(*a, **k):
        raise OSError('rede caiu')
    monkeypatch.setattr(amb.preset.regras, 'identificar', quebrar)
    r = amb.ciclo()
    assert r.erro == ('recuperação do ciclo interrompido falhou: rede caiu; nada foi gravado, tenta de novo no '
                      'próximo ciclo')
    assert amb.sessao.comandos == [] and r.inseridos == 0
    assert amb.estado.gravando() == {'marcas': {'marcas'}}
    monkeypatch.setattr(amb.preset.regras, 'identificar', original)
    r = amb.ciclo()
    assert r.erro is None and (r.inseridos, r.atualizados) == (0, 0)
    assert [l['ID_MARCA'] for l in amb.linhas()] == [1, 2]
    assert amb.estado.gravando() == {}


def test_marcador_gravado_antes_do_commit_do_destino(amb, monkeypatch):
    vistos = []
    real = amb.sessao.commit

    def commit():
        vistos.append(amb.estado.gravando())
        real()
    monkeypatch.setattr(amb.sessao, 'commit', commit)
    amb.gravar([_reg(1, 'ACME', '20261201100000')])
    assert amb.ciclo().erro is None
    assert vistos == [{'marcas': {'marcas'}}]
    assert amb.estado.gravando() == {}


def test_avisos_da_recuperacao_chegam_ao_resultado(amb, monkeypatch):
    amb.gravar([_reg(1, 'ACME', '20261201100000')])
    lote = amb.estado.novo_lote('outro')
    lote.ligar_id('marcas', (1,), 7)
    amb.estado.aplicar(lote)
    amb.estado.marcar_gravando('marcas', {'marcas'})
    monkeypatch.setattr(amb.preset.regras, 'identificar', lambda s, o, p, avisos=None: [('marcas', (1,), 3)])
    r = amb.ciclo()
    assert 'marcas 1: o banco está no ID 3, mas o estado já o liga ao 7; mantido o do estado' in r.avisos
    assert amb.estado.gravando() == {}


def test_preset_sem_identificar_com_ciclo_interrompido_nao_grava(amb, monkeypatch):
    monkeypatch.delattr(amb.preset.regras, 'identificar')
    amb.gravar([_reg(1, 'ACME', '20261201100000')])
    amb.estado.marcar_gravando('marcas', {'marcas'})
    r = amb.ciclo()
    assert r.erro == ("ciclo interrompido em marcas e o preset não sabe religar os cadastros; não é seguro gravar "
                      "— conferir o banco e limpar com 'ciclo <perfil> --religar marcas'")
    assert amb.linhas() == [] and amb.estado.gravando() == {'marcas': {'marcas'}}


def test_entidade_sem_identidades_so_limpa_o_marcador(amb, monkeypatch):
    """Sem ID gerado e sem auxiliares no marcador: não há o que religar; `identificar` nem é chamado."""
    amb.preset = replace(amb.preset, entidades={
        'marcas': replace(amb.preset.entidades['marcas'], id_gerado=False)})

    def proibido(*a, **k):
        raise AssertionError('identificar não deveria rodar')
    monkeypatch.setattr(amb.preset.regras, 'identificar', proibido)
    amb.gravar([_reg(1, 'ACME', '20261201100000')])
    amb.estado.marcar_gravando('marcas', set())
    amb.ciclo()  # o preset de teste não mapeia ID_MARCA sem ID gerado; importa só a recuperação
    assert amb.estado.gravando() == {}


# ---------------------------------------------------------------- N6: o que sumiu, com cautela
def test_leitura_curta_nao_tira_nada_do_espelho(amb):
    amb.gravar([_reg(i, f'M{i}', '20261201100000') for i in range(1, 21)])
    amb.ciclo()
    caminho = amb.pasta / 'MARCAS.DBF'
    dados = caminho.read_bytes()
    caminho.write_bytes(dados[:-(51 * 3 + 1)])  # cabeçalho diz 20; o arquivo tem 17
    r = amb.ciclo(completa=True)
    assert r.erro is None
    assert r.avisos == ['MARCAS: o arquivo tem menos registros que o cabeçalho indica (leitura incompleta); '
                        'nada foi tirado do espelho']
    assert len(amb.estado.espelho('marcas')) == 20


def test_muitos_sumidos_so_avisam(amb):
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261201100000'),
                _reg(3, 'GAMA', '20261201100000')])
    amb.ciclo()
    amb.gravar([_reg(1, 'ACME', '20261201100000')])
    r = amb.ciclo(completa=True)
    assert r.avisos == ['2 registros sumiriam da origem (mais de 10% dos 3 conhecidos); nada foi tirado do espelho '
                        '— conferir o arquivo']
    assert set(amb.estado.espelho('marcas')) == {(1,), (2,), (3,)}


# ---------------------------------------------------------------- N7: no máximo 20 avisos de registro ignorado
def test_avisos_de_registro_ignorado_limitados(amb, monkeypatch):
    def pmar_ativo(registro, parametros):
        if registro['CODIGO'] > 5:
            raise ValueError('valor estranho')
        return 'S'
    monkeypatch.setattr(amb.preset.regras, 'pmar_ativo', pmar_ativo)
    amb.gravar([_reg(i, f'M{i}', '20261201100000') for i in range(1, 31)])
    r = amb.ciclo(margem_s=0)
    assert r.erro is None and r.inseridos == 5
    ignorados = [a for a in r.avisos if 'ignorado' in a]
    assert len(ignorados) == 21
    assert ignorados[-1] == '… e mais 5 registros ignorados'
    assert len(amb.estado.espelho('marcas')) == 5
