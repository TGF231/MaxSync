"""Exemplos reais para a aba Correspondência: o registro da origem, a linha que o preset monta com ele e o que
o destino tem hoje, para os primeiros registros já ligados a um ID. Só lê: nada vai para o estado nem para o
destino (o lote do contexto é descartado)."""
from typing import Any

from .ciclo import campos_lidos_padrao, desejados_padrao
from .contexto import Contexto
from .mapeamento import Preset


def _achatar(ent, linha: dict) -> dict[str, Any]:
    """Linha de várias tabelas ({tabela: {coluna: valor}}) vira {"TABELA.COLUNA": valor}, como `Campo.destino`."""
    if not isinstance(ent.tabela_destino, list):
        return dict(linha)
    return {f'{t}.{c}': v for t, colunas in linha.items() for c, v in colunas.items()}


def _destino_atual(ent, sessao, id_) -> dict[str, Any]:
    tabelas = ent.tabela_destino if isinstance(ent.tabela_destino, list) else [ent.tabela_destino]
    atual: dict[str, Any] = {}
    for tabela in tabelas:
        chave = ent.chave_destino[tabela] if isinstance(ent.chave_destino, dict) else ent.chave_destino
        linhas = sessao.ler(tabela, list(chave), filtro={chave[-1]: id_})
        linha = next(iter(linhas.values()), {})
        prefixo = f'{tabela}.' if len(tabelas) > 1 else ''
        atual.update({prefixo + c: v for c, v in linha.items()})
    return atual


def exemplos(preset: Preset, ent_nome: str, origem, sessao, estado, n: int = 3) -> list[dict]:
    """[{'chave', 'id', 'origem': {campo: valor}, 'convertido': {destino: valor}, 'destino': {destino: valor}}].

    Lista vazia para listas (vários itens por dono) e para o perfil que ainda não ligou nenhum registro."""
    ent = preset.entidades[ent_nome]
    if ent.tipo != 'cadastro':
        return []
    ids = estado.ids(ent_nome)
    if not ids:
        return []
    regras = preset.regras
    nomes = [x.upper() for x in (regras.campos_lidos(ent) if hasattr(regras, 'campos_lidos')
                                 else campos_lidos_padrao(ent))]
    chave_origem = [k.upper() for k in ent.chave_origem]
    registros: dict[tuple, dict] = {}
    for reg in origem.ler(ent.tabela_origem, campos=nomes):
        chave = tuple(reg[k] for k in chave_origem)
        if chave in ids:
            registros[chave] = reg
            if len(registros) == n:
                break
    lidos = {k: {x: r[x] for x in nomes} for k, r in registros.items()}
    ctx = Contexto(origem, sessao, preset.parametros, estado, estado.novo_lote(ent_nome), ent_nome, registros, lidos)
    if hasattr(regras, 'desejados'):
        desejados = regras.desejados(ent, ctx, set(registros))
    else:
        desejados = desejados_padrao(ent, ctx, set(registros), regras)
    saida = []
    for chave, reg in registros.items():
        saida.append({'chave': chave, 'id': ids[chave],
                      'origem': {c.destino: reg.get(c.origem.upper()) for c in ent.campos if c.origem},
                      'convertido': _achatar(ent, desejados.get(chave, {})),
                      'destino': _destino_atual(ent, sessao, ids[chave])})
    return saida
