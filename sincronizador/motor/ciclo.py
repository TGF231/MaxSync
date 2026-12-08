"""Ciclo de sincronização de uma entidade: lê só o que mudou, grava só a diferença.

Ordem: assinatura do DBF igual (e não `completa`) → nada a fazer, sem abrir o DBF · lê a
partir da marca menos a margem · compara com o espelho → `alterados` · `desejados()` do
preset · para cada linha desejada, lê a atual pelo ID e grava só o que `decidir()` mandar ·
`commit` do destino e só então `estado.aplicar(lote)` (marca, assinatura, espelho, ids,
histórico). Simulação e erro desfazem o destino e não aplicam o lote.

Marca d'água: a maior data de alteração lida, mas nunca depois da hora local do início da leitura (data no
futuro, relógio errado numa estação: aviso) nem depois de um registro adiado. Leitura completa (`completa`,
`leitura_completa` ou sem marca): o que sumiu da origem sai do espelho (aviso), o cadastro no destino fica.

Isolamento: a identidade cuja linha desejada não se monta (dado da origem, regra do preset) ou que o banco recusa
(`RegistroRecusado`, sob um SAVEPOINT por identidade) fica de fora com aviso, sem ir para o espelho; as outras
seguem. Registro adiado (`ctx.adiar`: dono ou item citado ainda sem ID) também fica fora do espelho. Falha de
conexão ou trava derruba a entidade inteira.

Lista (`tipo='lista'`): a mesma leitura; `desejados()` devolve `{dono: {item: linha}}` e, para
cada dono afetado, inclui o item desejado ausente, remove só o item próprio (incluído pelo motor)
que deixou de ser desejado e nunca mexe no item do usuário. Ao fim, `regras.depois_das_listas(ent, ctx, sessao)`.

Várias tabelas (`tabela_destino` lista): `desejados()` devolve `{identidade: {tabela: linha}}`; um só ID
por identidade, que vai na última coluna da chave de cada tabela; cada tabela é lida e gravada à parte.
"""
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from collections.abc import Callable

from . import contexto as _contexto
from .contexto import Contexto, isolavel, texto_chave
from .conversoes import converter
from .decisao import decidir
from .destino import RegistroRecusado, Sessao
from .estado import Estado, Lote
from .mapeamento import Entidade, Preset
from .origem.dbf import OrigemDbf
from .valores import canonico, igual

_FORMATO_MARCA = '%Y%m%d%H%M%S'
_MARCA_VALIDA = re.compile(r'\d{14}')
_FUTURO = timedelta(minutes=5)  # data de alteração além disso no futuro: aviso de relógio
_PONTO = 'SINC_IDENTIDADE'  # SAVEPOINT de cada identidade


@dataclass
class Resultado:
    entidade: str
    lidos: int = 0
    alterados_origem: int = 0
    inseridos: int = 0
    atualizados: int = 0
    excluidos: int = 0
    campos: int = 0
    avisos: list[str] = field(default_factory=list)
    erro: str | None = None
    simulado: bool = False
    segundos: float = field(default=0.0, compare=False)  # duração da entidade (o agendador mede)


def campos_lidos_padrao(ent: Entidade) -> list[str]:
    """Origens dos campos ligados + chave + campo de alteração, sem repetição, em maiúsculas."""
    nomes = [c.origem for c in ent.campos if c.ligado and c.origem] + list(ent.chave_origem)
    if ent.campo_alteracao:
        nomes.append(ent.campo_alteracao)
    return list(dict.fromkeys(n.upper() for n in nomes))


def desejados_padrao(ent: Entidade, ctx: Contexto, alterados: set[tuple], regras: Any = None) -> dict[tuple, dict]:
    """Linha desejada de cada registro alterado: conversão dos campos com origem e regra dos calculados."""
    saida: dict[tuple, dict] = {}
    for chave, registro in ctx.registros(ent.nome).items():
        if chave not in alterados:
            continue
        try:
            saida[chave] = _linha_padrao(ent, ctx, registro, regras)
        except Exception as exc:
            if not isolavel(exc):
                raise
            ctx.pular(chave, exc)
    return saida


