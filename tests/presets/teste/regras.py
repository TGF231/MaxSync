"""Regras do preset de teste: valor calculado dos campos sem origem."""


def pmar_ativo(registro: dict, parametros: dict) -> str:
    return 'S'


def identificar(sessao, origem, parametros: dict, avisos: list[str] | None = None):
    """Liga pela descrição (o banco de teste não guarda o código de origem): exercita a recuperação de ciclo
    interrompido quando o ID do destino não é o código da origem."""
    codigo_por_descricao = {r['DESCRICAO']: r['CODIGO']
                            for r in origem.ler('MARCAS', campos=['CODIGO', 'DESCRICAO'])}
    saida = []
    for (id_,), linha in sessao.ler('TB_PROD_MARCA', ['ID_MARCA'], ['PMAR_DESCRICAO']).items():
        codigo = codigo_por_descricao.get(linha['PMAR_DESCRICAO'])
        if codigo is not None:
            saida.append(('marcas', (codigo,), id_))
    return saida
