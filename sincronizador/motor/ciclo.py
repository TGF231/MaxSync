"""Ciclo de sincronização de uma entidade: lê só o que mudou, grava só a diferença.

Ordem: assinatura do DBF igual (e não `completa`) → nada a fazer, sem abrir o DBF · lê a
partir da marca menos a margem · compara com o espelho → `alterados` · `desejados()` do
preset · para cada linha desejada, lê a atual pelo ID e grava só o que `decidir()` mandar ·
`commit` do destino e só então `estado.aplicar(lote)` (marca, assinatura, espelho, ids,
histórico). Simulação e erro desfazem o destino e não aplicam o lote.

Lista (`tipo='lista'`): a mesma leitura; `desejados()` devolve `{dono: {item: linha}}` e, para
cada dono afetado, inclui o item desejado ausente, remove só o item próprio (incluído pelo motor)
que deixou de ser desejado e nunca mexe no item do usuário. Ao fim, `regras.depois_das_listas`.

Várias tabelas (`tabela_destino` lista): `desejados()` devolve `{identidade: {tabela: linha}}`; um só ID
por identidade, que vai na última coluna da chave de cada tabela; cada tabela é lida e gravada à parte.
"""
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from .contexto import Contexto
from .conversoes import converter
from .decisao import decidir
from .destino import Sessao
from .estado import Estado, Lote
from .mapeamento import Entidade, Preset
from .origem.dbf import OrigemDbf
from .valores import canonico, igual

_FORMATO_MARCA = '%Y%m%d%H%M%S'
_MARCA_VALIDA = re.compile(r'\d{14}')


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
        saida[chave] = linha
    return saida


def _desde(marca: str | None, margem_s: int) -> str | None:
    if marca is None or not _MARCA_VALIDA.fullmatch(marca):
        return None
    return (datetime.strptime(marca, _FORMATO_MARCA) - timedelta(seconds=margem_s)).strftime(_FORMATO_MARCA)


def _texto_chave(chave: tuple) -> str:
    return str(chave[0]) if len(chave) == 1 else ' / '.join(str(v) for v in chave)


def _sugerido(chave: tuple) -> int | None:
    v = chave[0] if len(chave) == 1 else None
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _canonica(chave: tuple) -> tuple:
    return tuple(canonico(v) for v in chave)


def _ids_do_ciclo(ctx: Contexto, tipo: str, desejados: dict[tuple, dict], tabela: str,
                  col_id: str, sugerir: bool = True) -> dict[tuple, int]:
    """ID de cada identidade desejada. Primeiro reserva todo sugerido livre e só depois dá
    maior+1 aos demais, para que código = ID não dependa da ordem dos registros.
    Sem `sugerir`, todo ID novo é maior+1, na ordem do dict."""
    if not sugerir:
        return {chave: ctx.id(tipo, chave, None, tabela, col_id) for chave in desejados}
    for chave in desejados:
        sugerido = _sugerido(chave)
        if sugerido is not None:
            ctx.reservar_sugerido(tipo, chave, sugerido, tabela, col_id)
    return {chave: ctx.id(tipo, chave, _sugerido(chave), tabela, col_id) for chave in desejados}


@dataclass
class _Leitura:
    """O que o ciclo leu da origem: registros, valores de `campos_lidos`, chaves alteradas e marca."""
    registros: dict[tuple, dict]
    lidos: dict[tuple, dict]
    alterados: set[tuple]
    marca: str | None
    repetidas: list[tuple] = field(default_factory=list)  # chaves vistas mais de uma vez na leitura


