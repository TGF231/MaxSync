import json
import os
import sqlite3
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from sincronizador.motor import contexto
from sincronizador.motor.ciclo import sincronizar_entidade
from sincronizador.motor.destino.memoria import SessaoMemoria
from sincronizador.motor.estado import Estado
from sincronizador.motor.mapeamento import carregar_preset
from sincronizador.motor.origem.dbf import OrigemDbf
from tests.util_dbf import gravar_dbf

PRESETS = Path(__file__).parent / 'presets'
CAMPOS = [('CODIGO', 'N', 6), ('DESCRICAO', 'C', 30), ('BARRAS1', 'C', 14), ('BARRAS2', 'C', 14),
          ('DT_UPGRADE', 'C', 14)]
PRODUTO = 'TB_PRODUTO'
BARRAS = 'TB_PROD_BARRAS'


@pytest.fixture
def amb(tmp_path):
    class Amb:
        pasta = tmp_path / 'dbf'
        pasta.mkdir()
        preset = carregar_preset(PRESETS / 'teste_lista')
        origem = OrigemDbf(pasta)
        estado = Estado(tmp_path / 'estado.db')
        sessao = SessaoMemoria(chaves={PRODUTO: ['ID_PRODUTO'], BARRAS: ['ID_PRODUTO', 'PBAR_CODIGO']})
        _mtime = 1_700_000_000

        def gravar(self, registros):
            caminho = gravar_dbf(self.pasta / 'PRODUTOS.DBF', CAMPOS, registros)
            Amb._mtime += 10
            os.utime(caminho, (Amb._mtime, Amb._mtime))

        def ciclo(self, nome='codigos', **kw):
            return sincronizar_entidade(self.preset, nome, self.origem, self.sessao, self.estado, **kw)

        def sincronizar(self, **kw):
            r = self.ciclo('produtos', **kw)
            assert r.erro is None
            return self.ciclo('codigos', **kw)

        def codigos(self):
            return sorted((l['ID_PRODUTO'], l['PBAR_CODIGO'], l.get('PBAR_PRINCIPAL'))
                          for l in self.sessao.tabelas.get(BARRAS, []))

        def usuario_inclui(self, id_produto, codigo, principal='N'):
            self.sessao.inserir(BARRAS, {'ID_PRODUTO': id_produto, 'PBAR_CODIGO': codigo,
                                         'PBAR_PRINCIPAL': principal})
            self.sessao.commit()
            self.sessao.comandos.clear()

    a = Amb()
    yield a
    a.estado.close()


def _reg(codigo, b1='', b2='', descricao='PROD', dt='20261201100000'):
    return {'CODIGO': codigo, 'DESCRICAO': descricao, 'BARRAS1': b1, 'BARRAS2': b2, 'DT_UPGRADE': dt}


def test_inclui_ausente(amb):
    amb.gravar([_reg(1, '789A', '789B'), _reg(2, '789C')])
    r = amb.sincronizar()
    assert r.erro is None and not r.simulado
    assert (r.lidos, r.alterados_origem, r.inseridos, r.atualizados, r.excluidos) == (2, 2, 3, 0, 0)
    assert r.campos == 3
    assert amb.codigos() == [(1, '789A', 'S'), (1, '789B', 'N'), (2, '789C', 'S')]
    assert amb.estado.proprios('codigos') == {(1, '789A'), (1, '789B'), (2, '789C')}
    hist = [h for h in amb.estado.historico() if h['tabela'] == BARRAS]
    assert {(h['chave'], h['campo'], h['antes'], h['depois']) for h in hist} == {
        ((1, '789A'), 'PBAR_PRINCIPAL', None, 'S'), ((1, '789B'), 'PBAR_PRINCIPAL', None, 'N'),
        ((2, '789C'), 'PBAR_PRINCIPAL', None, 'S')}
    assert amb.estado.assinatura('codigos') == amb.origem.assinatura('PRODUTOS')
    assert set(amb.estado.espelho('codigos')) == {(1,), (2,)}


