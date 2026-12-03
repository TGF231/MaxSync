# Motor do Sincronizador UpSystem — plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Motor de sincronização (sem tela) que leva o cadastro do Autosys Autopeças para o UpSystem — migração inicial e ciclos incrementais —, rodando por linha de comando e passando nos critérios de aceitação do design.

**Architecture:** O preset gera o **estado desejado** das linhas do UpSystem a partir de um **espelho** local da origem (atualizado só com registros cujo `DT_UPGRADE` avançou e cujos campos usados mudaram); o motor genérico compara desejado × UpSystem campo a campo pela regra de cada campo e grava só a diferença, uma transação por cadastro, cadastros independentes em paralelo. Identidade origem → ID do UpSystem e o espelho ficam num SQLite por perfil. A tela MegUI é o plano seguinte e usa só a API pública daqui.

**Tech Stack:** Python 3.15.2 (pyenv-win, `.venv` do projeto), `dbfread` (só para conferência em teste), leitor DBF próprio, `firebird-driver` (fbclient FB5), `sqlite3`, `concurrent.futures`, `pytest`.

**Spec:** `docs/superpowers/specs/2026-12-03-sincronizador-design.md`

## Global Constraints

- Projeto em `C:\Users\User\Documents\Github\SincronizadorUpSystem`, git próprio; `.python-version` = `3.15.2`; dependências só no `.venv` do projeto.
- Origem é somente leitura: nunca abrir DBF para escrita nem com lock exclusivo.
- Firebird: `charset='WIN1252'`, cliente `C:/Program Files/Firebird/Firebird_5_0/fbclient.dll`, porta padrão 3050.
- Senha nunca em texto puro no disco: perfil guarda a senha protegida com DPAPI (usuário do Windows).
- Nunca excluir registro de cadastro no UpSystem; listas (códigos de barras etc.) só perdem itens que o próprio sincronizador incluiu, ou pela regra do código de barras igual ao código interno de outro produto.
- Testes de integração nunca usam banco de produção: só cópias feitas por gbak em `C:\UpSystem\Dados\` com prefixo `SINC_TESTE_`, apagadas no fim.
- Mensagens e relatórios em português do Brasil, sem "você", número com substantivo (`417 produtos`).
- Valores do preset Autosys Autopeças vêm do migrador validado: `C:\Users\User\Desktop\99-MIGRACAO\99.01-EM ANDAMENTO\MIRANTE\migrador\migrador.py` e `regras.py` (copiar a lógica, não importar daquela pasta).

## Review Focus

1. DBF sendo gravado pelo Autosys durante a leitura (último registro incompleto, arquivo crescendo): o leitor para no último registro completo, não quebra, e a marca d'água não passa do que foi lido. → teste em Task 4.
2. `DT_UPGRADE` vazio ou fora do formato `AAAAMMDDhhmmss`: o registro é sempre candidato (não some), sem exceção. → teste em Task 4.
3. Registro alterado no mesmo segundo da marca d'água: entra no ciclo seguinte (comparação `>=` com margem). → teste em Task 6.
4. Valor igual com forma diferente (`'ABC  '` × `'ABC'`, `35` × `Decimal('35.00')`, `''` × `None`, BLOB em bytes): não conta como mudança. → teste em Task 1.
5. Registro apagado no UpSystem pelo usuário (identidade aponta para ID que não existe mais): não é recriado e vai para o relatório. → teste em Task 6.

---

### Task 1: Projeto, conversões e igualdade de valores

**Files:**
- Create: `.python-version`, `pyproject.toml`, `.gitignore`, `sincronizador/__init__.py`, `sincronizador/motor/__init__.py`, `sincronizador/motor/conversoes.py`, `sincronizador/motor/valores.py`
- Test: `tests/test_conversoes.py`, `tests/test_valores.py`

**Interfaces:**
- Produces: `converter(nome: str, valor: Any, params: dict | None = None) -> Any`; `CONVERSOES: dict[str, Callable[[Any, dict], Any]]` com as chaves `texto, numero, inteiro, codigo_zeros, so_digitos, data, data_hora, sim_nao, depara, constante`; `igual(a: Any, b: Any) -> bool`; `vazio(v: Any) -> bool`; `texto_dbf(bruto: bytes) -> str` (decodificação do Autosys: cp1252, com recuperação de UTF-8 gravado como mojibake — portar `txt()` do migrador).

- [ ] **Step 1:** `git init`; `pyenv local 3.15.2`; criar `.venv`; `pyproject.toml` com `dbfread`, `firebird-driver`, `pytest`; `.gitignore` com `.venv/`, `perfis/`, `*.FDB`, `*.FBK`.
- [ ] **Step 2: testes que falham**

```python
def test_conversoes():
    assert converter('texto', '  ABC  ') == 'ABC' and converter('texto', '   ') is None
    assert converter('numero', 12.5) == Decimal('12.5') and converter('numero', None) is None
    assert converter('codigo_zeros', 60, {'n': 2}) == '60' and converter('codigo_zeros', 0, {'n': 2}) == '00'
    assert converter('so_digitos', '12.345.678/0001-90') == '12345678000190'
    assert converter('data_hora', '20261203102315') == datetime(2026, 12, 3, 10, 23, 15)
    assert converter('data_hora', 'xx') is None
    assert converter('sim_nao', True) == 'S' and converter('sim_nao', None) == 'N'
    assert converter('depara', 7, {'tabela': {'7': 'U'}, 'padrao': 'N'}) == 'U'
    assert converter('depara', 99, {'tabela': {'7': 'U'}, 'padrao': 'N'}) == 'N'
    assert converter('constante', 'qualquer', {'valor': 'S'}) == 'S'

