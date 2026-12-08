"""Linha de comando do sincronizador.

    python -m sincronizador perfil criar <nome> --origem <pasta> --banco <fdb> --preset autosys_autopecas
    python -m sincronizador ciclo <nome> [--simular] [--completa] [--adotar] [--religar <entidade>]
    python -m sincronizador historico <nome> [--filtro X] [--limite N]

Códigos de saída: 0 ok · 1 alguma entidade com erro · 2 uso, perfil ou conexão · 3 banco em uso sem identidades
(ou adotar recusado) · 4 já há um ciclo em andamento neste perfil.
"""
import argparse
import getpass
import sqlite3
import sys
import tempfile
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from sincronizador.motor.adotar import adotar
from sincronizador.motor.agendador import (CicloEmAndamento, Perfil, Sincronizador, carregar_perfil, pasta_perfil,
                                           salvar_perfil)
from sincronizador.motor.ciclo import Resultado
from sincronizador.motor.credencial import proteger
from sincronizador.motor.estado import Estado

RAIZ_PRESETS = Path(__file__).resolve().parents[1] / 'presets'
MAX_AVISOS = 20


class _ErroUso(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _ErroUso(message)


def numero(v, casas: int = 0) -> str:
    """Número no formato brasileiro: ponto nos milhares, vírgula nos decimais."""
    texto = f'{v:,.{casas}f}'
    return texto.replace(',', '\0').replace('.', ',').replace('\0', '.')


def _qtd(n: int, singular: str, plural: str) -> str:
    return f'{numero(n)} {singular if n == 1 else plural}'


def _contagens(lidos, alterados, inseridos, atualizados, excluidos, sempre: bool) -> list[str]:
    partes = [_qtd(lidos, 'lido', 'lidos'), _qtd(alterados, 'alterado', 'alterados')]
    for n, s, p in ((inseridos, 'incluído', 'incluídos'), (atualizados, 'atualizado', 'atualizados'),
                    (excluidos, 'excluído', 'excluídos')):
        if n or sempre:
            partes.append(_qtd(n, s, p))
    return partes


def _avisos(avisos: list[str]) -> list[str]:
    linhas = [f'  {a}' for a in avisos[:MAX_AVISOS]]
    if len(avisos) > MAX_AVISOS:
        linhas.append(f'  … e mais {_qtd(len(avisos) - MAX_AVISOS, "aviso", "avisos")}')
    return linhas


def linhas_resultado(r: Resultado) -> list[str]:
    partes = _contagens(r.lidos, r.alterados_origem, r.inseridos, r.atualizados, r.excluidos, False)
    linha = f'{r.entidade}: {" · ".join(partes)} · {numero(r.segundos, 1)} s' + (' (simulado)' if r.simulado else '')
    saida = [linha, *_avisos(r.avisos)]
    if r.erro:
        saida.append(f'  erro: {r.erro}')
    return saida


def linha_total(resultados: list[Resultado], segundos: float, simulado: bool) -> str:
    soma = [sum(getattr(r, c) for r in resultados)
            for c in ('lidos', 'alterados_origem', 'inseridos', 'atualizados', 'excluidos')]
    linha = f'total: {" · ".join(_contagens(*soma, True))} · {numero(segundos, 1)} s'
    if simulado:
        linha += ' (simulado)'
    erros = sum(1 for r in resultados if r.erro)
    if erros:
        linha += f' · {_qtd(erros, "entidade com erro", "entidades com erro")}'
    return linha


def _criar_sincronizador(perfil: Perfil) -> Sincronizador:
    return Sincronizador(perfil)


def _carregar(nome: str) -> Perfil:
    try:
        return carregar_perfil(nome)
    except FileNotFoundError:
        raise _ErroUso(f'Perfil "{nome}" não encontrado em {pasta_perfil(nome).parent}.') from None


# ---------------------------------------------------------------- perfil criar
def _perfil_criar(a) -> int:
    pasta = pasta_perfil(a.nome)  # valida o nome
    if (pasta / 'perfil.json').exists():
        raise _ErroUso(f'O perfil "{a.nome}" já existe.')
    origem = Path(a.origem)
    if not origem.is_dir():
        raise _ErroUso(f'Pasta de origem não encontrada: {origem}')
    if not (RAIZ_PRESETS / a.preset / 'preset.json').is_file():
        raise _ErroUso(f'Preset "{a.preset}" não encontrado em {RAIZ_PRESETS}.')
    senha = getpass.getpass('Senha do banco: ')
    if not senha:
        raise _ErroUso('Senha vazia; o perfil não foi criado.')
    salvar_perfil(Perfil(nome=a.nome, pasta_origem=origem, servidor=a.servidor, porta=a.porta, banco=a.banco,
                         usuario=a.usuario, senha_protegida=proteger(senha), preset=a.preset))
    print(f'Perfil "{a.nome}" criado em {pasta}.')
    return 0


# ---------------------------------------------------------------- ciclo
def _com_sessao(sinc, funcao):
    sessao = sinc.abrir_sessao()
    try:
        return funcao(sessao)
    finally:
        sessao.fechar()


def _banco_em_uso(sinc) -> bool:
    regras = sinc.preset.regras
    if not hasattr(regras, 'banco_em_uso'):
        return False
    return bool(_com_sessao(sinc, lambda s: regras.banco_em_uso(s, sinc.preset.parametros)))


def _adotar(sinc) -> int | None:
    avisos: list[str] = []
    try:
        contagem = _com_sessao(sinc, lambda s: adotar(sinc.preset, sinc.origem, s, sinc.estado, avisos))
    except ValueError as exc:
        print(f'Adotar recusado: {exc}')
        return 3
    print('adotar:')
    for tipo, n in contagem.items():
        print(f'  {tipo}: {_qtd(n, "identidade", "identidades")}')
    for linha in _avisos(avisos):
        print(linha)
    return None


def _copia_do_estado(estado: Estado, pasta: Path) -> Estado:
    """Cópia do estado do perfil numa pasta temporária (API de backup do SQLite, coerente com o WAL)."""
    destino = pasta / 'estado.sqlite'
    origem = sqlite3.connect(estado.caminho)
    try:
        copia = sqlite3.connect(destino)
        try:
            origem.backup(copia)
        finally:
            copia.close()
    finally:
        origem.close()
    return Estado(destino)


def _ciclo(a) -> int:
    perfil = _carregar(a.nome)
    sinc = _criar_sincronizador(perfil)
    try:
        with sinc.exclusivo():  # adotar, guarda e ciclo: nenhum outro ciclo do perfil no meio
            return _ciclo_exclusivo(a, sinc)
    except CicloEmAndamento as exc:
        print(f'{exc} Tente de novo quando ele terminar.')
        return 4
    finally:
        sinc.fechar()


def _religar(sinc, ent: str) -> int:
    """Decisão do usuário, depois de conferir o banco: o ciclo interrompido da entidade não vai ser religado (o
    preset não sabe); o marcador sai e o próximo ciclo grava normalmente."""
    if ent not in sinc.estado.gravando():
        print(f'{ent} não tem ciclo interrompido: nada a limpar.')
        return 2
    sinc.estado.limpar_gravando(ent)
    print(f'Marcador de ciclo interrompido de {ent} limpo por decisão do usuário: o próximo ciclo grava sem '
          'religar os cadastros dessa entidade.')
    return 0


def _ciclo_exclusivo(a, sinc) -> int:
    if a.religar:
        return _religar(sinc, a.religar)
    estado_real, temporario = sinc.estado, None
    try:
        completa = a.completa
        if a.adotar:
            if a.simular:  # a adoção vale só para a simulação: numa cópia do estado, descartada no fim
                temporario = tempfile.TemporaryDirectory(prefix='sinc_simular_', ignore_cleanup_errors=True)
                sinc.estado = _copia_do_estado(estado_real, Path(temporario.name))
            codigo = _adotar(sinc)
            if codigo is not None:
                return codigo
            completa = True
        if not sinc.estado.tem_identidades() and _banco_em_uso(sinc):
            print('O banco de destino já tem cadastros e este perfil ainda não conhece nenhum deles: '
                  'um ciclo agora duplicaria tudo. Rode o ciclo com --adotar para ligar o que já existe.')
            return 3

        def ao_terminar(r: Resultado) -> None:
            for linha in linhas_resultado(r):
                print(linha, flush=True)

        devidas = set() if completa else sinc.conferencia_devida()
        if devidas:
            print(f'Conferência diária ({sinc.perfil.conferencia_diaria}): relendo toda a origem de '
                  f'{", ".join(sorted(devidas))}.')
            completa = devidas
        inicio = time.perf_counter()
        resultados = sinc.ciclo(simular=a.simular, completa=completa, ao_terminar=ao_terminar)
        print(linha_total(resultados, time.perf_counter() - inicio, a.simular))
        return 1 if any(r.erro for r in resultados) else 0
    finally:
        if temporario is not None:
            sinc.estado.close()
            sinc.estado = estado_real
            temporario.cleanup()


# ---------------------------------------------------------------- histórico
def _valor(v) -> str:
    if v is None:
        return '(vazio)'
    if isinstance(v, Decimal):
        return numero(v, max(0, -v.as_tuple().exponent)) if v.is_finite() else str(v)
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return _valor(Decimal(str(v)))
    if isinstance(v, datetime):
        return v.strftime('%d/%m/%Y %H:%M:%S')
    if isinstance(v, date):
        return v.strftime('%d/%m/%Y')
    if isinstance(v, (bytes, bytearray)):
        return f'({len(v)} bytes)'
    return str(v).replace('\r\n', ' | ').replace('\n', ' | ')


def _quando(q: str) -> str:
    try:
        return datetime.fromisoformat(q).strftime('%d/%m/%Y %H:%M:%S')
    except (TypeError, ValueError):
        return str(q)


def _historico(a) -> int:
    perfil = _carregar(a.nome)
    caminho = pasta_perfil(perfil.nome) / 'estado.sqlite'
    if not caminho.is_file():
        print('Nenhuma alteração no histórico.')
        return 0
    estado = Estado(caminho)
    try:
        filtro = a.filtro.casefold() if a.filtro else None
        saida = []
        for h in estado.historico(limite=10 ** 9 if filtro else a.limite):
            linha = ' · '.join([_quando(h['quando']), h['ciclo'] or '', h['entidade'] or '', h['tabela'],
                                ' / '.join(str(v) if isinstance(v, int) else _valor(v) for v in h['chave']),
                                f"{h['campo']}: {_valor(h['antes'])} → {_valor(h['depois'])}"])
            if filtro and filtro not in linha.casefold():
                continue
            saida.append(linha)
            if len(saida) >= a.limite:
                break
    finally:
        estado.close()
    print('\n'.join(saida) if saida else 'Nenhuma alteração no histórico.')
    return 0


# ---------------------------------------------------------------- entrada
def _parser() -> _Parser:
    p = _Parser(prog='python -m sincronizador', description='Sincroniza cadastros da origem com o UpSystem.')
    sub = p.add_subparsers(dest='comando', required=True, parser_class=_Parser)

    perfil = sub.add_parser('perfil', help='perfis de cliente')
    psub = perfil.add_subparsers(dest='acao', required=True, parser_class=_Parser)
    criar = psub.add_parser('criar', help='cria um perfil (a senha é pedida sem eco)')
    criar.add_argument('nome')
    criar.add_argument('--origem', required=True, help='pasta dos arquivos de origem')
    criar.add_argument('--banco', required=True, help='caminho do banco no servidor')
    criar.add_argument('--preset', required=True)
    criar.add_argument('--servidor', default='localhost')
    criar.add_argument('--porta', type=int, default=3050)
    criar.add_argument('--usuario', default='SYSDBA')
    criar.set_defaults(funcao=_perfil_criar)

    ciclo = sub.add_parser('ciclo', help='roda um ciclo de sincronização')
    ciclo.add_argument('nome')
    ciclo.add_argument('--simular', action='store_true',
                       help='mostra o que mudaria, sem gravar no banco nem no estado (com --adotar, a adoção vale '
                            'só para esta simulação)')
    ciclo.add_argument('--completa', action='store_true', help='relê toda a origem')
    ciclo.add_argument('--adotar', action='store_true', help='liga os cadastros que o banco já tem antes do ciclo')
    ciclo.add_argument('--religar', metavar='ENTIDADE',
                       help='limpa o marcador de ciclo interrompido da entidade (depois de conferir o banco) e sai, '
                            'sem rodar o ciclo')
    ciclo.set_defaults(funcao=_ciclo)

    hist = sub.add_parser('historico', help='alterações gravadas, da mais recente')
    hist.add_argument('nome')
    hist.add_argument('--filtro', help='trecho procurado na linha, sem diferenciar maiúsculas')
    hist.add_argument('--limite', type=int, default=200)
    hist.set_defaults(funcao=_historico)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    try:
        args = parser.parse_args(argv)
        return args.funcao(args)
    except SystemExit as exc:  # --help
        return exc.code if isinstance(exc.code, int) else 0
    except _ErroUso as exc:
        print(f'erro: {exc}')
        return 2
    except Exception as exc:  # perfil ilegível, banco fora do ar etc.: uma linha, sem rastreamento
        print(f'erro: {_mensagem(exc)}')
        return 2


def _mensagem(exc: Exception) -> str:
    """Primeira linha da mensagem; erro de arquivo sem o "[Errno n]" do Python."""
    if isinstance(exc, OSError) and exc.filename:
        motivo = {FileNotFoundError: 'arquivo ou pasta não encontrado', PermissionError: 'sem permissão de acesso',
                  IsADirectoryError: 'é uma pasta, não um arquivo'}.get(type(exc), exc.strerror or 'erro de acesso')
        return f'{motivo}: {exc.filename}'
    texto = str(exc.strerror if isinstance(exc, OSError) and exc.strerror else exc)
    return texto.splitlines()[0] if texto else type(exc).__name__


if __name__ == '__main__':
    sys.stdout.reconfigure(errors='replace')
    sys.exit(main())
