"""Agendador paralelo e perfil do cliente.

`executar_ciclo` roda as entidades de um preset num pool de threads: cada entidade começa assim que
todas as suas dependências terminaram sem erro (sem níveis fixos); dependência com erro vira
`Resultado` com erro, sem rodar. Cada entidade abre e fecha a própria sessão na sua thread.
`Sincronizador` é a entrada única de um perfil: mantém o pool e o estado vivos entre ciclos e
recusa um segundo ciclo simultâneo.
"""
import json
import os
import re
import threading
import time
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Executor, ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from .ciclo import Resultado, sincronizar_entidade
from .credencial import revelar
from .destino import Sessao
from .destino.upsystem import UpSystem
from .estado import Estado
from .mapeamento import Preset, carregar_preset
from .origem.dbf import OrigemDbf

_NOME_VALIDO = re.compile(r'[A-Za-z0-9_-]+')


class CicloEmAndamento(RuntimeError):
    pass


def _validar(preset: Preset) -> None:
    ents = preset.entidades
    for nome, ent in ents.items():
        for dep in ent.depende_de:
            if dep not in ents:
                raise ValueError(f'Entidade "{nome}" depende de "{dep}", que não existe no preset.')
    estado: dict[str, int] = {}  # 1 = visitando, 2 = pronta

    def visitar(nome: str, caminho: list[str]) -> None:
        if estado.get(nome) == 2:
            return
        if estado.get(nome) == 1:
            raise ValueError('Dependências em ciclo: ' + ' -> '.join([*caminho[caminho.index(nome):], nome]))
        estado[nome] = 1
        for dep in ents[nome].depende_de:
            visitar(dep, [*caminho, nome])
        estado[nome] = 2

    for nome in ents:
        visitar(nome, [])


def _rodar_entidade(preset, nome, origem, abrir_sessao, estado, simular, completa, ciclo) -> Resultado:
    inicio = time.perf_counter()
    try:
        sessao = abrir_sessao()
    except Exception as exc:
        res = Resultado(nome, erro=str(exc) or type(exc).__name__, simulado=simular)
    else:
        try:
            res = sincronizar_entidade(preset, nome, origem, sessao, estado, simular=simular, completa=completa,
                                       ciclo=ciclo)
        finally:
            try:
                sessao.fechar()
            except Exception:
                pass
    res.segundos = time.perf_counter() - inicio
    return res


def executar_ciclo(preset: Preset, origem: OrigemDbf, abrir_sessao: Callable[[], Sessao], estado: Estado,
                   simular: bool = False, completa: bool = False, max_threads: int = 4,
                   ao_terminar: Callable[[Resultado], None] | None = None,
                   executor: Executor | None = None) -> list[Resultado]:
    _validar(preset)
    ents = preset.entidades
    ciclo = datetime.now().strftime('%Y%m%d%H%M%S')
    proprio = executor is None
    pool = executor or ThreadPoolExecutor(max_workers=max_threads)
    resultados: dict[str, Resultado] = {}
    pendentes = set(ents)
    em_voo: dict = {}

    falha_callback: list[BaseException] = []

    def concluir(res: Resultado) -> None:
        resultados[res.entidade] = res
        if ao_terminar and not falha_callback:
            try:
                ao_terminar(res)
            except Exception as exc:  # o ciclo escoa o que já roda e só então propaga
                falha_callback.append(exc)

    try:
        while (pendentes and not falha_callback) or em_voo:
            for nome in sorted(pendentes) if not falha_callback else ():
                deps = ents[nome].depende_de
                ruim = next((d for d in deps if d in resultados and resultados[d].erro), None)
                if ruim is not None:
                    pendentes.discard(nome)
                    concluir(Resultado(nome, erro=f'Dependência com erro: {ruim}', simulado=simular))
                elif all(d in resultados for d in deps):
                    pendentes.discard(nome)
                    em_voo[pool.submit(_rodar_entidade, preset, nome, origem, abrir_sessao, estado, simular,
                                       completa, ciclo)] = nome
            if not em_voo:
                continue  # só havia bloqueios; reavalia os dependentes deles
            prontos, _ = wait(em_voo, return_when=FIRST_COMPLETED)
            for f in prontos:
                nome = em_voo.pop(f)
                try:
                    res = f.result()
                except Exception as exc:  # defesa: _rodar_entidade não deve levantar
                    res = Resultado(nome, erro=str(exc) or type(exc).__name__, simulado=simular)
                concluir(res)
    finally:
        if proprio:
            pool.shutdown(wait=True)
    if falha_callback:
        raise falha_callback[0]
    return list(resultados.values())


