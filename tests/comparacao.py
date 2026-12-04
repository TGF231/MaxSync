"""Comparação de dois bancos UpSystem por identidade, nas tabelas de cadastro que o preset Autosys grava.

Cada banco é lido inteiro (`ler`) e normalizado (`normalizar`): as colunas que guardam um ID de produto, de pessoa,
de grupo ou um ID substituto de lista passam por uma função de identidade de cada lado, e a chave de cada linha vira
a das identidades. `diferencas` lista o que falta, o que sobra e cada coluna diferente, menos as exclusões do
ledger: `PES_GUID` e as datas "de hoje" (a do lado obtido é a do dia do teste, a do esperado é a do dia em que ele
foi gerado).
"""
from collections import Counter
from collections.abc import Callable
from datetime import date, datetime

BARRAS, ENDERECO, SIMILAR, XML = ('TB_PROD_CODIGO_BARRAS', 'TB_PRODUTO_ENDERECO', 'TB_PRODUTO_SIMILAR',
                                  'TB_PROD_XML_IMPORTADO')
TABELAS = {
    'TB_UNIDADE_MEDIDA': ['UN_SIGLA'],
    'TB_PROD_MARCA': ['PMAR_EMPRESA', 'PMAR_ID'],
    'TB_PROD_GRUPO': ['PGRU_EMPRESA', 'PGRU_ID'],
    'TB_ENDERECO_ESTOQUE': ['END_ID'],
    'TB_PESSOA': ['PES_ID'],
    'TB_FORNECEDOR': ['FOR_EMPRESA', 'FOR_PESSOA'],
    'TB_CLIENTE': ['CLI_EMPRESA', 'CLI_PESSOA'],
    'TB_PRODUTO': ['PRD_EMPRESA', 'PRD_ID'],
    'TB_PRODUTO_TRIBUTO': ['PRDT_EMPRESA', 'PRDT_PRODUTO'],
    'TB_PRODUTO_ESTOQUE': ['PRDE_EMPRESA', 'PRDE_LOCAL', 'PRDE_VARIACAO', 'PRDE_PRODUTO'],
    BARRAS: ['PRDC_PRODUTO', 'PRDC_COD_BARRAS'],
    ENDERECO: ['PEND_ID'],
    SIMILAR: ['PRDS_ID'],
    XML: ['PXI_EMITENTE', 'PXI_COD_PROD_EMIT', 'PXI_UN_EMIT', 'PXI_PRODUTO'],
}
COLUNAS_PRODUTO = {'PRD_ID', 'PRDT_PRODUTO', 'PRDE_PRODUTO', 'PRDC_PRODUTO', 'PEND_PRODUTO', 'PRDS_PRODUTO',
                   'PRDS_SIMILAR', 'PXI_PRODUTO'}
COLUNAS_PESSOA = {'PES_ID', 'FOR_PESSOA', 'CLI_PESSOA', 'PRD_FORNECEDOR', 'PXI_EMITENTE'}
COLUNAS_GRUPO = {'PGRU_ID', 'PRD_GRUPO'}
SUBSTITUTOS = {'PEND_ID', 'PRDS_ID'}  # chave primária substituta de lista
FORA = {'PES_GUID'}


def ler(sessao, tabelas=TABELAS) -> dict[str, dict[tuple, dict]]:
    return {t: sessao.ler(t, chave) for t, chave in tabelas.items()}


def _mesmo(v):
    return v


def funcoes_por_coluna(produto: Callable = _mesmo, pessoa: Callable = _mesmo, grupo: Callable = _mesmo,
                       substituto: Callable = _mesmo) -> dict[str, Callable]:
    """Coluna -> função de identidade (as colunas que guardam um ID de produto, pessoa, grupo ou item de lista)."""
    return {**dict.fromkeys(COLUNAS_PRODUTO, produto), **dict.fromkeys(COLUNAS_PESSOA, pessoa),
            **dict.fromkeys(COLUNAS_GRUPO, grupo), **dict.fromkeys(SUBSTITUTOS, substituto)}


def normalizar(dados: dict[str, dict[tuple, dict]], produto: Callable = _mesmo, pessoa: Callable = _mesmo,
               grupo: Callable = _mesmo, substituto: Callable = _mesmo) -> dict[str, dict[tuple, dict]]:
    """Troca IDs por identidades. `grupo` pode devolver None para tirar a linha (grupo fora da comparação).
    Tabela de chave substituta: a chave vira (identidade do ID, linha inteira), para não colidir entre itens novos."""
    funcoes = funcoes_por_coluna(produto, pessoa, grupo, substituto)
    saida: dict[str, dict[tuple, dict]] = {}
    for tabela, linhas in dados.items():
        chave = TABELAS[tabela]
        novas: dict[tuple, dict] = {}
        for linha in linhas.values():
            nova = {c: (funcoes[c](v) if c in funcoes and v is not None else v)
                    for c, v in linha.items() if c not in FORA}
            if tabela == 'TB_PROD_GRUPO' and nova['PGRU_ID'] is None:
                continue
            k = tuple(nova[c] for c in chave)
            if set(chave) & SUBSTITUTOS:
                k = (*k, *sorted((c, repr(v)) for c, v in nova.items() if c not in chave))
            n = 0
            while (k, n) in novas:  # linhas repetidas viram itens distintos
                n += 1
            novas[(k, n)] = nova
        saida[tabela] = {(k if n == 0 else (*k, ('#', n))): l for (k, n), l in novas.items()}
    return saida


def _de_hoje(obtido, esperado, dia_esperado: date) -> bool:
    if not (isinstance(obtido, date) and isinstance(esperado, date)):
        return False
    a = obtido.date() if isinstance(obtido, datetime) else obtido
    b = esperado.date() if isinstance(esperado, datetime) else esperado
    return a == date.today() and b in (date.today(), dia_esperado)


def diferencas(obtido: dict[str, dict[tuple, dict]], esperado: dict[str, dict[tuple, dict]],
               dia_esperado: date) -> list[tuple]:
    """(tabela, chave, 'falta'|'sobra') e (tabela, chave, coluna, obtido, esperado)."""
    saida: list[tuple] = []
    for tabela in esperado:
        a, b = obtido.get(tabela, {}), esperado[tabela]
        saida += [(tabela, k, 'falta') for k in b if k not in a]
        saida += [(tabela, k, 'sobra') for k in a if k not in b]
        for k in a.keys() & b.keys():
            for c, v in b[k].items():
                w = a[k].get(c)
                if w != v and not _de_hoje(w, v, dia_esperado):
                    saida.append((tabela, k, c, w, v))
    return saida


def resumo(difs: list[tuple]) -> Counter:
    """Quantas diferenças por (tabela, coluna ou falta/sobra)."""
    return Counter((d[0], d[2]) for d in difs)
