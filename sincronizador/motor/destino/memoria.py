"""Sessão em memória para os testes do motor."""
import copy
from collections.abc import Callable


from . import RegistroRecusado


class ChaveDuplicadaError(RegistroRecusado):
    """Inserção com chave primária já existente (como o banco real recusaria)."""


class SessaoMemoria:
    def __init__(self, tabelas: dict[str, list[dict]] | None = None,
                 colunas: dict[str, dict[str, str]] | None = None,
                 falhar_em: Callable[[str, str, dict], bool] | None = None,
                 chaves: dict[str, list[str]] | None = None,
                 recusar_em: Callable[[str, str, dict], bool] | None = None):
        """`falhar_em`: a operação levanta RuntimeError (falha que derruba a entidade); `recusar_em`: levanta
        RegistroRecusado, como o banco que recusa um registro (valor fora da faixa, restrição)."""
        self._chaves = chaves or {}
        self.recusar_em = recusar_em
        self._pontos: dict[str, tuple[int, int]] = {}  # nome -> (tamanho do desfazer, tamanho de comandos)
        self._desfazer: list[Callable[[], None]] = []  # desde o ponto mais antigo
        self.tabelas = copy.deepcopy(tabelas) if tabelas else {}
        self._colunas = colunas or {}
        self.falhar_em = falhar_em
        self.comandos: list[tuple[str, str, dict]] = []
        self._durável = copy.deepcopy(self.tabelas)

    def _checar(self, operacao: str, tabela: str, dados: dict) -> None:
        if self.falhar_em and self.falhar_em(operacao, tabela, dados):
            raise RuntimeError(f'falha simulada em {operacao} {tabela}')
        if self.recusar_em and self.recusar_em(operacao, tabela, dados):
            raise RegistroRecusado(f'{tabela} recusou o registro (simulado)')

    def ler(self, tabela, chave, colunas=None, filtro=None):
        resultado = {}
        for linha in self.tabelas.get(tabela, []):
            if filtro and any(linha.get(c) != v for c, v in filtro.items()):
                continue
            copia = dict(linha) if colunas is None else {c: linha.get(c) for c in colunas}
            for c in chave:
                copia.setdefault(c, linha.get(c))
            resultado[tuple(linha.get(c) for c in chave)] = copia
        return resultado

    def inserir(self, tabela, linha):
        self._checar('inserir', tabela, linha)
        pk = self._chaves.get(tabela)
        if pk and self._achar(tabela, {c: linha.get(c) for c in pk}) is not None:
            raise ChaveDuplicadaError(f'chave duplicada em {tabela}')
        self.comandos.append(('inserir', tabela, dict(linha)))
        nova = dict(linha)
        self.tabelas.setdefault(tabela, []).append(nova)
        if self._pontos:
            self._desfazer.append(lambda: self.tabelas[tabela].remove(nova))

    def _achar(self, tabela, chave):
        for linha in self.tabelas.get(tabela, []):
            if all(linha.get(k) == v for k, v in chave.items()):
                return linha
        return None

    def atualizar(self, tabela, chave, campos):
        dados = {'chave': dict(chave), 'campos': dict(campos)}
        self._checar('atualizar', tabela, dados)
        self.comandos.append(('atualizar', tabela, dados))
        linha = self._achar(tabela, chave)
        if linha is not None:
            if self._pontos:
                antes = dict(linha)
                self._desfazer.append(lambda: (linha.clear(), linha.update(antes)))
            linha.update(campos)

    def excluir(self, tabela, chave):
        self._checar('excluir', tabela, dict(chave))
        self.comandos.append(('excluir', tabela, dict(chave)))
        linha = self._achar(tabela, chave)
        if linha is not None:
            i = self.tabelas[tabela].index(linha)
            del self.tabelas[tabela][i]
            if self._pontos:
                self._desfazer.append(lambda: self.tabelas[tabela].insert(i, linha))

    def maior(self, tabela, coluna):
        valores = [l[coluna] for l in self.tabelas.get(tabela, []) if l.get(coluna) is not None]
        return max(valores) if valores else 0

    def colunas(self, tabela):
        return dict(self._colunas.get(tabela, {}))

    def savepoint(self, nome):
        self._pontos[nome] = (len(self._desfazer), len(self.comandos))

    def rollback_to(self, nome):
        n_desfazer, n_comandos = self._pontos[nome]
        while len(self._desfazer) > n_desfazer:
            self._desfazer.pop()()
        del self.comandos[n_comandos:]

    def _sem_pontos(self):
        self._pontos.clear()
        self._desfazer.clear()

    def commit(self):
        self._durável = copy.deepcopy(self.tabelas)
        self._sem_pontos()

    def rollback(self):
        self.tabelas = copy.deepcopy(self._durável)
        self._sem_pontos()

    def fechar(self):
        self.rollback()
