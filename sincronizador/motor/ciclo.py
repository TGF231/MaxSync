"""Ciclo de sincronização de uma entidade: lê só o que mudou, grava só a diferença.

Ordem: assinatura do DBF igual (e não `completa`) → nada a fazer, sem abrir o DBF · lê a
partir da marca menos a margem · compara com o espelho → `alterados` · `desejados()` do
preset · para cada linha desejada, lê a atual pelo ID e grava só o que `decidir()` mandar ·
`commit` do destino e só então `estado.aplicar(lote)` (marca, assinatura, espelho, ids,
histórico). Simulação e erro desfazem o destino e não aplicam o lote.
"""
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from .contexto import Contexto
from .conversoes import converter
from .decisao import decidir
from .destino import Sessao
from .estado import Estado
from .mapeamento import Entidade, Preset
from .origem.dbf import OrigemDbf
from .valores import igual

_FORMATO_MARCA = '%Y%m%d%H%M%S'
_MARCA_VALIDA = re.compile(r'\d{14}')


@dataclass
class Resultado:
    entidade: str
    lidos: int = 0
    alterados_origem: int = 0
    inseridos: int = 0
    atualizados: int = 0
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


def _ids_do_ciclo(ctx: Contexto, tipo: str, desejados: dict[tuple, dict], tabela: str,
                  col_id: str) -> dict[tuple, int]:
    """ID de cada identidade desejada. Primeiro reserva todo sugerido livre e só depois dá
    maior+1 aos demais, para que código = ID não dependa da ordem dos registros."""
    for chave in desejados:
        sugerido = _sugerido(chave)
        if sugerido is not None:
            ctx.reservar_sugerido(tipo, chave, sugerido, tabela, col_id)
    return {chave: ctx.id(tipo, chave, _sugerido(chave), tabela, col_id) for chave in desejados}


def sincronizar_entidade(preset: Preset, nome: str, origem: OrigemDbf, sessao: Sessao, estado: Estado,
                         simular: bool = False, completa: bool = False, margem_s: int = 120,
                         ciclo: str | None = None) -> Resultado:
    ent = preset.entidades[nome]
    if ent.tipo != 'cadastro':
        raise NotImplementedError(f'Entidade "{nome}" do tipo "{ent.tipo}": só cadastros são sincronizados aqui.')
    if not isinstance(ent.tabela_destino, str):
        raise NotImplementedError(f'Entidade "{nome}" com várias tabelas de destino ainda não é suportada.')

    res = Resultado(nome, simulado=simular)
    regras = preset.regras
    gravado = False  # destino já com commit
    try:
        assinatura = origem.assinatura(ent.tabela_origem)
        if not completa and estado.assinatura(nome) == assinatura:
            return res
        lote = estado.novo_lote(nome)
        lote.ciclo = ciclo or datetime.now().isoformat(timespec='seconds')
        lidos_campos = (regras.campos_lidos(ent) if hasattr(regras, 'campos_lidos')
                        else campos_lidos_padrao(ent))
        lidos_campos = [n.upper() for n in lidos_campos]
        marca_antiga = estado.marca(nome)
        desde = None if completa else _desde(marca_antiga, margem_s)
        chave_origem = [k.upper() for k in ent.chave_origem]

        registros: dict[tuple, dict] = {}
        lidos: dict[tuple, dict] = {}
        marca_nova: str | None = None
        alteracao = ent.campo_alteracao.upper() if ent.campo_alteracao else None
        for reg in origem.ler(ent.tabela_origem, ent.campo_alteracao, desde, campos=lidos_campos):
            chave = tuple(reg[k] for k in chave_origem)
            registros[chave] = reg
            lidos[chave] = {n: reg[n] for n in lidos_campos}
            valor = reg.get(alteracao) if alteracao else None
            if isinstance(valor, str) and _MARCA_VALIDA.fullmatch(valor) and (marca_nova is None or valor > marca_nova):
                marca_nova = valor
        res.lidos = len(registros)

        espelho = estado.espelho(nome)
        if completa:
            alterados = set(registros)
        else:
            alterados = {k for k, v in lidos.items()
                         if k not in espelho or any(not igual(v[n], espelho[k].get(n)) for n in lidos_campos)}
        res.alterados_origem = len(alterados)

        ctx = Contexto(origem, sessao, preset.parametros, estado, lote, nome, registros, lidos)
        res.avisos = ctx.avisos
        if hasattr(regras, 'desejados'):
            desejados = regras.desejados(ent, ctx, alterados)
        else:
            desejados = desejados_padrao(ent, ctx, alterados, regras)

        tabela = ent.tabela_destino
        col_id = ent.chave_destino[-1]
        ligados = [c for c in ent.campos if c.ligado]
        colunas = [c.destino for c in ligados]
        ids = _ids_do_ciclo(ctx, nome, desejados, tabela, col_id)
        for chave, desejado in desejados.items():
            linha = dict(desejado)
            id_estado = ctx.id_conhecido(nome, chave)
            linha[col_id] = ids[chave]
            faltam = [c for c in ent.chave_destino if c not in linha]
            if faltam:
                raise ValueError(f'Linha desejada de "{nome}" {_texto_chave(chave)} sem a coluna da chave '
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

        for chave, valores in lidos.items():
            lote.espelhar(chave, valores)
        lote.assinatura = assinatura
        if marca_nova is not None:
            lote.marca = marca_nova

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
            res.inseridos = res.atualizados = res.campos = 0
    return res