def test_remove_so_proprio(amb):
    amb.gravar([_reg(1, '789A', '789B')])
    amb.sincronizar()
    amb.usuario_inclui(1, 'DO USUARIO')
    amb.gravar([_reg(1, '789A', '', dt='20261203100000')])
    r = amb.ciclo()
    assert r.erro is None
    assert (r.inseridos, r.atualizados, r.excluidos) == (0, 0, 1)
    assert amb.sessao.comandos == [('excluir', BARRAS, {'ID_PRODUTO': 1, 'PBAR_CODIGO': '789B'})]
    assert amb.codigos() == [(1, '789A', 'S'), (1, 'DO USUARIO', 'N')]
    assert amb.estado.proprios('codigos') == {(1, '789A')}
    ultimo = amb.estado.historico(limite=1)[0]
    assert (ultimo['tabela'], ultimo['chave'], ultimo['campo']) == (BARRAS, (1, '789B'), '<item>')
    assert (ultimo['antes'], ultimo['depois']) == ('789B', None)
    # o dono sem item meu desejado: o do usuário continua
    amb.gravar([_reg(1, '', '', dt='20261204100000')])
    r = amb.ciclo()
    assert r.excluidos == 1 and amb.codigos() == [(1, 'DO USUARIO', 'N')]
    assert amb.estado.proprios('codigos') == set()


def test_dono_sem_mudanca_nao_mexe(amb):
    amb.gravar([_reg(1, '789A'), _reg(2, '789C')])
    amb.sincronizar()
    amb.usuario_inclui(2, 'DO USUARIO')
    amb.sessao.comandos.clear()
    # só a descrição (que não é campo da lista) e o carimbo mudaram: o dono é revisto, nada é gravado
    amb.gravar([_reg(1, '789A', descricao='OUTRA', dt='20261203100000'), _reg(2, '789C')])
    r = amb.ciclo()
    assert r.erro is None and (r.lidos, r.alterados_origem) == (2, 1)
    assert (r.inseridos, r.atualizados, r.excluidos, r.campos) == (0, 0, 0, 0)
    assert amb.sessao.comandos == []
    # o produto 1 mudou de código; o 2 (com item do usuário) nem é lido no destino
    lidos = []
    original = amb.sessao.ler

    def espiar(tabela, chave, colunas=None, filtro=None):
        lidos.append((tabela, filtro))
        return original(tabela, chave, colunas, filtro)
    amb.sessao.ler = espiar
    amb.gravar([_reg(1, '789Z', dt='20261204100000'), _reg(2, '789C')])
    r = amb.ciclo()
    assert (r.inseridos, r.excluidos) == (1, 1)
    assert lidos == [(BARRAS, {'ID_PRODUTO': 1})]
    assert amb.codigos() == [(1, '789Z', 'S'), (2, '789C', 'S'), (2, 'DO USUARIO', 'N')]


def test_item_igual_ao_desejado_vira_proprio_e_e_corrigido(amb):
    amb.gravar([_reg(1, '789A')])
    amb.ciclo('produtos')
    amb.usuario_inclui(1, '789A', principal='N')
    r = amb.ciclo()
    assert r.erro is None and (r.inseridos, r.atualizados, r.campos) == (0, 1, 1)
    assert amb.sessao.comandos == [('atualizar', BARRAS, {'chave': {'ID_PRODUTO': 1, 'PBAR_CODIGO': '789A'},
                                                          'campos': {'PBAR_PRINCIPAL': 'S'}})]
    assert amb.estado.proprios('codigos') == {(1, '789A')}
    # assumido: deixa de ser desejado e sai
    amb.gravar([_reg(1, '', dt='20261203100000')])
    assert amb.ciclo().excluidos == 1 and amb.codigos() == []


def test_proprio_apagado_pelo_usuario_sai_dos_proprios(amb):
    amb.gravar([_reg(1, '789A', '789B')])
    amb.sincronizar()
    amb.sessao.excluir(BARRAS, {'ID_PRODUTO': 1, 'PBAR_CODIGO': '789B'})
    amb.sessao.commit()
    amb.sessao.comandos.clear()
    amb.gravar([_reg(1, '789A', dt='20261203100000')])
    r = amb.ciclo()
    assert r.erro is None and r.excluidos == 0 and amb.sessao.comandos == []
    # se o usuário incluir o mesmo código depois, ele é do usuário
    assert amb.estado.proprios('codigos') == {(1, '789A')}