def _linha_padrao(ent: Entidade, ctx: Contexto, registro: dict, regras: Any) -> dict:
    linha: dict[str, Any] = {}
    for c in ent.campos:
        if not c.ligado:
            continue
        if not c.calculado:
            linha[c.destino] = converter(c.conversao, registro[c.origem.upper()], c.params)
        elif regras is not None and hasattr(regras, c.destino.lower()):
            linha[c.destino] = getattr(regras, c.destino.lower())(registro, ctx.parametros)
        elif c.conversao == 'constante':
            linha[c.destino] = converter(c.conversao, None, c.params)
    return linha


def _desde(marca: str | None, margem_s: int) -> str | None:
    if marca is None or not _MARCA_VALIDA.fullmatch(marca):
        return None
    return (datetime.strptime(marca, _FORMATO_MARCA) - timedelta(seconds=margem_s)).strftime(_FORMATO_MARCA)


_texto_chave = texto_chave


def _canonica(chave: tuple) -> tuple:
    return tuple(canonico(v) for v in chave)


class _Atuais:
    """Linha atual do destino por chave. Poucas identidades: uma leitura por chave. Acima de
    `contexto.LIMITE_EM_BLOCO`: a tabela é lida uma vez (filtrada pelas colunas da chave que têm o mesmo
    valor em todas as linhas desejadas, ex.: a empresa) e consultada em memória; o que o ciclo grava é
    refletido na memória, para que o resultado seja o mesmo da leitura por chave."""

    def __init__(self, sessao: Sessao, tabela: str, chave: list[str], colunas: list[str], chaves_dest: list[dict]):
        self._sessao, self._tabela, self._chave, self._colunas = sessao, tabela, chave, colunas
        self._bloco: dict[tuple, dict] | None = None
        if len(chaves_dest) > _contexto.LIMITE_EM_BLOCO:
            filtro = {c: chaves_dest[0][c] for c in chave[:-1]
                      if len({canonico(d[c]) for d in chaves_dest}) == 1}
            self._bloco = {_canonica(k): l for k, l in sessao.ler(tabela, chave, colunas, filtro or None).items()}

    def ler(self, chave_dest: dict) -> dict | None:
        if self._bloco is None:
            return next(iter(self._sessao.ler(self._tabela, self._chave, self._colunas, chave_dest).values()), None)
        linha = self._bloco.get(_canonica(tuple(chave_dest[c] for c in self._chave)))
        return None if linha is None else dict(linha)

    def gravou(self, chave_dest: dict, campos: dict) -> None:
        if self._bloco is not None:
            k = _canonica(tuple(chave_dest[c] for c in self._chave))
            linha = self._bloco.setdefault(k, {c: None for c in self._colunas})
            linha.update({c: v for c, v in {**campos, **chave_dest}.items() if c in linha or c in self._chave})


class _Identidade:
    """Gravações de uma identidade sob um SAVEPOINT (criado só antes da primeira gravação): se o banco recusar uma
    delas, `desfazer` volta o destino, o lote e os contadores ao ponto de antes da identidade."""

    def __init__(self, sessao: Sessao, lote: Lote, res: Resultado):
        self._sessao, self._lote, self._res = sessao, lote, res
        self._lote_antes = lote.posicao()
        self._res_antes = (res.inseridos, res.atualizados, res.excluidos, res.campos)
        self._marcado = False

    def gravar(self) -> None:
        if not self._marcado:
            self._sessao.savepoint(_PONTO)
            self._marcado = True

    def desfazer(self) -> None:
        if self._marcado:
            self._sessao.rollback_to(_PONTO)
        self._lote.voltar(self._lote_antes)
        self._res.inseridos, self._res.atualizados, self._res.excluidos, self._res.campos = self._res_antes


