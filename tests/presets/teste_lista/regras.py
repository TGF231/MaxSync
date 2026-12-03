"""Regras do preset de teste com lista: códigos de barras do produto (BARRAS1 principal, BARRAS2)."""
from sincronizador.motor.ciclo import campos_lidos_padrao, desejados_padrao

_BARRAS = ('BARRAS1', 'BARRAS2')


def campos_lidos(ent) -> list[str]:
    if ent.nome == 'codigos':
        return ['CODIGO', *_BARRAS, 'DT_UPGRADE']
    return campos_lidos_padrao(ent)


def desejados(ent, ctx, alterados):
    if ent.nome != 'codigos':
        return desejados_padrao(ent, ctx, alterados)
    saida = {}
    for dono, reg in ctx.registros('codigos').items():
        if dono not in alterados:
            continue
        itens = {}
        for i, campo in enumerate(_BARRAS):
            codigo = (reg[campo] or '').strip()
            if codigo:
                itens.setdefault((codigo,), {'PBAR_PRINCIPAL': 'S' if i == 0 else 'N'})
        saida[dono] = itens
    return saida
