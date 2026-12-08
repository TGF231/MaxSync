"""Preset (mapeamento por entidade + regras) e ajustes por perfil de cliente."""
import importlib.util
import json
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path
from types import ModuleType


class Regra(StrEnum):
    PREVALECE = 'origem_prevalece'
    PREENCHE_VAZIO = 'preenche_vazio'
    SO_INCLUSAO = 'so_inclusao'


@dataclass
class Campo:
    destino: str
    origem: str | None
    conversao: str
    params: dict
    ligado: bool
    regra: Regra
    calculado: bool = False


@dataclass
class Entidade:
    nome: str
    tabela_origem: str
    chave_origem: list[str]
    campo_alteracao: str | None
    # lista: uma entidade grava em várias tabelas; `chave_destino` vira {tabela: [colunas]} e cada
    # `Campo.destino` é "TABELA.COLUNA"
    tabela_destino: str | list[str]
    chave_destino: list[str] | dict[str, list[str]]
    depende_de: list[str]
    campos: list[Campo]
    tipo: str = 'cadastro'
    # False: chave natural; todas as colunas de `chave_destino` vêm da linha desejada, sem ID gerado
    id_gerado: bool = True
    # True: com a assinatura mudada, lê a tabela inteira (sem marca d'água); para tabelas pequenas
    leitura_completa: bool = False
    # False: o ID novo é sempre maior+1, mesmo quando a identidade é um único inteiro (código ≠ ID)
    id_sugerido: bool = True
    # lista com chave primária substituta: coluna preenchida com maior+1 na inclusão do item (fora da chave)
    coluna_id: str | None = None

    def campos_da_tabela(self, tabela: str) -> list[Campo]:
        """Campos de uma das tabelas de destino, com o destino sem o prefixo da tabela."""
        prefixo = tabela + '.'
        return [replace(c, destino=c.destino[len(prefixo):]) for c in self.campos if c.destino.startswith(prefixo)]


@dataclass
class Preset:
    nome: str
    entidades: dict[str, Entidade]
    parametros: dict
    regras: ModuleType
    origem_tipo: str = 'autosys_dbf'
    destino_tipo: str = 'upsystem_fb5'
    parametros_tela: dict = field(default_factory=dict)


_CHAVES_AJUSTE_CAMPO = {'ligado', 'regra', 'conversao', 'params', 'origem'}
_CHAVES_AJUSTE_ENTIDADE = {'campos', 'novos_campos'}
_CHAVES_AJUSTE = {'parametros', 'entidades'}


def _campo(d: dict) -> Campo:
    origem = d.get('origem')
    return Campo(
        destino=d['destino'], origem=origem, conversao=d.get('conversao', 'texto'),
        params=dict(d.get('params') or {}), ligado=d.get('ligado', True),
        regra=Regra(d.get('regra', Regra.PREVALECE)),
        calculado=d.get('calculado', origem is None))


def _destino_varias_tabelas(nome: str, d: dict) -> tuple[list[str], dict[str, list[str]]]:
    tabelas = list(d['tabela_destino'])
    chave = d['chave_destino']
    if not isinstance(chave, dict) or set(chave) != set(tabelas):
        raise ValueError(f'Entidade "{nome}" grava em {", ".join(tabelas)}: "chave_destino" tem de dar as '
                         'colunas da chave de cada uma dessas tabelas.')
    for c in d['campos']:
        tabela, _, coluna = c['destino'].partition('.')
        if not coluna or tabela not in tabelas:
            raise ValueError(f'Campo "{c["destino"]}" da entidade "{nome}": o destino tem de ser '
                             f'TABELA.COLUNA, com a tabela entre {", ".join(tabelas)}.')
    return tabelas, {t: list(chave[t]) for t in tabelas}


def _entidade(nome: str, d: dict) -> Entidade:
    if isinstance(d['tabela_destino'], list):
        tabela_destino, chave_destino = _destino_varias_tabelas(nome, d)
    else:
        tabela_destino, chave_destino = d['tabela_destino'], list(d['chave_destino'])
    return Entidade(
        nome=nome, tabela_origem=d['tabela_origem'], chave_origem=list(d['chave_origem']),
        campo_alteracao=d.get('campo_alteracao'), tabela_destino=tabela_destino,
        chave_destino=chave_destino, depende_de=list(d.get('depende_de', [])),
        campos=[_campo(c) for c in d['campos']], tipo=d.get('tipo', 'cadastro'),
        id_gerado=bool(d.get('id_gerado', True)), leitura_completa=bool(d.get('leitura_completa', False)),
        id_sugerido=bool(d.get('id_sugerido', True)), coluna_id=d.get('coluna_id'))