@dataclass
class _Leitura:
    """O que o ciclo leu da origem: registros, valores de `campos_lidos`, chaves alteradas e marca."""
    registros: dict[tuple, dict]
    lidos: dict[tuple, dict]
    alterados: set[tuple]
    marca: str | None
    repetidas: list[tuple] = field(default_factory=list)  # chaves vistas mais de uma vez na leitura
    datas: dict[tuple, str] = field(default_factory=dict)  # data de alteração válida de cada chave lida
    sumidos: set[tuple] = field(default_factory=set)  # leitura completa: do espelho, mas não mais na origem
    futuros: int = 0  # registros com data de alteração mais de 5 min depois do início da leitura
    avisos: list[str] = field(default_factory=list)  # do leitor (número inválido)


def _ler_origem(ent: Entidade, regras: Any, origem: OrigemDbf, estado: Estado, completa: bool,
                margem_s: int, relogio: Callable[[], datetime] = datetime.now) -> _Leitura:
    """Lê a partir da marca (menos a margem) e compara com o espelho para achar os alterados. A marca nova é a
    maior data lida, limitada à hora do início da leitura."""
    nomes = regras.campos_lidos(ent) if hasattr(regras, 'campos_lidos') else campos_lidos_padrao(ent)
    nomes = [n.upper() for n in nomes]
    # tabela pequena com `leitura_completa`: sempre lida inteira, para que chave repetida na origem
    # dê sempre o mesmo registro (o último do arquivo), e não o que a marca d'água deixar passar
    desde = None if completa or ent.leitura_completa else _desde(estado.marca(ent.nome), margem_s)
    chave_origem = [k.upper() for k in ent.chave_origem]
    alteracao = ent.campo_alteracao.upper() if ent.campo_alteracao else None

    inicio = relogio()
    agora, limite_futuro = inicio.strftime(_FORMATO_MARCA), (inicio + _FUTURO).strftime(_FORMATO_MARCA)
    leitura = _Leitura({}, {}, set(), None)
    registros, lidos, datas = leitura.registros, leitura.lidos, leitura.datas
    maior: str | None = None
    sinais: dict = {}
    for reg in origem.ler(ent.tabela_origem, ent.campo_alteracao, desde, campos=nomes, avisos=leitura.avisos,
                          sinais=sinais):
        chave = tuple(reg[k] for k in chave_origem)
        if chave in registros and chave not in leitura.repetidas:
            leitura.repetidas.append(chave)
        registros[chave] = reg  # chave repetida: vale o último registro do arquivo, como no migrador
        lidos[chave] = {n: reg[n] for n in nomes}
        valor = reg.get(alteracao) if alteracao else None
        if isinstance(valor, str) and _MARCA_VALIDA.fullmatch(valor):
            datas[chave] = valor
            leitura.futuros += valor > limite_futuro
            if maior is None or valor > maior:
                maior = valor
        else:
            datas.pop(chave, None)
    leitura.marca = None if maior is None else min(maior, agora)

    espelho = estado.espelho(ent.nome)
    if desde is None:  # leitura completa: o que está no espelho e não foi lido sumiu da origem
        sumidos = set(espelho) - set(lidos)
        if sumidos and sinais.get('curta'):  # o leitor não viu o arquivo inteiro: não dá para dizer o que sumiu
            leitura.avisos.append(f'{ent.tabela_origem}: o arquivo tem menos registros que o cabeçalho indica '
                                  '(leitura incompleta); nada foi tirado do espelho')
        elif len(sumidos) * 10 > len(espelho):  # sumiço em massa: mais provável arquivo trocado que exclusão
            leitura.avisos.append(f'{len(sumidos)} registros sumiriam da origem (mais de 10% dos {len(espelho)} '
                                  'conhecidos); nada foi tirado do espelho — conferir o arquivo')
        else:
            leitura.sumidos = sumidos
    if completa:
        leitura.alterados = set(registros)
    else:
        leitura.alterados = {k for k, v in lidos.items()
                             if k not in espelho or any(not igual(v[n], espelho[k].get(n)) for n in nomes)}
    leitura.alterados |= leitura.sumidos  # os donos de antes deles são refeitos (listas)
    return leitura


def _qtd(n: int, singular: str, plural: str) -> str:
    return singular if n == 1 else f'{n} {plural}'


