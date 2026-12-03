import json
import os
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
                      'Rodar com --adotar antes do próximo ciclo.')
    assert (r.inseridos, r.campos) == (2, 4)
    amb.sessao.rollback()  # o commit já valeu
    assert [l['ID_MARCA'] for l in amb.linhas()] == [1, 2]
    assert amb.estado.marca('marcas') is None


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


@pytest.fixture
def pessoas(tmp_path):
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
