"""Linha de comando: perfil, ciclo (guarda, adotar, saída, códigos de saída) e histórico, sem banco real."""
import contextlib
import json
from types import SimpleNamespace
from decimal import Decimal
from pathlib import Path

import pytest

import sincronizador.__main__ as cli
from sincronizador.motor.agendador import CicloEmAndamento, Perfil, Sincronizador, carregar_perfil, salvar_perfil
from sincronizador.motor.ciclo import Resultado
from sincronizador.motor.credencial import proteger, revelar
from sincronizador.motor.destino.memoria import SessaoMemoria
from sincronizador.motor.estado import Estado
from sincronizador.motor.mapeamento import carregar_preset

PRESET = Path(__file__).resolve().parents[1] / 'presets' / 'autosys_autopecas'


@pytest.fixture
def perfis(tmp_path, monkeypatch):
    raiz = tmp_path / 'perfis'
    monkeypatch.setenv('SINC_PERFIS', str(raiz))
    return raiz


def _perfil(nome='loja', origem='C:/origem'):
    return Perfil(nome=nome, pasta_origem=Path(origem), servidor='localhost', porta=3050, banco='X.FDB',
                  usuario='SYSDBA', senha_protegida=proteger('x'), preset='autosys_autopecas')


# ---------------------------------------------------------------- perfil criar
def test_perfil_criar_ida_e_volta_sem_senha_em_claro(perfis, tmp_path, monkeypatch, capsys):
    origem = tmp_path / 'dbf'
    origem.mkdir()
    monkeypatch.setattr(cli.getpass, 'getpass', lambda prompt='': 'segredo-123')
    assert cli.main(['perfil', 'criar', 'loja', '--origem', str(origem), '--banco', r'C:\Dados\X.FDB',
                     '--preset', 'autosys_autopecas', '--porta', '3051']) == 0
    texto = (perfis / 'loja' / 'perfil.json').read_text(encoding='utf-8')
    assert 'segredo-123' not in texto and 'segredo-123' not in capsys.readouterr().out
    p = carregar_perfil('loja')
    assert (p.pasta_origem, p.banco, p.servidor, p.porta, p.usuario, p.preset) == (
        origem, r'C:\Dados\X.FDB', 'localhost', 3051, 'SYSDBA', 'autosys_autopecas')
    assert revelar(p.senha_protegida) == 'segredo-123'
    assert set(json.loads(texto)) >= {'senha_protegida'}


@pytest.mark.parametrize('caso', ['origem', 'preset', 'senha', 'existe', 'nome'])
def test_perfil_criar_recusa(caso, perfis, tmp_path, monkeypatch, capsys):
    origem = tmp_path / 'dbf'
    origem.mkdir()
    monkeypatch.setattr(cli.getpass, 'getpass', lambda prompt='': '' if caso == 'senha' else 'segredo-123')
    if caso == 'existe':
        salvar_perfil(_perfil())
    args = ['perfil', 'criar', 'loja/x' if caso == 'nome' else 'loja',
            '--origem', str(tmp_path / 'nada' if caso == 'origem' else origem),
            '--banco', 'X.FDB', '--preset', 'nao_existe' if caso == 'preset' else 'autosys_autopecas']
    assert cli.main(args) == 2
    saida = capsys.readouterr()
    linhas = (saida.out + saida.err).strip().splitlines()
    assert len(linhas) == 1 and 'Traceback' not in linhas[0] and 'segredo-123' not in linhas[0]


def test_argumentos_invalidos_saem_com_2(capsys):
    assert cli.main(['ciclo']) == 2
    assert cli.main(['nada']) == 2


# ---------------------------------------------------------------- ciclo: guarda e adotar
def _sinc_memoria(tabelas, monkeypatch, perfis):
    salvar_perfil(_perfil())
    criados = []

    def criar(perfil):
        s = Sincronizador(perfil, preset=carregar_preset(PRESET), origem=object(),
                          abrir_sessao=lambda: SessaoMemoria(tabelas))
        criados.append(s)
        return s

    monkeypatch.setattr(cli, '_criar_sincronizador', criar)
    return criados