def _marca_final(leitura: _Leitura, adiados: set[tuple]) -> str | None:
    """A marca da leitura, sem passar da data de um registro adiado (para que o próximo ciclo o leia de novo)."""
    datas = [leitura.datas[k] for k in adiados if k in leitura.datas]
    if leitura.marca is None or not datas:
        return leitura.marca
    return min(leitura.marca, *datas)


def _aviso_repetidas(nome: str, repetidas: list[tuple]) -> str:
    n = len(repetidas)
    lista = ', '.join(_texto_chave(k) for k in repetidas[:5]) + (', …' if n > 5 else '')
    qtd = '1 código repetido' if n == 1 else f'{n} códigos repetidos'
    return f'{nome}: {qtd} na origem ({lista}); vale o último registro'



def _gravar_cadastro(ent: Entidade, ctx: Contexto, desejados: dict[tuple, dict], sessao: Sessao,
                     lote: Lote, res: Resultado) -> None:
    """Para cada linha desejada, lê a atual pela chave do destino e grava só o que `decidir()` mandar.

    Com ID gerado, o ID vem do estado ou de `ctx.id`, na ordem do dict de `desejados`. Com chave
    natural (`id_gerado=False`), a chave inteira vem da linha desejada: não há ID a ligar nem
    registro "apagado no UpSystem"; o que falta no destino é incluído."""
    tabela = ent.tabela_destino
    col_id = ent.chave_destino[-1]
    colunas = [c.destino for c in ent.campos if c.ligado]
    ids = ctx.ids_em_ordem(ent.nome, desejados, tabela, col_id, ent.id_sugerido) if ent.id_gerado else {}
    linhas: dict[tuple, dict] = {}
    for chave, desejado in desejados.items():
        linha = dict(desejado)
        if ent.id_gerado:
            linha[col_id] = ids[chave]
        faltam = [c for c in ent.chave_destino if c not in linha]
        if faltam:
            raise ValueError(f'Linha desejada de "{ent.nome}" {_texto_chave(chave)} sem a coluna da chave '
                             f'{", ".join(faltam)}.')
        linhas[chave] = linha
    atuais = _Atuais(sessao, tabela, ent.chave_destino, colunas,
                     [{c: l[c] for c in ent.chave_destino} for l in linhas.values()])
    for chave, linha in linhas.items():
        id_estado = ctx.id_conhecido(ent.nome, chave) if ent.id_gerado else None
        chave_dest = {c: linha[c] for c in ent.chave_destino}
        atual = atuais.ler(chave_dest)
        if atual is None and id_estado is not None:
            ctx.aviso(f'Registro {_texto_chave(chave)} apagado no UpSystem: não recriado')
            continue
        gravar = decidir(ent.campos, linha, atual)
        if atual is not None and not gravar:
            continue
        identidade = _Identidade(sessao, lote, res)
        try:
            identidade.gravar()
            if atual is None:
                sessao.inserir(tabela, {**gravar, **chave_dest})
                res.inseridos += 1
            else:
                sessao.atualizar(tabela, chave_dest, gravar)
                res.atualizados += 1
        except RegistroRecusado as exc:
            identidade.desfazer()
            ctx.pular(chave, exc)
            continue
        atuais.gravou(chave_dest, gravar)
        for campo, depois in gravar.items():
            lote.alteracao(tabela, chave, campo, None if atual is None else atual.get(campo), depois)
        res.campos += len(gravar)


