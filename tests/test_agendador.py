import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from sincronizador.motor import agendador
from sincronizador.motor.agendador import (CicloEmAndamento, Perfil, Sincronizador, carregar_perfil, executar_ciclo,
                                           pasta_perfil, salvar_perfil)
from sincronizador.motor.ciclo import Resultado
from sincronizador.motor.credencial import proteger


def preset_falso(**deps):
    return SimpleNamespace(entidades={n: SimpleNamespace(nome=n, depende_de=list(d)) for n, d in deps.items()})


class Sessao:
    def __init__(self, abertas):
        self.fechada = False
        abertas.append(self)

    def fechar(self):
        self.fechada = True


@pytest.fixture
def falso(monkeypatch):
    """Troca sincronizar_entidade por uma função que registra início/fim e pode dormir ou falhar."""
    reg = SimpleNamespace(eventos=[], inicios=[], fins=[], ciclos=[], completas=[], dorme=0.0, erra=set(), trava=threading.Lock(), abertas=[])

    def fake(preset, nome, origem, sessao, estado, simular=False, completa=False, margem_s=120, ciclo=None):
        with reg.trava:
            reg.inicios.append(nome)
            reg.eventos.append(('ini', nome))
            reg.ciclos.append(ciclo)
            reg.completas.append((nome, completa))
        time.sleep(reg.dorme)
        with reg.trava:
            reg.fins.append(nome)
            reg.eventos.append(('fim', nome))
        return Resultado(nome, erro='falhou' if nome in reg.erra else None, simulado=simular)

    monkeypatch.setattr(agendador, 'sincronizar_entidade', fake)
    reg.abrir = lambda: Sessao(reg.abertas)
    return reg


def test_respeita_dependencias(falso):
    falso.dorme = 0.05
    # nomes em ordem alfabética oposta à das dependências
    preset = preset_falso(a=['b'], b=['z'], z=[], c=['z'])
    res = executar_ciclo(preset, None, falso.abrir, None)
    ev = falso.eventos
    for dep, nome in (('z', 'b'), ('b', 'a'), ('z', 'c')):
        assert ev.index(('fim', dep)) < ev.index(('ini', nome))
    assert sorted(r.entidade for r in res) == ['a', 'b', 'c', 'z']
    assert len(set(falso.ciclos)) == 1 and len(falso.ciclos[0]) == 14


def test_independentes_em_paralelo(falso):
    falso.dorme = 0.3
    t = time.perf_counter()
    executar_ciclo(preset_falso(a=[], b=[]), None, falso.abrir, None)
    assert time.perf_counter() - t < 0.55


def test_erro_bloqueia_dependentes(falso):
    falso.erra = {'a'}
    terminados = []
    res = {r.entidade: r for r in executar_ciclo(preset_falso(a=[], b=['a'], c=['b'], d=[]), None, falso.abrir,
                                                 None, ao_terminar=terminados.append)}
    assert res['a'].erro == 'falhou'
    assert res['b'].erro == 'Dependência com erro: a'
    assert res['c'].erro == 'Dependência com erro: b'
    assert res['d'].erro is None
    assert 'b' not in falso.inicios and 'c' not in falso.inicios
    assert sorted(r.entidade for r in terminados) == ['a', 'b', 'c', 'd']


def test_dependencia_inexistente_e_ciclo(falso):
    with pytest.raises(ValueError, match='x'):
        executar_ciclo(preset_falso(a=['x']), None, falso.abrir, None)
    with pytest.raises(ValueError, match='ciclo'):
        executar_ciclo(preset_falso(a=['b'], b=['a']), None, falso.abrir, None)
    assert falso.inicios == []


def test_sessao_fechada_inclusive_com_erro_e_falha_ao_abrir(falso):
    falso.erra = {'a'}
    executar_ciclo(preset_falso(a=[], b=[]), None, falso.abrir, None)
    assert len(falso.abertas) == 2 and all(s.fechada for s in falso.abertas)

    def abrir_ruim():
        raise OSError('sem banco')

    res = {r.entidade: r for r in executar_ciclo(preset_falso(a=[], b=['a']), None, abrir_ruim, None)}
    assert 'sem banco' in res['a'].erro
    assert res['b'].erro == 'Dependência com erro: a'


def test_executor_externo_nao_e_fechado(falso):
    with ThreadPoolExecutor(2) as ex:
        executar_ciclo(preset_falso(a=[]), None, falso.abrir, None, executor=ex)
        assert ex.submit(lambda: 1).result() == 1