def test_dono_sem_cadastro_avisa(amb):
    amb.gravar([_reg(1, '789A'), _reg(2, '789C')])
    amb.ciclo('produtos')
    # o produto 2 perde o ID no estado (como se nunca tivesse sido sincronizado)
    with sqlite3.connect(amb.estado.caminho) as con:
        con.execute("DELETE FROM ident WHERE tipo='produtos' AND chave=?", (json.dumps([2]),))
    amb.sessao.comandos.clear()
    r = amb.ciclo()
    assert r.erro is None and r.inseridos == 1
    assert r.avisos == ['Dono 2 de codigos sem cadastro no UpSystem: lista não sincronizada']
    assert amb.codigos() == [(1, '789A', 'S')]


def test_depois_das_listas_roda_antes_do_commit(amb, monkeypatch):
    chamadas = []

    def depois_das_listas(ent, ctx, sessao):
        chamadas.append(ent.nome)
        sessao.inserir(BARRAS, {'ID_PRODUTO': 99, 'PBAR_CODIGO': 'DA REGRA'})
        return ['1 código corrigido']
    monkeypatch.setattr(amb.preset.regras, 'depois_das_listas', depois_das_listas, raising=False)
    amb.gravar([_reg(1, '789A')])
    r = amb.ciclo('produtos')
    assert r.erro is None and chamadas == []  # só ao fim de uma lista
    r = amb.ciclo(simular=True)
    assert r.simulado and r.avisos == ['1 código corrigido'] and chamadas == ['codigos']
    assert amb.codigos() == []  # simulação desfaz também o que a regra fez
    r = amb.ciclo()
    assert r.erro is None and r.avisos == ['1 código corrigido'] and chamadas == ['codigos', 'codigos']
    amb.sessao.rollback()  # já houve commit
    assert amb.codigos() == [(1, '789A', 'S'), (99, 'DA REGRA', None)]


def test_erro_na_lista_desfaz(amb):
    amb.gravar([_reg(1, '789A', '789B')])
    amb.sincronizar()
    amb.sessao.falhar_em = lambda operacao, tabela, dados: operacao == 'inserir'
    amb.gravar([_reg(1, '789A', '789N', dt='20261203100000')])
    r = amb.ciclo()
    assert r.erro and 'falha simulada' in r.erro
    assert (r.inseridos, r.atualizados, r.excluidos, r.campos) == (0, 0, 0, 0)
    assert amb.codigos() == [(1, '789A', 'S'), (1, '789B', 'N')]
    assert amb.estado.proprios('codigos') == {(1, '789A'), (1, '789B')}


def test_lista_sem_desejados_nao_implementada(amb, monkeypatch):
    monkeypatch.delattr(amb.preset.regras, 'desejados')
    amb.gravar([_reg(1, '789A')])
    with pytest.raises(NotImplementedError, match='desejados'):
        amb.ciclo()


def test_chave_com_padding_no_destino_casa_com_desejada(amb):
    amb.gravar([_reg(1, '789A')])
    amb.ciclo('produtos')
    amb.usuario_inclui(1, '789A  ', principal='S')  # CHAR com padding, como o driver devolve
    r = amb.ciclo()
    assert r.erro is None and (r.inseridos, r.atualizados, r.excluidos) == (0, 0, 0)
    assert amb.sessao.comandos == []
    assert amb.estado.proprios('codigos') == {(1, '789A')}
    amb.gravar([_reg(1, '', dt='20261203100000')])
    r = amb.ciclo()
    assert r.erro is None and r.excluidos == 1
    # o WHERE usa o valor que o banco tem
    assert amb.sessao.comandos == [('excluir', BARRAS, {'ID_PRODUTO': 1, 'PBAR_CODIGO': '789A  '})]
    assert amb.codigos() == [] and amb.estado.proprios('codigos') == set()