def _gravar_varias_tabelas(ent: Entidade, ctx: Contexto, desejados: dict[tuple, dict[str, dict]],
                           sessao: Sessao, lote: Lote, res: Resultado) -> None:
    """Uma identidade, várias tabelas: o mesmo ID na última coluna da chave de cada tabela.

    Para cada tabela presente na linha desejada: lê a atual pela chave e grava só o que `decidir()`
    mandar (inclusão sem os valores NULL, que ficam com o padrão do banco, como no migrador). Tabela
    ausente do dict não é tocada. Sem a linha da primeira tabela e com ID já conhecido: "apagado no
    UpSystem", a identidade inteira fica de fora; linha ausente numa tabela secundária é incluída."""
    tabelas = ent.tabela_destino
    principal = tabelas[0]
    campos = {t: ent.campos_da_tabela(t) for t in tabelas}
    ids = ctx.ids_em_ordem(ent.nome, desejados, principal, ent.chave_destino[principal][-1], ent.id_sugerido)
    linhas: dict[tuple, dict[str, dict]] = {}
    for chave, por_tabela in desejados.items():
        desconhecidas = set(por_tabela) - set(tabelas)
        if desconhecidas:
            raise ValueError(f'Linha desejada de "{ent.nome}" {_texto_chave(chave)} para tabela fora do '
                             f'mapeamento: {", ".join(sorted(desconhecidas))}.')
        linhas[chave] = {}
        for tabela in tabelas:
            if tabela not in por_tabela:
                continue
            chave_tab = ent.chave_destino[tabela]
            linha = {**por_tabela[tabela], chave_tab[-1]: ids[chave]}
            faltam = [c for c in chave_tab if c not in linha]
            if faltam:
                raise ValueError(f'Linha desejada de "{ent.nome}" {_texto_chave(chave)} em {tabela} sem a coluna '
                                 f'da chave {", ".join(faltam)}.')
            linhas[chave][tabela] = linha
    atuais = {t: _Atuais(sessao, t, ent.chave_destino[t], [c.destino for c in campos[t] if c.ligado],
                         [{c: l[t][c] for c in ent.chave_destino[t]} for l in linhas.values() if t in l])
              for t in tabelas}
    for chave, por_tabela in linhas.items():
        identidade = _Identidade(sessao, lote, res)
        try:
            _gravar_identidade(ent, ctx, chave, por_tabela, campos, atuais, identidade, sessao, lote, res)
        except RegistroRecusado as exc:
            identidade.desfazer()
            ctx.pular(chave, exc)


def _gravar_identidade(ent: Entidade, ctx: Contexto, chave: tuple, por_tabela: dict[str, dict], campos: dict,
                       atuais: dict, identidade: _Identidade, sessao: Sessao, lote: Lote, res: Resultado) -> None:
    principal = ent.tabela_destino[0]
    id_conhecido = ctx.id_conhecido(ent.nome, chave)
    for tabela, linha in por_tabela.items():
        chave_tab = ent.chave_destino[tabela]
        chave_dest = {c: linha[c] for c in chave_tab}
        atual = atuais[tabela].ler(chave_dest)
        if atual is None and tabela == principal and id_conhecido is not None:
            ctx.aviso(f'Registro {_texto_chave(chave)} apagado no UpSystem: não recriado')
            return
        gravar = decidir(campos[tabela], linha, atual)
        if atual is None:
            gravar = {c: v for c, v in gravar.items() if v is not None}
            identidade.gravar()
            sessao.inserir(tabela, {**gravar, **chave_dest})
            res.inseridos += 1
        elif gravar:
            identidade.gravar()
            sessao.atualizar(tabela, chave_dest, gravar)
            res.atualizados += 1
        else:
            continue
        atuais[tabela].gravou(chave_dest, gravar)
        for campo, depois in gravar.items():
            lote.alteracao(tabela, chave, campo, None if atual is None else atual.get(campo), depois)
        res.campos += len(gravar)


def _itens_atuais(ent: Entidade, sessao: Sessao, colunas: list[str], donos_ids: list):
    """Itens atuais de cada dono: {dono canônico: {chave canônica: (chave como o banco a tem, linha)}}. Poucos
    donos: uma leitura por dono (sob demanda); acima de `contexto.LIMITE_EM_BLOCO`: a tabela uma vez só."""
    col_dono = ent.chave_destino[0]
    if len(donos_ids) <= _contexto.LIMITE_EM_BLOCO:
        return lambda dono_id: {_canonica(k): (k, linha) for k, linha in
                                sessao.ler(ent.tabela_destino, ent.chave_destino, colunas, {col_dono: dono_id}).items()}
    por_dono: dict = {}
    for k, linha in sessao.ler(ent.tabela_destino, ent.chave_destino, colunas).items():
        por_dono.setdefault(canonico(k[0]), {})[_canonica(k)] = (k, linha)
    return lambda dono_id: por_dono.get(canonico(dono_id), {})


