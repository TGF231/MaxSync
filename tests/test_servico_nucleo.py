from datetime import datetime, timedelta
from pathlib import Path

import pytest

from sincronizador.motor.agendador import CicloEmAndamento, Perfil, salvar_perfil
from sincronizador.motor.ciclo import Resultado
from sincronizador.motor.estado import Estado
from sincronizador.servico.nucleo import Nucleo


class Relogio:
    def __init__(self):
        self.agora = datetime(2026, 12, 7, 10, 0)

    def __call__(self):
        return self.agora


class SincFalso:
    criados: list['SincFalso'] = []
    ocupado = False

    def __init__(self, perfil, raiz=None):
        self.perfil, self.chamadas, self.fechado = perfil, [], False
        self.estado = Estado(Path(raiz) / perfil.nome / 'estado.sqlite')
        SincFalso.criados.append(self)

    def ciclo(self, simular=False, completa=False, ao_terminar=None):
        if SincFalso.ocupado:
            raise CicloEmAndamento('Já existe um ciclo em andamento neste perfil.')
        self.chamadas.append((simular, completa))
        return [Resultado('produtos', lidos=3, simulado=simular)]

    def fechar(self):
        self.fechado = True
        self.estado.close()


@pytest.fixture
def amb(tmp_path):
    SincFalso.criados, SincFalso.ocupado = [], False
    relogio = Relogio()

    def perfil(nome='loja', **extra):
        salvar_perfil(Perfil(nome=nome, pasta_origem=tmp_path, servidor='localhost', porta=3050, banco='X.FDB',
                             usuario='SYSDBA', senha_protegida='m1:x', preset='autosys_autopecas', **extra),
                      tmp_path / 'perfis')

    nucleo = Nucleo(tmp_path, relogio=relogio, fabrica=SincFalso)
    yield tmp_path, relogio, perfil, nucleo
    nucleo.fechar()


def _sinc(nome='loja'):
    return next(s for s in SincFalso.criados if s.perfil.nome == nome and not s.fechado)


def test_roda_no_intervalo(amb):
    raiz, relogio, perfil, nucleo = amb
    perfil(intervalo_min=5)
    nucleo.passo(esperar=True)
    assert _sinc().chamadas == [(False, False)]
    relogio.agora += timedelta(minutes=4)
    nucleo.passo(esperar=True)
    assert len(_sinc().chamadas) == 1
    relogio.agora += timedelta(minutes=1)
    nucleo.passo(esperar=True)
    assert len(_sinc().chamadas) == 2
    assert _sinc().estado.ultimos_resultados()['produtos']['lidos'] == 3


def test_atende_pedido_sincronizar(amb):
    raiz, relogio, perfil, nucleo = amb
    perfil()
    nucleo.passo(esperar=True)
    n = _sinc().estado.pedir('sincronizar')
    nucleo.passo(esperar=True)
    assert _sinc().chamadas == [(False, False), (False, False)]
    assert _sinc().estado.pedidos_abertos() == []


def test_simular_e_completa(amb):
    raiz, relogio, perfil, nucleo = amb
    perfil()
    nucleo.passo(esperar=True)
    _sinc().estado.pedir('simular')
    nucleo.passo(esperar=True)
    _sinc().estado.pedir('completa')
    nucleo.passo(esperar=True)
    assert _sinc().chamadas[1:] == [(True, False), (False, True)]


def test_pedido_durante_ciclo_espera(amb):
    raiz, relogio, perfil, nucleo = amb
    perfil()
    nucleo.passo(esperar=True)
    n = _sinc().estado.pedir('sincronizar')
    SincFalso.ocupado = True  # o painel roda um ciclo neste perfil
    nucleo.passo(esperar=True)
    abertos = _sinc().estado.pedidos_abertos()
    assert [(p['id'], p['inicio']) for p in abertos] == [(n, None)]
    SincFalso.ocupado = False
    nucleo.passo(esperar=True)
    assert _sinc().estado.pedidos_abertos() == []


def test_perfil_inativo_nao_roda_mas_atende_pedido(amb):
    raiz, relogio, perfil, nucleo = amb
    perfil(ativo=False)
    nucleo.passo(esperar=True)
    assert _sinc().chamadas == []
    _sinc().estado.pedir('sincronizar')
    nucleo.passo(esperar=True)
    assert _sinc().chamadas == [(False, False)]


def test_recarregar_recria_o_sincronizador(amb):
    raiz, relogio, perfil, nucleo = amb
    perfil()
    nucleo.passo(esperar=True)
    antigo = _sinc()
    antigo.estado.pedir('recarregar')
    nucleo.passo(esperar=True)
    assert antigo.fechado and _sinc() is not antigo


def test_perfil_quebrado_nao_derruba_os_outros(amb):
    raiz, relogio, perfil, nucleo = amb
    perfil('boa')
    (raiz / 'perfis' / 'ruim').mkdir(parents=True)
    (raiz / 'perfis' / 'ruim' / 'perfil.json').write_text('{quebrado', encoding='utf-8')
    nucleo.passo(esperar=True)
    assert _sinc('boa').chamadas == [(False, False)]
    log = (raiz / 'logs' / 'servico.log').read_text(encoding='utf-8')
    assert 'ruim' in log


def test_pedido_iniciado_antes_de_cair_volta(amb):
    raiz, relogio, perfil, nucleo = amb
    perfil(ativo=False)
    e = Estado(raiz / 'perfis' / 'loja' / 'estado.sqlite')
    e.pedir('sincronizar')
    e.proximo_pedido()  # o serviço anterior começou e caiu
    e.close()
    nucleo.passo(esperar=True)
    assert _sinc().chamadas == [(False, False)]


def test_perfil_quebrado_loga_o_erro_uma_vez(amb):
    raiz, relogio, perfil, nucleo = amb
    (raiz / 'perfis' / 'ruim').mkdir(parents=True)
    arquivo = raiz / 'perfis' / 'ruim' / 'perfil.json'
    arquivo.write_text('{quebrado', encoding='utf-8')
    for _ in range(3):
        nucleo.passo(esperar=True)
    log = raiz / 'logs' / 'servico.log'
    assert log.read_text(encoding='utf-8').count('Perfil "ruim": falha') == 1
    arquivo.write_text('{ainda quebrado', encoding='utf-8')  # outro erro volta a aparecer
    nucleo.passo(esperar=True)
    assert log.read_text(encoding='utf-8').count('Perfil "ruim": falha') == 2