def test_igual():
    assert igual('ABC  ', 'ABC') and igual(35, Decimal('35.00')) and igual('', None)
    assert igual(b'texto \xe7', 'texto ç') and not igual('1', 1) and not igual(Decimal('1.5'), 1)

def test_texto_dbf():
    assert texto_dbf('AÇÚCAR'.encode('cp1252')) == 'AÇÚCAR'
    assert texto_dbf('AÇÚCAR'.encode('utf-8')) == 'AÇÚCAR'
```

- [ ] **Step 3:** `pytest tests/test_conversoes.py tests/test_valores.py -v` → FAIL (módulos inexistentes).
- [ ] **Step 4:** Implementar em `conversoes.py` e `valores.py`. Chave do `depara` é sempre `str(valor)`. `igual` compara números como `Decimal`, texto com `rstrip`, bytes decodificados em cp1252, e trata `''`/`None` como vazio; número × texto é diferente.
- [ ] **Step 5:** `pytest -v` → PASS. Commit `feat: conversões e igualdade de valores`.

### Task 2: Mapeamento, preset e decisão por campo

**Files:**
- Create: `sincronizador/motor/mapeamento.py`, `sincronizador/motor/decisao.py`, `tests/presets/teste/preset.json`, `tests/presets/teste/mapeamento.json`, `tests/presets/teste/regras.py`, `tests/presets/teste_filho/preset.json`
- Test: `tests/test_mapeamento.py`, `tests/test_decisao.py`

**Interfaces:**
- Consumes: `converter`, `igual`, `vazio` (Task 1).
- Produces:
  - `class Regra(StrEnum)`: `PREVALECE = 'origem_prevalece'`, `PREENCHE_VAZIO = 'preenche_vazio'`, `SO_INCLUSAO = 'so_inclusao'`.
  - `@dataclass Campo(destino: str, origem: str | None, conversao: str, params: dict, ligado: bool, regra: Regra, calculado: bool = False)` — `calculado=True` quando o valor vem da regra do preset (origem `None`).
  - `@dataclass Entidade(nome: str, tabela_origem: str, chave_origem: list[str], campo_alteracao: str | None, tabela_destino: str, chave_destino: list[str], depende_de: list[str], campos: list[Campo], tipo: str = 'cadastro')` — `tipo` é `'cadastro'` ou `'lista'`.
  - `@dataclass Preset(nome: str, entidades: dict[str, Entidade], parametros: dict, regras: ModuleType)`.
  - `carregar_preset(pasta: Path, ajustes: dict | None = None) -> Preset` — `preset.json` pode ter `"herda": "<pasta irmã>"`; o filho sobrescreve entidades e parâmetros por nome. `ajustes` (do perfil) tem o formato `{"parametros": {...}, "entidades": {"<nome>": {"campos": {"<destino>": {"ligado"?, "regra"?, "conversao"?, "params"?, "origem"?}}, "novos_campos": [<Campo como dict>]}}}`.
  - `decidir(campos: list[Campo], desejado: dict, atual: dict | None) -> dict[str, Any]` — devolve só o que gravar.

- [ ] **Step 1: testes que falham**

```python
def test_decidir_inclusao_grava_tudo_ligado(): # atual None
    assert decidir([c('A', PREVALECE), c('B', SO_INCLUSAO), c('C', PREVALECE, ligado=False)],
                   {'A': 1, 'B': 2, 'C': 3}, None) == {'A': 1, 'B': 2}