@dataclass
class Perfil:
    nome: str
    pasta_origem: Path
    servidor: str
    porta: int
    banco: str
    usuario: str
    senha_protegida: str
    preset: str
    ajustes: dict = field(default_factory=dict)
    intervalo_min: int = 5
    conferencia_diaria: str = '12:00'


PROJETO = Path(__file__).resolve().parents[2]


def _raiz_perfis(raiz: Path | None) -> Path:
    """Pasta dos perfis: `raiz`, senão SINC_PERFIS, senão `perfis` na pasta do projeto (não a pasta atual)."""
    return Path(raiz) if raiz else Path(os.environ.get('SINC_PERFIS') or PROJETO / 'perfis')


def pasta_perfil(nome: str, raiz: Path | None = None) -> Path:
    if not _NOME_VALIDO.fullmatch(nome or ''):
        raise ValueError(f'Nome de perfil inválido: "{nome}". Use só letras, números, "_" e "-".')
    return _raiz_perfis(raiz) / nome


def salvar_perfil(p: Perfil, raiz: Path | None = None) -> None:
    pasta = pasta_perfil(p.nome, raiz)
    pasta.mkdir(parents=True, exist_ok=True)
    dados = asdict(p)
    dados['pasta_origem'] = str(p.pasta_origem)
    (pasta / 'perfil.json').write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding='utf-8')


def carregar_perfil(nome: str, raiz: Path | None = None) -> Perfil:
    dados = json.loads((pasta_perfil(nome, raiz) / 'perfil.json').read_text(encoding='utf-8'))
    dados['pasta_origem'] = Path(dados['pasta_origem'])
    return Perfil(**dados)


class Sincronizador:
    """Entrada única de um perfil: um ciclo por vez, pool e estado reaproveitados entre ciclos."""

    def __init__(self, perfil: Perfil, raiz_presets: Path | None = None, max_threads: int = 4, *,
                 raiz: Path | None = None, preset: Preset | None = None, origem: OrigemDbf | None = None,
                 abrir_sessao: Callable[[], Sessao] | None = None):
        self.perfil = perfil
        pasta = pasta_perfil(perfil.nome, raiz)
        pasta.mkdir(parents=True, exist_ok=True)
        raiz_presets = raiz_presets or PROJETO / 'presets'
        self.preset = preset or carregar_preset(raiz_presets / perfil.preset, perfil.ajustes)
        self.origem = origem or OrigemDbf(perfil.pasta_origem)
        self.abrir_sessao = abrir_sessao or UpSystem(perfil.servidor, perfil.porta, perfil.banco, perfil.usuario,
                                                      revelar(perfil.senha_protegida)).abrir
        self.estado = Estado(pasta / 'estado.sqlite')
        self._executor = ThreadPoolExecutor(max_workers=max_threads)
        self._max_threads = max_threads
        self._trava = threading.Lock()

    def ciclo(self, simular: bool = False, completa: bool = False,
              ao_terminar: Callable[[Resultado], None] | None = None) -> list[Resultado]:
        if not self._trava.acquire(blocking=False):
            raise CicloEmAndamento('Já existe um ciclo em andamento neste perfil.')
        try:
            return executar_ciclo(self.preset, self.origem, self.abrir_sessao, self.estado, simular=simular,
                                  completa=completa, max_threads=self._max_threads, ao_terminar=ao_terminar,
                                  executor=self._executor)
        finally:
            self._trava.release()

    def fechar(self) -> None:
        with self._trava:  # espera um ciclo em andamento terminar
            self._executor.shutdown(wait=True)
            self.estado.close()