def _perfil(tmp_path, senha='segredo-xyz'):
    return Perfil('cli', tmp_path / 'dbf', 'localhost', 3050, r'C:\x.fdb', 'SYSDBA', proteger(senha), 'autosys', {})


def test_perfil_ida_e_volta_sem_senha_em_claro(tmp_path):
    p = _perfil(tmp_path)
    salvar_perfil(p, tmp_path)
    texto = (tmp_path / 'cli' / 'perfil.json').read_text(encoding='utf-8')
    assert 'segredo-xyz' not in texto
    assert carregar_perfil('cli', tmp_path) == p
    assert p.intervalo_min == 5 and p.conferencia_diaria == '12:00'


def test_perfil_nome_invalido(tmp_path):
    for nome in ('..', 'a/b', '', 'a b'):
        with pytest.raises(ValueError):
            carregar_perfil(nome, tmp_path)


def _sinc(tmp_path, falso, **kw):
    return Sincronizador(_perfil(tmp_path), raiz=tmp_path, preset=preset_falso(a=[], b=['a']), origem=None,
                         abrir_sessao=falso.abrir, **kw)


def test_ciclo_simultaneo_recusado(tmp_path, falso):
    falso.dorme = 0.3
    s = _sinc(tmp_path, falso)
    try:
        saida = []
        t = threading.Thread(target=lambda: saida.append(s.ciclo()))
        t.start()
        time.sleep(0.1)
        with pytest.raises(CicloEmAndamento):
            s.ciclo()
        t.join()
        assert len(saida[0]) == 2
        assert len(s.ciclo()) == 2  # liberado depois
    finally:
        s.fechar()


def test_executor_reutilizado_entre_ciclos(tmp_path, falso):
    s = _sinc(tmp_path, falso)
    try:
        for _ in range(3):
            s.ciclo()
        assert len({t.name for t in s._executor._threads}) <= 4
        assert len(s._executor._threads) <= 2  # só 2 entidades em paralelo no máximo
    finally:
        s.fechar()
    with pytest.raises(RuntimeError):
        s._executor.submit(lambda: 1)


def test_erro_no_callback_escoa_e_nao_sobrepoe(tmp_path, falso):
    falso.dorme = 0.2
    s = Sincronizador(_perfil(tmp_path), raiz=tmp_path, preset=preset_falso(a=[], b=[], c=['a']), origem=None,
                      abrir_sessao=falso.abrir)

    def ruim(res):
        raise KeyError('callback')

    try:
        with pytest.raises(KeyError):
            s.ciclo(ao_terminar=ruim)
        # tudo que estava rodando terminou antes de propagar; c não foi iniciada
        assert sorted(falso.fins) == ['a', 'b']
        assert 'c' not in falso.inicios
        falso.eventos.clear()
        assert len(s.ciclo()) == 3  # não recusado
        assert falso.eventos.index(('fim', 'a')) < falso.eventos.index(('ini', 'c'))
    finally:
        s.fechar()


def test_fechar_espera_ciclo_em_andamento(tmp_path, falso):
    falso.dorme = 0.3
    s = _sinc(tmp_path, falso)
    t = threading.Thread(target=s.ciclo)
    t.start()
    time.sleep(0.1)
    s.fechar()
    assert falso.fins == ['a', 'b']
    t.join()


def test_duracao_de_cada_entidade(falso):
    falso.dorme = 0.05
    res = {r.entidade: r for r in executar_ciclo(preset_falso(a=[], b=['a']), None, falso.abrir, None)}
    assert all(0.04 <= r.segundos < 5 for r in res.values())


def test_raiz_padrao_dos_perfis_e_a_do_projeto(tmp_path, monkeypatch):
    from sincronizador.motor import agendador
    monkeypatch.delenv('SINC_PERFIS', raising=False)
    monkeypatch.chdir(tmp_path)
    projeto = Path(agendador.__file__).resolve().parents[2]
    assert pasta_perfil('loja') == projeto / 'perfis' / 'loja'
    monkeypatch.setenv('SINC_PERFIS', str(tmp_path / 'outra'))
    assert pasta_perfil('loja') == tmp_path / 'outra' / 'loja'


