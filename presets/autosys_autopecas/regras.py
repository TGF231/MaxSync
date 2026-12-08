"""Regras do preset Autosys Autopeças.

Lógica portada do migrador validado (`MIRANTE/migrador/migrador.py`, `Carga.unidades`, `grupos`, `marcas`,
`enderecos`, `fornecedores` e `clientes`, com `cidade`, `cidade_texto`, `campos_pessoa` e `nova_pessoa`);
nada é importado daquela pasta.

A ordem do dict devolvido por `desejados` é a ordem em que o motor dá os IDs novos (maior+1). Ela segue
a do migrador, para que num banco limpo os IDs sejam os mesmos: grupos por CODIGO, marcas por ID_MARCA,
endereços pelo texto, fornecedores e clientes por CODIGO, produtos por CODIGO e depois os suplentes na
ordem em que `suplentes_e_similares` os cria.
"""
import collections
import json
import re
import unicodedata
import uuid
from pathlib import Path
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from types import SimpleNamespace

from sincronizador.motor import contexto
from sincronizador.motor.ciclo import campos_lidos_padrao, desejados_padrao
from sincronizador.motor.valores import canonico, decodificar, vazio

_CAMPOS_ENDERECO = ['CODIGO', 'LOCALIZA', 'DT_UPGRADE']
_ENDERECO_PESSOA = ['ENDERECO', 'NUM_END', 'COMPLEMENT', 'BAIRRO', 'CIDADE', 'UF', 'CID_IBGE', 'CEP', 'TELEFONE',
                    'FAX', 'EMAIL', 'TIPO_IE', 'INSCRICAO', 'CNPJ', 'CRED_ICMS', 'OBS']
_CAMPOS_FORNECEDOR = ['CODIGO', 'NOME', 'RAZAOSOC', 'NOME_VEN', 'TEL_VEN', 'FORPROPRIO', *_ENDERECO_PESSOA,
                      'DT_UPGRADE']
# (campo, rótulo) que vão para a observação do cliente quando preenchidos (`Carga.clientes`)
_OBS_CLIENTE = (('LIMITE_CR2', 'Limite de crédito 2'), ('CARENCIA1', 'Carência 1'), ('CARENCIA2', 'Carência 2'),
                ('PAGAMENTO', 'Pagamento'), ('PRAZOPAG', 'Prazo de pagamento'), ('OPC_PGTO', 'Opção de pagamento'),
                ('TIPOBOLETO', 'Tipo de boleto'), ('CARTAO_PR', 'Cartão'), ('COD_FORN', 'Código fornecedor Autosys'),
                ('REC_ATRASO', 'Dias de atraso'), ('REC_ABERTO', 'Valor em aberto'), ('ULT_VRPAGO', 'Último valor pago'),
                ('DT_ULTVRPG', 'Data do último pagamento'), ('INDICACAO', 'Indicação'), ('CF_DF', 'CF/DF'),
                ('TIPO_IE', 'Tipo IE'), ('REGTRIBUTA', 'Regime tributário'))
_CAMPOS_CLIENTE = ['CODIGO', 'TIPOPESSOA', 'NOME', 'APELIDO', 'CPF', 'IDENTIDADE', 'CELULAR', 'DATA_NASC', 'TRABALHO',
                   'CADASTRO', 'INATIVO', 'LIMITE_CR1', 'PROPRIO', *_ENDERECO_PESSOA,
                   *(c for c, _ in _OBS_CLIENTE if c not in _ENDERECO_PESSOA), 'DT_UPGRADE']


def campos_lidos(ent) -> list[str]:
    if ent.nome == 'produtos':
        return list(_CAMPOS_PRODUTO)
    if ent.nome in _CAMPOS_LISTA:
        return list(_CAMPOS_LISTA[ent.nome])
    if ent.nome == 'enderecos':
        return list(_CAMPOS_ENDERECO)
    if ent.nome == 'fornecedores':
        return list(dict.fromkeys(_CAMPOS_FORNECEDOR))
    if ent.nome == 'clientes':
        return list(dict.fromkeys(_CAMPOS_CLIENTE))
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
def _montar(ctx, saida: dict, identidade: tuple, montar) -> None:
    """`saida[identidade] = montar()`; erro de uma identidade só (dado da origem, regra) a deixa de fora deste ciclo
    com aviso (`ctx.pular`), sem derrubar a entidade."""
    try:
        saida[identidade] = montar()
    except Exception as exc:
        if not contexto.isolavel(exc):
            raise
        ctx.pular(identidade, exc)


def _unidades(ctx, alterados: set[tuple]) -> dict[tuple, dict]:
    """Sigla em maiúsculas (vazia fica de fora); descrição = DESCRICAO ou a sigla. Sigla repetida: a primeira."""
    saida: dict[tuple, dict] = {}
    for chave, u in ctx.registros('unidades').items():
        sigla = (u['SIMBOLO'] or '').upper()
        if chave not in alterados or not sigla or (sigla,) in saida:
            continue
        ctx.origem_de((sigla,), chave)
        saida[(sigla,)] = {'UN_SIGLA': sigla, 'UN_DESCRICAO': u['DESCRICAO'] or sigla}
    return saida


def _enderecos(ctx, alterados: set[tuple], parametros: dict) -> dict[tuple, dict]:
    """Textos distintos e não vazios de LOCALIZA dos produtos alterados (todos, quando não há estado)."""
    espelho = ctx.espelho('enderecos')
    textos = sorted({espelho[k]['LOCALIZA'] for k in alterados if k in espelho and espelho[k].get('LOCALIZA')})
    for k in alterados:
        if k in espelho and espelho[k].get('LOCALIZA'):
            ctx.origem_de((espelho[k]['LOCALIZA'],), k)
    return {(t,): {'END_LOCAL': parametros['local'], 'END_DESCRICAO': t, 'END_MONTAR_DESCRICAO': 'N',
                   'END_STATUS': 'A'} for t in textos}


