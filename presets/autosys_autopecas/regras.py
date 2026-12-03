"""Regras do preset Autosys Autopeças.

Lógica portada do migrador validado (`MIRANTE/migrador/migrador.py`, `Carga.unidades`, `grupos`, `marcas`,
`enderecos`, `fornecedores` e `clientes`, com `cidade`, `cidade_texto`, `campos_pessoa` e `nova_pessoa`);
nada é importado daquela pasta.

A ordem do dict devolvido por `desejados` é a ordem em que o motor dá os IDs novos (maior+1). Ela segue
a do migrador, para que num banco limpo os IDs sejam os mesmos: grupos por CODIGO, marcas por ID_MARCA,
endereços pelo texto, fornecedores e clientes por CODIGO.
"""
import unicodedata
import uuid
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from sincronizador.motor.ciclo import campos_lidos_padrao, desejados_padrao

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
        f = regs[chave]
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
        saida[chave] = {'TB_PESSOA': pessoa,
                        'TB_FORNECEDOR': {'FOR_EMPRESA': empresa, 'FOR_DT_CADASTRO': hoje,
                                          'FOR_OBSERVACAO': '\n'.join(([f['OBS']] if f['OBS'] else []) + extras)}}
    return saida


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
    if ent.nome == 'unidades':
        return _unidades(ctx, alterados)
    if ent.nome == 'enderecos':
        return _enderecos(ctx, alterados, ctx.parametros)
    if ent.nome == 'fornecedores':
        return _fornecedores(ctx, alterados)
    if ent.nome == 'clientes':
        return _clientes(ctx, alterados)
    saida = desejados_padrao(ent, ctx, alterados, _CALCULADOS)
    if ent.nome in ('marcas', 'grupos'):  # ID_MARCA / CODIGO
        return dict(sorted(saida.items(), key=lambda item: item[0]))
    return saida
