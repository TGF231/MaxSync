"""Adotar um banco já migrado: liga as identidades do preset aos registros que o UpSystem já tem.

Só lê o destino, nunca grava nele. As identidades vêm de `regras.identificar(sessao, origem, parametros, avisos)`
do preset, como `(tipo, chave, id)`, e vão para o estado num só `Lote` (`ciclo='adotar'`). O espelho fica vazio:
o primeiro ciclo depois disso lê tudo e só atualiza o que difere; os itens de lista iguais aos desejados viram
próprios nesse ciclo (não há o que adotar nas listas).

Identidade reclamada por mais de um ID: fica o menor, com aviso. Tipo que o estado já tem: só se as identidades
forem exatamente as mesmas (adotar de novo não muda nada); senão `ValueError`, sem ligar nada.

Modo mescla (`mesclar=True`, usado na recuperação de ciclo interrompido): acrescenta ao estado as identidades que
ele ainda não tem; chave que o estado liga a outro ID é conflito, com aviso, e fica a do estado; ID que já é de outra
chave (no estado ou antes nesta mescla) também, e a chave nova não é religada.
"""
from .destino import Sessao
from .estado import Estado
from .mapeamento import Preset
from .origem.dbf import OrigemDbf


def _texto_chave(chave: tuple) -> str:
    return ' / '.join(str(v) for v in chave)


def adotar(preset: Preset, origem: OrigemDbf, sessao: Sessao, estado: Estado,
           avisos: list[str] | None = None, mesclar: bool = False, tipos: set[str] | None = None) -> dict[str, int]:
    """Quantas identidades por tipo o banco tem (as mesmas numa segunda vez, que não liga nada novo).

    `tipos` limita aos tipos de identidade dados (a recuperação: os da entidade interrompida)."""
    regras = preset.regras
    if not hasattr(regras, 'identificar'):
        raise NotImplementedError(f'O preset "{preset.nome}" não sabe identificar um banco já migrado '
                                  '(sem identificar() nas regras).')
    avisos = [] if avisos is None else avisos
    reclamados: dict[str, dict[tuple, set[int]]] = {}
    for tipo, chave, id_ in regras.identificar(sessao, origem, preset.parametros, avisos):
        if tipos is not None and tipo not in tipos:
            continue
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
        if mesclar:
            novos[tipo] = {}
            dono_do_id = {i: c for c, i in atuais.items()}  # o ID é de uma chave só (estado ou esta mescla)
            for chave, id_ in ids.items():
                if chave not in atuais:
                    outra = dono_do_id.get(id_)
                    if outra is not None:
                        avisos.append(f'{tipo} {_texto_chave(chave)} não religado: o ID {id_} já é de '
                                      f'{_texto_chave(outra)}')
                        continue
                    novos[tipo][chave] = id_
                    dono_do_id[id_] = chave
                elif atuais[chave] != id_:
                    avisos.append(f'{tipo} {_texto_chave(chave)}: o banco está no ID {id_}, mas o estado já o liga '
                                  f'ao {atuais[chave]}; mantido o do estado')
        elif not atuais:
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
    if mesclar:  # quantas o estado ganhou (a recuperação avisa)
        return {tipo: len(novos.get(tipo, {})) for tipo in por_tipo}
    return {tipo: len(ids) for tipo, ids in por_tipo.items()}