def _gravar_listas(ent: Entidade, ctx: Contexto, desejados: dict[tuple, dict[tuple, dict]], sessao: Sessao,
                   estado: Estado, lote: Lote, res: Resultado, mesma_origem: bool = False) -> None:
    """Para cada dono afetado: inclui o item desejado ausente, remove o próprio que deixou de ser
    desejado e nunca mexe no item que não é próprio (incluído pelo usuário). Com `coluna_id`, o item
    incluído recebe maior+1 (lido uma vez por ciclo), na ordem de `desejados`.

    Dono sem ID (ex.: produto criado no Autosys durante o ciclo): aviso, e os registros de origem dele (os que as
    regras indicaram com `ctx.origem_de`, ou o próprio dono se a lista lê a mesma tabela que ele, `mesma_origem`)
    ficam para o próximo ciclo. Dono cujos itens o
    banco recusa: os itens dele voltam ao que eram (SAVEPOINT) e ele fica para o próximo ciclo."""
    pai = ent.depende_de[0]
    colunas = [c.destino for c in ent.campos if c.ligado]
    meus_por_dono: dict = {}
    for p in estado.proprios(ent.nome):
        meus_por_dono.setdefault(canonico(p[0]), {})[_canonica(p)] = p
    donos = {}
    for dono in desejados:
        dono_id = ctx.id_conhecido(pai, dono)
        if dono_id is None:
            ctx.aviso(f'Dono {_texto_chave(dono)} de {ent.nome} sem cadastro no UpSystem: lista não sincronizada')
            ctx.adiar(*(ctx.origens(dono) or ({dono} if mesma_origem else set())))
        else:
            donos[dono] = dono_id
    ler_atuais = _itens_atuais(ent, sessao, colunas, list(donos.values()))
    proximo = [None]  # maior+1 de `coluna_id`, lido uma vez por ciclo
    for dono, dono_id in donos.items():
        identidade = _Identidade(sessao, lote, res)
        try:
            _gravar_dono(ent, ctx, desejados[dono], dono_id, ler_atuais(dono_id),
                         meus_por_dono.get(canonico(dono_id), {}), identidade, proximo, sessao, lote, res)
        except RegistroRecusado as exc:
            identidade.desfazer()
            ctx.pular(dono, exc)


def _gravar_dono(ent: Entidade, ctx: Contexto, itens: dict[tuple, dict], dono_id, atuais: dict, meus: dict,
                 identidade: _Identidade, proximo: list, sessao: Sessao, lote: Lote, res: Resultado) -> None:
    """Itens de um dono. Chaves comparadas na forma canônica (padding de CHAR, Decimal do driver); o que vai para
    atualizar/excluir é a chave como o banco a tem."""
    tabela = ent.tabela_destino
    desejados_c = set()
    for item, desejado in itens.items():
        chave = (dono_id, *item)
        if len(chave) != len(ent.chave_destino):
            raise ValueError(f'Item {_texto_chave(item)} de "{ent.nome}" não corresponde às colunas '
                             f'{", ".join(ent.chave_destino[1:])}.')
        chave_c = _canonica(chave)
        desejados_c.add(chave_c)
        chave_dest = dict(zip(ent.chave_destino, chave))
        chave_banco, atual = atuais.get(chave_c, (chave, None))
        gravar = decidir(ent.campos, {**desejado, **chave_dest}, atual)
        if atual is None:
            if ent.coluna_id:
                if proximo[0] is None:
                    proximo[0] = sessao.maior(tabela, ent.coluna_id) + 1
                gravar = {**gravar, ent.coluna_id: proximo[0]}
                proximo[0] += 1
            identidade.gravar()
            sessao.inserir(tabela, {**gravar, **chave_dest})
            res.inseridos += 1
        elif gravar:
            identidade.gravar()
            sessao.atualizar(tabela, dict(zip(ent.chave_destino, chave_banco)), gravar)
            res.atualizados += 1
        if chave_c not in meus:
            lote.incluir_proprio(ent.nome, chave)  # item igual ao desejado é assumido
        for campo, depois in gravar.items():
            lote.alteracao(tabela, chave, campo, None if atual is None else atual.get(campo), depois)
        res.campos += len(gravar)
    for chave_c, chave in meus.items():
        if chave_c in desejados_c:
            continue
        if chave_c in atuais:
            identidade.gravar()
            sessao.excluir(tabela, dict(zip(ent.chave_destino, atuais[chave_c][0])))
            lote.alteracao(tabela, chave, '<item>', _texto_chave(chave[1:]), None)
            res.excluidos += 1
        # apagado pelo usuário: deixa de ser próprio, para que o mesmo item incluído
        # depois por ele não seja tomado como nosso
        lote.remover_proprio(ent.nome, chave)