@pytest.mark.parametrize('tabelas', [{'TB_PRODUTO': [{'PRD_EMPRESA': 1, 'PRD_ID': 7}]},
                                     {'TB_PESSOA': [{'PES_ID': 1, 'PES_CLIENTE': 'S'}, {'PES_ID': 9, 'PES_CLIENTE': 'S'}]},
                                     {'TB_PESSOA': [{'PES_ID': 5, 'PES_FORNECEDOR': 'S'}]}])
def test_guarda_recusa_banco_em_uso_sem_identidades(tabelas, perfis, monkeypatch, capsys):
    criados = _sinc_memoria(tabelas, monkeypatch, perfis)
    assert cli.main(['ciclo', 'loja']) == 3
    saida = capsys.readouterr().out
    assert '--adotar' in saida and 'Traceback' not in saida
    assert criados[0].estado.historico() == []


def test_guarda_deixa_banco_vazio(perfis, monkeypatch):
    """Como o DADOS_LIMPO: cliente só a pessoa 1, outras pessoas sem papel e produto de outra empresa: passa da
    guarda (o ciclo falso confirma)."""
    tabelas = {'TB_PESSOA': [{'PES_ID': 1, 'PES_CLIENTE': 'S'}, {'PES_ID': 3}, {'PES_ID': 4}],
               'TB_PRODUTO': [{'PRD_EMPRESA': 2, 'PRD_ID': 1}]}
    _sinc_memoria(tabelas, monkeypatch, perfis)
    chamadas = []
    monkeypatch.setattr(Sincronizador, 'ciclo', lambda self, simular=False, completa=False, ao_terminar=None:
                        chamadas.append((simular, completa)) or [])
    assert cli.main(['ciclo', 'loja', '--simular']) == 0
    assert len(chamadas) == 1 and chamadas[0][0] is True
    assert chamadas[0][1] and chamadas[0][1] is not True  # perfil novo: conferência devida em todas


def test_adotar_recusado_com_estado_de_outras_identidades(perfis, monkeypatch, capsys):
    criados = _sinc_memoria({}, monkeypatch, perfis)
    monkeypatch.setattr(cli, 'adotar', lambda *a, **k: (_ for _ in ()).throw(
        ValueError('O estado já tem 3 identidades de produtos, diferentes das deste banco')))
    assert cli.main(['ciclo', 'loja', '--adotar']) == 3
    assert 'identidades de produtos' in capsys.readouterr().out
    assert criados[0].estado.historico() == []


def test_adotar_mostra_contagem_e_avisos_e_roda_completo(perfis, monkeypatch, capsys):
    _sinc_memoria({'TB_PRODUTO': [{'PRD_EMPRESA': 1, 'PRD_ID': 7}]}, monkeypatch, perfis)

    def adotar_falso(preset, origem, sessao, estado, avisos=None):
        avisos.append('produtos 12: o mesmo cadastro está nos IDs 7, 9; ligado ao 7')
        lote = estado.novo_lote('adotar')
        lote.ligar_id('produtos', (12,), 7)
        estado.aplicar(lote)
        return {'produtos': 1, 'fornecedores': 1520}

    chamadas = []
    monkeypatch.setattr(cli, 'adotar', adotar_falso)
    monkeypatch.setattr(Sincronizador, 'ciclo', lambda self, simular=False, completa=False, ao_terminar=None:
                        chamadas.append((simular, completa)) or [])
    assert cli.main(['ciclo', 'loja', '--adotar']) == 0
    saida = capsys.readouterr().out
    assert 'produtos: 1 identidade' in saida and 'fornecedores: 1.520 identidades' in saida
    assert 'o mesmo cadastro está nos IDs 7, 9' in saida
    assert chamadas == [(False, True)]


