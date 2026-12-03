"""Sessão em memória para os testes do motor."""
import copy
from collections.abc import Callable


class ChaveDuplicadaError(RuntimeError):
    """Inserção com chave primária já existente (como o banco real recusaria)."""


class SessaoMemoria:
    def __init__(self, tabelas: dict[str, list[dict]] | None = None,
                 colunas: dict[str, dict[str, str]] | None = None,
                 falhar_em: Callable[[str, str, dict], bool] | None = None,
                 chaves: dict[str, list[str]] | None = None):
        self._chaves = chaves or {}
        self.tabelas = copy.deepcopy(tabelas) if tabelas else {}
        self._colunas = colunas or {}
        self.falhar_em = falhar_em
        self.comandos: list[tuple[str, str, dict]] = []
        self._durável = copy.deepcopy(self.tabelas)

    def _checar(self, operacao: str, tabela: str, dados: dict) -> None:
        if self.falhar_em and self.falhar_em(operacao, tabela, dados):
            raise RuntimeError(f'falha simulada em {operacao} {tabela}')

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
        self.tabelas.setdefault(tabela, []).append(dict(linha))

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
            linha.update(campos)

    def excluir(self, tabela, chave):
        self._checar('excluir', tabela, dict(chave))
        self.comandos.append(('excluir', tabela, dict(chave)))
        linha = self._achar(tabela, chave)
        if linha is not None:
            self.tabelas[tabela].remove(linha)

    def maior(self, tabela, coluna):
        valores = [l[coluna] for l in self.tabelas.get(tabela, []) if l.get(coluna) is not None]
        return max(valores) if valores else 0

    def colunas(self, tabela):
        return dict(self._colunas.get(tabela, {}))

    def commit(self):
        self._durável = copy.deepcopy(self.tabelas)

    def rollback(self):
        self.tabelas = copy.deepcopy(self._durável)

    def fechar(self):
        self.rollback()
