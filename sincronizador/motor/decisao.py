"""Decisão por campo: o que gravar no destino, conforme a regra de cada campo."""
from typing import Any

from .mapeamento import Campo, Regra
from .valores import igual, vazio


def decidir(campos: list[Campo], desejado: dict, atual: dict | None) -> dict[str, Any]:
    """Devolve só os campos a gravar. `atual` None significa inclusão."""
    saida: dict[str, Any] = {}
    for c in campos:
        if not c.ligado or c.destino not in desejado:
            continue
        novo = desejado[c.destino]
        if atual is None:
            saida[c.destino] = novo
            continue
        velho = atual.get(c.destino)
        if c.regra is Regra.PREVALECE:
            if not igual(novo, velho):
                saida[c.destino] = novo
        elif c.regra is Regra.PREENCHE_VAZIO:
            if vazio(velho) and not vazio(novo):
                saida[c.destino] = novo
    return saida
