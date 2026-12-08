"""Agendador paralelo e perfil do cliente.

`executar_ciclo` roda as entidades de um preset num pool de threads: cada entidade começa assim que
todas as suas dependências terminaram sem erro (sem níveis fixos); dependência com erro vira
`Resultado` com erro, sem rodar. Cada entidade abre e fecha a própria sessão na sua thread.
`Sincronizador` é a entrada única de um perfil: mantém o pool e o estado vivos entre ciclos e
recusa um segundo ciclo simultâneo do perfil, na mesma instância ou em outra (outra thread ou outro processo),
pela trava do sistema no arquivo `perfis/<nome>/ciclo.lock`.
"""
import json
import msvcrt
import os
import re
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from concurrent.futures import FIRST_COMPLETED, Executor, ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass, field
from datetime import datetime, time as hora, timedelta
from pathlib import Path

from .ciclo import Resultado, sincronizar_entidade
from .credencial import revelar
from .destino import Sessao
from ..raiz import localizar_preset, pasta_perfis
from .destino import TIPOS
from .estado import Estado
from .mapeamento import Preset, carregar_preset
from .origem.dbf import OrigemDbf

_NOME_VALIDO = re.compile(r'[A-Za-z0-9_-]+')


class CicloEmAndamento(RuntimeError):
    pass