# ---------------------------------------------------------------- ciclo: saída e códigos
class SincFalso:
    """Sincronizador de mentira: devolve os resultados dados, na ordem, pelo `ao_terminar`."""

    def __init__(self, resultados, erro=None, tmp=None):
        self.resultados, self.erro = resultados, erro
        self.estado = Estado(tmp / 'estado.sqlite')
        lote = self.estado.novo_lote('x')
        lote.ligar_id('produtos', (1,), 1)
        self.estado.aplicar(lote)
        self.preset = self.origem = self.abrir_sessao = None
        self.chamadas = []
        self.fechado = False
        self.devida = set()
        self.perfil = SimpleNamespace(conferencia_diaria='12:00')

    def conferencia_devida(self):
        return self.devida

    def exclusivo(self):
        return contextlib.nullcontext()

    def ciclo(self, simular=False, completa=False, ao_terminar=None):
        self.chamadas.append((simular, completa))
        if self.erro:
            raise self.erro
        for r in self.resultados:
            ao_terminar(r)
        return list(self.resultados)

    def fechar(self):
        self.fechado = True
        self.estado.close()


def _rodar(monkeypatch, perfis, tmp_path, resultados, args=(), erro=None):
    salvar_perfil(_perfil())
    sinc = SincFalso(resultados, erro, tmp_path)
    monkeypatch.setattr(cli, '_criar_sincronizador', lambda perfil: sinc)
    return cli.main(['ciclo', 'loja', *args]), sinc


def test_saida_uma_linha_por_entidade_e_total(perfis, tmp_path, monkeypatch, capsys):
    resultados = [
        Resultado('marcas', lidos=0, segundos=0.04),
        Resultado('produtos', lidos=18234, alterados_origem=1648, inseridos=3, atualizados=1645, campos=2000,
                  avisos=[f'aviso {i}' for i in range(23)], segundos=12.345),
        Resultado('clientes', lidos=1, alterados_origem=1, excluidos=2, segundos=1234.5),
    ]
    codigo, sinc = _rodar(monkeypatch, perfis, tmp_path, resultados)
    assert codigo == 0 and sinc.chamadas == [(False, False)] and sinc.fechado
    linhas = capsys.readouterr().out.splitlines()
    assert linhas[0] == 'marcas: 0 lidos · 0 alterados · 0,0 s'
    assert linhas[1] == ('produtos: 18.234 lidos · 1.648 alterados · 3 incluídos · 1.645 atualizados · 12,3 s')
    assert linhas[2:22] == [f'  aviso {i}' for i in range(20)]
    assert linhas[22] == '  … e mais 3 avisos'
    assert linhas[23] == 'clientes: 1 lido · 1 alterado · 2 excluídos · 1.234,5 s'
    assert linhas[24].startswith('total: 18.235 lidos · 1.649 alterados · 3 incluídos · 1.645 atualizados · '
                                 '2 excluídos · ')
    assert linhas[24].endswith(' s') and len(linhas) == 25


def test_saida_simulada_e_com_erro(perfis, tmp_path, monkeypatch, capsys):
    resultados = [Resultado('marcas', lidos=2, alterados_origem=2, inseridos=2, simulado=True, segundos=0.5),
                  Resultado('produtos', erro='conexão perdida', simulado=True, avisos=['um aviso']),
                  Resultado('codigos_barras', erro='Dependência com erro: produtos', simulado=True)]
    codigo, sinc = _rodar(monkeypatch, perfis, tmp_path, resultados, ['--simular', '--completa'])
    assert codigo == 1 and sinc.chamadas == [(True, True)]
    linhas = capsys.readouterr().out.splitlines()
    assert linhas[0] == 'marcas: 2 lidos · 2 alterados · 2 incluídos · 0,5 s (simulado)'
    assert linhas[1:4] == ['produtos: 0 lidos · 0 alterados · 0,0 s (simulado)', '  um aviso',
                           '  erro: conexão perdida']
    assert linhas[5] == '  erro: Dependência com erro: produtos'
    assert linhas[-1].startswith('total: 2 lidos · 2 alterados · 2 incluídos · 0 atualizados · 0 excluídos · ')
    assert linhas[-1].endswith('(simulado) · 2 entidades com erro')


def test_conferencia_diaria_avisa_que_o_ciclo_roda_completo(perfis, tmp_path, monkeypatch, capsys):
    salvar_perfil(_perfil())
    sinc = SincFalso([Resultado('marcas')], None, tmp_path)
    sinc.devida = {'produtos', 'marcas'}
    monkeypatch.setattr(cli, '_criar_sincronizador', lambda perfil: sinc)
    assert cli.main(['ciclo', 'loja']) == 0
    assert sinc.chamadas == [(False, {'produtos', 'marcas'})]
    assert capsys.readouterr().out.splitlines()[0] == (
        'Conferência diária (12:00): relendo toda a origem de marcas, produtos.')