def _ler_origem(ent: Entidade, regras: Any, origem: OrigemDbf, estado: Estado, completa: bool,
                margem_s: int) -> _Leitura:
    """Lê a partir da marca (menos a margem) e compara com o espelho para achar os alterados."""
    nomes = regras.campos_lidos(ent) if hasattr(regras, 'campos_lidos') else campos_lidos_padrao(ent)
    nomes = [n.upper() for n in nomes]
    # tabela pequena com `leitura_completa`: sempre lida inteira, para que chave repetida na origem
    # dê sempre o mesmo registro (o último do arquivo), e não o que a marca d'água deixar passar
    desde = None if completa or ent.leitura_completa else _desde(estado.marca(ent.nome), margem_s)
    chave_origem = [k.upper() for k in ent.chave_origem]
    alteracao = ent.campo_alteracao.upper() if ent.campo_alteracao else None

    registros: dict[tuple, dict] = {}
    lidos: dict[tuple, dict] = {}
    marca: str | None = None
    repetidas: list[tuple] = []
    for reg in origem.ler(ent.tabela_origem, ent.campo_alteracao, desde, campos=nomes):
        chave = tuple(reg[k] for k in chave_origem)
        if chave in registros and chave not in repetidas:
            repetidas.append(chave)
        registros[chave] = reg  # chave repetida: vale o último registro do arquivo, como no migrador
        lidos[chave] = {n: reg[n] for n in nomes}
        valor = reg.get(alteracao) if alteracao else None
        if isinstance(valor, str) and _MARCA_VALIDA.fullmatch(valor) and (marca is None or valor > marca):
            marca = valor

    if completa:
        alterados = set(registros)
    else:
        espelho = estado.espelho(ent.nome)
        alterados = {k for k, v in lidos.items()
                     if k not in espelho or any(not igual(v[n], espelho[k].get(n)) for n in nomes)}
    return _Leitura(registros, lidos, alterados, marca, repetidas)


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
    ids = _ids_do_ciclo(ctx, ent.nome, desejados, tabela, col_id, ent.id_sugerido) if ent.id_gerado else {}
    for chave, desejado in desejados.items():
        linha = dict(desejado)
        id_estado = ctx.id_conhecido(ent.nome, chave) if ent.id_gerado else None
        if ent.id_gerado:
            linha[col_id] = ids[chave]
        faltam = [c for c in ent.chave_destino if c not in linha]
        if faltam:
            raise ValueError(f'Linha desejada de "{ent.nome}" {_texto_chave(chave)} sem a coluna da chave '
                             f'{", ".join(faltam)}.')
        chave_dest = {c: linha[c] for c in ent.chave_destino}
        atuais = sessao.ler(tabela, ent.chave_destino, colunas, chave_dest)
        atual = next(iter(atuais.values()), None)
        if atual is None and id_estado is not None:
            ctx.aviso(f'Registro {_texto_chave(chave)} apagado no UpSystem: não recriado')
            continue
        gravar = decidir(ent.campos, linha, atual)
        if atual is None:
            sessao.inserir(tabela, {**gravar, **chave_dest})
            res.inseridos += 1
        elif gravar:
            sessao.atualizar(tabela, chave_dest, gravar)
            res.atualizados += 1
        else:
            continue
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
    ids = _ids_do_ciclo(ctx, ent.nome, desejados, principal, ent.chave_destino[principal][-1], ent.id_sugerido)
    for chave, por_tabela in desejados.items():
        desconhecidas = set(por_tabela) - set(tabelas)
        if desconhecidas:
            raise ValueError(f'Linha desejada de "{ent.nome}" {_texto_chave(chave)} para tabela fora do '
                             f'mapeamento: {", ".join(sorted(desconhecidas))}.')
        id_conhecido = ctx.id_conhecido(ent.nome, chave)
        for tabela in tabelas:
            if tabela not in por_tabela:
                continue
            chave_tab = ent.chave_destino[tabela]
            linha = {**por_tabela[tabela], chave_tab[-1]: ids[chave]}
            faltam = [c for c in chave_tab if c not in linha]
            if faltam:
                raise ValueError(f'Linha desejada de "{ent.nome}" {_texto_chave(chave)} em {tabela} sem a coluna '
                                 f'da chave {", ".join(faltam)}.')
            chave_dest = {c: linha[c] for c in chave_tab}
            colunas = [c.destino for c in campos[tabela] if c.ligado]
            atual = next(iter(sessao.ler(tabela, chave_tab, colunas, chave_dest).values()), None)
            if atual is None and tabela == principal and id_conhecido is not None:
                ctx.aviso(f'Registro {_texto_chave(chave)} apagado no UpSystem: não recriado')
                break
            gravar = decidir(campos[tabela], linha, atual)
            if atual is None:
                gravar = {c: v for c, v in gravar.items() if v is not None}
                sessao.inserir(tabela, {**gravar, **chave_dest})
                res.inseridos += 1
            elif gravar:
                sessao.atualizar(tabela, chave_dest, gravar)
                res.atualizados += 1
            else:
                continue
            for campo, depois in gravar.items():
                lote.alteracao(tabela, chave, campo, None if atual is None else atual.get(campo), depois)
            res.campos += len(gravar)


