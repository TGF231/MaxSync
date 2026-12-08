import base64

import pytest

from sincronizador.motor import credencial
from sincronizador.motor.agendador import carregar_perfil
from sincronizador.motor.destino import TIPOS, CampoConexao, TipoDestino
from sincronizador.painel.janela import JanelaPrincipal


class DestinoFalso:
    def __init__(self, conexao, senha):
        self.conexao, self.senha = conexao, senha

    def testar(self):
        if self.senha != 'certa':
            raise RuntimeError(f'login recusado para a senha {self.senha}')
        return 'Firebird 5.0'


@pytest.fixture
def destino_falso(monkeypatch):
    campos = [CampoConexao('servidor', 'Servidor', 'localhost'), CampoConexao('banco', 'Banco de dados')]
    monkeypatch.setitem(TIPOS, 'upsystem_fb5', TipoDestino('upsystem_fb5', 'Falso', campos, DestinoFalso))


def _aba(qtbot):
    j = JanelaPrincipal(servico=lambda: 'não instalado')
    qtbot.addWidget(j)
    return j, j.paginas[4]


def test_campos_vem_do_tipo_de_destino(qtbot, criar_perfil, destino_falso):
    criar_perfil()
    j, aba = _aba(qtbot)
    assert list(aba.campos_destino) == ['servidor', 'banco']
    assert aba.campos_destino['banco'].text() == r'C:\Dados\X.FDB'


def test_novo_perfil_salva_sem_senha_em_texto(qtbot, raiz_maxsync, destino_falso):
    (raiz_maxsync / 'dbf').mkdir(exist_ok=True)
    j, aba = _aba(qtbot)
    aba.nome.setText('filial')
    aba.origem.setText(str(raiz_maxsync / 'dbf'))
    aba.campos_destino['banco'].setText(r'C:\Dados\F.FDB')
    aba.senha.setText('segredo-123')
    aba.executar_acao()
    assert aba.mensagem.text() == 'Perfil "filial" salvo.'
    assert j.perfil_atual() == 'filial'
    for arquivo in (raiz_maxsync / 'perfis' / 'filial').iterdir():
        assert b'segredo-123' not in arquivo.read_bytes()
    p = carregar_perfil('filial')
    assert credencial.revelar(p.senha_protegida) == 'segredo-123' and not credencial.antiga(p.senha_protegida)
    assert p.banco == r'C:\Dados\F.FDB' and p.usuario == 'SYSDBA'


def test_novo_perfil_sem_senha_recusado(qtbot, raiz_maxsync, destino_falso):
    (raiz_maxsync / 'dbf').mkdir(exist_ok=True)
    j, aba = _aba(qtbot)
    aba.nome.setText('filial')
    aba.origem.setText(str(raiz_maxsync / 'dbf'))
    aba.executar_acao()
    assert aba.mensagem.text() == 'Informe a senha do banco de destino.'
    assert not (raiz_maxsync / 'perfis' / 'filial').exists()


def test_senha_vazia_mantem_a_atual(qtbot, criar_perfil, destino_falso):
    criar_perfil(senha_protegida=credencial.proteger('antiga-1'))
    j, aba = _aba(qtbot)
    aba.campos_destino['servidor'].setText('srv01')
    aba.executar_acao()
    p = carregar_perfil('loja')
    assert p.servidor == 'srv01' and credencial.revelar(p.senha_protegida) == 'antiga-1'
    assert [x['tipo'] for x in j.estado().pedidos_abertos()] == ['recarregar']


def test_perfil_antigo_convertido_ao_salvar(qtbot, criar_perfil, destino_falso):
    velha = base64.b64encode(credencial._aplicar(credencial._crypt32.CryptProtectData, b'velha-1')).decode()
    criar_perfil(senha_protegida=velha)
    j, aba = _aba(qtbot)
    aba.executar_acao()
    p = carregar_perfil('loja')
    assert not credencial.antiga(p.senha_protegida) and credencial.revelar(p.senha_protegida) == 'velha-1'


def test_testar_conexao_mostra_erro_sem_senha(qtbot, criar_perfil, destino_falso):
    criar_perfil(senha_protegida=credencial.proteger('errada-77'))
    j, aba = _aba(qtbot)
    aba.testar()
    assert aba.mensagem.text().startswith('Não foi possível conectar:')
    assert 'errada-77' not in aba.mensagem.text()
    aba.senha.setText('certa')
    aba.testar()
    assert aba.mensagem.text() == 'Conexão bem-sucedida (Firebird 5.0).'


def test_pasta_de_rede():
    from pathlib import Path

    from sincronizador.painel.aba_conexao import pasta_de_rede
    assert pasta_de_rede(Path(r'\\servidor\autosys'))
    assert not pasta_de_rede(Path(r'C:\Autosys'))


def test_origem_em_pasta_de_rede_recusada(qtbot, raiz_maxsync, destino_falso, monkeypatch):
    from sincronizador.painel import aba_conexao
    monkeypatch.setattr(aba_conexao, 'pasta_de_rede', lambda pasta: True)
    (raiz_maxsync / 'dbf').mkdir(exist_ok=True)
    j, aba = _aba(qtbot)
    aba.nome.setText('filial')
    aba.origem.setText(str(raiz_maxsync / 'dbf'))
    aba.senha.setText('x')
    aba.executar_acao()
    assert aba.mensagem.text().startswith('A pasta de origem está na rede')
    assert not (raiz_maxsync / 'perfis' / 'filial').exists()