def test_dois_sincronizadores_no_mesmo_perfil_um_ciclo_por_vez(tmp_path, falso):
    """A trava é do perfil (arquivo ciclo.lock travado pelo sistema), não só da instância: outro Sincronizador do
    mesmo perfil, noutra thread (ou noutro processo), recebe CicloEmAndamento."""
    falso.dorme = 0.3
    a, b = _sinc(tmp_path, falso), _sinc(tmp_path, falso)
    try:
        saida = []
        t = threading.Thread(target=lambda: saida.append(a.ciclo()))
        t.start()
        time.sleep(0.1)
        with pytest.raises(CicloEmAndamento):
            b.ciclo()
        t.join()
        assert len(saida[0]) == 2
        assert len(b.ciclo()) == 2  # liberada no fim do ciclo de a
    finally:
        a.fechar()
        b.fechar()


def test_arquivo_de_trava_que_sobrou_nao_bloqueia(tmp_path, falso):
    (tmp_path / 'cli').mkdir()
    (tmp_path / 'cli' / 'ciclo.lock').write_bytes(b'')  # sobra de um processo que morreu
    s = _sinc(tmp_path, falso)
    try:
        assert len(s.ciclo()) == 2
    finally:
        s.fechar()


_OUTRO_PROCESSO = """
import sys, time
from sincronizador.motor.agendador import _TravaArquivo
t = _TravaArquivo(sys.argv[1])
print(t.adquirir(), flush=True)
"""


def test_trava_vale_entre_processos(tmp_path, falso):
    import subprocess
    import sys
    falso.dorme = 1.0
    s = _sinc(tmp_path, falso)
    try:
        t = threading.Thread(target=s.ciclo)
        t.start()
        time.sleep(0.2)
        r = subprocess.run([sys.executable, '-c', _OUTRO_PROCESSO, str(tmp_path / 'cli' / 'ciclo.lock')],
                           capture_output=True, text=True, timeout=60, cwd=str(Path(agendador.__file__).parents[2]))
        t.join()
        assert r.stdout.strip() == 'False', r.stderr[-500:]
    finally:
        s.fechar()


def test_conferencia_diaria_por_entidade(tmp_path, falso):
    """Perfil.conferencia_diaria '12:00', por entidade: roda completa quando o último completo sem erro dela é de
    antes da última passagem pelas 12:00 E a última tentativa foi há mais de 1 h. A que falha tenta de novo no
    máximo de hora em hora; as outras seguem incrementais. Simulação não conta."""
    agora = [datetime(2026, 12, 4, 11, 0)]
    s = _sinc(tmp_path, falso, relogio=lambda: agora[0])
    try:
        def completas(**kw):
            falso.completas.clear()
            s.ciclo(**kw)
            feitas = {n for n, c in falso.completas if c}
            assert s.ultimos_completos == feitas
            return feitas

        assert completas() == {'a', 'b'}  # perfil novo: nunca houve completo
        assert completas() == set()
        agora[0] = datetime(2026, 12, 4, 12, 5)
        falso.erra = {'b'}
        assert completas() == {'a', 'b'}
        agora[0] = datetime(2026, 12, 4, 12, 30)
        assert completas() == set()  # b tentou há menos de 1 h
        agora[0] = datetime(2026, 12, 4, 13, 6)
        assert completas() == {'b'}  # a já conferiu hoje
        falso.erra = set()
        agora[0] = datetime(2026, 12, 4, 13, 30)
        assert completas() == set()
        agora[0] = datetime(2026, 12, 4, 14, 10)
        assert completas() == {'b'}
        assert completas() == set()
        agora[0] = datetime(2026, 12, 5, 11, 59)
        assert completas() == set()  # ainda não é a hora de hoje
        agora[0] = datetime(2026, 12, 5, 12, 0)
        assert completas(simular=True) == {'a', 'b'}  # simulação não conta
        assert completas() == {'a', 'b'}
        agora[0] = datetime(2026, 12, 6, 13, 0)
        assert completas(completa=True) == {'a', 'b'}  # pedido: vale como a conferência
        assert completas() == set()
    finally:
        s.fechar()


def test_conferencia_diaria_invalida(tmp_path, falso):
    p = _perfil(tmp_path)
    p.conferencia_diaria = '25h'
    with pytest.raises(ValueError, match='conferencia_diaria'):
        Sincronizador(p, raiz=tmp_path, preset=preset_falso(a=[]), origem=None, abrir_sessao=falso.abrir)
