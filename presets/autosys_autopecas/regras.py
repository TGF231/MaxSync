"""Regras do preset Autosys Autopeças.

Lógica portada do migrador validado (`MIRANTE/migrador/migrador.py`, `Carga.unidades`, `grupos`, `marcas`
e `enderecos`); nada é importado daquela pasta.

A ordem do dict devolvido por `desejados` é a ordem em que o motor dá os IDs novos (maior+1). Ela segue
a do migrador, para que num banco limpo os IDs sejam os mesmos: grupos por CODIGO, marcas por ID_MARCA
e endereços pelo texto.
"""
from types import SimpleNamespace

from sincronizador.motor.ciclo import campos_lidos_padrao, desejados_padrao

_CAMPOS_ENDERECO = ['CODIGO', 'LOCALIZA', 'DT_UPGRADE']


def campos_lidos(ent) -> list[str]:
    if ent.nome == 'enderecos':
        return list(_CAMPOS_ENDERECO)
    return campos_lidos_padrao(ent)


# ---------------------------------------------------------------- campos calculados
def pmar_empresa(registro: dict, parametros: dict) -> int:
    return parametros['empresa']


def pgru_empresa(registro: dict, parametros: dict) -> int:
    return parametros['empresa']


def _descricao(registro: dict, parametros: dict) -> str:
    # como o migrador (`Carga.marcas` e `Carga.grupos`): o texto do DBF, mesmo vazio
    # (a conversão 'texto' tornaria '' em NULL)
    return registro['DESCRICAO']


# campos calculados entregues a `desejados_padrao`: só estes, nunca outra função do módulo
_CALCULADOS = SimpleNamespace(pmar_empresa=pmar_empresa, pmar_descricao=_descricao,
                              pgru_empresa=pgru_empresa, pgru_descricao=_descricao)


# ---------------------------------------------------------------- linhas desejadas
def _unidades(ctx, alterados: set[tuple]) -> dict[tuple, dict]:
    """Sigla em maiúsculas (vazia fica de fora); descrição = DESCRICAO ou a sigla. Sigla repetida: a primeira."""
    saida: dict[tuple, dict] = {}
    for chave, u in ctx.registros('unidades').items():
        sigla = (u['SIMBOLO'] or '').upper()
        if chave not in alterados or not sigla or (sigla,) in saida:
            continue
        saida[(sigla,)] = {'UN_SIGLA': sigla, 'UN_DESCRICAO': u['DESCRICAO'] or sigla}
    return saida


def _enderecos(ctx, alterados: set[tuple], parametros: dict) -> dict[tuple, dict]:
    """Textos distintos e não vazios de LOCALIZA dos produtos alterados (todos, quando não há estado)."""
    espelho = ctx.espelho('enderecos')
    textos = sorted({espelho[k]['LOCALIZA'] for k in alterados if k in espelho and espelho[k].get('LOCALIZA')})
    return {(t,): {'END_LOCAL': parametros['local'], 'END_DESCRICAO': t, 'END_MONTAR_DESCRICAO': 'N',
                   'END_STATUS': 'A'} for t in textos}


def desejados(ent, ctx, alterados: set[tuple]) -> dict[tuple, dict]:
    if ent.nome == 'unidades':
        return _unidades(ctx, alterados)
    if ent.nome == 'enderecos':
        return _enderecos(ctx, alterados, ctx.parametros)
    saida = desejados_padrao(ent, ctx, alterados, _CALCULADOS)
    if ent.nome in ('marcas', 'grupos'):  # ID_MARCA / CODIGO
        return dict(sorted(saida.items(), key=lambda item: item[0]))
    return saida
