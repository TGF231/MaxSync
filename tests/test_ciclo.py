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
    amb.gravar([_reg(1, 'ACME', '20261201100000'), _reg(2, 'BETA', '20261201100000'),
                _reg(3, 'GAMA', '20261201100000')])
    r = amb.ciclo()
    assert r.erro is None and r.inseridos == 3
    assert amb.estado.ids('marcas') == {(1,): 1, (2,): 6, (3,): 3}
    assert {l['ID_MARCA']: l['PMAR_DESCRICAO'] for l in amb.linhas()} == {
        1: 'ACME', 2: 'DO CLIENTE', 3: 'GAMA', 5: 'OUTRA', 6: 'BETA'}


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