def test_decidir_alteracao():
    campos = [c('A', PREVALECE), c('B', SO_INCLUSAO), c('V', PREENCHE_VAZIO), c('W', PREENCHE_VAZIO)]
    assert decidir(campos, {'A': 2, 'B': 9, 'V': 'x', 'W': 'y'}, {'A': 1, 'B': 1, 'V': None, 'W': 'z'}) == {'A': 2, 'V': 'x'}
    assert decidir([c('A', PREVALECE)], {'A': Decimal('35.00')}, {'A': 35}) == {}
def test_preset_heranca_e_ajustes(tmp_path):
    p = carregar_preset(PRESETS / 'teste_filho', {'entidades': {'marcas': {'campos': {'PMAR_DESCRICAO': {'regra': 'so_inclusao'}}}}})
    assert p.parametros['separador'] == ' / '          # herdado de 'teste'
    assert p.entidades['marcas'].campos[0].regra is Regra.SO_INCLUSAO
    assert p.regras.__name__.endswith('teste.regras')   # filho sem regras.py usa o do pai
```

- [ ] **Step 2:** rodar → FAIL. **Step 3:** implementar. `mapeamento.json` é `{"<entidade>": {"tabela_origem", "chave_origem", "campo_alteracao", "tabela_destino", "chave_destino", "depende_de", "tipo", "campos": [...]}}`; `regras.py` é carregado com `importlib` a partir do arquivo.
- [ ] **Step 4:** PASS. Commit `feat: mapeamento por preset e decisão por campo`.

### Task 3: Estado do perfil (SQLite)

**Files:** Create `sincronizador/motor/estado.py`; Test `tests/test_estado.py`

**Interfaces:**
- Produces: `class Estado(caminho: Path)` com, por entidade: `assinatura(ent) -> tuple[float, int] | None`, `marca(ent) -> str | None`, `espelho(ent) -> dict[tuple, dict]` (último valor lido de cada registro da origem, só os campos usados), `id_de(tipo: str, chave: tuple) -> int | None`, `ids(tipo) -> dict[tuple, int]`, `proprios(lista: str) -> set[tuple]`, `historico(limite: int = 500, filtro: str | None = None) -> list[dict]`; e `novo_lote(ent) -> Lote`, onde `Lote` acumula `assinatura=`, `marca=`, `espelhar(chave, valores)`, `ligar_id(tipo, chave, id)`, `incluir_proprio(lista, item)`, `remover_proprio(lista, item)`, `alteracao(tabela, chave, campo, antes, depois)`; `Estado.aplicar(lote)` grava tudo numa transação SQLite. Thread-safe (uma conexão por thread ou trava interna).

- [ ] **Step 1: testes que falham** — `test_lote_so_vale_depois_de_aplicar` (antes de `aplicar`, `marca()` é `None`; depois, o valor do lote); `test_espelho_e_ids_persistem` (reabrir `Estado` no mesmo arquivo devolve espelho, ids e próprios); `test_historico_filtra` (filtro por texto em tabela/chave/campo); `test_aplicar_em_threads` (8 threads aplicando lotes de entidades diferentes, nenhum perdido).
- [ ] **Step 2:** FAIL. **Step 3:** implementar; chaves/itens serializados em JSON; tabelas `assinatura, marca, espelho(ent, chave, valores), ident(tipo, chave, id), proprio(lista, item), historico(quando, ciclo, tabela, chave, campo, antes, depois)`.
- [ ] **Step 4:** PASS. Commit `feat: estado do perfil em SQLite`.

### Task 4: Leitor DBF com filtro rápido por data de alteração

**Files:** Create `sincronizador/motor/origem/__init__.py`, `sincronizador/motor/origem/dbf.py`, `tests/util_dbf.py` (gravador mínimo de DBF dBase III para os testes: campos C, N, D, L); Test `tests/test_origem_dbf.py`

**Interfaces:**
- Consumes: `texto_dbf` (Task 1).
- Produces: `class OrigemDbf(pasta: Path)`: `assinatura(tabela: str) -> tuple[float, int]` (mtime, tamanho); `campos(tabela) -> list[str]`; `ler(tabela: str, campo_alteracao: str | None = None, desde: str | None = None, campos: list[str] | None = None) -> Iterator[dict]` — com `desde`, lê só os bytes do campo de alteração de cada registro e decodifica o registro inteiro apenas se `valor >= desde` ou vazio/fora do formato; pula registro marcado como excluído; para no último registro completo. Abre o arquivo com `open(..., 'rb')` (compartilhado).

- [ ] **Step 1: testes que falham**

```python
def test_filtro_por_alteracao(tmp_path):  # 3 registros: 20261201..., 20261203..., ''
    r = list(OrigemDbf(tmp_path).ler('T', 'DT_UPGRADE', desde='20261202000000'))
    assert [x['CODIGO'] for x in r] == [2, 3]
