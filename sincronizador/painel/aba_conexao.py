"""Aba Conexão: preset, pasta de origem, destino (campos do tipo de destino), senha, adotar e o serviço."""
from pathlib import Path

from PySide6.QtWidgets import (QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton)

from sincronizador.motor import credencial
from sincronizador.motor.agendador import Perfil, Sincronizador, conexao_de, pasta_perfil
from sincronizador.motor.destino import TIPOS
from sincronizador.motor.mapeamento import carregar_preset
from sincronizador.painel.aba import Aba
from sincronizador.painel.megui.dialogo import perguntar
from sincronizador.painel.trabalho import Tarefa
from sincronizador.raiz import localizar_preset, pasta_perfis, presets_disponiveis
from sincronizador.servico import windows

_ROTULO_SERVICO = {'rodando': 'Serviço rodando', 'parado': 'Serviço parado',
                   'não instalado': 'Serviço não instalado: o painel sincroniza enquanto estiver aberto'}


def pasta_de_rede(pasta: Path) -> bool:
    """Caminho UNC ou unidade mapeada: o serviço roda como SYSTEM e não enxerga pastas de rede."""
    ancora = pasta.anchor
    if ancora.startswith('\\\\'):
        return True
    import ctypes
    return bool(ancora) and ctypes.windll.kernel32.GetDriveTypeW(ancora) == 4  # DRIVE_REMOTE


def _sem_senha(texto: str, *senhas: str) -> str:
    for s in senhas:
        if s:
            texto = texto.replace(s, '•••')
    return texto


