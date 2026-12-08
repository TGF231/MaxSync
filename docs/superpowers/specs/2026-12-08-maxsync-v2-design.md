# MaxSync v2 — interface corrigida e sincronização entre quatro sistemas

Data: 2026-12-08. Aprovado em conversa: divisão em três fases, regra de conflito da via dupla.

## Intenção

O MaxSync hoje leva cadastros do Autosys (DBF) para o UpSystem (Firebird 5). A empresa atende clientes nos
quatro sistemas que conhece — Autosys, Eagle, UpSystem e eTrade — e precisa migrar e manter cadastros entre
qualquer par deles com a mesma ferramenta, configurando origem, destino e parâmetros no painel, sem código
novo por cliente. Junto, o painel precisa ficar no padrão MegUI de verdade: hoje há defeitos visíveis.

## Fases

1. **Interface MegUI corrigida** (entrega própria, vem primeiro).
2. **Sincronização em um sentido entre quaisquer dos quatro sistemas.**
3. **Via dupla** (último plano, desenho resumido aqui; plano próprio depois).

## Fase 1 — Interface

Defeitos relatados pelo usuário, todos a confirmar na tela antes de corrigir:

- Janela não personalizada: a barra de título própria (`JanelaMegUI`, sem moldura) não aparece como deveria.
- Sem ícone: falta ícone na janela, na barra de tarefas, na bandeja e nos dois EXEs.
- Botão de alternar tema claro/escuro na barra de título, imediatamente antes do minimizar.
- Margens mal posicionadas.
- Animações quebrando o layout.

Regras: tudo pelos tokens MegUI (nenhum valor à mão); o kit fica em `sincronizador/painel/megui/`. Correção que
for do kit (barra, botão de tema, ícone) entra no kit, não na tela do MaxSync. O tema escolhido persiste entre
aberturas. Aceite: galeria `python -m sincronizador.painel.megui.exemplo` e o painel conferidos em claro e
escuro, maximizado e restaurado, sem salto de layout ao trocar aba ou abrir/fechar cartões.

## Fase 2 — Sincronização entre quatro sistemas

### Sistemas

| Sistema | Banco | Ler | Gravar |
|---|---|---|---|
| Autosys | DBF (pasta) | sim (existe hoje) | só depois do teste de trava (abaixo) |
| Eagle | Firebird 2.5 | sim | sim |
| UpSystem | Firebird 5 | sim | sim (existe hoje) |
| eTrade | SQL Server | sim | sim |

São 12 pares em um sentido. Cada trabalho no painel = um sistema de origem, um de destino, parâmetros.

### Abordagens consideradas

- **Modelo comum com um adaptador por sistema (escolhida).** Cada sistema descreve uma vez como suas tabelas
  viram as entidades comuns (produto, pessoa, código de barras, …) e de volta. Um par é a composição do adaptador
  de origem com o de destino. 4 descrições cobrem 12 pares e preparam a via dupla.
- **Um preset por par (como hoje).** 12 mapeamentos com as mesmas regras repetidas. Descartada.
- **Cadastro central já na fase 2.** Só se paga com a via dupla; fica para a fase 3.

### Desenho

- **Entidades comuns**: dicionário de entidades e campos neutro (nomes de negócio, tipos, chave natural).
  Parte do que o preset `autosys_autopecas` já mapeia; cresce só com o que os quatro sistemas têm em comum.
- **Adaptador de sistema**: para cada entidade comum, a tabela/colunas do sistema, chave, coluna de alteração
  (quando houver), conversões nos dois sentidos e as regras especiais do sistema (ex.: gerador de ID, tabelas
  filhas, procedures obrigatórias). Leitura e gravação por uma interface só, a `Sessao` que o motor já usa
  (`ler`, `inserir`, `atualizar`, `excluir`, `maior`, `colunas`, savepoint, commit).
- **Registro de tipos**: origem e destino deixam de ser fixos. `motor/destino/__init__.py` já tem `TIPOS`; a
  origem ganha o mesmo registro, e o painel monta os campos de conexão a partir dele.
- **Preset vira a composição**: `origem_tipo` e `destino_tipo` (já existem em `Preset`) escolhem os adaptadores;
  `parametros` e `parametros_tela` continuam dando as regras de tela (aba Regras).
- **Compatibilidade**: Autosys → UpSystem tem de produzir exatamente o mesmo resultado de hoje. Os testes atuais
  (unidade e integração em cópias `SINC_TESTE_`) são o aceite.

### Conhecimento a reaproveitar (ler antes de escrever cada adaptador)

- Eagle (Firebird 2.5): `EAGLE_IMPORTER` (colunas NOT NULL sem DEFAULT, DDL do IBExpert, scripts de importação),
  `Eagle_conta_estoque` (estoque só via `KARDEX_ALTERA_QUANTIDADE`, nunca gravação direta), sessão
  "Sugestão de compra eagle", plugin firebird25 (dialeto 2.5: sem `BOOLEAN`, sem `MERGE ... RETURNING` etc.).
- UpSystem (Firebird 5): motor atual, sessões "UpSystem Geral" e "UpReports Skill".
- eTrade (SQL Server): `ETRADE_TOOLS` (`db/engine.py`, `db/schema.py`, `config/connection_config.py`).
- Autosys: `motor/origem/dbf.py` e decisões em `docs/entrega/decisoes.md`.
- MegReporting: só relatórios `.fr3`; sem uso direto na sincronização.

### Riscos

- **Gravar no Autosys**: o Autosys aberto trava os DBF. Antes de habilitar gravação, testar numa cópia como ele
  trava (arquivo, registro, índice `.cdx/.ntx`). Se não houver forma segura, Autosys fica só como origem.
- **Estoque e saldos**: nunca gravar coluna mantida por trigger ou procedure; usar a procedure do sistema.
- **eTrade**: confirmar driver (pyodbc / ODBC Driver 18) e permissões do usuário de banco.

## Fase 3 — Via dupla (último plano)

- Cadastro central: o `estado.sqlite` evolui para guardar a versão vigente de cada registro comum.
- Detecção: impressão (hash) por registro por sistema a cada ciclo; coluna de data de alteração quando houver.
- Conflito: **a última alteração vence** (escolha do usuário); empate no mesmo ciclo → prioridade configurada
  entre os sistemas. Toda decisão vai para o histórico.

## Restrições que continuam valendo

- Python só no `.venv` do projeto (3.15.2). Senha nunca em texto puro. Testes só em cópias `SINC_TESTE_`.
- Nunca gravar em DADOS_LIMPO, MIRANTE_ALVO_2026-12-03.FDB, "DADOS - Copia.FDB", pastas DBF reais ou `.sql`;
  `MIRANTE\AUTOSYS` está em uso e não se toca.
- Execução sem subagentes; teto de 45% do uso semanal.

## Deixado ao construtor

Nomes de módulos e classes, formato JSON do adaptador, ordem de implementação dos adaptadores dentro da fase 2
(sugestão: Eagle → eTrade → gravação no Autosys), quais entidades comuns entram na primeira entrega.