def test_registro_incompleto_no_fim(tmp_path):  # arquivo cortado no meio do 3º registro
    assert [x['CODIGO'] for x in OrigemDbf(tmp_path).ler('T')] == [1, 2]
def test_excluido_e_campos(tmp_path):
    assert list(OrigemDbf(tmp_path).ler('T', campos=['CODIGO'])) == [{'CODIGO': 1}]  # 2º marcado '*'
def test_igual_ao_dbfread_no_dbf_real():  # pula se a pasta não existir
    # MARCAS.DBF de C:\Users\User\Desktop\99-MIGRACAO\99.01-EM ANDAMENTO\MIRANTE\DBF_2026-12-03
    assert lidos_pelo_leitor == lidos_pelo_dbfread_com_txt
```

- [ ] **Step 2:** FAIL. **Step 3:** implementar o parse do cabeçalho dBase (versão, nº de registros, tamanho do cabeçalho/registro, descritores de campo) e a conversão C/N/F/D/L; ignorar o nº de registros do cabeçalho quando o arquivo é menor (arquivo em gravação).
- [ ] **Step 4:** PASS. Commit `feat: leitor DBF com filtro por data de alteração`.

### Task 5: Destino UpSystem e credencial protegida

**Files:** Create `sincronizador/motor/credencial.py`, `sincronizador/motor/destino/__init__.py`, `sincronizador/motor/destino/upsystem.py`, `tests/conftest.py` (fixture `banco_teste`: gbak de `C:\UpSystem\Dados\DADOS_LIMPO.FDB` para `C:\UpSystem\Dados\SINC_TESTE_<uuid>.FDB`, apagada no fim; credencial lida de `SINC_FB_USUARIO`/`SINC_FB_SENHA`; marcador `integracao`, pulado sem essas variáveis); Test `tests/test_credencial.py`, `tests/test_upsystem.py`

**Interfaces:**
- Produces:
  - `proteger(texto: str) -> str` / `revelar(protegido: str) -> str` (DPAPI via `ctypes`, base64).
  - `class Sessao(Protocol)`: `ler(tabela: str, chave: list[str], colunas: list[str] | None = None, onde: str | None = None) -> dict[tuple, dict]`; `inserir(tabela: str, linha: dict) -> None`; `atualizar(tabela: str, chave: dict, campos: dict) -> None`; `excluir(tabela: str, chave: dict) -> None`; `maior(tabela: str, coluna: str) -> int`; `colunas(tabela: str) -> dict[str, str]` (nome → tipo); `commit()`; `rollback()`.
  - `class UpSystem(servidor: str, porta: int, banco: str, usuario: str, senha: str)`: `testar() -> str` (versão do servidor), `abrir() -> Sessao` (conexão e transação próprias; chamar por thread).
  - `class SessaoMemoria(Sessao)` em `destino/memoria.py`, para os testes do motor (tabelas como dicts, registra cada comando).

- [ ] **Step 1: testes que falham** — `test_proteger_revelar` (ida e volta; o protegido não contém o texto); `test_upsystem_ida_e_volta` (integração: inserir uma marca, `ler` devolve, `rollback` some; texto com `º`/`Ç` volta igual); `test_colunas_do_ddl` (`colunas('TB_PRODUTO')['PRD_PRECO_VENDA']` é numérico).
- [ ] **Step 2:** FAIL. **Step 3:** implementar com `firebird.driver`; comandos sempre com parâmetros (`?`), nunca valor concatenado; BLOB de texto gravado como `str` em WIN1252.
- [ ] **Step 4:** PASS. Commit `feat: destino UpSystem e credencial protegida`.

### Task 6: Ciclo de um cadastro

**Files:** Create `sincronizador/motor/contexto.py`, `sincronizador/motor/ciclo.py`; Test `tests/test_ciclo.py` (preset `tests/presets/teste` com uma entidade `marcas` sobre DBF de teste e `SessaoMemoria`)

**Interfaces:**
- Consumes: Tasks 1–5.
- Produces:
  - Contrato do `regras.py` de um preset: `campos_lidos(ent: Entidade) -> list[str]` (opcional; padrão = origens dos campos + chave + campo de alteração) e `desejados(ent: Entidade, ctx: Contexto, alterados: set[tuple]) -> dict[tuple, dict]` — chave = identidade; valor = linha desejada com as colunas do destino; pode devolver mais chaves que `alterados` (ex.: grupo de similares).
  - `class Contexto`: `origem: OrigemDbf`, `sessao: Sessao`, `parametros: dict`, `espelho(ent_nome) -> dict[tuple, dict]`, `id(tipo: str, chave: tuple, sugerido: int | None = None, tabela: str = '', coluna: str = '') -> int` (do estado; senão o sugerido se livre no destino; senão maior+1), `aviso(texto: str)`.
  - `@dataclass Resultado(entidade: str, lidos: int, alterados_origem: int, inseridos: int, atualizados: int, campos: int, avisos: list[str], erro: str | None, simulado: bool)`.
  - `sincronizar_entidade(preset: Preset, nome: str, origem: OrigemDbf, sessao: Sessao, estado: Estado, simular: bool = False, completa: bool = False, margem_s: int = 120) -> Resultado`.

Ordem dentro de `sincronizar_entidade`: assinatura igual e não `completa` → `Resultado` vazio sem abrir o DBF · ler com `desde = marca − margem_s` (ou tudo se `completa`/sem marca) · comparar `campos_lidos` com o espelho → `alterados` · `desejados()` · para cada chave: `atual = sessao.ler(...)` pelo ID da identidade; identidade com ID que não existe mais no destino → aviso `Registro <chave> apagado no UpSystem: não recriado`, segue · `decidir()` · inserir/atualizar · histórico · `commit` e depois `estado.aplicar(lote)` (marca = maior `DT_UPGRADE` lido) · `simular=True` → `rollback` e estado não aplicado · exceção → `rollback`, estado não aplicado, `erro` preenchido.

- [ ] **Step 1: testes que falham** — `test_primeira_vez_insere_tudo`; `test_segundo_ciclo_sem_mudanca_nao_abre_dbf` (assinatura igual → `lidos == 0`); `test_so_carimbo_mudou_nao_grava` (`DT_UPGRADE` novo, campos iguais → `atualizados == 0`, nenhum comando na sessão); `test_mudou_um_campo_grava_so_ele` (1 `atualizar` com 1 campo; histórico com antes/depois); `test_mesmo_segundo_da_marca_entra` (registro com `DT_UPGRADE` == marca entra no ciclo seguinte); `test_simular_nao_grava_nem_avanca`; `test_erro_no_meio_desfaz` (sessão que falha no 2º `inserir` → nada gravado, marca não avança); `test_apagado_no_upsystem_nao_volta`.
- [ ] **Step 2:** FAIL. **Step 3:** implementar. **Step 4:** PASS. Commit `feat: ciclo de sincronização de um cadastro`.

### Task 7: Listas (códigos de barras, localização, similares, códigos por fornecedor)

**Files:** Modify `sincronizador/motor/ciclo.py`; Test `tests/test_listas.py`

**Interfaces:**
- Produces: para entidade `tipo='lista'`, `desejados()` devolve `{dono: {item_chave: linha}}`, onde `dono` é a chave da entidade pai; o motor, para cada dono afetado: insere item desejado ausente no destino (e o registra como próprio); remove item próprio que deixou de ser desejado; nunca remove item que não é próprio. Hook opcional `regras.depois_das_listas(ctx, sessao) -> list[str]` (avisos) para regras que corrigem o banco inteiro (Task 12).

- [ ] **Step 1: testes que falham** — `test_inclui_ausente`; `test_remove_so_proprio` (item do usuário fica; item próprio fora do desejado sai); `test_dono_sem_mudanca_nao_mexe`.
- [ ] **Step 2–4:** FAIL → implementar → PASS. Commit `feat: sincronização de listas`.

### Task 8: Agendador paralelo

**Files:** Create `sincronizador/motor/agendador.py`; Test `tests/test_agendador.py`

**Interfaces:**
- Produces: `executar_ciclo(preset: Preset, origem: OrigemDbf, abrir_sessao: Callable[[], Sessao], estado: Estado, simular: bool = False, completa: bool = False, max_threads: int = 4, ao_terminar: Callable[[Resultado], None] | None = None) -> list[Resultado]` — roda as entidades respeitando `depende_de` (entidade só começa quando todas as dependências terminaram sem erro; dependência com erro → `Resultado` com `erro='Dependência com erro: <nome>'`); uma sessão por entidade. `class Sincronizador(perfil: Perfil)` com `ciclo(simular=False, completa=False) -> list[Resultado]` que recusa um segundo ciclo simultâneo (`CicloEmAndamento`). `@dataclass Perfil(nome: str, pasta_origem: Path, servidor: str, porta: int, banco: str, usuario: str, senha_protegida: str, preset: str, ajustes: dict, intervalo_min: int = 5, conferencia_diaria: str = '12:00')`, salvo em `perfis/<nome>/perfil.json` (`carregar_perfil(nome) -> Perfil`, `salvar_perfil(p) -> None`); estado em `perfis/<nome>/estado.sqlite`.

- [ ] **Step 1: testes que falham** — `test_respeita_dependencias` (ordem de início registrada); `test_independentes_em_paralelo` (duas entidades com `sleep` 0,3 s terminam em < 0,5 s); `test_erro_bloqueia_dependentes`; `test_ciclo_simultaneo_recusado`.
- [ ] **Step 2–4:** FAIL → implementar → PASS. Commit `feat: agendador paralelo e perfil`.

### Task 9: Preset Autosys Autopeças — cadastros de apoio

**Files:** Create `presets/autosys_autopecas/preset.json`, `presets/autosys_autopecas/mapeamento.json`, `presets/autosys_autopecas/regras.py`, `presets/autosys_autopecas/depara/tipo_produto.json`; Test `tests/test_preset_autosys.py` (DBFs reais de `DBF_2026-12-03`, sessão de integração)

**Interfaces:**
- Consumes: contrato de Task 6.
- Produces: entidades `unidades` (UNIDADES → TB_UNIDADE_MEDIDA, identidade = sigla), `marcas` (MARCAS → TB_PROD_MARCA, identidade = `ID_MARCA`, ID sugerido = `ID_MARCA`), `grupos` (GRUPOS → TB_PROD_GRUPO, identidade = descrição), `enderecos` (valores distintos de `ESTOQUE.LOCALIZA` → TB_ENDERECO_ESTOQUE, identidade = descrição). Parâmetros do preset: `empresa: 1`, `local: 1`, `usuario: 1`, `separador_referencia: ' / '`, `marca_por_produto: {"4958": 779}`, `codigos_nao_similar: ["SEM GTIN", "12345"]`, `campos_codigo_barras: ["CODBARRA","NUM_FABRIC","NORIGINAL","CONTROLE1","CONTROLE2","CONTROLE3","CONTROLE4","CONTROLE5"]`, `barras_nao_igual_codigo_interno: true`, `barras_ignorar_zeros: false`. Regras padrão de campo conforme spec §9.

- [ ] **Step 1: testes que falham** — `test_apoio_num_banco_limpo` (iguais ao `C:\UpSystem\Dados\MIRANTE_ALVO_2026-12-03.FDB`, que tem a mesma origem: mesmo conjunto de siglas em TB_UNIDADE_MEDIDA, 782 marcas, 77 grupos, 1.413 endereços) e `test_apoio_segunda_vez_nao_grava`.
- [ ] **Step 2–4:** FAIL → implementar → PASS. Commit `feat: preset Autosys Autopeças, cadastros de apoio`.

### Task 10: Preset — fornecedores e clientes

**Files:** Modify `presets/autosys_autopecas/{mapeamento.json,regras.py}`; Test `tests/test_preset_autosys.py`

**Interfaces:** entidades `fornecedores` (FORNECED → TB_PESSOA + TB_FORNECEDOR; identidade `('F', CODIGO)`), `clientes` (CLIENTES → TB_PESSOA + TB_CLIENTE; identidade `('C', CODIGO)`; cliente com `COD_FORN` ou mesmo CPF/CNPJ de um fornecedor usa a pessoa dele e só preenche o vazio; pessoa já cadastrada à mão no UpSystem com o mesmo CPF/CNPJ ou nome não é duplicada). Uma entidade grava em duas tabelas: `desejados()` devolve `{chave: {'TB_PESSOA': {...}, 'TB_FORNECEDOR': {...}}}` e o motor (Task 6) aceita esse formato quando `tabela_destino` é uma lista. Portar `campos_pessoa`, `cidade`, `cidade_texto`, `fornecedores`, `clientes` do migrador.

- [ ] **Step 1: testes que falham** — `test_pessoas_iguais_ao_migrador` (no banco limpo: 405 fornecedores, 1.382 clientes, 49 clientes unidos ao fornecedor, `CLI_OBSERVACAO` igual ao do `MIRANTE_ALVO` por identidade); `test_cliente_cadastrado_a_mao_nao_duplica`.
- [ ] **Step 2–4:** FAIL → implementar → PASS. Commit `feat: preset Autosys Autopeças, pessoas`.

### Task 11: Preset — produtos, tributação e suplentes

**Files:** Modify `presets/autosys_autopecas/{mapeamento.json,regras.py}`; Test `tests/test_preset_autosys.py`

**Interfaces:** entidade `produtos` (ESTOQUE → TB_PRODUTO + TB_PRODUTO_TRIBUTO + TB_PRODUTO_ESTOQUE na inclusão com saldo 0; identidade `('A', CODIGO)` para produto, `('S', código do suplente)` para suplente com cadastro próprio). `PRD_ID` sugerido = código do Autosys; `PRD_CODIGO` = código do Autosys (ou do suplente) se não repetir outro. `desejados()` recalcula o grupo de suplentes/similares de todo produto alterado usando `ctx.espelho('produtos')` (todos os produtos), e devolve os suplentes afetados. Portar `suplentes_e_similares`, `tipo_produto`, `csosn`, `referencia`, `codigos_barras` (só para montar `PRD_REFERENCIA`), blocos de observação e os defaults fiscais do migrador.

- [ ] **Step 1: testes que falham** — `test_produtos_iguais_ao_migrador` (no banco limpo: 18.234 produtos, 1.764 suplentes com cadastro, 42 com o ID como código, soma de preço de venda `7390059.721` e de custo `4479687.5447`, `TB_PRODUTO` e `TB_PRODUTO_TRIBUTO` iguais ao `MIRANTE_ALVO` campo a campo por identidade); `test_preco_alterado_grava_so_o_preco` (espelho com o DBF de 30/11, ciclo com o de 03/12: produto 15018 não tem preço sobrescrito se o perfil marcar `PRD_PRECO_VENDA` como `so_inclusao`).
- [ ] **Step 2–4:** FAIL → implementar → PASS. Commit `feat: preset Autosys Autopeças, produtos`.

### Task 12: Preset — listas do produto

**Files:** Modify `presets/autosys_autopecas/{mapeamento.json,regras.py}`; Test `tests/test_preset_autosys.py`

**Interfaces:** listas `codigos_barras` (TB_PROD_CODIGO_BARRAS; código igual ao código interno de outro produto fica fora e vai para a referência), `localizacao` (TB_PRODUTO_ENDERECO), `similares` (TB_PRODUTO_SIMILAR em estrela, nunca linha nos dois sentidos), `codigos_fornecedor` (PROD_XML → TB_PROD_XML_IMPORTADO). `depois_das_listas()` aplica a regra do código de barras igual ao código interno de outro produto no banco inteiro (como o `EXECUTE BLOCK` do `atualizacao_2026-12-03.sql`).

- [ ] **Step 1: testes que falham** — `test_listas_iguais_ao_migrador` (40.402 códigos de barras, 2.113 linhas de similar, 6.866 localizações, 32.778 códigos por fornecedor; nenhum código de barras igual ao código interno de outro produto); `test_codigo_de_barras_do_usuario_fica` (item incluído à mão que não colide permanece).
- [ ] **Step 2–4:** FAIL → implementar → PASS. Commit `feat: preset Autosys Autopeças, listas do produto`.

### Task 13: Adotar um banco já migrado

**Files:** Create `sincronizador/motor/adotar.py`; Modify `presets/autosys_autopecas/regras.py` (função `identificar(sessao) -> list[tuple[str, tuple, int]]`, portada de `Banco.chaves` em `migrador/atualizacao/gerar_atualizacao.py`, incluindo produto novo identificado pelo `PRD_CODIGO`); Test `tests/test_adotar.py`

**Interfaces:** `adotar(preset: Preset, sessao: Sessao, estado: Estado) -> dict[str, int]` (quantas identidades por tipo). Os itens de lista existentes que coincidem com o desejado viram próprios no primeiro ciclo.

- [ ] **Step 1: testes que falham** — `test_adotar_dados_copia` (integração sobre cópia gbak de `MIRANTE\DADOS - Copia.FDB`: 18.220 produtos, 1.725 pessoas do Autosys identificadas; o produto 18221, criado no UpSystem, fica sem identidade).
- [ ] **Step 2–4:** FAIL → implementar → PASS. Commit `feat: adotar banco já migrado`.

### Task 14: Linha de comando e aceitação

**Files:** Create `sincronizador/__main__.py`; Test `tests/test_aceitacao.py` (integração, lenta)

**Interfaces:** `python -m sincronizador perfil criar <nome> --origem <pasta> --banco <fdb> --preset autosys_autopecas` (pede a senha sem ecoar), `python -m sincronizador ciclo <nome> [--simular] [--completa] [--adotar]`, `python -m sincronizador historico <nome> [--filtro X]`. Saída: uma linha por cadastro (`produtos: 417 lidos · 48 alterados · 0,8 s`) e o total.

- [ ] **Step 1: testes de aceitação (spec §8)**
  - `test_migracao_inicial_igual_ao_migrador`: banco limpo + DBFs de 03/12 → comparação por identidade com `C:\UpSystem\Dados\MIRANTE_ALVO_2026-12-03.FDB` sem diferença nas tabelas de cadastro.
  - `test_sobre_banco_em_uso_igual_ao_sql`: cópia de `DADOS - Copia.FDB`, `--adotar`, um ciclo → mesmo efeito do `atualizacao_2026-12-03.sql` nas tabelas de cadastro (estoque fora).
  - `test_segundo_ciclo_nao_grava`: ciclo seguinte sem mudança na origem → 0 comandos de escrita.
  - `test_preco_no_ciclo_seguinte`: alterar `PCO_VENDA` de um produto numa cópia do DBF → só aquele produto e campo mudam.
  - `test_so_inclusao_nao_volta`: campo `so_inclusao` alterado no UpSystem continua com o valor do UpSystem.
- [ ] **Step 2:** FAIL → **Step 3:** implementar a CLI → **Step 4:** PASS (`pytest -m integracao -v`). Commit `feat: linha de comando e testes de aceitação`.