def _ler_json(arquivo: Path) -> dict:
    return json.loads(arquivo.read_text(encoding='utf-8')) if arquivo.exists() else {}


def _carregar_regras(pasta: Path) -> ModuleType:
    arquivo = pasta / 'regras.py'
    spec = importlib.util.spec_from_file_location(f'{pasta.name}.regras', arquivo)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _carregar_base(pasta: Path, visitadas: tuple[Path, ...]) -> Preset:
    pasta = pasta.resolve()
    if pasta in visitadas:
        raise ValueError(f'Herança circular no preset "{pasta.name}".')
    meta = _ler_json(pasta / 'preset.json')
    pai = None
    if meta.get('herda'):
        pasta_pai = pasta.parent / meta['herda']
        if not pasta_pai.is_dir():
            raise ValueError(f'Preset pai "{meta["herda"]}" não encontrado ao lado de "{pasta.name}".')
        pai = _carregar_base(pasta_pai, visitadas + (pasta,))
    entidades = dict(pai.entidades) if pai else {}
    for nome, d in _ler_json(pasta / 'mapeamento.json').items():
        entidades[nome] = _entidade(nome, d)
    parametros = {**(pai.parametros if pai else {}), **meta.get('parametros', {})}
    if (pasta / 'regras.py').exists():
        regras = _carregar_regras(pasta)
    elif pai:
        regras = pai.regras
    else:
        raise ValueError(f'Preset "{pasta.name}" não tem regras.py nem pai que o tenha.')
    origem_tipo = meta.get('origem', {}).get('tipo') or (pai.origem_tipo if pai else 'autosys_dbf')
    destino_tipo = meta.get('destino', {}).get('tipo') or (pai.destino_tipo if pai else 'upsystem_fb5')
    tela = {**(pai.parametros_tela if pai else {}), **meta.get('parametros_tela', {})}
    return Preset(meta.get('nome', pasta.name), entidades, parametros, regras, origem_tipo, destino_tipo, tela)


def _aplicar_ajustes(preset: Preset, ajustes: dict) -> None:
    desconhecidas = set(ajustes) - _CHAVES_AJUSTE
    if desconhecidas:
        raise ValueError(f'Ajustes com chave desconhecida: {", ".join(sorted(desconhecidas))}.')
    preset.parametros.update(ajustes.get('parametros', {}))
    for nome, aj in ajustes.get('entidades', {}).items():
        if nome not in preset.entidades:
            raise ValueError(f'Entidade desconhecida nos ajustes: "{nome}".')
        desconhecidas = set(aj) - _CHAVES_AJUSTE_ENTIDADE
        if desconhecidas:
            raise ValueError(f'Ajustes da entidade "{nome}" com chave desconhecida: '
                             f'{", ".join(sorted(desconhecidas))}.')
        ent = preset.entidades[nome]
        campos = [replace(c) for c in ent.campos]
        por_destino = {c.destino: c for c in campos}
        for destino, mudancas in aj.get('campos', {}).items():
            if destino not in por_destino:
                raise ValueError(f'Campo desconhecido "{destino}" na entidade "{nome}".')
            desconhecidas = set(mudancas) - _CHAVES_AJUSTE_CAMPO
            if desconhecidas:
                raise ValueError(f'Ajuste do campo "{destino}" com chave desconhecida: '
                                 f'{", ".join(sorted(desconhecidas))}.')
            c = por_destino[destino]
            if 'ligado' in mudancas:
                c.ligado = bool(mudancas['ligado'])
            if 'regra' in mudancas:
                c.regra = Regra(mudancas['regra'])
            if 'conversao' in mudancas:
                c.conversao = mudancas['conversao']
            if 'params' in mudancas:
                c.params = dict(mudancas['params'])
            if 'origem' in mudancas:
                c.origem = mudancas['origem']
                c.calculado = c.origem is None
        for novo in aj.get('novos_campos', []):
            c = _campo(novo)
            if c.destino in por_destino:
                raise ValueError(f'Campo "{c.destino}" já existe na entidade "{nome}".')
            campos.append(c)
            por_destino[c.destino] = c
        preset.entidades[nome] = replace(ent, campos=campos)


def carregar_preset(pasta: Path, ajustes: dict | None = None) -> Preset:
    preset = _carregar_base(Path(pasta), ())
    if ajustes:
        _aplicar_ajustes(preset, ajustes)
    return preset