class RecuperacaoImpossivel(RuntimeError):
    """O ciclo interrompido não pôde ser religado: a entidade não grava, o marcador fica."""


def _recuperar(preset: Preset, ent: Entidade, tipos: set[str], origem: OrigemDbf, sessao: Sessao,
               estado: Estado, avisos: list[str]) -> int:
    """Ciclo interrompido entre o commit do destino e o `estado.aplicar`: religa, em modo mescla, as identidades
    que o banco já tem (as que o estado perdeu) e só então limpa o marcador — sem isso a próxima leitura acharia que
    os registros são novos e os duplicaria. Entidade sem identidades (lista, sem ID gerado e sem auxiliares no
    marcador): só limpa. Falha, ou preset sem `identificar`: `RecuperacaoImpossivel`, marcador mantido. Devolve
    quantas identidades foram religadas; os avisos da mescla vão para `avisos`."""
    from .adotar import adotar  # import local: `adotar` usa o próprio ciclo só indiretamente
    nome = ent.nome
    if ent.tipo == 'cadastro' and ent.id_gerado:
        tipos = tipos | {nome, f'{nome}_unidos'}
    if not tipos:
        estado.limpar_gravando(nome)
        return 0
    if not hasattr(preset.regras, 'identificar'):
        raise RecuperacaoImpossivel(
            f'ciclo interrompido em {nome} e o preset não sabe religar os cadastros; não é seguro gravar — '
            f"conferir o banco e limpar com 'ciclo <perfil> --religar {nome}'")
    try:
        contagem = adotar(preset, origem, sessao, estado, avisos, mesclar=True, tipos=tipos)
    except Exception as exc:
        raise RecuperacaoImpossivel(f'recuperação do ciclo interrompido falhou: {str(exc) or type(exc).__name__}; '
                                    'nada foi gravado, tenta de novo no próximo ciclo') from exc
    estado.limpar_gravando(nome)
    return sum(contagem.values())


