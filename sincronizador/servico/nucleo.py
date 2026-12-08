"""Núcleo do serviço do MaxSync, sem nada do Windows: agenda os ciclos de cada perfil e atende os pedidos do painel.

Um `Sincronizador` por perfil, criado na primeira vez e refeito quando o `perfil.json` muda ou chega o pedido
`recarregar`. Cada perfil gira na sua thread: um ciclo longo de uma loja não atrasa a outra nem os pedidos dela.
Erro de um perfil (arquivo corrompido, preset que não existe, banco fora do ar) vai para o log com o nome dele e
os outros seguem.
"""
import logging
from concurrent.futures import Future, ThreadPoolExecutor, wait
from datetime import datetime, timedelta
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable

from sincronizador.motor.agendador import CicloEmAndamento, Sincronizador, carregar_perfil

log = logging.getLogger('maxsync.servico')

_OPCOES = {'sincronizar': {}, 'simular': {'simular': True}, 'completa': {'completa': True}}


def configurar_log(raiz: Path) -> None:
    pasta = Path(raiz) / 'logs'
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = str(pasta / 'servico.log')
    if any(getattr(h, 'baseFilename', None) == arquivo for h in log.handlers):
        return
    for h in list(log.handlers):
        log.removeHandler(h)
        h.close()
    handler = RotatingFileHandler(arquivo, maxBytes=1_000_000, backupCount=5, encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
    log.addHandler(handler)
    log.setLevel(logging.INFO)


class _Perfil:
    def __init__(self, sinc, mtime: float):
        self.sinc, self.mtime = sinc, mtime
        self.ultimo: datetime | None = None  # início do último ciclo agendado


class Nucleo:
    def __init__(self, raiz: Path, relogio: Callable[[], datetime] = datetime.now, fabrica=Sincronizador):
        self.raiz = Path(raiz)
        self.perfis = self.raiz / 'perfis'
        self._relogio, self._fabrica = relogio, fabrica
        self._abertos: dict[str, _Perfil] = {}
        self._em_voo: dict[str, Future] = {}
        self._vistos: set[str] = set()
        self._falhas: dict[str, tuple] = {}  # último erro logado por perfil: o mesmo não se repete a cada giro
        self._pool = ThreadPoolExecutor(thread_name_prefix='perfil')
        configurar_log(self.raiz)

    def _nomes(self) -> list[str]:
        if not self.perfis.is_dir():
            return []
        return sorted(p.name for p in self.perfis.iterdir() if (p / 'perfil.json').is_file())

    def passo(self, esperar: bool = False) -> None:
        """Um giro: cada perfil que não está ocupado ganha uma volta na sua thread."""
        nomes = self._nomes()
        for nome in set(self._abertos) - set(nomes):  # perfil apagado
            if nome not in self._em_voo:
                self._fechar(nome)
        for nome in nomes:
            if nome not in self._em_voo:
                futuro = self._pool.submit(self._girar, nome)
                self._em_voo[nome] = futuro
                futuro.add_done_callback(lambda _f, n=nome: self._em_voo.pop(n, None))
        if esperar:
            wait(list(self._em_voo.values()))

    def _girar(self, nome: str) -> None:
        try:
            self._girar_perfil(nome)
        except Exception as erro:
            arquivo = self.perfis / nome / 'perfil.json'
            chave = (arquivo.stat().st_mtime if arquivo.exists() else None, type(erro), str(erro))
            if self._falhas.get(nome) != chave:
                self._falhas[nome] = chave
                log.exception('Perfil "%s": falha no serviço.', nome)
        else:
            self._falhas.pop(nome, None)

    def _abrir(self, nome: str) -> _Perfil:
        mtime = (self.perfis / nome / 'perfil.json').stat().st_mtime
        aberto = self._abertos.get(nome)
        if aberto and aberto.mtime != mtime:  # perfil salvo pelo painel
            self._fechar(nome)
            aberto = None
        if not aberto:
            perfil = carregar_perfil(nome, self.perfis)
            primeira = nome not in self._vistos
            aberto = self._abertos[nome] = _Perfil(self._fabrica(perfil, raiz=self.perfis), mtime)
            if primeira:  # serviço que caiu no meio de um pedido: ele volta para a fila
                aberto.sinc.estado.reabrir_pedidos()
                self._vistos.add(nome)
            log.info('Perfil "%s" aberto.', nome)
        return aberto

    def _fechar(self, nome: str) -> None:
        aberto = self._abertos.pop(nome, None)
        if aberto:
            try:
                aberto.sinc.fechar()
            except Exception:
                log.exception('Perfil "%s": falha ao fechar.', nome)

    def _girar_perfil(self, nome: str) -> None:
        aberto = self._abrir(nome)
        pedido = aberto.sinc.estado.proximo_pedido()
        if pedido:
            self._atender(nome, aberto, pedido)
            return
        perfil = aberto.sinc.perfil
        agora = self._relogio()
        if perfil.ativo and (aberto.ultimo is None
                             or agora >= aberto.ultimo + timedelta(minutes=perfil.intervalo_min)):
            try:
                self._ciclo(nome, aberto, 'agendado', {})
                aberto.ultimo = agora
            except CicloEmAndamento:
                log.info('Perfil "%s": ciclo agendado adiado, outro ciclo em andamento.', nome)

    def _atender(self, nome: str, aberto: _Perfil, pedido: dict) -> None:
        estado = aberto.sinc.estado
        if pedido['tipo'] == 'recarregar':
            estado.concluir_pedido(pedido['id'], None)
            self._fechar(nome)
            self._abrir(nome)
            log.info('Perfil "%s" recarregado a pedido do painel.', nome)
            return
        try:
            self._ciclo(nome, aberto, pedido['tipo'], _OPCOES[pedido['tipo']])
        except CicloEmAndamento:
            estado.devolver_pedido(pedido['id'])
            log.info('Perfil "%s": pedido %s aguarda o ciclo em andamento.', nome, pedido['tipo'])
            return
        except Exception as erro:
            estado.concluir_pedido(pedido['id'], str(erro))
            raise
        estado.concluir_pedido(pedido['id'], None)

    def _ciclo(self, nome: str, aberto: _Perfil, rotulo: str, opcoes: dict) -> None:
        inicio = self._relogio()
        resultados = aberto.sinc.ciclo(**opcoes)
        aberto.sinc.estado.registrar_resultados(rotulo, inicio, resultados)
        erros = [r.entidade for r in resultados if r.erro]
        log.info('Perfil "%s": ciclo %s com %d cadastro(s)%s.', nome, rotulo, len(resultados),
                 f', erro em {", ".join(erros)}' if erros else '')

    def fechar(self) -> None:
        wait(list(self._em_voo.values()))
        self._pool.shutdown(wait=True)
        for nome in list(self._abertos):
            self._fechar(nome)