def _gravar_listas(ent: Entidade, ctx: Contexto, desejados: dict[tuple, dict[tuple, dict]], sessao: Sessao,
                   estado: Estado, lote: Lote, res: Resultado) -> None:
    """Para cada dono afetado: inclui o item desejado ausente, remove o próprio que deixou de ser
    desejado e nunca mexe no item que não é próprio (incluído pelo usuário)."""
    pai = ent.depende_de[0]
    tabela = ent.tabela_destino
    col_dono = ent.chave_destino[0]
    colunas = [c.destino for c in ent.campos if c.ligado]
    proprios = estado.proprios(ent.nome)
    for dono, itens in desejados.items():
        dono_id = ctx.id_conhecido(pai, dono)
        if dono_id is None:
            ctx.aviso(f'Dono {_texto_chave(dono)} de {ent.nome} sem cadastro no UpSystem: lista não sincronizada')
            continue
        # chaves comparadas na forma canônica (padding de CHAR, Decimal do driver); o que vai
        # para atualizar/excluir é a chave como o banco a tem
        atuais = {_canonica(k): (k, linha) for k, linha in
                  sessao.ler(tabela, ent.chave_destino, colunas, {col_dono: dono_id}).items()}
        dono_c = canonico(dono_id)
        meus = {_canonica(p): p for p in proprios if canonico(p[0]) == dono_c}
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
                sessao.inserir(tabela, {**gravar, **chave_dest})
                res.inseridos += 1
            elif gravar:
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
                sessao.excluir(tabela, dict(zip(ent.chave_destino, atuais[chave_c][0])))
                lote.alteracao(tabela, chave, '<item>', _texto_chave(chave[1:]), None)
                res.excluidos += 1
            # apagado pelo usuário: deixa de ser próprio, para que o mesmo item incluído
            # depois por ele não seja tomado como nosso
            lote.remover_proprio(ent.nome, chave)


def sincronizar_entidade(preset: Preset, nome: str, origem: OrigemDbf, sessao: Sessao, estado: Estado,
                         simular: bool = False, completa: bool = False, margem_s: int = 120,
                         ciclo: str | None = None) -> Resultado:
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
        assinatura = origem.assinatura(ent.tabela_origem)
        if not completa and estado.assinatura(nome) == assinatura:
            return res
        lote = estado.novo_lote(nome)
        lote.ciclo = ciclo or datetime.now().isoformat(timespec='seconds')
        leitura = _ler_origem(ent, regras, origem, estado, completa, margem_s)
        res.lidos = len(leitura.registros)
        res.alterados_origem = len(leitura.alterados)

        ctx = Contexto(origem, sessao, preset.parametros, estado, lote, nome, leitura.registros, leitura.lidos)
        res.avisos = ctx.avisos
        if leitura.repetidas:
            ctx.aviso(_aviso_repetidas(nome, leitura.repetidas))
        if hasattr(regras, 'desejados'):
            desejados = regras.desejados(ent, ctx, leitura.alterados)
        else:
            desejados = desejados_padrao(ent, ctx, leitura.alterados, regras)

        if lista:
            _gravar_listas(ent, ctx, desejados, sessao, estado, lote, res)
            if hasattr(regras, 'depois_das_listas'):
                ctx.avisos.extend(regras.depois_das_listas(ctx, sessao) or [])
        elif varias:
            _gravar_varias_tabelas(ent, ctx, desejados, sessao, lote, res)
        else:
            _gravar_cadastro(ent, ctx, desejados, sessao, lote, res)

        for chave, valores in leitura.lidos.items():
            lote.espelhar(chave, valores)
        lote.assinatura = assinatura
        if leitura.marca is not None:
            lote.marca = leitura.marca

        if simular:
            sessao.rollback()
        else:
            sessao.commit()
            gravado = True
            estado.aplicar(lote)
    except Exception as exc:
        motivo = str(exc) or type(exc).__name__
        if gravado:
            # o destino já está gravado: os contadores valem, mas o estado local ficou para trás
            res.erro = (f'Destino gravado, mas o estado local não foi atualizado: {motivo}. '
                        'Rodar com --adotar antes do próximo ciclo.')
            return res
        try:
            sessao.rollback()
        finally:
            res.erro = motivo
            res.inseridos = res.atualizados = res.excluidos = res.campos = 0
    return res