def sincronizar_entidade(preset: Preset, nome: str, origem: OrigemDbf, sessao: Sessao, estado: Estado,
                         simular: bool = False, completa: bool = False, margem_s: int = 120,
                         ciclo: str | None = None, relogio: Callable[[], datetime] = datetime.now) -> Resultado:
    ent = preset.entidades[nome]
    regras = preset.regras
    if ent.tipo not in ('cadastro', 'lista'):
        raise NotImplementedError(f'Entidade "{nome}" do tipo "{ent.tipo}": só cadastros e listas são '
                                  'sincronizados aqui.')
    lista = ent.tipo == 'lista'
    varias = not isinstance(ent.tabela_destino, str)
    if varias and (lista or not ent.id_gerado):
        raise NotImplementedError(f'Entidade "{nome}" com várias tabelas de destino: só cadastro com ID gerado.')
    if varias and not hasattr(regras, 'desejados'):
        raise NotImplementedError(f'Entidade "{nome}" com várias tabelas de destino sem desejados() nas regras '
                                  'do preset: não há padrão para várias tabelas.')
    if lista and not hasattr(regras, 'desejados'):
        raise NotImplementedError(f'Lista "{nome}" sem desejados() nas regras do preset: não há padrão '
                                  'para listas.')

    res = Resultado(nome, simulado=simular)
    gravado = False  # destino já com commit
    try:
        religadas = 0
        interrompido = estado.gravando()
        if not simular and nome in interrompido:
            religadas = _recuperar(preset, ent, interrompido[nome], origem, sessao, estado, res.avisos)
            if religadas:
                res.avisos.insert(0, 'recuperando ciclo interrompido: '
                                  + _qtd(religadas, '1 identidade religada', 'identidades religadas'))
        assinatura = origem.assinatura(ent.tabela_origem)
        if not completa and estado.assinatura(nome) == assinatura:
            return res
        lote = estado.novo_lote(nome)
        lote.ciclo = ciclo or datetime.now().isoformat(timespec='seconds')
        leitura = _ler_origem(ent, regras, origem, estado, completa, margem_s, relogio)
        res.lidos = len(leitura.registros)
        res.alterados_origem = len(leitura.alterados)

        ctx = Contexto(origem, sessao, preset.parametros, estado, lote, nome, leitura.registros, leitura.lidos,
                       leitura.sumidos)
        ctx.avisos[:0] = res.avisos  # os da recuperação vêm primeiro
        res.avisos = ctx.avisos
        if leitura.repetidas:
            ctx.aviso(_aviso_repetidas(nome, leitura.repetidas))
        for aviso in leitura.avisos:
            ctx.aviso(aviso)
        if leitura.futuros:
            ctx.aviso(f'{_qtd(leitura.futuros, "1 registro", "registros")} com data de alteração no futuro — '
                      'conferir o relógio das estações')
        if leitura.sumidos:
            ctx.aviso(_qtd(len(leitura.sumidos), '1 registro sumiu', 'registros sumiram') + ' da origem')
        if hasattr(regras, 'desejados'):
            desejados = regras.desejados(ent, ctx, leitura.alterados)
        else:
            desejados = desejados_padrao(ent, ctx, leitura.alterados, regras)

        if lista:
            pai = preset.entidades.get(ent.depende_de[0]) if ent.depende_de else None
            _gravar_listas(ent, ctx, desejados, sessao, estado, lote, res,
                           mesma_origem=pai is not None and pai.tabela_origem.upper() == ent.tabela_origem.upper())
            if hasattr(regras, 'depois_das_listas'):
                ctx.avisos.extend(regras.depois_das_listas(ent, ctx, sessao) or [])
        elif varias:
            _gravar_varias_tabelas(ent, ctx, desejados, sessao, lote, res)
        else:
            _gravar_cadastro(ent, ctx, desejados, sessao, lote, res)
        ctx.fechar_avisos()
        res.inseridos += ctx.inseridos  # registros auxiliares de `ctx.garantir`
        res.atualizados += ctx.atualizados  # e gravações das regras (ex.: `depois_das_listas`)
        res.excluidos += ctx.excluidos
        res.campos += ctx.campos

        adiados = ctx.adiados & set(leitura.lidos)  # ficam fora do espelho: alterados de novo no próximo ciclo
        for chave, valores in leitura.lidos.items():
            if chave not in adiados:
                lote.espelhar(chave, valores)
        for chave in leitura.sumidos:
            lote.esquecer(chave)
        # com registro adiado, a assinatura fica a de antes: o arquivo é lido de novo mesmo sem mudar
        lote.assinatura = None if adiados else assinatura
        marca = _marca_final(leitura, adiados)
        if marca is not None:
            lote.marca = marca

        if simular:
            sessao.rollback()
        else:
            if res.inseridos or res.atualizados or res.excluidos:
                estado.marcar_gravando(nome, lote.tipos_ligados())  # o estado local só sabe depois do `aplicar`
            sessao.commit()
            gravado = True
            estado.aplicar(lote)
    except Exception as exc:
        motivo = str(exc) or type(exc).__name__
        if gravado:
            # o destino já está gravado: os contadores valem, mas o estado local ficou para trás
            res.erro = (f'Destino gravado, mas o estado local não foi atualizado: {motivo}. '
                        'O próximo ciclo religa o que já foi gravado.')
            return res
        try:
            sessao.rollback()
        except Exception as falha:  # o erro original, os avisos e o tempo ficam; a falha do desfazer é acrescentada
            motivo += f' (o desfazer também falhou: {str(falha) or type(falha).__name__})'
        res.erro = motivo
        res.inseridos = res.atualizados = res.excluidos = res.campos = 0
    return res