class AbaConexao(Aba):
    rotulo = 'Conexão'
    acao = 'Salvar'
    rolar = True

    def __init__(self, janela):
        super().__init__(janela)
        self._tarefa = None
        titulo = QLabel('Conexão')
        titulo.setProperty('role', 'titulo')
        self.lay.addWidget(titulo)
        self.form = QFormLayout()
        self.nome = QLineEdit()
        self.preset = QComboBox()
        for pasta, nome in presets_disponiveis():
            self.preset.addItem(nome, pasta)
        self.preset.currentIndexChanged.connect(lambda _i: self._montar_destino())
        self.origem = QLineEdit()
        escolher = QPushButton('Escolher pasta')
        escolher.clicked.connect(self._escolher_origem)
        linha_origem = QHBoxLayout()
        linha_origem.addWidget(self.origem, 1)
        linha_origem.addWidget(escolher)
        self.form.addRow('Nome do perfil', self.nome)
        self.form.addRow('Preset', self.preset)
        self.form.addRow('Pasta de origem', linha_origem)
        self.lay.addLayout(self.form)

        destino = QLabel('Destino')
        destino.setProperty('role', 'secao')
        self.lay.addWidget(destino)
        self.form_destino = QFormLayout()
        self.lay.addLayout(self.form_destino)
        self.campos_destino: dict[str, QLineEdit] = {}
        self.senha = QLineEdit()
        self.senha.setEchoMode(QLineEdit.EchoMode.Password)

        botoes = QHBoxLayout()
        for texto, funcao in (('Testar conexão', self.testar), ('Adotar banco em uso', self.adotar),
                              ('Novo perfil', self.novo)):
            b = QPushButton(texto)
            b.clicked.connect(funcao)
            botoes.addWidget(b)
        botoes.addStretch(1)
        self.lay.addLayout(botoes)
        self.mensagem = QLabel()
        self.mensagem.setProperty('role', 'info')
        self.mensagem.setWordWrap(True)
        self.lay.addWidget(self.mensagem)

        servico = QLabel('Serviço do Windows')
        servico.setProperty('role', 'secao')
        self.lay.addWidget(servico)
        linha_servico = QHBoxLayout()
        self.estado_servico = QLabel()
        self.iniciar_servico = QPushButton('Iniciar')
        self.iniciar_servico.clicked.connect(lambda: self._servico(windows.iniciar))
        self.parar_servico = QPushButton('Parar')
        self.parar_servico.clicked.connect(lambda: self._servico(windows.parar))
        linha_servico.addWidget(self.estado_servico)          # botões junto do estado, longe da ação flutuante
        linha_servico.addWidget(self.iniciar_servico)
        linha_servico.addWidget(self.parar_servico)
        linha_servico.addStretch(1)
        self.lay.addLayout(linha_servico)
        self.lay.addStretch(1)
        self._montar_destino()

    # ------------------------------------------------------------- formulário
    def _tipo(self):
        pasta = self.preset.currentData()
        return TIPOS[carregar_preset(localizar_preset(pasta)).destino_tipo] if pasta else None

    def _montar_destino(self, perfil: Perfil | None = None) -> None:
        while self.form_destino.rowCount():
            self.form_destino.removeRow(0)
        self.campos_destino = {}
        self.senha = QLineEdit()
        self.senha.setEchoMode(QLineEdit.EchoMode.Password)
        tipo = self._tipo()
        if not tipo:
            return
        conexao = conexao_de(perfil) if perfil else {}
        for campo in tipo.campos:
            caixa = QLineEdit(str(conexao.get(campo.nome, campo.padrao)))
            caixa.setAccessibleName(campo.rotulo)
            self.campos_destino[campo.nome] = caixa
            self.form_destino.addRow(campo.rotulo, caixa)
        if perfil:
            self.senha.setPlaceholderText('Em branco mantém a senha atual')
        self.form_destino.addRow('Senha', self.senha)

    def carregar(self) -> None:
        perfil = self.janela.perfil()
        self.nome.setText(perfil.nome if perfil else '')
        self.nome.setReadOnly(perfil is not None)
        self.origem.setText(str(perfil.pasta_origem) if perfil else '')
        if perfil:
            indice = self.preset.findData(localizar_preset(perfil.preset).name)
            self.preset.blockSignals(True)
            self.preset.setCurrentIndex(max(indice, 0))
            self.preset.blockSignals(False)
        self._montar_destino(perfil)
        self.mensagem.clear()
        self.atualizar()

    def atualizar(self) -> None:
        situacao = self.janela.servico()
        self.estado_servico.setText(_ROTULO_SERVICO[situacao])
        self.iniciar_servico.setEnabled(situacao == 'parado')
        self.parar_servico.setEnabled(situacao == 'rodando')

    def novo(self) -> None:
        self.janela.seletor.blockSignals(True)
        self.janela.seletor.setCurrentIndex(-1)
        self.janela.seletor.blockSignals(False)
        self.janela._trocar_perfil('')

    def _escolher_origem(self) -> None:
        pasta = QFileDialog.getExistingDirectory(self, 'Pasta de origem', self.origem.text())
        if pasta:
            self.origem.setText(pasta)

    def _avisar(self, texto: str, papel: str = 'info') -> None:
        self.mensagem.setText(texto)
        self.mensagem.setProperty('role', papel)
        self.mensagem.style().unpolish(self.mensagem)
        self.mensagem.style().polish(self.mensagem)

    def _senha(self, atual: Perfil | None) -> str | None:
        if self.senha.text():
            return self.senha.text()
        return credencial.revelar(atual.senha_protegida) if atual else None

    # ------------------------------------------------------------- ações
    def executar_acao(self) -> None:
        """Salvar: senha nova protegida; em branco mantém a atual (regravada no formato da máquina)."""
        atual = self.janela.perfil()
        nome = self.nome.text().strip()
        try:
            pasta_perfil(nome)
        except ValueError as erro:
            return self._avisar(str(erro), 'erro')
        origem = Path(self.origem.text().strip())
        if not origem.is_dir():
            return self._avisar(f'Pasta de origem não encontrada: {origem}', 'erro')
        if pasta_de_rede(origem):
            return self._avisar('A pasta de origem está na rede. O serviço do MaxSync roda neste servidor como '
                                'SYSTEM e só lê pastas locais: instale o MaxSync na máquina dos arquivos do Autosys.',
                                'erro')
        if atual is None and (pasta_perfil(nome, pasta_perfis()) / 'perfil.json').exists():
            return self._avisar(f'O perfil "{nome}" já existe.', 'erro')
        try:
            senha = self._senha(atual)
        except credencial.SenhaIlegivel as erro:
            return self._avisar(str(erro), 'erro')
        if not senha:
            return self._avisar('Informe a senha do banco de destino.', 'erro')
        conexao = {**(conexao_de(atual) if atual else {}),
                   **{n: c.text().strip() for n, c in self.campos_destino.items()}}
        base = atual.__dict__ if atual else {}
        perfil = Perfil(**{**base, 'nome': nome, 'pasta_origem': origem, 'preset': self.preset.currentData(),
                           'servidor': conexao.get('servidor', 'localhost'),
                           'porta': int(conexao.get('porta') or 3050), 'banco': conexao.get('banco', ''),
                           'usuario': conexao.get('usuario') or 'SYSDBA',
                           'senha_protegida': credencial.proteger(senha)})
        self.janela.salvar_perfil(perfil)
        self.janela.recarregar_perfis(escolher=nome)
        self.janela.estado().pedir('recarregar')
        self._avisar(f'Perfil "{nome}" salvo.', 'ok')

    def testar(self) -> None:
        atual = self.janela.perfil()
        try:
            senha = self._senha(atual)
        except credencial.SenhaIlegivel as erro:
            return self._avisar(str(erro), 'erro')
        conexao = {n: c.text().strip() for n, c in self.campos_destino.items()}
        try:
            versao = self._tipo().conectar({'porta': 3050, 'usuario': 'SYSDBA', **conexao}, senha or '').testar()
        except Exception as erro:
            return self._avisar('Não foi possível conectar: ' + _sem_senha(str(erro), senha), 'erro')
        self._avisar(f'Conexão bem-sucedida ({versao}).', 'ok')

    def adotar(self) -> None:
        perfil = self.janela.perfil()
        if perfil is None:
            return self._avisar('Salve o perfil antes de adotar o banco.', 'erro')
        if not perguntar(self, 'Adotar banco em uso',
                         'Ligar os cadastros da origem aos que o destino já tem? Nada é gravado no destino.'):
            return
        self._avisar('Adotando o banco em uso…')

        def rodar():
            from sincronizador.motor.adotar import adotar
            sinc = Sincronizador(perfil, raiz=pasta_perfis())
            try:
                with sinc.exclusivo():
                    sessao = sinc.abrir_sessao()
                    try:
                        return adotar(sinc.preset, sinc.origem, sessao, sinc.estado)
                    finally:
                        sessao.fechar()
            finally:
                sinc.fechar()

        self._tarefa = Tarefa(rodar, self)
        self._tarefa.terminou.connect(lambda contagem: self._avisar(
            'Banco adotado: ' + ', '.join(f'{n} {t}' for t, n in sorted(dict(contagem).items())) + '.', 'ok'))
        self._tarefa.falhou.connect(lambda texto: self._avisar('Não foi possível adotar: ' + texto, 'erro'))
        self._tarefa.iniciar()

    def _servico(self, funcao) -> None:
        try:
            funcao()
        except Exception as erro:
            self._avisar(f'Não foi possível mudar o serviço: {erro}', 'erro')
        self.atualizar()