def test_ciclo_em_andamento_sai_com_4(perfis, tmp_path, monkeypatch, capsys):
    codigo, sinc = _rodar(monkeypatch, perfis, tmp_path, [], erro=CicloEmAndamento('Já existe um ciclo em andamento'))
    assert codigo == 4 and 'em andamento' in capsys.readouterr().out and sinc.fechado


def test_perfil_inexistente_sai_com_2(perfis, capsys):
    assert cli.main(['ciclo', 'nao_existe']) == 2
    assert cli.main(['historico', 'nao_existe']) == 2
    saida = capsys.readouterr().out
    assert 'Traceback' not in saida and 'nao_existe' in saida


def test_numero_brasileiro():
    assert cli.numero(1234567) == '1.234.567'
    assert cli.numero(0.84, 1) == '0,8'
    assert cli.numero(12345.678, 2) == '12.345,68'


# ---------------------------------------------------------------- histórico
def test_historico_mais_recente_primeiro_filtro_e_limite(perfis, capsys):
    salvar_perfil(_perfil())
    estado = Estado(perfis / 'loja' / 'estado.sqlite')
    l1 = estado.novo_lote('produtos')
    l1.ciclo = '20261203100000'
    l1.alteracao('TB_PRODUTO', (1, 15018), 'PRD_PRECO_VENDA', Decimal('35.000'), Decimal('40.000'))
    estado.aplicar(l1)
    l2 = estado.novo_lote('clientes')
    l2.ciclo = '20261203110000'
    l2.alteracao('TB_PESSOA', (77,), 'PES_RSOCIAL_NOME', None, 'Ação Peças')
    estado.aplicar(l2)
    estado.close()

    assert cli.main(['historico', 'loja']) == 0
    linhas = capsys.readouterr().out.splitlines()
    assert len(linhas) == 2
    assert linhas[0].endswith('20261203110000 · clientes · TB_PESSOA · 77 · PES_RSOCIAL_NOME: (vazio) → Ação Peças')
    assert linhas[1].endswith('produtos · TB_PRODUTO · 1 / 15018 · PRD_PRECO_VENDA: 35,000 → 40,000')

    assert cli.main(['historico', 'loja', '--filtro', 'ação']) == 0
    assert [l.split(' · ')[2] for l in capsys.readouterr().out.splitlines()] == ['clientes']
    assert cli.main(['historico', 'loja', '--filtro', 'PRODUTOS']) == 0
    assert [l.split(' · ')[2] for l in capsys.readouterr().out.splitlines()] == ['produtos']
    assert cli.main(['historico', 'loja', '--limite', '1']) == 0
    assert len(capsys.readouterr().out.splitlines()) == 1
    assert cli.main(['historico', 'loja', '--filtro', 'nada disso']) == 0
    assert capsys.readouterr().out.strip() == 'Nenhuma alteração no histórico.'


def test_historico_numeros_no_formato_brasileiro(perfis, capsys):
    salvar_perfil(_perfil())
    estado = Estado(perfis / 'loja' / 'estado.sqlite')
    lote = estado.novo_lote('produtos')
    lote.ciclo = 'c1'
    lote.alteracao('TB_PRODUTO', (1, 15018), 'PRD_PRECO_VENDA', Decimal('1234.500'), Decimal('0E-8'))
    lote.alteracao('TB_PRODUTO', (1, 15018), 'PRD_ESTOQUE_MINIMO', 2, 12345)
    estado.aplicar(lote)
    estado.close()
    assert cli.main(['historico', 'loja']) == 0
    linhas = capsys.readouterr().out.splitlines()
    assert any(l.endswith('· 1 / 15018 · PRD_PRECO_VENDA: 1.234,500 → 0,00000000') for l in linhas), linhas
    assert any(l.endswith('· 1 / 15018 · PRD_ESTOQUE_MINIMO: 2 → 12.345') for l in linhas), linhas
    assert 'E-' not in '\n'.join(linhas)