# ---------------------------------------------------------------- pessoas: apoio do migrador
def sem_acento(s: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFD', s.upper()) if unicodedata.category(c) != 'Mn').strip()


def digitos(s: str) -> str:
    return ''.join(c for c in s if c.isdigit())


def num(v, casas=None):
    if v in (None, ''):
        return None
    d = Decimal(str(v))
    return round(d, casas) if casas is not None else d


def _como_dbfread(v):
    """Número com casas como o dbfread o entrega ao migrador (float), para o texto da observação ser o mesmo
    (LIMITE_CR2 1500.00 vira "1500.0")."""
    return float(v) if isinstance(v, Decimal) else v


_CONTAS = ('PES_CONTA_RECEBER', 'PES_CONTA_PAGAR', 'PES_CONTA_CHEQUES_REC', 'PES_CONTA_CREDITO_REC',
           'PES_CONTA_CREDITO_PAG')
# colunas da pessoa lidas uma vez por ciclo: o que as duas entidades gravam, mais os papéis
_COLUNAS_PESSOA = ('PES_TIPO_PESSOA', 'PES_CNPJ_CPF', 'PES_IE_RG', 'PES_ENDERECO', 'PES_NUMERO', 'PES_COMPLEMENTO',
                   'PES_BAIRRO', 'PES_CIDADE', 'PES_CEP', 'PES_TELEFONE', 'PES_FAX', 'PES_EMAIL', 'PES_CONTRIBUINTE',
                   'PES_RSOCIAL_NOME', 'PES_FANTASIA_APELIDO', 'PES_CONTATO', 'PES_CELULAR', 'PES_DT_NASCIMENTO',
                   'PES_PROFISSAO', 'PES_DT_CADASTRO', 'PES_STATUS', 'PES_CLIENTE', 'PES_FORNECEDOR')


def _apoio(ctx) -> dict:
    """Como `Carga._pessoas_init`: contas padrão da pessoa 1 e cidades (por IBGE e por nome/UF). Mais as
    pessoas do UpSystem, para unir cadastros. Lido uma vez por ciclo, em `ctx.cache`."""
    c = ctx.cache
    if 'cid_ibge' not in c:
        s = ctx.sessao
        um = s.ler('TB_PESSOA', ['PES_ID'], list(_CONTAS), {'PES_ID': 1}).get((1,), {})
        c['contas'] = {k: um.get(k) for k in _CONTAS}
        estados = {k[0]: l['EST_SIGLA'] for k, l in s.ler('TB_ESTADO', ['EST_ID'], ['EST_SIGLA']).items()}
        cidades = s.ler('TB_CIDADE', ['CID_ID'], ['CID_NOME', 'CID_ESTADO', 'CID_CODIGO_MUNICIPIO'])
        c['cid_ibge'] = {l['CID_CODIGO_MUNICIPIO']: k[0] for k, l in cidades.items()}
        c['cid_nome'] = {(sem_acento(l['CID_NOME']), estados[l['CID_ESTADO']]): k[0]
                         for k, l in cidades.items() if l['CID_ESTADO'] in estados}
        c['pessoas'] = {k[0]: l for k, l in sorted(s.ler('TB_PESSOA', ['PES_ID'], list(_COLUNAS_PESSOA)).items())}
    return c


def cidade(ctx, r: dict, rotulo: str | None):
    c = _apoio(ctx)
    cid = c['cid_ibge'].get(str(r['CID_IBGE'] or '').strip()) or c['cid_nome'].get((sem_acento(r['CIDADE']),
                                                                                       r['UF'].upper()))
    if cid is None and rotulo:
        ctx.aviso(f"{rotulo}: cidade '{r['CIDADE']}'/{r['UF']} (IBGE {r['CID_IBGE']}) não encontrada")
    return cid


def cidade_texto(ctx, r: dict) -> list[str]:
    """Cidade sem correspondente no UpSystem: o texto do Autosys vai para a observação."""
    if r['CIDADE'] and cidade(ctx, r, None) is None:
        return [f"Cidade no Autosys: {r['CIDADE']}/{r['UF']}"]
    return []


def campos_pessoa(ctx, r: dict, rotulo: str, tipo: str, doc: str, ie_rg: str) -> dict:
    """Campos de TB_PESSOA comuns ao fornecedor e ao cliente do Autosys."""
    return dict(PES_TIPO_PESSOA=tipo, PES_CNPJ_CPF=doc or None, PES_IE_RG=ie_rg or None,
                PES_ENDERECO=r['ENDERECO'] or None, PES_NUMERO=str(r['NUM_END']) if r['NUM_END'] else None,
                PES_COMPLEMENTO=r['COMPLEMENT'] or None, PES_BAIRRO=r['BAIRRO'] or None,
                PES_CIDADE=cidade(ctx, r, rotulo), PES_CEP=digitos(r['CEP']) or None,
                PES_TELEFONE=r['TELEFONE'] or None, PES_FAX=r['FAX'] or None, PES_EMAIL=r['EMAIL'] or None,
                PES_CONTRIBUINTE='S' if str(r['TIPO_IE']).strip() == '1' else 'N')


def nova_pessoa(ctx, campos: dict) -> dict:
    """Linha de TB_PESSOA de uma pessoa criada pelo motor (o ID vem do motor)."""
    return dict(PES_EXTERIOR='N', PES_GUID=str(uuid.uuid4()).upper(), **_apoio(ctx)['contas'], **campos)


def _so_vazios(campos: dict, atual: dict) -> dict:
    """O que a pessoa existente tem vazio e a origem tem preenchido (cadastro unido)."""
    return {c: v for c, v in campos.items() if v not in (None, '') and atual.get(c) in (None, '')}


def _doc_valido(doc: str) -> bool:
    return bool(doc) and len(set(doc)) > 1  # 111.111.111-11 e afins não são documento


def _indice_doc(ctx) -> dict[str, list[int]]:
    """Pessoas do UpSystem por CPF/CNPJ só com dígitos (o cadastro à mão pode estar formatado)."""
    c = ctx.cache
    if 'por_digitos' not in c:
        c['por_digitos'] = {}
        for i, l in _apoio(ctx)['pessoas'].items():
            c['por_digitos'].setdefault(digitos(l['PES_CNPJ_CPF'] or ''), []).append(i)
    return c['por_digitos']


def _pessoa_a_mao(ctx, doc: str, nome: str) -> tuple[int, str] | None:
    """Pessoa cadastrada à mão no UpSystem, sem identidade do Autosys: a de mesmo CPF/CNPJ válido; senão,
    a de mesmo nome (sem acento) que não tem documento válido e não é a pessoa 1 (consumidor final).
    Devolve (PES_ID, 'por documento' | 'por nome')."""
    ligados = ctx.ids_ligados('fornecedores') | ctx.ids_ligados('clientes')
    if _doc_valido(doc):
        achado = next((i for i in _indice_doc(ctx).get(doc, []) if i not in ligados), None)
        if achado is not None:
            return achado, 'por documento'
    nome = sem_acento(nome or '')
    if not nome:
        return None
    c = ctx.cache
    if 'por_nome' not in c:  # só pessoas sem documento válido, menos a 1
        c['por_nome'] = {}
        for i, l in _apoio(ctx)['pessoas'].items():
            if i != 1 and not _doc_valido(digitos(l['PES_CNPJ_CPF'] or '')):
                c['por_nome'].setdefault(sem_acento(l['PES_RSOCIAL_NOME'] or ''), []).append(i)
    achado = next((i for i in c['por_nome'].get(nome, []) if i not in ligados), None)
    return None if achado is None else (achado, 'por nome')


def _ligar_a_mao(ctx, tipo: str, rotulo: str, chave: tuple, achado: tuple[int, str]) -> int:
    pid, motivo = achado
    ctx.ligar(tipo, chave, pid)
    ctx.ligar(f'{tipo}_unidos', chave, pid)
    ctx.aviso(f'{rotulo}: ligado à pessoa {pid} já cadastrada no UpSystem ({motivo})')
    return pid


def _pessoa_de_cliente(ctx, doc: str) -> int | None:
    """Pessoa que o motor criou (ou ligou) para um cliente e que tem o CPF/CNPJ do fornecedor novo: o
    fornecedor usa essa pessoa, como o cliente usa a do fornecedor."""
    if not _doc_valido(doc):
        return None
    clientes, fornecedores = ctx.ids_ligados('clientes'), ctx.ids_ligados('fornecedores')
    return next((i for i in _indice_doc(ctx).get(doc, []) if i in clientes and i not in fornecedores), None)


def _hoje() -> date:
    return date.today()


# ---------------------------------------------------------------- fornecedores
def _fornecedores(ctx, alterados: set[tuple]) -> dict[tuple, dict]:
    """`Carga.fornecedores`: uma pessoa e uma linha de TB_FORNECEDOR por fornecedor, em ordem de CODIGO.

    Fornecedor novo com o CPF/CNPJ de uma pessoa criada para um cliente, ou com pessoa cadastrada à mão
    (mesmo CPF/CNPJ, ou mesmo nome sem documento), é ligado a ela e só preenche o vazio; a ligação fica também no tipo `fornecedores_unidos` do estado, para que os ciclos seguintes
    continuem só preenchendo o vazio. Pessoa que também é cliente: o vazio do fornecedor não apaga o que
    o cliente preencheu."""
    regs = ctx.registros('fornecedores')
    pessoas = _apoio(ctx)['pessoas']
    empresa, hoje = ctx.parametros['empresa'], _hoje()
    saida: dict[tuple, dict] = {}
    for chave in sorted(k for k in regs if k in alterados):
        _montar(ctx, saida, chave, lambda: _fornecedor(ctx, regs[chave], chave, pessoas, empresa, hoje))
    return saida


def _fornecedor(ctx, f: dict, chave: tuple, pessoas: dict, empresa, hoje) -> dict:
    doc = digitos(f['CNPJ'])
    contato = ' - '.join(x for x in (f['NOME_VEN'], f['TEL_VEN']) if x)
    extras = [f"Código Autosys: {f['CODIGO']}"]
    extras += [f'{rot}: {"Sim" if f[k] else "Não"}' for k, rot in (('CRED_ICMS', 'Crédito ICMS'),
                                                                  ('FORPROPRIO', 'Fornecedor próprio'))
               if f[k] is not None]
    extras.append(f"Tipo IE Autosys: {f['TIPO_IE']}")
    extras += cidade_texto(ctx, f)
    campos = dict(campos_pessoa(ctx, f, f"fornecedor {f['CODIGO']}", 'J' if len(doc) == 14 else 'F', doc,
                                f['INSCRICAO']),
                  PES_RSOCIAL_NOME=f['RAZAOSOC'] or f['NOME'], PES_FANTASIA_APELIDO=f['NOME'] or None,
                  PES_CONTATO=contato or None, PES_DT_CADASTRO=hoje, PES_STATUS='A')
    pid = ctx.id_conhecido('fornecedores', chave)
    if pid is None:
        pid = _pessoa_de_cliente(ctx, doc)
        if pid is not None:
            ctx.ligar('fornecedores', chave, pid)
            ctx.ligar('fornecedores_unidos', chave, pid)
        else:
            achado = _pessoa_a_mao(ctx, doc, campos['PES_RSOCIAL_NOME'])
            if achado is not None:
                pid = _ligar_a_mao(ctx, 'fornecedores', f"fornecedor {f['CODIGO']}", chave, achado)
    if ctx.id_conhecido('fornecedores_unidos', chave) is not None:
        pessoa = dict(_so_vazios(campos, pessoas.get(pid, {})), PES_FORNECEDOR='S')
    else:
        pessoa = nova_pessoa(ctx, dict(campos, PES_FORNECEDOR='S', PES_CODIGO_INTERNO=str(f['CODIGO'])))
        if pid is not None and pid in ctx.ids_ligados('clientes'):
            pessoa = {c: v for c, v in pessoa.items() if v not in (None, '')}
    return {'TB_PESSOA': pessoa,
            'TB_FORNECEDOR': {'FOR_EMPRESA': empresa, 'FOR_DT_CADASTRO': hoje,
                              'FOR_OBSERVACAO': '\n'.join(([f['OBS']] if f['OBS'] else []) + extras)}}


# ---------------------------------------------------------------- clientes
def _pessoa_do_fornecedor(ctx, k: dict, doc: str, ja_clientes: set[int]) -> int | None:
    """Cliente que é o mesmo cadastro de um fornecedor (COD_FORN ou mesmo CNPJ/CPF), se a pessoa ainda não
    virou outro cliente."""
    pid = ctx.id_conhecido('fornecedores', (k['COD_FORN'],)) if k['COD_FORN'] else None
    if not pid and doc:
        if 'por_doc' not in ctx.cache:
            pessoas = _apoio(ctx)['pessoas']
            ctx.cache['por_doc'] = {digitos(pessoas[i]['PES_CNPJ_CPF']): i
                                    for i in sorted(ctx.ids_ligados('fornecedores'))
                                    if i in pessoas and pessoas[i]['PES_CNPJ_CPF']}
        pid = ctx.cache['por_doc'].get(doc)
    return None if pid in ja_clientes else pid


def _clientes(ctx, alterados: set[tuple]) -> dict[tuple, dict]:
    """`Carga.clientes`: cliente = pessoa com PES_CLIENTE='S'; TB_CLIENTE guarda só o que é próprio do
    cliente. Cliente que é o mesmo cadastro de um fornecedor, ou de uma pessoa cadastrada à mão, usa essa
    pessoa e só preenche o vazio (ligação guardada também em `clientes_unidos`); as diferenças vão para a
    observação."""
    regs = ctx.registros('clientes')
    pessoas = _apoio(ctx)['pessoas']
    empresa, hoje = ctx.parametros['empresa'], _hoje()
    saida: dict[tuple, dict] = {}
    for chave in sorted(k for k in regs if k in alterados):
        k = regs[chave]
        rot = f"cliente {k['CODIGO']}"
        tipo = k['TIPOPESSOA'] or ('J' if len(digitos(k['CNPJ'])) == 14 else 'F')
        doc = digitos(k['CNPJ'] if tipo == 'J' else k['CPF']) or digitos(k['CNPJ']) or digitos(k['CPF'])
        obs = [f"Código cliente Autosys: {k['CODIGO']}"] + ([k['OBS']] if k['OBS'] else [])
        if doc and len(set(doc)) == 1:  # 111.111.111-11 e afins: não é documento
            obs.append(f"CPF/CNPJ no Autosys: {k['CPF'] or k['CNPJ']} (inválido, não migrado para o cadastro)")
            doc = ''
        ident = k['IDENTIDADE'] if k['IDENTIDADE'] not in ('', '-') else ''
        ie_rg = k['INSCRICAO'] or ident
        if ident and ie_rg != ident:
            obs.append(f'Identidade: {ident}')
        campos = dict(campos_pessoa(ctx, k, rot, tipo, doc, ie_rg),
                      PES_RSOCIAL_NOME=k['NOME'], PES_FANTASIA_APELIDO=k['APELIDO'] or None,
                      PES_CELULAR=k['CELULAR'] or None, PES_DT_NASCIMENTO=k['DATA_NASC'],
                      PES_PROFISSAO=k['TRABALHO'] or None, PES_DT_CADASTRO=k['CADASTRO'] or hoje,
                      PES_STATUS='I' if k['INATIVO'] else 'A')
        for campo, rotulo in _OBS_CLIENTE:
            v = _como_dbfread(k[campo])
            if v not in (None, '', 0):
                obs.append(f"{rotulo}: {v.strftime('%d/%m/%Y') if isinstance(v, date) else v}")
        obs += cidade_texto(ctx, k)
        obs += [f'{rotulo}: Sim' for campo, rotulo in (('CRED_ICMS', 'Crédito ICMS'), ('PROPRIO', 'Cliente próprio'))
                if k[campo]]

        pid = ctx.id_conhecido('clientes', chave)
        if pid is None:
            pid = _pessoa_do_fornecedor(ctx, k, doc, ctx.ids_ligados('clientes'))
            if pid:
                ctx.ligar('clientes', chave, pid)
                ctx.ligar('clientes_unidos', chave, pid)
            else:
                achado = _pessoa_a_mao(ctx, doc, k['NOME'])
                pid = _ligar_a_mao(ctx, 'clientes', rot, chave, achado) if achado is not None else None
        if ctx.id_conhecido('clientes_unidos', chave) is not None:
            atual = pessoas.get(pid, {})
            difere = [f'{c[4:]}: {v}' for c, v in campos.items() if v not in (None, '') and atual.get(c) not in (None, '')
                      and str(atual[c]).strip() != str(v).strip() and c not in ('PES_DT_CADASTRO',)]
            if difere:
                de_quem = 'do fornecedor' if pid in ctx.ids_ligados('fornecedores') else 'do cadastro no UpSystem'
                obs.append(f'Dados do cadastro de cliente no Autosys diferentes {de_quem}: ' + '; '.join(difere))
            pessoa = dict(_so_vazios(campos, atual), PES_CLIENTE='S')
        else:
            pessoa = nova_pessoa(ctx, dict(campos, PES_CLIENTE='S', PES_CODIGO_INTERNO=str(k['CODIGO'])))
            if pid is not None and pid in ctx.ids_ligados('fornecedores'):
                # pessoa do cliente que um fornecedor passou a usar: o vazio do cliente não apaga o dele
                pessoa = {c: v for c, v in pessoa.items() if v not in (None, '')}
        saida[chave] = {'TB_PESSOA': pessoa,
                        'TB_CLIENTE': {'CLI_EMPRESA': empresa, 'CLI_DT_CADASTRO': k['CADASTRO'] or hoje,
                                       'CLI_STATUS': 'I' if k['INATIVO'] else 'A',
                                       'CLI_LIMITE_CREDITO': num(k['LIMITE_CR1'], 2),
                                       'CLI_OBSERVACAO': '\n'.join(obs)}}
    return saida


def desejados(ent, ctx, alterados: set[tuple]) -> dict[tuple, dict]:
    if ent.nome == 'produtos':
        return _produtos(ctx, alterados)
    if ent.nome == 'unidades':
        return _unidades(ctx, alterados)
    if ent.nome == 'enderecos':
        return _enderecos(ctx, alterados, ctx.parametros)
    if ent.nome == 'fornecedores':
        return _fornecedores(ctx, alterados)
    if ent.nome == 'clientes':
        return _clientes(ctx, alterados)
    if ent.nome in _LISTAS:
        return _LISTAS[ent.nome](ctx, alterados)
    saida = desejados_padrao(ent, ctx, alterados, _CALCULADOS)
    if ent.nome in ('marcas', 'grupos'):  # ID_MARCA / CODIGO
        return dict(sorted(saida.items(), key=lambda item: item[0]))
    return saida


# ---------------------------------------------------------------- produtos, tributação e suplentes
# Campos de ESTOQUE.DBF que `Carga.produtos`, `codigos_barras` e `suplentes_e_similares` usam. Ficam de fora
# os que mudam com o movimento de estoque e só valem na inclusão (ESTOQUE, PCO_M_CUS, ULT_MOVIM): o
# DT_UPGRADE carimbado por uma venda não deixa o produto alterado. PCO_M_CUS e ULT_MOVIM são lidos à parte,
# só quando há produto novo (`_so_na_inclusao`).
_SUPLENTES = ['CONTROLE1', 'CONTROLE2', 'CONTROLE3', 'CONTROLE4', 'CONTROLE5']  # 1º a 5º suplente do Autosys
_CAMPOS_PRODUTO = ['CODIGO', 'PRODUTO', 'UNIDADE', 'GRUPO', 'MARCA', 'COD_MARCA', 'PCO_CUSTO', 'PCO_VENDA',
                   'PCO_COMPRA', 'REAL_CUSTO', 'LUCRO', 'MARGEM_MIN', 'COMISSAO', 'MINIMO', 'REFERENCIA', 'APLICACAO',
                   'APLICACAO2', 'OBS', 'COMPLEMENT', 'OBS_NFE1', 'OBS_NFE2', 'COD_NCM', 'PESO', 'INATIVO', 'FRACIONAR',
                   'LOCALIZA', 'CODBARRA', 'NUM_FABRIC', 'NORIGINAL', *_SUPLENTES, 'TIPOITEM', 'ORIGEM', 'CST', 'ICMS',
                   'ICMSPERCBC', 'FCP_ALIQ', 'IPI', 'CST_IPI', 'CSTIPIENT', 'CST_PIS', 'ALIQPIS', 'CSTCOFINS',
                   'ALIQCOFINS', 'CSTPISENT', 'ALIQPISENT', 'CSTCOFINSE', 'ALICOFINSE', 'NAT_REC', 'CEST', 'BEN_FISCAL',
                   'COD_ANP', 'ULT_FCOMP', 'DT_UPGRADE']
_SO_NA_INCLUSAO = ['CODIGO', 'PCO_M_CUS', 'ULT_MOVIM']
_TIPO_PRODUTO = json.loads((Path(__file__).parent / 'depara' / 'tipo_produto.json').read_text(encoding='utf-8'))


def cod(v, n):
    """Código numérico do DBF como texto com zeros (CST, NCM, CEST...)."""
    return None if v is None else str(int(v)).zfill(n)


def csosn(p: dict) -> str:
    """Autosys não tem CSOSN: 500 para ICMS já retido por ST (CST 60), senão 102 (padrão do UpSystem)."""
    return '500' if cod(p['CST'], 2) == '60' else '102'


def tipo_produto(p: dict) -> str:
    """TIPOITEM (tipo do item SPED) -> PRD_TIPO_PRODUTO; sem tipo = revenda (N)."""
    return _TIPO_PRODUTO['tabela'].get(str(p['TIPOITEM'] or 0), _TIPO_PRODUTO['padrao'])


def chave_codigo(v, parametros: dict) -> str:
    v = str(v).strip()
    return v.lstrip("'0") or v if parametros['barras_ignorar_zeros'] else v


def codigos_barras(p: dict, ident, internos: dict, parametros: dict) -> tuple[list, list]:
    """Separa os códigos do produto: (vão para TB_PROD_CODIGO_BARRAS [(campo, valor)], ficam fora [(campo, valor)]).
    Fica fora o valor de `codigos_fora_das_barras` e o igual ao código interno de outro produto (`internos`:
    código interno normalizado -> produto, de `internos_por_codigo`), porque a busca do UpSystem acharia este
    produto no lugar daquele."""
    fora_sempre = set(parametros.get('codigos_fora_das_barras', ()))
    barras, fora, vistos = [], [], set()
    for campo in parametros['campos_codigo_barras']:
        v = p[campo]
        if not v or v in vistos:
            continue
        vistos.add(v)
        outro = internos.get(chave_codigo(v, parametros), ident)
        if v in fora_sempre or (parametros['barras_nao_igual_codigo_interno'] and outro != ident):
            fora.append((campo, v))
        else:
            barras.append((campo, v))
    return barras, fora


def referencia(p: dict, fora: list, parametros: dict) -> str | None:
    """PRD_REFERENCIA: a referência do Autosys + os códigos que ficaram fora dos códigos de barras (sem repetir)."""
    return parametros['separador_referencia'].join(
        dict.fromkeys([p['REFERENCIA']] * bool(p['REFERENCIA']) + [v for _, v in fora])) or None


def codigo_valido(v, parametros: dict) -> bool:
    """Valor que identifica peça: 3+ dígitos e não é marcador."""
    return bool(v) and v not in parametros['codigos_nao_similar'] and sum(ch.isdigit() for ch in v) >= 3


def suplentes_e_similares(prods: list[dict], parametros: dict) -> tuple[list[dict], list[list[tuple]]]:
    """`suplentes_e_similares` do migrador. No Autosys os suplentes ficam dentro do cadastro; no UpSystem cada
    suplente é um produto, ligado como similar. Só os campos de suplente (CONTROLE1..5) criam ligação.

    Devolve (cadastros novos, grupos de similares). Cada cadastro novo é a réplica do produto que cita o
    suplente (o de menor CODIGO), com `IDENT` = ('S', código do suplente), REFERENCIA = esse código, sem
    códigos de barras, `SUPLENTE_DE` = CODIGO de quem o cita e `CODIGO_UPSYSTEM` = o código do suplente quando
    ele não é o CODIGO de outro produto (senão o código do produto será o ID). Os grupos são listas de
    identidades — (CODIGO,) do produto do Autosys ou ('S', código) do suplente — na ordem do migrador
    (produtos por CODIGO, depois os suplentes na ordem de criação)."""
    cadastro = collections.defaultdict(set)  # código -> produtos que SÃO esse código
    for p in prods:
        for k in ('CODBARRA', 'REFERENCIA', 'NUM_FABRIC'):
            v = p[k]
            interno = k == 'CODBARRA' and v.lstrip("'0") == str(p['CODIGO'])  # código interno com zeros
            if codigo_valido(v, parametros) and not interno:
                cadastro[v].add(p['CODIGO'])
    tem_cadastro = set(cadastro)
    donos = collections.defaultdict(set)  # suplente -> quem o cita + quem é esse código (ordem do migrador)
    for p in prods:
        for v in (p[k] for k in _SUPLENTES):
            if codigo_valido(v, parametros):
                donos[v] |= {p['CODIGO']} | cadastro[v]
    codigos_em_uso = {str(p['CODIGO']) for p in prods}
    ident = {p['CODIGO']: (p['CODIGO'],) for p in prods}  # ordem -> identidade
    novos, prox = [], max((p['CODIGO'] for p in prods), default=0) + 1
    vazios = dict.fromkeys(parametros['campos_codigo_barras'], '')
    for p in sorted(prods, key=lambda p: p['CODIGO']):
        for v in dict.fromkeys(p[k] for k in _SUPLENTES):
            if codigo_valido(v, parametros) and v not in tem_cadastro:
                tem_cadastro.add(v)
                novo = {**p, **vazios, 'REFERENCIA': v, 'SUPLENTE_DE': p['CODIGO'], 'IDENT': ('S', v)}
                if v not in codigos_em_uso:  # código do produto = código do suplente, salvo se já é o de outro
                    novo['CODIGO_UPSYSTEM'] = v
                novos.append(novo)
                donos[v].add(prox)  # `prox`: a posição do suplente na ordem do migrador (o CODIGO provisório)
                ident[prox] = novo['IDENT']
                prox += 1
    pai: dict[int, int] = {}  # grupos = componentes ligados por código em comum

    def raiz(x):
        while pai.setdefault(x, x) != x:
            pai[x] = pai[pai[x]]
            x = pai[x]
        return x

    for d in donos.values():
        d = sorted(d)
        for o in d[1:]:
            pai[raiz(o)] = raiz(d[0])
    grupos = collections.defaultdict(list)
    for x in pai:
        grupos[raiz(x)].append(x)
    return novos, [[ident[x] for x in sorted(g)] for g in grupos.values() if len(g) > 1]


def produtos_e_suplentes(espelho: dict[tuple, dict], parametros: dict) -> tuple[list[dict], list[list[tuple]]]:
    """Todos os produtos do espelho (identidade (CODIGO,)) mais os suplentes com cadastro próprio, e os grupos
    de similares. É o que a tarefa das listas (códigos de barras, similares) recalcula a partir do espelho."""
    return suplentes_e_similares(list(espelho.values()), parametros)


def _inteiro(v, coluna: str, rot: str):
    """Decimal em coluna inteira (PRD_ESTOQUE_MINIMO); com casas decimais, arredondado (meio para cima)."""
    return None if v is None else int(Decimal(v).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _so_na_inclusao(ctx) -> dict[int, dict]:
    """PCO_M_CUS e ULT_MOVIM de cada CODIGO, lidos do ESTOQUE.DBF só quando há produto novo (fora de
    `campos_lidos`, mudam com o movimento de estoque). Código repetido: vale o último registro, como no motor."""
    c = ctx.cache
    if 'so_na_inclusao' not in c:
        c['so_na_inclusao'] = {r['CODIGO']: r for r in ctx.origem.ler('ESTOQUE', campos=_SO_NA_INCLUSAO)}
    return c['so_na_inclusao']


def _observacao(ctx, obs: str):
    """PRD_OBSERVACAO é BLOB: binário (sub_type 0) recebe bytes cp1252, como o migrador; texto recebe str."""
    if 'obs_binaria' not in ctx.cache:
        ctx.cache['obs_binaria'] = ctx.sessao.colunas('TB_PRODUTO').get('PRD_OBSERVACAO') == 'BLOB'
    if not obs:
        return None
    return obs.encode('cp1252', errors='replace') if ctx.cache['obs_binaria'] else obs


def _marcas_por_descricao(ctx) -> dict[str, int]:
    """Descrição -> ID_MARCA de MARCAS.DBF (descrição repetida: o menor ID), como `marca_desc` do migrador."""
    if 'marca_desc' not in ctx.cache:
        marca_desc: dict[str, int] = {}
        for (id_marca,), m in sorted(ctx.espelho('marcas').items()):
            marca_desc.setdefault(m['DESCRICAO'], id_marca)
        ctx.cache['marca_desc'] = marca_desc
    return ctx.cache['marca_desc']


def _marca(ctx, p: dict, rot: str, codigo_autosys: int | None, blocos: list) -> int | None:
    """PRD_MARCA como em `Carga.produtos`: o texto MARCA achado em MARCAS.DBF pela descrição (texto que não
    existe lá cria a marca, com `ctx.garantir`); senão `marca_por_produto` dos parâmetros; senão COD_MARCA.
    Código sem cadastro de marca vai para a observação."""
    par = ctx.parametros
    marca_texto = None  # PMAR_ID
    if p['MARCA']:
        id_marca = _marcas_por_descricao(ctx).get(p['MARCA'])
        if id_marca is not None:
            marca_texto = ctx.id_conhecido('marcas', (id_marca,))
        else:
            antes = ctx.inseridos
            marca_texto = ctx.garantir('marcas', ('T', p['MARCA']), 'TB_PROD_MARCA', ['PMAR_EMPRESA', 'PMAR_ID'],
                                       {'PMAR_EMPRESA': par['empresa'], 'PMAR_DESCRICAO': p['MARCA']})
            if ctx.inseridos > antes:
                ctx.aviso(f"{rot}: marca '{p['MARCA']}' não existia em MARCAS.DBF; criada com id {marca_texto}")
    por_produto = par['marca_por_produto'].get(str(codigo_autosys)) if codigo_autosys is not None else None
    codigo = por_produto or (None if marca_texto else p['COD_MARCA'])
    if not codigo:
        return marca_texto
    marca = ctx.id_conhecido('marcas', (codigo,))
    if marca is None:  # ESTOQUE.DBF mais novo que MARCAS.DBF: o código fica só como texto na observação
        blocos.append(('Marca no Autosys (código sem cadastro em MARCAS.DBF)', str(codigo)))
        ctx.aviso(f'{rot}: marca {codigo} não existe em MARCAS.DBF; foi para a observação')
    return marca


def _linha_produto(ctx, p: dict, dono, codigo: str, internos: dict, novo: bool, rot: str) -> dict:
    """Linhas de TB_PRODUTO, TB_PRODUTO_TRIBUTO e (produto novo) TB_PRODUTO_ESTOQUE, como `Carga.produtos`."""
    par = ctx.parametros
    empresa = par['empresa']
    aplic = ' '.join(x for x in (p['APLICACAO'], p['APLICACAO2']) if x)
    blocos = [(r, p[k]) for r, k in (('Aplicação', 'APLICACAO'), ('Aplicação 2', 'APLICACAO2'), ('Obs', 'OBS'),
                                     ('Complemento', 'COMPLEMENT')) if p[k]]
    if p.get('SUPLENTE_DE'):
        blocos.append(('Suplente do produto (Autosys)', str(p['SUPLENTE_DE'])))
    if p['COD_ANP'] and not p['COD_ANP'].isdigit():
        blocos.append(('Código ANP (Autosys)', p['COD_ANP']))
        ctx.aviso(f"{rot}: código ANP '{p['COD_ANP']}' não é numérico; guardado na observação")
    marca = _marca(ctx, p, rot, None if 'SUPLENTE_DE' in p else p['CODIGO'], blocos)
    fornecedor = ctx.id_conhecido('fornecedores', (p['ULT_FCOMP'],)) if p['ULT_FCOMP'] else None
    if p['ULT_FCOMP'] and fornecedor is None:
        blocos.append(('Último fornecedor no Autosys (código sem cadastro em FORNECED.DBF)', str(p['ULT_FCOMP'])))
        ctx.aviso(f"{rot}: fornecedor {p['ULT_FCOMP']} não existe em FORNECED.DBF; foi para a observação")
    _, fora = codigos_barras(p, dono, internos, par)  # o que fica fora vai para a referência
    atual = _produtos_destino(ctx).get(dono, (None, None))[1] if isinstance(dono, int) else None
    obs = '\n'.join(f'{r}: {v}' for r, v in blocos)
    comissao = num(p['COMISSAO'])
    un = p['UNIDADE'].upper() or None
    produto = dict(
        PRD_EMPRESA=empresa, PRD_CODIGO=codigo, PRD_STATUS='I' if p['INATIVO'] else 'A', PRD_DESCRICAO=p['PRODUTO'],
        PRD_GRUPO=ctx.id_conhecido('grupos', (p['GRUPO'],)), PRD_MARCA=marca, PRD_UN_COMPRA=un, PRD_UN_VENDA=un,
        PRD_PRECO_CUSTO=num(p['PCO_CUSTO']), PRD_LUCRO=num(p['LUCRO']), PRD_PRECO_VENDA=num(p['PCO_VENDA']),
        PRD_PRECO_COMPRA=num(p['PCO_COMPRA']), PRD_CUSTO_AQUISICAO=num(p['REAL_CUSTO']),
        PRD_PRECO_MINIMO_PERC=num(p['MARGEM_MIN']), PRD_NCM=cod(p['COD_NCM'], 8) if p['COD_NCM'] else None,
        PRD_PESO_LIQUIDO=num(p['PESO']), PRD_PESO_BRUTO=num(p['PESO']),
        PRD_CONTROLA_ESTOQUE='S', PRD_TIPO_PRODUTO=tipo_produto(p),
        PRD_ESTOQUE_MINIMO=_inteiro(num(p['MINIMO']), 'PRD_ESTOQUE_MINIMO', rot),
        PRD_COMISSAO_PERC=comissao, PRD_CALCULA_COMISSAO='S' if comissao else 'N',
        PRD_APLICA_DESCONTO='S', PRD_EXPORTAR='S', PRD_SISTEMA='S', PRD_MOEDA=1,
        PRD_ALTERAR_PRECO='S', PRD_APLICAR_TX_SERVICO='S',  # como o UpSystem cadastra um produto novo
        PRD_DT_CADASTRO=_hoje(), PRD_OBSERVACAO=_observacao(ctx, obs),
        PRD_REFERENCIA=_referencia_mantendo_movidos(referencia(p, fora, par), atual, dono, internos, par),
        PRD_OBS_RESUMIDA=aplic[:200] or None,
        PRD_INFADPROD=' '.join(x for x in (p['OBS_NFE1'], p['OBS_NFE2']) if x)[:500] or None,
        PRD_FRACIONADO=p['FRACIONAR'] or None, PRD_FORNECEDOR=fornecedor)
    tributo = dict(
        PRDT_EMPRESA=empresa,
        PRDT_TIPO_PRODUTO=cod(p['TIPOITEM'], 2) if p['TIPOITEM'] is not None else '00',
        PRDT_ICMS_ORIGEM=None if p['ORIGEM'] is None else str(p['ORIGEM']),
        PRDT_ICMS_CST=cod(p['CST'], 2), PRDT_ICMS_CSOSN=csosn(p),
        PRDT_ICMS_MOD_BC=3, PRDT_ICMS_ST_MOD_BC=4, PRDT_IPI_ENQ='999',  # padrões do UpSystem em produto novo
        PRDT_ICMS_ALIQ=num(p['ICMS']), PRDT_ICMS_RED_BC=num(p['ICMSPERCBC']), PRDT_FCP_ALIQ=num(p['FCP_ALIQ']),
        PRDT_IPI_ALIQ=num(p['IPI']), PRDT_IPI_CST=cod(p['CST_IPI'], 2), PRDT_IPI_CST_ENT=cod(p['CSTIPIENT'], 2),
        PRDT_PIS_CST_SAI=cod(p['CST_PIS'], 2), PRDT_PIS_ALIQ_SAI=num(p['ALIQPIS']),
        PRDT_CONFINS_CST_SAI=cod(p['CSTCOFINS'], 2), PRDT_CONFINS_ALIQ_SAI=num(p['ALIQCOFINS']),
        PRDT_PIS_CST_ENT=cod(p['CSTPISENT'], 2), PRDT_PIS_ALIQ_ENT=num(p['ALIQPISENT']),
        PRDT_CONFINS_CST_ENT=cod(p['CSTCOFINSE'], 2), PRDT_CONFINS_ALIQ_ENT=num(p['ALICOFINSE']),
        PRDT_PIS_NAT=p['NAT_REC'] or None, PRDT_CONFINS_NAT=p['NAT_REC'] or None,
        PRDT_CEST=cod(p['CEST'], 7) if p['CEST'] else None, PRDT_COD_BENEF=p['BEN_FISCAL'] or None)
    linhas = {'TB_PRODUTO': produto, 'TB_PRODUTO_TRIBUTO': tributo}
    if novo:  # o que muda com o movimento de estoque só vale na inclusão; saldo 0, sem movimento
        estoque = _so_na_inclusao(ctx).get(p['SUPLENTE_DE'] if 'SUPLENTE_DE' in p else p['CODIGO'], {})
        produto['PRD_DT_ULTIMO_LANCAMENTO'] = estoque.get('ULT_MOVIM')
        linhas['TB_PRODUTO_ESTOQUE'] = dict(PRDE_EMPRESA=empresa, PRDE_LOCAL=par['local'], PRDE_VARIACAO=0,
                                            PRDE_ESTOQUE=0, PRDE_ESTOQUE_NF=0,
                                            PRDE_CUSTO_MEDIO=num(estoque.get('PCO_M_CUS')))
    return linhas


def _produtos_destino(ctx) -> dict[int, tuple[str, str | None]]:
    """PRD_ID -> (PRD_CODIGO, PRD_REFERENCIA) dos produtos da empresa no UpSystem, lido uma vez por ciclo."""
    if 'produtos_destino' not in ctx.cache:
        linhas = ctx.sessao.ler('TB_PRODUTO', ['PRD_EMPRESA', 'PRD_ID'], ['PRD_CODIGO', 'PRD_REFERENCIA'],
                                {'PRD_EMPRESA': ctx.parametros['empresa']})
        ctx.cache['produtos_destino'] = {int(k[-1]): ((l['PRD_CODIGO'] or '').rstrip(), l['PRD_REFERENCIA'])
                                         for k, l in linhas.items()}
    return ctx.cache['produtos_destino']


def _codigos_destino(ctx) -> dict[int, str]:
    """PRD_ID -> PRD_CODIGO dos produtos da empresa no UpSystem."""
    return {pid: c for pid, (c, _) in _produtos_destino(ctx).items()}


_TAMANHO_REFERENCIA = 100  # PRD_REFERENCIA VARCHAR(100)
_VARIOS = ('varios',)  # código interno de mais de um produto: nunca é o próprio produto


def internos_por_codigo(ctx, autosys: dict, suplentes: dict) -> dict:
    """Código interno normalizado (`chave_codigo`) -> produto que o tem, na empresa. É a única regra de "código
    interno de outro produto": a referência do produto, os códigos de barras e `depois_das_listas` usam esta.

    Produto = PRD_ID, ou a identidade quando ainda não há ID. `autosys` e `suplentes`: {produto: código} calculados
    pelo preset (substituem o código que esses produtos têm hoje no UpSystem); os demais produtos da empresa no
    UpSystem (cadastrados à mão) entram com o PRD_CODIGO. Código de mais de um produto -> `_VARIOS`; o código de um
    produto do Autosys é sempre dele (prevalece, como em `_codigos_suplentes`)."""
    par = ctx.parametros
    calculados = set(autosys) | set(suplentes)
    internos: dict = {}

    def incluir(codigo: str, dono) -> None:
        if codigo:
            k = chave_codigo(codigo, par)
            internos[k] = _VARIOS if internos.get(k, dono) != dono else dono

    for pid, codigo in _codigos_destino(ctx).items():
        if pid not in calculados:
            incluir(codigo, pid)
    for dono, codigo in suplentes.items():
        incluir(codigo, dono)
    for dono, codigo in autosys.items():
        internos[chave_codigo(codigo, par)] = dono
    return internos


def _partes(ref: str | None, sep: str) -> list[str]:
    return [x.strip() for x in ref.split(sep)] if ref and ref.strip() else []


def _referencia_mantendo_movidos(base: str | None, atual: str | None, dono, internos: dict, par: dict) -> str | None:
    """PRD_REFERENCIA desejada: a do Autosys (`referencia`) mais, na ordem em que estão e sem repetir, as partes da
    referência atual no UpSystem que são o código interno de outro produto — as que `depois_das_listas` move para
    lá. O resto digitado à mão segue `origem_prevalece`. Só entra o que cabe em PRD_REFERENCIA, como no gancho."""
    sep = par['separador_referencia']
    ref = base or ''
    partes = _partes(ref, sep)
    for x in _partes(atual, sep):
        outro = internos.get(chave_codigo(x, par))
        if x and x not in partes and outro is not None and outro != dono:
            nova = ref + sep + x if ref.strip() else x
            if len(nova) <= _TAMANHO_REFERENCIA:
                ref = nova
                partes.append(x)
    return ref or None


def _reservado(codigo: str, ids_suplentes: set[int]) -> int | None:
    """ID n do código 'S<n>' quando n é o ID de um suplente: esse código é reservado a ele (é o que o suplente
    recebe se for recodificado). 'S<n>' com n de produto do Autosys (que nunca é recodificado) é código livre,
    como os suplentes 'S9019' e 'S8018' do Autosys."""
    m = re.fullmatch(r'S(\d+)', codigo)
    return int(m.group(1)) if m and int(m.group(1)) in ids_suplentes else None


def _codigos_suplentes(ctx, novos: list[dict], autosys_cod: set[str], ids: dict) -> tuple[dict, set]:
    """PRD_CODIGO de cada suplente e os que precisam ser regravados (recodificados).

    O produto do Autosys tem sempre PRD_CODIGO = CODIGO e prevalece. O suplente fica com o próprio código
    (ou o ID, quando o código já é o de um produto do Autosys, como no migrador). Se esse código, ou o que ele
    tem hoje no UpSystem, é o de um produto do Autosys ou de outro produto do UpSystem, o suplente passa a
    'S' + ID (e continua assim nos ciclos seguintes). O código 'S<n>' é reservado ao produto de ID n: um
    suplente de outro ID com esse código (próprio ou atual) também é recodificado."""
    destino = _codigos_destino(ctx)
    em_uso: dict[str, int | tuple] = {c: i for i, c in destino.items() if c}  # código -> PRD_ID
    em_uso.update({c: ('A', c) for c in autosys_cod})
    codigos: dict[tuple, str] = {}
    recodificados: set[tuple] = set()
    ids_suplentes = {ids.get(n['IDENT']) or ctx.id_conhecido('produtos', n['IDENT']) for n in novos}
    for n in novos:
        ident = n['IDENT']
        pid = ids.get(ident) or ctx.id_conhecido('produtos', ident)
        base = n.get('CODIGO_UPSYSTEM') or str(pid)
        atual = destino.get(pid)
        s_id = f'S{pid}'
        conflito = next((c for c in (base, atual) if c and c != s_id
                         and (_reservado(c, ids_suplentes) is not None or em_uso.get(c, pid) != pid)), None)
        codigo = s_id if conflito is not None or atual == s_id else base
        if conflito is not None and atual != s_id:
            dono = em_uso.get(conflito)
            if _reservado(conflito, ids_suplentes) is not None:
                motivo = f'reservado ao produto {_reservado(conflito, ids_suplentes)}'
            elif isinstance(dono, tuple):
                motivo = f'passou a ser do produto {conflito} do Autosys'
            else:
                motivo = f'já é do produto {dono} no UpSystem'
            ctx.aviso(f'suplente {ident[1]} (produto {pid}) recodificado para {s_id}: o código {conflito} {motivo}')
            if atual is not None:
                recodificados.add(ident)
        codigos[ident] = codigo
        em_uso[codigo] = pid
    return codigos, recodificados


def _com_codigo_mudado(ctx, espelho: dict, alterados: set[tuple], novos: list[dict], codigos: dict,
                       recodificados: set[tuple]) -> set[tuple]:
    """Produtos do Autosys não alterados que têm, nos códigos de barras, um código interno que mudou de dono
    neste ciclo (produto novo, suplente novo ou recodificado): a referência deles depende disso
    (`codigos_barras`), então são recalculados para não ficarem para trás."""
    par = ctx.parametros
    destino = _codigos_destino(ctx)
    mudados = {str(c) for (c,) in alterados if (c,) in espelho and ctx.id_conhecido('produtos', (c,)) is None}
    for n in novos:
        ident = n['IDENT']
        if ident in recodificados:
            mudados |= {codigos[ident], destino.get(ctx.id_conhecido('produtos', ident)) or ''}
        elif ctx.id_conhecido('produtos', ident) is None:
            mudados.add(codigos[ident])
    mudados = {chave_codigo(c, par) for c in mudados if c}
    if not mudados:
        return set()
    return {k for k, p in espelho.items() if k not in alterados
            and any(p[c] and chave_codigo(p[c], par) in mudados for c in par['campos_codigo_barras'])}


def _suplentes_sem_origem(ctx, espelho: dict, novos: list[dict], alterados: set[tuple]) -> None:
    """Suplente que deixou de ser suplente porque um produto do Autosys passou a ser esse código: o produto
    criado para ele fica no UpSystem (nada é excluído), sem origem, com aviso."""
    atuais = {n['IDENT'] for n in novos}
    campos = ('CODBARRA', 'REFERENCIA', 'NUM_FABRIC')
    for ident, pid in ctx.ids_do_estado('produtos').items():
        if ident[0] != 'S' or ident in atuais:
            continue
        donos = sorted(k[0] for k in alterados if k in espelho and any(espelho[k][c] == ident[1] for c in campos))
        if donos:
            ctx.aviso(f'suplente {ident[1]} (produto {pid}) agora tem cadastro próprio no Autosys '
                      f'({", ".join(map(str, donos))}); o produto {pid} ficou sem origem')


def _produtos(ctx, alterados: set[tuple]) -> dict[tuple, dict]:
    """`Carga.produtos` (até TB_PRODUTO_ESTOQUE, sem movimento de estoque) dos produtos alterados, em ordem de
    CODIGO, e depois os suplentes com cadastro próprio, na ordem do migrador.

    Os suplentes são recalculados sobre todos os produtos do espelho (o de antes do ciclo mais o lido agora):
    entra o suplente cujo produto que o cita mudou, o que ainda não tem cadastro no UpSystem e o que precisa
    ser recodificado. Os IDs são dados aqui, na mesma ordem que o motor usaria (sugeridos livres primeiro,
    depois maior+1), porque o código do suplente pode depender do ID."""
    par = ctx.parametros
    espelho = ctx.espelho('produtos')
    novos, _ = produtos_e_suplentes(espelho, par)
    autosys = sorted(k for k in espelho if k in alterados)
    entram = {n['IDENT'] for n in novos
              if (n['SUPLENTE_DE'],) in alterados or ctx.id_conhecido('produtos', n['IDENT']) is None}
    ids = ctx.ids_em_ordem('produtos', autosys + [n['IDENT'] for n in novos if n['IDENT'] in entram],
                           'TB_PRODUTO', 'PRD_ID')
    autosys_cod = {str(c) for (c,) in espelho}
    codigos, recodificados = _codigos_suplentes(ctx, novos, autosys_cod, ids)
    _suplentes_sem_origem(ctx, espelho, novos, alterados)
    autosys = sorted(set(autosys) | _com_codigo_mudado(ctx, espelho, alterados, novos, codigos, recodificados))

    def produto(ident):  # PRD_ID (dado neste ciclo ou do estado); sem ID, a própria identidade
        return ids.get(ident) or ctx.id_conhecido('produtos', ident) or ident

    internos = internos_por_codigo(ctx, {produto((c,)): str(c) for (c,) in espelho},
                                   {produto(n['IDENT']): codigos[n['IDENT']] for n in novos})

    saida: dict[tuple, dict] = {}
    for k in autosys:
        _montar(ctx, saida, k, lambda k=k: _linha_produto(
            ctx, espelho[k], produto(k), str(k[0]), internos,
            ctx.id_conhecido('produtos', k) is None, f'produto {k[0]}'))
    for n in novos:
        if n['IDENT'] in entram or n['IDENT'] in recodificados:
            _montar(ctx, saida, n['IDENT'], lambda n=n: _linha_produto(
                ctx, n, produto(n['IDENT']), codigos[n['IDENT']], internos,
                ctx.id_conhecido('produtos', n['IDENT']) is None,
                f"suplente {n['IDENT'][1]} do produto {n['SUPLENTE_DE']}"))
    return saida


# ---------------------------------------------------------------- listas do produto
# Campos que decidem os suplentes e os grupos de similares (`suplentes_e_similares`)
_CAMPOS_SUPLENTE = ['CODIGO', 'CODBARRA', 'REFERENCIA', 'NUM_FABRIC', *_SUPLENTES]
# Campos de ESTOQUE.DBF (ou PROD_XML.DBF) que cada lista lê e guarda no próprio espelho: a mudança de um deles
# torna o dono alterado. Códigos de barras: todos os campos que `campos_codigo_barras` pode citar.
_CAMPOS_LISTA = {
    'codigos_barras': ['CODIGO', 'CODBARRA', 'REFERENCIA', 'NUM_FABRIC', 'NORIGINAL', *_SUPLENTES, 'DT_UPGRADE'],
    'localizacao': [*_CAMPOS_SUPLENTE, 'LOCALIZA', 'DT_UPGRADE'],
    'similares': [*_CAMPOS_SUPLENTE, 'DT_UPGRADE'],
    'codigos_fornecedor': ['CODIGO', 'FORNECEDOR', 'PROD_SIST', 'PROD_FORN', 'DT_UPGRADE'],
}


def _internos_listas(ctx) -> dict:
    """`internos_por_codigo` nas listas e no gancho: os produtos do Autosys do espelho de `produtos` (que já rodou)
    e, para os demais (suplentes, cadastrados à mão), o PRD_CODIGO que têm no UpSystem."""
    if 'internos' not in ctx.cache:
        autosys = {(ctx.id_conhecido('produtos', (c,)) or (c,)): str(c) for (c,) in ctx.espelho('produtos')}
        ctx.cache['internos'] = internos_por_codigo(ctx, autosys, {})
    return ctx.cache['internos']


def _barras_atuais(ctx, donos: list[int]) -> dict[int, dict]:
    """Códigos de barras atuais de cada produto: {PRD_ID: {código canônico: sequência}}. Poucos produtos: uma
    leitura por produto; muitos: a tabela uma vez só."""
    chave = ['PRDC_PRODUTO', 'PRDC_COD_BARRAS']
    if len(donos) > contexto.LIMITE_EM_BLOCO:
        linhas = ctx.sessao.ler('TB_PROD_CODIGO_BARRAS', chave, ['PRDC_SEQUENCIA']).items()
    else:
        linhas = [item for d in donos for item in
                  ctx.sessao.ler('TB_PROD_CODIGO_BARRAS', chave, ['PRDC_SEQUENCIA'], {'PRDC_PRODUTO': d}).items()]
    atuais: dict[int, dict] = {}
    for (pid, codigo), linha in linhas:
        atuais.setdefault(canonico(pid), {})[canonico(codigo)] = linha['PRDC_SEQUENCIA'] or 0
    return atuais


def _codigos_barras(ctx, alterados: set[tuple]) -> dict[tuple, dict]:
    """`codigos_barras` de cada produto do Autosys alterado (o suplente não tem códigos de barras): um item por
    valor, PRINCIPAL 'S' no primeiro campo de `campos_codigo_barras`; o valor igual ao código interno de outro
    produto do UpSystem fica fora (está na referência). Item novo: a maior sequência do produto + 1 (num banco
    limpo, 1..n como no migrador)."""
    par = ctx.parametros
    espelho = ctx.espelho('codigos_barras')
    internos = _internos_listas(ctx)
    donos = [k for k in sorted(alterados) if k in espelho]
    ids = {k: ctx.id_conhecido('produtos', k) for k in donos}
    atuais = _barras_atuais(ctx, [i for i in ids.values() if i is not None])
    primeiro = par['campos_codigo_barras'][0]
    saida: dict[tuple, dict] = {}
    for k in donos:
        pid = ids[k]
        barras, _ = codigos_barras(espelho[k], pid, internos, par)
        existentes = atuais.get(canonico(pid), {})
        seq = max(existentes.values(), default=0)
        itens = {}
        for campo, v in barras:
            if canonico(v) in existentes:
                seq_item = existentes[canonico(v)]
            else:
                seq += 1
                seq_item = seq
            itens[(v,)] = {'PRDC_SEQUENCIA': seq_item, 'PRDC_PRINCIPAL': 'S' if campo == primeiro else 'N'}
        saida[k] = itens
    return saida


def _novos_suplentes(espelho: dict, parametros: dict) -> tuple[list[dict], list[list[tuple]]]:
    return suplentes_e_similares(list(espelho.values()), parametros) if espelho else ([], [])


def _localizacao(ctx, alterados: set[tuple]) -> dict[tuple, dict]:
    """TB_PRODUTO_ENDERECO de cada produto alterado e de cada suplente (réplica do produto que o cita, com a
    mesma LOCALIZA) cujo produto mudou ou que é novo. Ordem do migrador: produtos, depois suplentes."""
    par = ctx.parametros
    agora = ctx.espelho('localizacao')
    novos, _ = _novos_suplentes(agora, par)
    antes = {n['IDENT']: n['SUPLENTE_DE'] for n in _novos_suplentes(ctx.espelho_anterior('localizacao'), par)[0]}
    linha = {'PEND_VARIACAO': 0, 'PEND_PRINCIPAL': 'S', 'PEND_EMPRESA': par['empresa']}
    saida: dict[tuple, dict] = {}

    def incluir(ident: tuple, p: dict, origem: tuple) -> None:
        ctx.origem_de(ident, origem)
        if not p['LOCALIZA']:
            saida[ident] = {}
            return
        end = ctx.id_conhecido('enderecos', (p['LOCALIZA'],))
        if end is None:  # o endereço ainda vem: o registro fica para o próximo ciclo
            ctx.aviso(f"produto {ident[-1]}: endereço '{p['LOCALIZA']}' sem cadastro no UpSystem; localização "
                      'não sincronizada; fica para o próximo ciclo')
            ctx.adiar(origem)
            return
        saida[ident] = {(end,): dict(linha)}

    for k, p in agora.items():
        if k in alterados:
            incluir(k, p, k)
    for n in novos:
        if (n['SUPLENTE_DE'],) in alterados or antes.get(n['IDENT']) != n['SUPLENTE_DE']:
            incluir(n['IDENT'], n, (n['SUPLENTE_DE'],))
    # o item novo só é o principal se o produto não tiver outro principal que fica (PEND_PRINCIPAL é só na inclusão)
    ids = {k: ctx.id_conhecido('produtos', k) for k, itens in saida.items() if itens}
    com_principal = _com_principal_do_usuario(ctx, [i for i in ids.values() if i is not None])
    for k, pid in ids.items():
        if pid is not None and canonico(pid) in com_principal:
            for item in saida[k].values():
                item['PEND_PRINCIPAL'] = 'N'
    return saida


def _com_principal_do_usuario(ctx, donos: list[int]) -> set:
    """Produtos (PRD_ID canônico) que têm localização principal que não é própria do motor: essa fica, então o
    item que o motor inclui não é principal. A própria que deixou de ser desejada sai neste ciclo e não conta (o
    produto que muda de lugar continua com um principal)."""
    if not donos:
        return set()
    colunas = ['PEND_PRODUTO', 'PEND_ENDERECO']
    if len(donos) > contexto.LIMITE_EM_BLOCO:
        linhas = ctx.sessao.ler('TB_PRODUTO_ENDERECO', ['PEND_ID'], colunas, {'PEND_PRINCIPAL': 'S'}).values()
    else:
        linhas = [l for d in donos for l in ctx.sessao.ler('TB_PRODUTO_ENDERECO', ['PEND_ID'], colunas,
                                                             {'PEND_PRODUTO': d, 'PEND_PRINCIPAL': 'S'}).values()]
    proprios = {(canonico(p), canonico(e)) for p, e in ctx.proprios('localizacao')}
    alvo = {canonico(d) for d in donos}
    return {canonico(l['PEND_PRODUTO']) for l in linhas
            if canonico(l['PEND_PRODUTO']) in alvo
            and (canonico(l['PEND_PRODUTO']), canonico(l['PEND_ENDERECO'])) not in proprios}


def _similares(ctx, alterados: set[tuple]) -> dict[tuple, dict]:
    """Grupos de `suplentes_e_similares` sobre o espelho inteiro, gravados em estrela: o primeiro do grupo tem uma
    linha para cada um dos outros, e os outros não têm linha (nunca nos dois sentidos, senão a consulta recursiva
    da tela de similares do UpSystem estoura). Donos afetados: todo produto de um grupo (de antes ou de agora) que
    tem um produto alterado, e os alterados — o antigo primeiro sem grupo fica sem linhas."""
    par = ctx.parametros
    novos, grupos = _novos_suplentes(ctx.espelho('similares'), par)
    origem = {n['IDENT']: (n['SUPLENTE_DE'],) for n in novos}  # o suplente vem do registro que o cita
    for ident, chave in origem.items():
        ctx.origem_de(ident, chave)
    _, grupos_antes = _novos_suplentes(ctx.espelho_anterior('similares'), par)
    afetados = set(alterados)
    for g in grupos_antes + grupos:
        if not alterados.isdisjoint(g):
            afetados.update(g)
    saida: dict[tuple, dict] = {}
    for raiz, *outros in grupos:
        if raiz not in afetados:
            continue
        itens = {}
        for o in outros:
            oid = ctx.id_conhecido('produtos', o)
            if oid is None:  # o similar ainda vem: os dois registros ficam para o próximo ciclo
                ctx.aviso(f'similar {_rotulo(o)} do produto {_rotulo(raiz)} sem cadastro no UpSystem; não ligado; '
                          'fica para o próximo ciclo')
                ctx.adiar(origem.get(raiz, raiz), origem.get(o, o))
                continue
            itens[(oid,)] = {}
        saida[raiz] = itens
    for k in sorted(afetados, key=lambda k: (k[0] == 'S', k)):
        saida.setdefault(k, {})
    return saida


def _rotulo(ident: tuple) -> str:
    return f'{ident[1]} (suplente)' if ident[0] == 'S' else str(ident[0])


def _codigos_na_origem(ctx, tabela: str) -> set | None:
    """Códigos que existem na tabela da origem (lida uma vez por ciclo, só quando um PROD_XML precisa): um registro
    cujo fornecedor ou produto ainda não chegou ao UpSystem fica para o próximo ciclo, em vez de ser descartado.
    Tabela ilegível: None, com um aviso (quem pergunta adia o registro: sem ela não dá para dizer que falta)."""
    if tabela not in ctx.cache.setdefault('codigos_origem', {}):
        try:
            codigos = {r['CODIGO'] for r in ctx.origem.ler(tabela, campos=['CODIGO'])}
        except (OSError, KeyError, ValueError) as exc:
            codigos = None
            if isinstance(exc, FileNotFoundError):
                motivo = 'arquivo não encontrado'
            elif isinstance(exc, OSError) and exc.strerror:
                motivo = exc.strerror
            else:
                motivo = str(exc) or type(exc).__name__
            ctx.aviso(f'{tabela}.DBF não pôde ser lido ({motivo}); os registros de PROD_XML '
                      'que dependem dele ficam para o próximo ciclo')
        ctx.cache['codigos_origem'][tabela] = codigos
    return ctx.cache['codigos_origem'][tabela]


def _ainda_vem(ctx, tabela: str, codigo) -> bool:
    """O código está na tabela da origem (ainda vai chegar ao UpSystem), ou a tabela não pôde ser lida."""
    codigos = _codigos_na_origem(ctx, tabela)
    return codigos is None or codigo in codigos



def _codigos_fornecedor(ctx, alterados: set[tuple]) -> dict[tuple, dict]:
    """`Carga.produtos`, PROD_XML -> TB_PROD_XML_IMPORTADO. Donos afetados: o PROD_SIST de cada registro alterado,
    o de agora e o de antes do ciclo (o registro pode ter mudado de produto); cada um recebe todos os códigos do
    produto no espelho inteiro. Repetidos (FORNECEDOR, PROD_FORN, PROD_SIST) entram uma vez; registro em branco ou
    sem produto/fornecedor/código fica de fora com aviso, como no migrador."""
    agora, antes = ctx.espelho('codigos_fornecedor'), ctx.espelho_anterior('codigos_fornecedor')
    donos = {esp[k]['PROD_SIST'] for k in alterados for esp in (agora, antes) if k in esp}
    produtos = ctx.espelho('produtos')
    empresa = ctx.parametros['empresa']
    saida: dict[tuple, dict] = {}
    feitos = set()
    for k, x in agora.items():
        if k not in alterados and x['PROD_SIST'] not in donos:
            continue
        ctx.origem_de((x['PROD_SIST'],), k)  # dono sem ID no UpSystem: os registros dele ficam para depois
        chave = (x['FORNECEDOR'], x['PROD_FORN'], x['PROD_SIST'])
        if chave in feitos:
            continue
        feitos.add(chave)
        if not any(chave):
            ctx.aviso('PROD_XML: registro em branco ignorado')
            continue
        p = produtos.get((x['PROD_SIST'],))
        emitente = ctx.id_conhecido('fornecedores', (x['FORNECEDOR'],)) if x['FORNECEDOR'] else None
        if emitente is None and x['FORNECEDOR'] and _ainda_vem(ctx, 'FORNECED', x['FORNECEDOR']):
            if k in alterados and _codigos_na_origem(ctx, 'FORNECED') is not None:
                ctx.aviso(f'PROD_XML {x["CODIGO"]}: fornecedor {x["FORNECEDOR"]} ainda sem cadastro no UpSystem; '
                          'fica para o próximo ciclo')
            ctx.adiar(k)
            continue
        if p is None and x['PROD_SIST'] and _ainda_vem(ctx, 'ESTOQUE', x['PROD_SIST']):
            if k in alterados and _codigos_na_origem(ctx, 'ESTOQUE') is not None:
                ctx.aviso(f'PROD_XML {x["CODIGO"]}: produto {x["PROD_SIST"]} ainda sem cadastro no UpSystem; '
                          'fica para o próximo ciclo')
            ctx.adiar(k)
            continue
        if p is None or emitente is None or not x['PROD_FORN']:
            if k in alterados:
                ctx.aviso(f'PROD_XML {x["CODIGO"]}: fornecedor {x["FORNECEDOR"]} / produto {x["PROD_SIST"]} '
                          f'/ código "{x["PROD_FORN"]}" sem correspondente; não migrado')
            continue
        un = p['UNIDADE'].upper()
        saida.setdefault((x['PROD_SIST'],), {})[(emitente, x['PROD_FORN'], un)] = {'PXI_EMPRESA': empresa,
                                                                                   'PXI_UN': un}
    for d in donos:  # dono que não está no espelho nem tem ID: não há lista a acertar (o registro já avisou)
        if d is not None and ((d,) in produtos or ctx.id_conhecido('produtos', (d,)) is not None):
            saida.setdefault((d,), {})
    return saida


_LISTAS = {'codigos_barras': _codigos_barras, 'localizacao': _localizacao, 'similares': _similares,
           'codigos_fornecedor': _codigos_fornecedor}


def depois_das_listas(ent, ctx, sessao) -> list[str]:
    """Ao fim de `codigos_barras`, em todos os códigos de barras dos produtos da empresa (como o EXECUTE BLOCK de
    `atualizacao_2026-12-03.sql`): o código de barras que é o código interno de outro produto (`internos_por_codigo`)
    vai para a referência do produto (com `separador_referencia`, sem repetir) e é excluído, mesmo que tenha sido
    incluído à mão; a busca do UpSystem acharia este produto no lugar do outro. A referência dos produtos o mantém
    (`_referencia_mantendo_movidos`). Se não couber na referência, o código fica e vai para o aviso."""
    if ent.nome != 'codigos_barras':
        return []
    par = ctx.parametros
    sep, empresa = par['separador_referencia'], par['empresa']
    internos = _internos_listas(ctx)
    # produtos da empresa por (empresa, PRD_ID) -> referência atual
    produtos = {(empresa, pid): ref for pid, (_, ref) in _produtos_destino(ctx).items()}
    proprios = {tuple(canonico(x) for x in item): item for item in ctx.proprios(ent.nome)}
    barras = sessao.ler('TB_PROD_CODIGO_BARRAS', ['PRDC_PRODUTO', 'PRDC_COD_BARRAS'], [])
    referencias: dict = {}  # (empresa, PRD_ID) -> referência nova
    movidos, sem_espaco = 0, []
    for (pid, v) in barras:
        chave = (empresa, canonico(pid))
        if vazio(v) or chave not in produtos:  # outra empresa
            continue
        outro = internos.get(chave_codigo(v, par))
        if outro is None or outro == canonico(pid):
            continue
        valor = str(v).strip()
        ref = referencias.get(chave, (produtos[chave] or '').rstrip())
        if valor not in _partes(ref, sep):
            nova = valor if not ref.strip() else ref + sep + valor
            if len(nova) > _TAMANHO_REFERENCIA:
                sem_espaco.append(f'{valor} (produto {pid})')
                continue
            referencias[chave] = nova
        sessao.excluir('TB_PROD_CODIGO_BARRAS', {'PRDC_PRODUTO': pid, 'PRDC_COD_BARRAS': v})
        ctx.historico('TB_PROD_CODIGO_BARRAS', (pid, valor), '<item>', valor, None)
        item = proprios.get((canonico(pid), canonico(v)))
        if item is not None:
            ctx.remover_proprio(ent.nome, item)
        ctx.excluidos += 1
        movidos += 1
    for (emp, pid), nova in referencias.items():
        sessao.atualizar('TB_PRODUTO', {'PRD_EMPRESA': emp, 'PRD_ID': pid}, {'PRD_REFERENCIA': nova})
        ctx.historico('TB_PRODUTO', (pid,), 'PRD_REFERENCIA', produtos[(emp, pid)], nova)
        ctx.atualizados += 1
        ctx.campos += 1
    avisos = []
    if movidos:
        qtd = '1 código de barras igual' if movidos == 1 else f'{movidos} códigos de barras iguais'
        avisos.append(f'{qtd} ao código interno de outro produto {"foi" if movidos == 1 else "foram"} para a '
                      'referência')
    if sem_espaco:
        avisos.append('Código de barras igual ao código interno de outro produto mantido (não cabe na referência): '
                      + ', '.join(sem_espaco))
    return avisos


# ---------------------------------------------------------------- adotar um banco já migrado
# Porta de `Banco.chaves` e do começo de `main` em `migrador/atualizacao/gerar_atualizacao.py`, com as chaves que as
# entidades deste preset usam. Só lê o destino e os DBFs.
_MARCA_SUPLENTE = re.compile(r'Suplente do produto \(Autosys\): (\d+)')
_MARCA_CLIENTE = re.compile(r'Código cliente Autosys: (\d+)')


def _texto(v) -> str:
    """Texto do banco (BLOB binário em cp1252 chega em bytes), sem espaços nas pontas."""
    return (decodificar(v) if isinstance(v, (bytes, bytearray)) else str(v or '')).strip()


def _identificar_produtos(sessao, estoque: dict, par: dict) -> dict[int, tuple[tuple, int | None]]:
    """PRD_ID -> (identidade, PRD_GRUPO). Marca de suplente na observação: ('S', 1ª parte da referência), o código
    que o migrador deu ao suplente (o PRD_CODIGO pode ter virado 'S<ID>'); senão PRD_CODIGO só com dígitos que existe
    no ESTOQUE: (CODIGO,), mesmo com PRD_ID ≠ código (produto que entrou por uma atualização). O resto foi
    cadastrado à mão e fica sem identidade."""
    linhas = sessao.ler('TB_PRODUTO', ['PRD_EMPRESA', 'PRD_ID'], ['PRD_CODIGO', 'PRD_REFERENCIA', 'PRD_OBSERVACAO',
                                                                  'PRD_GRUPO'], {'PRD_EMPRESA': par['empresa']})
    saida: dict[int, tuple[tuple, int | None]] = {}
    for k, l in sorted(linhas.items(), key=lambda item: item[0][-1]):
        pid, codigo = int(k[-1]), _texto(l['PRD_CODIGO'])
        if _MARCA_SUPLENTE.search(_texto(l['PRD_OBSERVACAO'])):
            partes = _partes(_texto(l['PRD_REFERENCIA']), par['separador_referencia'])
            if partes and partes[0]:
                saida[pid] = (('S', partes[0]), l['PRD_GRUPO'])
        elif codigo.isdigit() and int(codigo) in estoque:
            saida[pid] = ((int(codigo),), l['PRD_GRUPO'])
    return saida


def _identificar_pessoas(sessao, origem, par: dict) -> list[tuple[str, tuple, int]]:
    """Fornecedor: PES_FORNECEDOR='S' com PES_CODIGO_INTERNO numérico que existe no FORNECED. Cliente: a marca
    'Código cliente Autosys' na observação de TB_CLIENTE da empresa, com o ID = CLI_PESSOA. O cliente na mesma
    pessoa de um fornecedor foi unido a ele pelo migrador: vai também para `clientes_unidos` (só preenche o
    vazio, como no ciclo). A pessoa 1 (consumidor final) nunca é ligada."""
    forneced = {r['CODIGO'] for r in origem.ler('FORNECED', campos=['CODIGO'])}
    saida: list[tuple[str, tuple, int]] = []
    pessoas_fornecedor: set[int] = set()
    linhas = sessao.ler('TB_PESSOA', ['PES_ID'], ['PES_CODIGO_INTERNO'], {'PES_FORNECEDOR': 'S'})
    for (pid,), l in sorted(linhas.items()):
        codigo = _texto(l['PES_CODIGO_INTERNO'])
        if pid != 1 and codigo.isdigit() and int(codigo) in forneced:
            saida.append(('fornecedores', (int(codigo),), pid))
            pessoas_fornecedor.add(pid)
    linhas = sessao.ler('TB_CLIENTE', ['CLI_EMPRESA', 'CLI_PESSOA'], ['CLI_OBSERVACAO'],
                        {'CLI_EMPRESA': par['empresa']})
    for (_, pid), l in sorted(linhas.items(), key=lambda item: item[0][-1]):
        m = _MARCA_CLIENTE.search(_texto(l['CLI_OBSERVACAO']))
        if m and pid != 1:
            saida.append(('clientes', (int(m[1]),), pid))
            if pid in pessoas_fornecedor:
                saida.append(('clientes_unidos', (int(m[1]),), pid))
    return saida


def _identificar_marcas(sessao, origem, estoque: dict, par: dict) -> list[tuple[str, tuple, int]]:
    """Descrição de MARCAS.DBF: (ID_MARCA,); descrição repetida lá: a de ID_MARCA = PMAR_ID, senão a menor.
    Descrição que só o texto MARCA do ESTOQUE tem: ('T', texto), a chave de `ctx.garantir` (ex.: CIAMEDE)."""
    por_descricao: dict = {}
    for r in origem.ler('MARCAS', campos=['ID_MARCA', 'DESCRICAO']):
        por_descricao.setdefault(canonico(r['DESCRICAO']), set()).add(r['ID_MARCA'])
    textos = {canonico(p['MARCA']): p['MARCA'] for p in estoque.values() if not vazio(p['MARCA'])}
    linhas = sessao.ler('TB_PROD_MARCA', ['PMAR_EMPRESA', 'PMAR_ID'], ['PMAR_DESCRICAO'],
                        {'PMAR_EMPRESA': par['empresa']})
    saida = []
    for k, l in sorted(linhas.items(), key=lambda item: item[0][-1]):
        pmar_id, descricao = int(k[-1]), canonico(_texto(l['PMAR_DESCRICAO']))
        candidatos = por_descricao.get(descricao)
        if candidatos:
            saida.append(('marcas', (pmar_id if pmar_id in candidatos else min(candidatos),), pmar_id))
        elif descricao in textos:
            saida.append(('marcas', ('T', textos[descricao]), pmar_id))
    return saida


def _identificar_grupos(sessao, origem, estoque: dict, produtos: dict[int, tuple[tuple, int | None]], par: dict,
                        avisos: list[str]) -> list[tuple[str, tuple, int]]:
    """Descrição de GRUPOS.DBF: (CODIGO,). Código repetido em GRUPOS.DBF ('001'): o grupo que mais produtos
    migrados com esse ESTOQUE.GRUPO usam; os grupos com a descrição das linhas repetidas que nenhum código tomou
    ficam sem identidade (aviso). Descrição de mais de um código (VALVULA): decide o grupo que os produtos de cada
    código usam. `produtos`: PRD_ID -> (identidade, PRD_GRUPO)."""
    linhas = sessao.ler('TB_PROD_GRUPO', ['PGRU_EMPRESA', 'PGRU_ID'], ['PGRU_DESCRICAO'],
                        {'PGRU_EMPRESA': par['empresa']})
    grupos = {int(k[-1]): canonico(_texto(l['PGRU_DESCRICAO'])) for k, l in linhas.items()}
    registros = list(origem.ler('GRUPOS', campos=['CODIGO', 'DESCRICAO']))
    vezes = collections.Counter(r['CODIGO'] for r in registros)
    descricao = {r['CODIGO']: canonico(r['DESCRICAO']) for r in registros if vezes[r['CODIGO']] == 1}
    # votos: grupo do UpSystem de cada produto do Autosys identificado, pelo ESTOQUE.GRUPO
    votos: dict = collections.defaultdict(collections.Counter)
    for ident, grupo in produtos.values():
        if len(ident) == 1 and grupo is not None and int(grupo) in grupos:
            votos[estoque[ident[0]]['GRUPO']][int(grupo)] += 1

    def mais_usado(codigo, candidatos) -> int | None:
        contados = [(-votos[codigo][i], i) for i in candidatos if votos[codigo][i]]
        return min(contados)[1] if contados else None

    saida, tomados = [], set()
    repetidos = {c: mais_usado(c, grupos) for c in sorted(c for c, n in vezes.items() if n > 1)}
    for codigo, escolhido in repetidos.items():
        if escolhido is not None:
            saida.append(('grupos', (codigo,), escolhido))
            tomados.add(escolhido)
    for codigo in sorted(descricao):
        candidatos = sorted(i for i, d in grupos.items() if d == descricao[codigo])
        livres = [i for i in candidatos if i not in tomados] or candidatos
        if not livres:
            continue
        escolhido = livres[0] if len(livres) == 1 else (mais_usado(codigo, livres) or livres[0])
        saida.append(('grupos', (codigo,), escolhido))
        tomados.add(escolhido)
    for codigo, escolhido in repetidos.items():
        descricoes = {canonico(r['DESCRICAO']) for r in registros if r['CODIGO'] == codigo}
        sem = sorted(i for i, d in grupos.items() if d in descricoes and i not in tomados)
        texto = (f'ligado ao grupo {escolhido}, o que mais produtos migrados usam' if escolhido is not None
                 else 'nenhum produto migrado o usa, fica sem identidade')
        if sem:
            texto += f'; grupos {", ".join(map(str, sem))} com a mesma descrição ficam sem identidade'
        avisos.append(f'grupo {codigo}: código repetido em GRUPOS.DBF; {texto}')
    return saida


def _identificar_enderecos(sessao, par: dict) -> list[tuple[str, tuple, int]]:
    """TB_ENDERECO_ESTOQUE do local: (END_DESCRICAO,), o texto de LOCALIZA."""
    linhas = sessao.ler('TB_ENDERECO_ESTOQUE', ['END_ID'], ['END_DESCRICAO'], {'END_LOCAL': par['local']})
    return [('enderecos', (texto,), end_id) for (end_id,), l in sorted(linhas.items())
            if (texto := _texto(l['END_DESCRICAO']))]


def identificar(sessao, origem, parametros: dict, avisos: list[str] | None = None) -> list[tuple[str, tuple, int]]:
    """(tipo, chave, id) de cada cadastro do Autosys que o banco já tem, nas chaves que as entidades usam. Uma
    identidade pode vir com mais de um ID (`adotar` fica com o menor). Unidades usam chave natural: nada a ligar."""
    avisos = [] if avisos is None else avisos
    estoque = {r['CODIGO']: r for r in origem.ler('ESTOQUE', campos=['CODIGO', 'GRUPO', 'MARCA'])}
    produtos = _identificar_produtos(sessao, estoque, parametros)
    return ([('produtos', ident, pid) for pid, (ident, _) in produtos.items()]
            + _identificar_pessoas(sessao, origem, parametros)
            + _identificar_marcas(sessao, origem, estoque, parametros)
            + _identificar_grupos(sessao, origem, estoque, produtos, parametros, avisos)
            + _identificar_enderecos(sessao, parametros))


def banco_em_uso(sessao, parametros: dict) -> bool:
    """O banco já tem cadastro: produto da empresa, ou pessoa cliente ou fornecedor além da 1 (CONSUMIDOR FINAL).
    As outras pessoas de um banco novo (3 FLAGSHIP, 4 VENDEDOR PADRAO no DADOS_LIMPO) não contam. Um primeiro
    ciclo sem identidades num banco assim duplicaria tudo, então o motor exige adotar antes."""
    if sessao.ler('TB_PRODUTO', ['PRD_EMPRESA', 'PRD_ID'], [], {'PRD_EMPRESA': parametros['empresa']}):
        return True
    return any(set(sessao.ler('TB_PESSOA', ['PES_ID'], [], {papel: 'S'})) - {(1,)}
               for papel in ('PES_CLIENTE', 'PES_FORNECEDOR'))
