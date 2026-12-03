"""Adotar um banco já migrado: liga as identidades do preset aos registros que o UpSystem já tem.

Só lê o destino, nunca grava nele. As identidades vêm de `regras.identificar(sessao, origem, parametros, avisos)`
do preset, como `(tipo, chave, id)`, e vão para o estado num só `Lote` (`ciclo='adotar'`). O espelho fica vazio:
o primeiro ciclo depois disso lê tudo e só atualiza o que difere; os itens de lista iguais aos desejados viram
próprios nesse ciclo (não há o que adotar nas listas).

Identidade reclamada por mais de um ID: fica o menor, com aviso. Tipo que o estado já tem: só se as identidades
forem exatamente as mesmas (adotar de novo não muda nada); senão `ValueError`, sem ligar nada.
"""
from .destino import Sessao
from .estado import Estado
from .mapeamento import Preset
from .origem.dbf import OrigemDbf


def _texto_chave(chave: tuple) -> str:
    return ' / '.join(str(v) for v in chave)


def adotar(preset: Preset, origem: OrigemDbf, sessao: Sessao, estado: Estado,
           avisos: list[str] | None = None) -> dict[str, int]:
    """Quantas identidades por tipo o banco tem (as mesmas numa segunda vez, que não liga nada novo)."""
    regras = preset.regras
    if not hasattr(regras, 'identificar'):
        raise NotImplementedError(f'O preset "{preset.nome}" não sabe identificar um banco já migrado '
                                  '(sem identificar() nas regras).')
    avisos = [] if avisos is None else avisos
    reclamados: dict[str, dict[tuple, set[int]]] = {}
    for tipo, chave, id_ in regras.identificar(sessao, origem, preset.parametros, avisos):
        reclamados.setdefault(tipo, {}).setdefault(tuple(chave), set()).add(int(id_))

    por_tipo: dict[str, dict[tuple, int]] = {}
    for tipo, chaves in reclamados.items():
        por_tipo[tipo] = {}
        for chave, ids in chaves.items():
            escolhido = min(ids)
            if len(ids) > 1:
                avisos.append(f'{tipo} {_texto_chave(chave)}: o mesmo cadastro está nos IDs '
                              f'{", ".join(map(str, sorted(ids)))}; ligado ao {escolhido}')
            por_tipo[tipo][chave] = escolhido

    novos: dict[str, dict[tuple, int]] = {}
    for tipo, ids in por_tipo.items():
        atuais = estado.ids(tipo)
        if not atuais:
            novos[tipo] = ids
        elif atuais != ids:
            raise ValueError(f'O estado já tem {len(atuais)} identidades de {tipo}, diferentes das deste banco '
                             f'({len(ids)}); só é possível adotar com o estado vazio ou com as mesmas identidades.')
    if any(novos.values()):
        lote = estado.novo_lote('adotar')
        lote.ciclo = 'adotar'
        for tipo, ids in novos.items():
            for chave, id_ in ids.items():
                lote.ligar_id(tipo, chave, id_)
        estado.aplicar(lote)
    return {tipo: len(ids) for tipo, ids in por_tipo.items()}