def test_simular_com_adotar_nao_guarda_a_adocao(perfis, monkeypatch, capsys):
    """--simular --adotar: o ciclo simulado vê as identidades adotadas, mas o estado do perfil fica como estava."""
    criados = _sinc_memoria({'TB_PRODUTO': [{'PRD_EMPRESA': 1, 'PRD_ID': 7}]}, monkeypatch, perfis)

    def adotar_falso(preset, origem, sessao, estado, avisos=None):
        lote = estado.novo_lote('adotar')
        lote.ligar_id('produtos', (12,), 7)
        estado.aplicar(lote)
        return {'produtos': 1}

    vistos = []
    monkeypatch.setattr(cli, 'adotar', adotar_falso)
    monkeypatch.setattr(Sincronizador, 'ciclo', lambda self, simular=False, completa=False, ao_terminar=None:
                        vistos.append((simular, completa, self.estado.ids('produtos'))) or [])
    assert cli.main(['ciclo', 'loja', '--adotar', '--simular']) == 0
    assert vistos == [(True, True, {(12,): 7})]
    estado = Estado(perfis / 'loja' / 'estado.sqlite')
    try:
        assert not estado.tem_identidades()
    finally:
        estado.close()
    assert '(simulado)' in capsys.readouterr().out
    # sem --simular, a adoção fica
    assert cli.main(['ciclo', 'loja', '--adotar']) == 0
    estado = Estado(perfis / 'loja' / 'estado.sqlite')
    try:
        assert estado.ids('produtos') == {(12,): 7}
    finally:
        estado.close()
    assert len(criados) == 2


def test_erro_de_arquivo_sem_errno(perfis, monkeypatch, capsys):
    salvar_perfil(_perfil())

    def falhar(perfil):
        raise FileNotFoundError(2, 'No such file or directory', r'C:\origem\ESTOQUE.DBF')
    monkeypatch.setattr(cli, '_criar_sincronizador', falhar)
    assert cli.main(['ciclo', 'loja']) == 2
    saida = capsys.readouterr().out
    assert 'Errno' not in saida and r'C:\origem\ESTOQUE.DBF' in saida and 'não encontrado' in saida


def test_perfil_travado_por_outro_processo_sai_com_4(perfis, monkeypatch, capsys):
    from sincronizador.motor.agendador import _TravaArquivo
    criados = _sinc_memoria({}, monkeypatch, perfis)
    (perfis / 'loja').mkdir(parents=True, exist_ok=True)
    outro = _TravaArquivo(perfis / 'loja' / 'ciclo.lock')
    assert outro.adquirir()
    try:
        monkeypatch.setattr(cli, 'adotar', lambda *a, **k: pytest.fail('adotar não pode rodar sem a trava'))
        assert cli.main(['ciclo', 'loja', '--adotar']) == 4
        assert 'em andamento' in capsys.readouterr().out
    finally:
        outro.liberar()
    assert criados[0].estado.historico() == []


def test_religar_limpa_o_marcador_por_decisao_do_usuario(perfis, monkeypatch, capsys):
    criados = _sinc_memoria({}, monkeypatch, perfis)
    chamadas = []
    monkeypatch.setattr(Sincronizador, 'ciclo', lambda self, **kw: chamadas.append(kw) or [])
    salvar_perfil(_perfil())
    s = cli._criar_sincronizador(_perfil())
    s.estado.marcar_gravando('produtos', {'produtos'})
    s.fechar()
    criados.clear()
    assert cli.main(['ciclo', 'loja', '--religar', 'produtos']) == 0
    saida = capsys.readouterr().out
    assert saida.splitlines() == [
        'Marcador de ciclo interrompido de produtos limpo por decisão do usuário: o próximo ciclo grava sem '
        'religar os cadastros dessa entidade.']
    assert chamadas == [] and criados[0].estado.gravando() == {}


def test_religar_entidade_sem_marcador(perfis, monkeypatch, capsys):
    _sinc_memoria({}, monkeypatch, perfis)
    assert cli.main(['ciclo', 'loja', '--religar', 'produtos']) == 2
    assert capsys.readouterr().out.strip() == 'produtos não tem ciclo interrompido: nada a limpar.'