def test_chave_decimal_no_destino_casa_com_inteiro(amb):
    amb.gravar([_reg(1, '789A', '789B')])
    amb.sincronizar()
    # o driver devolve a coluna do dono como Decimal
    for linha in amb.sessao.tabelas[BARRAS]:
        linha['ID_PRODUTO'] = Decimal('1')
    amb.sessao.commit()
    amb.sessao.comandos.clear()
    amb.gravar([_reg(1, '789A', '', dt='20261203100000')])
    r = amb.ciclo()
    assert r.erro is None and (r.inseridos, r.atualizados, r.excluidos) == (0, 0, 1)
    assert amb.sessao.comandos == [('excluir', BARRAS, {'ID_PRODUTO': Decimal('1'), 'PBAR_CODIGO': '789B'})]
    assert amb.estado.proprios('codigos') == {(1, '789A')}


def test_coluna_id_numera_inclusoes_em_ordem(amb):
    """`coluna_id`: o item novo recebe maior+1 (lido uma vez por ciclo), na ordem de `desejados` (dono, item);
    a coluna não faz parte da chave do item."""
    amb.preset.entidades['codigos'] = replace(amb.preset.entidades['codigos'], coluna_id='PBAR_ID')
    amb.sessao.tabelas[BARRAS] = [{'ID_PRODUTO': 9, 'PBAR_CODIGO': 'DO USUARIO', 'PBAR_ID': 40}]
    amb.sessao.commit()
    maiores = []
    maior = amb.sessao.maior
    amb.sessao.maior = lambda t, c: maiores.append((t, c)) or maior(t, c)
    amb.gravar([_reg(1, '789A', '789B'), _reg(2, '789C')])
    r = amb.sincronizar()
    assert r.erro is None and r.inseridos == 3
    assert maiores == [(BARRAS, 'PBAR_ID')]
    ids = {(l['ID_PRODUTO'], l['PBAR_CODIGO']): l['PBAR_ID'] for l in amb.sessao.tabelas[BARRAS]}
    assert ids == {(9, 'DO USUARIO'): 40, (1, '789A'): 41, (1, '789B'): 42, (2, '789C'): 43}
    assert amb.estado.proprios('codigos') == {(1, '789A'), (1, '789B'), (2, '789C')}
    assert ('PBAR_ID', 41) in {(h['campo'], h['depois']) for h in amb.estado.historico() if h['chave'] == (1, '789A')}
    # item já presente não muda de ID; o novo continua a numeração
    amb.gravar([_reg(1, '789A', '789N', dt='20261203100000'), _reg(2, '789C')])
    r = amb.ciclo()
    assert r.erro is None and (r.inseridos, r.excluidos) == (1, 1)
    ids = {(l['ID_PRODUTO'], l['PBAR_CODIGO']): l['PBAR_ID'] for l in amb.sessao.tabelas[BARRAS]}
    assert ids == {(9, 'DO USUARIO'): 40, (1, '789A'): 41, (1, '789N'): 44, (2, '789C'): 43}