class _TravaArquivo:
    """Trava do sistema (msvcrt, sem espera) no 1º byte de um arquivo. Vale entre processos e entre instâncias; o
    sistema a solta se o processo morrer, então um arquivo que sobrou não bloqueia nada (conta a trava, não o
    arquivo existir)."""

    def __init__(self, caminho):
        self.caminho = Path(caminho)
        self._arquivo = None

    def adquirir(self) -> bool:
        arquivo = open(self.caminho, 'a+b')
        try:
            arquivo.seek(0)
            msvcrt.locking(arquivo.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            arquivo.close()
            return False
        self._arquivo = arquivo
        return True

    def liberar(self) -> None:
        arquivo, self._arquivo = self._arquivo, None
        if arquivo is None:
            return
        try:
            arquivo.seek(0)
            msvcrt.locking(arquivo.fileno(), msvcrt.LK_UNLCK, 1)
        finally:
            arquivo.close()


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
                   simular: bool = False, completa: bool | set[str] = False, max_threads: int = 4,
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
                    inteira = completa if isinstance(completa, bool) else nome in completa
                    em_voo[pool.submit(_rodar_entidade, preset, nome, origem, abrir_sessao, estado, simular,
                                       inteira, ciclo)] = nome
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
    ativo: bool = True  # sincronização automática (no intervalo); pedidos do painel rodam mesmo desligada


PROJETO = Path(__file__).resolve().parents[2]


def conexao_de(perfil: Perfil) -> dict:
    """Campos de conexão do destino guardados no perfil (os nomes de `TipoDestino.campos`)."""
    return {'servidor': perfil.servidor, 'porta': perfil.porta, 'banco': perfil.banco, 'usuario': perfil.usuario}


def _raiz_perfis(raiz: Path | None) -> Path:
    r"""Pasta dos perfis: `raiz`, senão SINC_PERFIS, senão `perfis` na raiz do MaxSync (`C:\MaxSync\perfis`)."""
    return Path(raiz) if raiz else Path(os.environ.get('SINC_PERFIS') or pasta_perfis())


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


def _hora_conferencia(texto: str) -> hora:
    try:
        return hora.fromisoformat(texto)
    except (TypeError, ValueError):
        motivo = f'Perfil com conferencia_diaria inválida: "{texto}". Use a hora do dia, ex.: "12:00".'
        raise ValueError(motivo) from None


# entidade que falhou na conferência tenta de novo, completa, no máximo uma vez neste intervalo
REPETIR_CONFERENCIA = timedelta(hours=1)


def conferencia_devida(sucesso: datetime | None, tentativa: datetime | None, agora: datetime,
                       conferencia: hora) -> bool:
    """O primeiro ciclo depois da hora da conferência de cada dia lê a entidade inteira: devida se o último completo
    sem erro dela é anterior à última vez que o relógio passou por essa hora (hoje, ou ontem se ainda não deu a
    hora) e a última tentativa foi há mais de `REPETIR_CONFERENCIA` (a que falha não relê tudo a cada ciclo)."""
    limite = datetime.combine(agora.date(), conferencia)
    if agora < limite:
        limite -= timedelta(days=1)
    return ((sucesso is None or sucesso < limite)
            and (tentativa is None or agora - tentativa > REPETIR_CONFERENCIA))


class Sincronizador:
    """Entrada única de um perfil: um ciclo por vez, pool e estado reaproveitados entre ciclos."""

    def __init__(self, perfil: Perfil, raiz_presets: Path | None = None, max_threads: int = 4, *,
                 raiz: Path | None = None, preset: Preset | None = None, origem: OrigemDbf | None = None,
                 abrir_sessao: Callable[[], Sessao] | None = None, relogio: Callable[[], datetime] = datetime.now):
        self.perfil = perfil
        self._conferencia = _hora_conferencia(perfil.conferencia_diaria)
        self._relogio = relogio
        self.ultimos_completos: set[str] = set()  # entidades que o último `ciclo` leu inteiras
        pasta = pasta_perfil(perfil.nome, raiz)
        pasta.mkdir(parents=True, exist_ok=True)
        if not preset:
            pasta_preset = raiz_presets / perfil.preset if raiz_presets else localizar_preset(perfil.preset)
            preset = carregar_preset(pasta_preset, perfil.ajustes)
        self.preset = preset
        self.origem = origem or OrigemDbf(perfil.pasta_origem)
        self.abrir_sessao = abrir_sessao or TIPOS[preset.destino_tipo].conectar(
            conexao_de(perfil), revelar(perfil.senha_protegida)).abrir
        self.estado = Estado(pasta / 'estado.sqlite')
        self._executor = ThreadPoolExecutor(max_workers=max_threads)
        self._max_threads = max_threads
        self._trava = threading.RLock()  # reentrante: `exclusivo` em volta de `ciclo` na mesma thread
        self._arquivo = _TravaArquivo(pasta / 'ciclo.lock')
        self._niveis = 0

    @contextmanager
    def exclusivo(self) -> Iterator[None]:
        """Só um ciclo do perfil por vez: nesta instância (outra thread) e em qualquer outra instância ou processo.
        Ocupado: CicloEmAndamento. Reentrante na mesma thread (ex.: adotar e ciclo da linha de comando)."""
        if not self._trava.acquire(blocking=False):
            raise CicloEmAndamento('Já existe um ciclo em andamento neste perfil.')
        try:
            if self._niveis == 0 and not self._arquivo.adquirir():
                raise CicloEmAndamento('Já existe um ciclo em andamento neste perfil (em outro processo).')
            self._niveis += 1
            try:
                yield
            finally:
                self._niveis -= 1
                if self._niveis == 0:
                    self._arquivo.liberar()
        finally:
            self._trava.release()

    def conferencia_devida(self) -> set[str]:
        """Entidades que o próximo ciclo lê inteiras pela conferência diária (`Perfil.conferencia_diaria`)."""
        agora, registro = self._relogio(), self.estado.conferencias()
        return {n for n in self.preset.entidades
                if conferencia_devida(*registro.get(n, (None, None)), agora, self._conferencia)}

    def ciclo(self, simular: bool = False, completa: bool | set[str] = False,
              ao_terminar: Callable[[Resultado], None] | None = None) -> list[Resultado]:
        """`completa`: True (todas) ou as entidades a ler inteiras; a elas se juntam as da conferência diária (ficam
        em `ultimos_completos`). Fora da simulação, cada completa registra a tentativa e, sem erro, o sucesso."""
        def terminar(r: Resultado) -> None:
            if r.erro:  # a mensagem de recuperação manda usar o perfil pelo nome
                r.erro = r.erro.replace('<perfil>', self.perfil.nome)
            if ao_terminar:
                ao_terminar(r)

        with self.exclusivo():
            inicio = self._relogio()
            completas = set(self.preset.entidades) if completa is True else set(completa or ())
            completas |= self.conferencia_devida()
            self.ultimos_completos = completas
            resultados = executar_ciclo(self.preset, self.origem, self.abrir_sessao, self.estado, simular=simular,
                                        completa=completas, max_threads=self._max_threads, ao_terminar=terminar,
                                        executor=self._executor)
            if completas and not simular:
                self.estado.registrar_conferencia(inicio, {r.entidade for r in resultados} & completas,
                                                  {r.entidade for r in resultados if not r.erro} & completas)
            return resultados

    def fechar(self) -> None:
        with self._trava:  # espera um ciclo em andamento terminar
            self._executor.shutdown(wait=True)
            self.estado.close()
