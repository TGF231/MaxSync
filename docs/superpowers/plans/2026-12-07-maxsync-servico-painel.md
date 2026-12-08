# MaxSync — serviço do Windows e painel — plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (decisão do usuário: execução sem subagentes) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Entregar o MaxSync instalável: serviço do Windows que roda os ciclos do motor sozinho e painel PySide6/MegUI na bandeja com as cinco abas.

**Architecture:** O motor (`sincronizador/motor`) não muda de papel. Um núcleo de serviço sem dependência do Windows (`sincronizador/servico/nucleo.py`) agenda ciclos e atende pedidos gravados no `estado.sqlite` de cada perfil; um invólucro pywin32 o roda como serviço. O painel (`sincronizador/painel/`) lê estado, resultados e histórico do SQLite e grava pedidos e ajustes no perfil.

**Tech Stack:** Python 3.15 (pyenv + `.venv` do projeto), PySide6 + kit MegUI (`pyside6/megui/` do artifact), pywin32, pytest + pytest-qt, PyInstaller, Inno Setup.

**Spec:** `docs/superpowers/specs/2026-12-07-maxsync-interface-design.md` (e o do motor, `2026-12-03-sincronizador-design.md`).

## Global Constraints

- Nome do produto **MaxSync**; raiz `C:\MaxSync\` (perfis em `C:\MaxSync\perfis\<cliente>\`); variável `MAXSYNC_RAIZ` sobrepõe a raiz (testes usam `tmp_path`).
- O destino não é obrigatoriamente o UpSystem: textos falam de "destino"; o tipo vem do preset.
- Senha de acesso do painel = senha do dia `(30676 × mês × dia) + ano`, data local; aceita ontem, hoje e amanhã. 07/12/2026 → `2578810`.
- Senha do banco: nunca em texto em arquivo; DPAPI escopo de máquina com a chave do build como entropia.
- Serviço roda com a conta de administrador (admin no PC, `Administrator` no Windows Server).
- MegUI: nenhuma cor/medida/fonte escrita à mão; tema por `tema.iniciar(app)`; esqueleto `JanelaMegUI`; tabelas por `tema.preparar_tabela()`; acento só na ação primária; textos em português, caixa de frase, sem "você".
- Python só no `.venv` do projeto (CLAUDE.md global). Testes de integração só em cópias `SINC_TESTE_`.
- Teto de uso: não passar de 45% do limite semanal; conferir antes de cada suíte de integração e parar num commit se chegar perto.

## Review Focus

1. Serviço e painel abertos ao mesmo tempo no mesmo perfil → nunca dois ciclos; o segundo vê "ciclo em andamento" (Task 5, teste `test_pedido_durante_ciclo_espera`).
2. Perfil criado pela linha de comando antiga (DPAPI do usuário) aberto no painel → convertido, sem pedir a senha do banco de novo (Task 3, `test_converte_senha_antiga`).
3. Serviço parado ou não instalado → painel avisa e roda o ciclo ele mesmo (Task 9, `test_servico_parado_roda_no_painel`).
4. Perfil com `perfil.json` corrompido ou preset inexistente → serviço registra no log e segue com os outros perfis (Task 5, `test_perfil_quebrado_nao_derruba_os_outros`).
5. Histórico com 1M+ linhas → painel pagina no SQL, sem carregar tudo (Task 4, `test_historico_paginado_no_sql`).

---

### Task 1: Ambiente e kit MegUI

**Files:** Modify `pyproject.toml`; Create `sincronizador/painel/__init__.py`, `sincronizador/painel/megui/` (cópia do kit); Test `tests/painel/test_kit.py`

- [ ] **Step 1:** No `.venv`, instalar `PySide6`, `pywin32`, `pytest-qt`, `pyinstaller` e acrescentar a `pyproject.toml` (`dependencies` e `dev`). Se algum não tiver wheel para 3.15: `Ruling` no ledger, criar o ambiente com a versão mais recente do pyenv que tenha os quatro, fixar em `.python-version`, rodar a suíte unitária do motor nela.
- [ ] **Step 2:** Ler `project/README.md` e `project/pyside6/kit.md`, `armadilhas.md` do artifact MegUI (https://claude.ai/artifact/XkYgbxCgCzakMXTcyj454i) e copiar `project/pyside6/megui/` para `sincronizador/painel/megui/`, sem alterar valores.
- [ ] **Step 3:** Teste `test_kit_carrega`: `QApplication` (fixture `qtbot`), `tema.iniciar(app)`, `JanelaMegUI` instancia e mostra. Rodar → PASS. Commit `feat: ambiente do painel e kit MegUI`.

### Task 2: Raiz MaxSync, presets por origem e destino

**Files:** Create `sincronizador/raiz.py`; Modify `sincronizador/motor/agendador.py` (`pasta_perfil`, raiz padrão), `sincronizador/motor/mapeamento.py`, `sincronizador/motor/destino/__init__.py`, `presets/autosys_autopecas/preset.json`; Test `tests/test_raiz.py`

**Interfaces — Produces:**
- `raiz() -> Path` (`MAXSYNC_RAIZ` ou `C:\MaxSync`); `pasta_perfis() -> Path` = `raiz()/'perfis'`; `pastas_presets() -> list[Path]` = `[raiz()/'presets', PROJETO/'presets']` (a primeira que tiver o preset vence). `SINC_PERFIS` continua sobrepondo `pasta_perfis()`.
- `preset.json` ganha `"origem": {"tipo": "autosys_dbf"}` e `"destino": {"tipo": "upsystem_fb5"}`; `Preset.origem_tipo`, `Preset.destino_tipo: str`.
- `destino.TIPOS: dict[str, TipoDestino]`, `TipoDestino(nome: str, rotulo: str, campos: list[CampoConexao], abrir: Callable[[dict, str], Sessao])`; `CampoConexao(nome, rotulo, padrao)`. Para `upsystem_fb5`: rótulo `UpSystem (Firebird 5)`, campos `servidor` (localhost), `porta` (3050), `banco`, `usuario` (SYSDBA).
- Nome de preset `<origem>__<destino>` (ex.: `autosys_autopecas__upsystem`) resolve para a pasta `autosys_autopecas` quando ela declara esse par; o nome antigo continua aceito.

- [ ] **Step 1:** Testes `test_raiz_padrao_e_variavel`, `test_preset_por_par_origem_destino` (`carregar_preset_por_nome('autosys_autopecas__upsystem').destino_tipo == 'upsystem_fb5'`), `test_tipo_de_destino_upsystem` (campos e rótulo acima). FAIL.
- [ ] **Step 2:** Implementar; `Sincronizador` usa `TIPOS[preset.destino_tipo].abrir(conexao, senha)`. PASS na suíte unitária inteira. Commit `feat: raiz C:\MaxSync e destino declarado no preset`.

### Task 3: Senha do banco e senha do dia

**Files:** Modify `sincronizador/motor/credencial.py`; Create `sincronizador/acesso.py`, `ferramentas/chave_build.py`; Test `tests/test_credencial.py`, `tests/test_acesso.py`

**Interfaces — Produces:**
- `credencial.proteger(texto) -> str` grava `"m1:" + base64(DPAPI máquina, entropia=CHAVE_BUILD)`; `revelar(protegida) -> str` aceita `m1:` e o formato antigo (escopo do usuário); `antiga(protegida) -> bool`.
- `CHAVE_BUILD: bytes` vem de `sincronizador/_chave_build.py` (gerado por `ferramentas/chave_build.py` com 32 bytes de `secrets`; ausente → chave fixa de desenvolvimento, com aviso no log).
- `acesso.senha_do_dia(d: date) -> int`; `acesso.senha_valida(texto: str, hoje: date) -> bool`.

- [ ] **Step 1:** Testes: `test_senha_do_dia` (`date(2026,12,7) → 2578810`; `date(2026,1,1) → 32702`), `test_aceita_ontem_e_amanha`, `test_recusa_anteontem_e_texto`, `test_protege_em_escopo_de_maquina` (prefixo `m1:`, ida e volta), `test_converte_senha_antiga` (texto protegido no formato antigo revela e `antiga()` é True). FAIL.
- [ ] **Step 2:** Implementar (`CryptProtectData` com `CRYPTPROTECT_LOCAL_MACHINE` via `win32crypt`). PASS. Commit `feat: senha do banco por máquina e senha do dia`.

### Task 4: Pedidos, resultados e histórico paginado no estado

**Files:** Modify `sincronizador/motor/estado.py`; Test `tests/test_estado.py`

**Interfaces — Produces (em `Estado`):**
- `pedir(tipo: str) -> int` (`sincronizar`|`simular`|`completa`|`recarregar`); `proximo_pedido() -> dict | None` (marca início; `{'id','tipo','criado'}`); `concluir_pedido(id: int, erro: str | None)`; `pedidos_abertos() -> list[dict]`.
- `registrar_resultados(ciclo: str, quando: datetime, resultados: list[Resultado])`; `ultimos_resultados() -> dict[str, dict]` (por entidade: todos os campos de `Resultado`, `quando`, `ciclo`).
- `historico(limite=200, filtro=None, deslocamento=0) -> list[dict]` filtrando no SQL (`LIKE` escapado em tabela, chave, campo, antes, depois, ent); `contar_historico(filtro=None) -> int`.

- [ ] **Step 1:** Testes `test_pedido_vai_e_volta`, `test_pedido_aberto_nao_sai_duas_vezes`, `test_ultimos_resultados_por_entidade`, `test_historico_paginado_no_sql` (10.000 linhas; página 2 de 50 com filtro; sem ler a tabela inteira — conferir com `sqlite3` trace ou contagem de linhas devolvidas). FAIL.
- [ ] **Step 2:** Implementar (tabelas criadas no `SCHEMA`, sem migração destrutiva). PASS. Commit `feat: pedidos e resultados no estado; histórico paginado`.

### Task 5: Núcleo do serviço

**Files:** Create `sincronizador/servico/__init__.py`, `sincronizador/servico/nucleo.py`; Modify `sincronizador/motor/agendador.py` (`Perfil.ativo: bool = True`); Test `tests/test_servico_nucleo.py`

**Interfaces — Produces:** `Nucleo(raiz: Path, relogio=datetime.now, fabrica=Sincronizador)`; `passo() -> None` (um giro: recarrega a lista de perfis ativos, atende o pedido aberto de cada um e roda o ciclo agendado quando `agora >= ultimo + intervalo_min`); `fechar()`. Log em `raiz/'logs'/'servico.log'` (rotativo, 5 × 1 MB).

- [ ] **Step 1:** Testes com `Sincronizador` falso: `test_roda_no_intervalo`, `test_atende_pedido_sincronizar`, `test_simular_nao_grava`, `test_pedido_durante_ciclo_espera` (`CicloEmAndamento` → pedido fica aberto), `test_perfil_inativo_nao_roda`, `test_perfil_quebrado_nao_derruba_os_outros` (log com o nome do perfil). FAIL.
- [ ] **Step 2:** Implementar (`registrar_resultados` após cada ciclo). PASS. Commit `feat: núcleo do serviço`.

### Task 6: Serviço do Windows

**Files:** Create `sincronizador/servico/windows.py`, `sincronizador/servico/__main__.py`; Test `tests/test_servico_windows.py` (marcador `windows`)

**Interfaces — Produces:** classe `ServicoMaxSync(win32serviceutil.ServiceFramework)`, `_svc_name_ = 'MaxSync'`, `_svc_display_name_ = 'MaxSync'`, descrição `Sincroniza cadastros entre o sistema de origem e o destino.`; laço `Nucleo.passo()` a cada 5 s até o evento de parada. `python -m sincronizador.servico install|start|stop|remove|debug`. `estado_servico() -> str` (`não instalado`|`parado`|`rodando`).

- [ ] **Step 1:** Teste `test_debug_roda_um_passo` (marcador `windows`, raiz em `tmp_path`, perfil falso via variável de ambiente, `debug --uma-vez`). FAIL → implementar → PASS.
- [ ] **Step 2:** Verificação manual registrada no relatório: `install` + `start` como administrador numa raiz de teste, conferir o log e `stop` + `remove`. Commit `feat: serviço do Windows`.

### Task 7: Painel — base, senha do dia e bandeja

**Files:** Create `sincronizador/painel/app.py`, `janela.py`, `login.py`, `bandeja.py`, `sincronizador/painel/__main__.py`; Test `tests/painel/test_base.py`

**Interfaces — Produces:** `JanelaPrincipal(raiz: Path)` (MegUI: título `MaxSync · <perfil>`, abas Sincronização, Correspondência, Regras, Histórico, Conexão, rodapé `Próxima sincronização às HH:MM · N cadastros alterados no último ciclo` e a versão); `perfil_atual() -> str | None`, sinal `perfil_trocado(str)`. `DialogoSenha.pedir(parent, hoje) -> bool`. `Bandeja.estado(resultados, servico) -> str` (`ok`|`aviso`|`erro`|`parado`); menu `Abrir painel`, `Sincronizar agora`, `Sair` (sem senha). Abrir painel pede a senha do dia uma vez por sessão do painel.

- [ ] **Step 1:** Testes: `test_senha_errada_nao_abre`, `test_senha_do_dia_abre`, `test_estado_da_bandeja` (erro > aviso > ok; serviço parado → `parado`), `test_rodape_com_proxima_execucao`. FAIL → implementar → PASS. Commit `feat: painel, senha do dia e bandeja`.

### Task 8: Aba Conexão

**Files:** Create `sincronizador/painel/aba_conexao.py`; Test `tests/painel/test_conexao.py`

**Interfaces — Consumes:** `TIPOS`, `Perfil`, `salvar_perfil`, `credencial`, `adotar`, `estado_servico`. **Produces:** formulário gerado dos `CampoConexao` do destino do preset escolhido; `Testar conexão` (abre e fecha a sessão; mensagem de sucesso/erro sem senha); `Salvar` (senha nova protegida com `proteger`; senha vazia mantém a atual); `Novo perfil`; `Adotar banco em uso` (confirmação, roda `adotar` numa thread, mostra a contagem); estado do serviço com `Iniciar`/`Parar` (`win32serviceutil`). Origem em servidor de banco que não seja `localhost` → aviso "Executar fora do servidor não é recomendado.".

- [ ] **Step 1:** Testes com destino falso: `test_campos_vem_do_tipo_de_destino`, `test_salvar_nao_grava_senha_em_texto` (procura a senha em todos os arquivos da pasta do perfil), `test_senha_vazia_mantem_a_atual`, `test_perfil_antigo_convertido_ao_salvar`, `test_testar_conexao_mostra_erro_sem_senha`. FAIL → implementar → PASS. Commit `feat: aba Conexão`.

### Task 9: Aba Sincronização

**Files:** Create `sincronizador/painel/aba_sincronizacao.py`, `sincronizador/painel/trabalho.py`; Test `tests/painel/test_sincronizacao.py`

**Interfaces — Produces:** um cartão por entidade a partir de `ultimos_resultados()` (última execução, lidos, alterados, incluídos/atualizados/excluídos, até 5 avisos + "ver todos", erro); intervalo (minutos) e interruptor "Sincronização automática" gravados no perfil (`intervalo_min`, `ativo`) + pedido `recarregar`; ação primária `Sincronizar agora` (pedido `sincronizar`), `Simular`, `Conferência completa`; cartão com ciclo interrompido mostra `Religar sem recuperar` (confirmação; `estado.limpar_gravando`). `trabalho.rodar_ciclo_no_painel(sinc, **opcoes)` em `QThread` quando `estado_servico() != 'rodando'`. Atualiza a cada 2 s.

- [ ] **Step 1:** Testes: `test_cartoes_dos_resultados`, `test_sincronizar_agora_grava_pedido`, `test_servico_parado_roda_no_painel` (Sincronizador falso; cartão atualizado ao fim), `test_automatico_desligado_grava_perfil`, `test_religar_pede_confirmacao`. FAIL → implementar → PASS. Commit `feat: aba Sincronização`.

### Task 10: Aba Histórico

**Files:** Create `sincronizador/painel/aba_historico.py`; Test `tests/painel/test_historico.py`

**Interfaces — Produces:** `ModeloHistorico(estado, tamanho_pagina=200)` (`QAbstractTableModel`, colunas Quando, Ciclo, Cadastro, Tabela, Registro, Campo, Antes, Depois; `fetchMore` pelo `deslocamento`); busca com espera de 300 ms; números no formato brasileiro (`numero()` da linha de comando, movido para `sincronizador/formato.py`).

- [ ] **Step 1:** Testes: `test_primeira_pagina`, `test_rolar_busca_mais`, `test_busca_filtra_no_sql`, `test_decimal_formatado`. FAIL → implementar → PASS. Commit `feat: aba Histórico`.

### Task 11: Aba Correspondência

**Files:** Create `sincronizador/motor/exemplos.py`, `sincronizador/painel/aba_correspondencia.py`; Modify `sincronizador/motor/mapeamento.py` (`ajustes_de(preset_padrao, preset_atual) -> dict`); Test `tests/test_exemplos.py`, `tests/painel/test_correspondencia.py`

**Interfaces — Produces:**
- `exemplos(preset, ent: str, origem, sessao, estado, n: int = 3) -> list[dict]` — para os `n` primeiros registros da origem que já têm ID no estado: `{'chave', 'origem': {campo: valor}, 'convertido': {destino: valor}, 'destino': {destino: valor}}` (destino lido por `sessao.ler`; só leitura).
- Grade por entidade: Origem, Destino, Conversão (+ parâmetros), Regra (`Origem prevalece`, `Só preenche vazio`, `Só na inclusão`), Ligado, e as três colunas de exemplo (origem → convertido → destino atual). Campo calculado mostra "calculado pelo preset" e só permite regra e ligado. Edição grava em `perfil.ajustes['entidades'][ent]['campos'][destino]` + pedido `recarregar`; `Restaurar padrão` por linha e por cadastro remove o ajuste. Alterar exige a senha do dia já informada na sessão.

- [ ] **Step 1:** Testes: `test_exemplos_de_produto` (SessaoMemoria + DBF de teste), `test_exemplos_sem_estado_lista_vazia`, `test_editar_regra_grava_ajuste`, `test_restaurar_padrao_remove_ajuste`, `test_campo_calculado_so_regra_e_ligado`, `test_ajuste_muda_o_proximo_ciclo` (preço `so_inclusao` não atualiza). FAIL → implementar → PASS. Commit `feat: aba Correspondência`.

### Task 12: Aba Regras

**Files:** Create `sincronizador/painel/aba_regras.py`; Modify `presets/autosys_autopecas/preset.json` (`"parametros_tela"`); Test `tests/painel/test_regras.py`

**Interfaces — Produces:** `preset.json` ganha `"parametros_tela": {nome: {"rotulo": str, "tipo": "sim_nao"|"texto"|"numero"|"lista", "ajuda": str, "opcoes": [...]}}` para cada parâmetro que o usuário pode mexer (separador da referência, ignorar zeros do código de barras, casar pessoa pelo nome, Autosys vazio apaga o destino, formato do código do suplente — os pontos "Note" de `docs/entrega/decisoes-motor.md` que o preset já expõe como parâmetro). Formulário gerado; grava em `perfil.ajustes['parametros']`. Parâmetro sem descrição não aparece.

- [ ] **Step 1:** Testes: `test_formulario_dos_parametros_tela`, `test_salvar_grava_ajuste`, `test_parametro_sem_descricao_nao_aparece`. FAIL → implementar → PASS. Se um ponto "Note" não for parâmetro do preset hoje, `Ruling` no ledger (não muda o motor nesta tarefa). Commit `feat: aba Regras`.

### Task 13: Empacotamento e instalador

**Files:** Create `ferramentas/empacotar.py`, `ferramentas/MaxSync.spec`, `ferramentas/MaxSyncServico.spec`, `instalador/maxsync.iss`; Test `tests/test_empacotar.py`

**Interfaces — Produces:** `python ferramentas/empacotar.py` gera `_chave_build.py`, roda o PyInstaller (`MaxSync.exe` janela, `MaxSyncServico.exe` console, presets ao lado) e o Inno Setup (`ISCC`), saída `dist/MaxSync-<versão>-instalador.exe`. O instalador: pasta fixa `C:\MaxSync`; `icacls C:\MaxSync\perfis /inheritance:r /grant:r *S-1-5-32-544:(OI)(CI)F *S-1-5-18:(OI)(CI)F`; página pedindo a conta do serviço (padrão: usuário atual administrador) e a senha; `MaxSyncServico.exe install` com essa conta + `start`; atalho do painel na pasta Inicializar. Desinstalar para e remove o serviço e mantém `perfis\`.

- [ ] **Step 1:** Teste `test_chave_build_gerada_e_diferente` (duas gerações, chaves diferentes, 32 bytes). FAIL → implementar → PASS.
- [ ] **Step 2:** Rodar `empacotar.py`; verificação manual registrada no relatório (máquina de teste ou a própria, raiz real `C:\MaxSync`): instalar, painel abre com a senha do dia, serviço sincroniza uma cópia `SINC_TESTE_` do banco no intervalo sem login, procurar a senha do banco em texto em `C:\MaxSync` (nada), desinstalar. Commit `feat: empacotamento e instalador do MaxSync`.

### Task 14: Aceitação

- [ ] Conferir `get_usage` (teto 45%). Rodar a suíte unitária e `pytest -m integracao`; nenhum `SINC_TESTE_*` sobrando.
- [ ] Percorrer os critérios da seção 8 do spec e registrar a evidência de cada um no relatório; atualizar `docs/entrega/decisoes-motor.md` → `docs/entrega/decisoes.md` com as rulings deste plano. Commit `docs: aceitação do MaxSync`.