def test_lista_em_bloco_da_o_mesmo_resultado(tmp_path, monkeypatch):
    """Muitos donos: a tabela da lista é lida uma vez só, com o mesmo resultado da leitura por dono."""
    resultados = {}
    for nome, limite in (('por_dono', 1000), ('em_bloco', 1)):
        monkeypatch.setattr(contexto, 'LIMITE_EM_BLOCO', limite)
        pasta = tmp_path / nome / 'dbf'
        pasta.mkdir(parents=True)
        preset = carregar_preset(PRESETS / 'teste_lista')
        origem = OrigemDbf(pasta)
        estado = Estado(tmp_path / nome / 'estado.db')
        sessao = SessaoMemoria(chaves={PRODUTO: ['ID_PRODUTO'], BARRAS: ['ID_PRODUTO', 'PBAR_CODIGO']})
        try:
            gravar_dbf(pasta / 'PRODUTOS.DBF', CAMPOS, [_reg(1, '789A', '789B'), _reg(2, '789C'), _reg(3, '789D')])
            os.utime(pasta / 'PRODUTOS.DBF', (1_700_000_000, 1_700_000_000))
            for ent in ('produtos', 'codigos'):
                assert sincronizar_entidade(preset, ent, origem, sessao, estado).erro is None
            sessao.inserir(BARRAS, {'ID_PRODUTO': 2, 'PBAR_CODIGO': 'DO USUARIO', 'PBAR_PRINCIPAL': 'N'})
            sessao.commit()
            sessao.comandos.clear()
            leituras = []
            ler = sessao.ler
            sessao.ler = lambda t, ch, co=None, f=None: leituras.append((t, f)) or ler(t, ch, co, f)
            gravar_dbf(pasta / 'PRODUTOS.DBF', CAMPOS, [_reg(1, '789A', dt='20261203100000'),
                                                        _reg(2, '789X', dt='20261203100000'), _reg(3, '789D')])
            os.utime(pasta / 'PRODUTOS.DBF', (1_700_000_100, 1_700_000_100))
            r = sincronizar_entidade(preset, 'codigos', origem, sessao, estado)
            assert r.erro is None
            resultados[nome] = (sessao.comandos, sorted((l['ID_PRODUTO'], l['PBAR_CODIGO']) for l in sessao.tabelas[BARRAS]),
                                estado.proprios('codigos'), (r.inseridos, r.excluidos), leituras)
        finally:
            estado.close()
    *iguais, leituras = resultados['por_dono']
    assert resultados['em_bloco'][:-1] == tuple(iguais)
    assert leituras == [(BARRAS, {'ID_PRODUTO': 1}), (BARRAS, {'ID_PRODUTO': 2})]
    assert resultados['em_bloco'][-1] == [(BARRAS, None)]


def test_produto_criado_durante_o_ciclo_tem_a_lista_no_ciclo_seguinte(amb):
    """O produto 2 entra no Autosys depois de `produtos` ler e antes de `codigos` ler: a lista dele não é
    sincronizada neste ciclo, mas também não vai para o espelho nem passa a marca d'água: entra no próximo."""
    amb.gravar([_reg(1, '789A'), _reg(3, '789D', dt='20261201110000')])
    assert amb.ciclo('produtos').erro is None
    amb.gravar([_reg(1, '789A'), _reg(2, '789C', dt='20261201120000'), _reg(3, '789E', dt='20261201130000')])
    r = amb.ciclo('codigos', margem_s=0)
    assert r.avisos == ['Dono 2 de codigos sem cadastro no UpSystem: lista não sincronizada']
    assert r.inseridos == 2  # 789A e 789E
    assert (2,) not in amb.estado.espelho('codigos')
    assert amb.estado.marca('codigos') == '20261201120000'  # não passa do 2, que ficou para o próximo ciclo
    assert amb.ciclo('produtos', margem_s=0).inseridos == 1
    r = amb.ciclo('codigos', margem_s=0)  # o PRODUTOS.DBF não mudou: lido de novo por causa do adiado
    assert r.erro is None and r.avisos == [] and r.inseridos == 1
    assert amb.codigos() == [(1, '789A', 'S'), (2, '789C', 'S'), (3, '789E', 'S')]
    assert amb.estado.marca('codigos') == '20261201130000'
    assert amb.ciclo('codigos', margem_s=0).lidos == 0  # nada mais adiado: a assinatura vale de novo


def test_lista_com_ciclo_interrompido_so_limpa_o_marcador(amb):
    """Lista não tem identidades: a recuperação só limpa o marcador (sem `identificar`, que este preset nem tem) e o
    item que o ciclo interrompido já tinha incluído é assumido, sem duplicar."""
    amb.gravar([_reg(1, '789A')])
    amb.sincronizar()
    amb.estado.marcar_gravando('codigos', set())
    amb.gravar([_reg(1, '789A', '789B', dt='20261202100000')])
    amb.usuario_inclui(1, '789B', 'N')  # gravado pelo ciclo interrompido
    r = amb.ciclo()
    assert r.erro is None and r.inseridos == 0
    assert amb.estado.gravando() == {}
    assert amb.estado.proprios('codigos') == {(1, '789A'), (1, '789B')}
