# MaxSync v2 — Fase 1: interface MegUI corrigida — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deixar o painel do MaxSync no padrão MegUI: janela com barra própria, ícone, botão de tema antes do minimizar, margens certas e nada saltando na tela.

**Architecture:** O que é da janela (barra, botão de tema, ícone) entra no kit `sincronizador/painel/megui/`; o painel só usa. Margens e saltos são corrigidos onde a causa estiver, depois de vista na tela (Task 1). Tema escolhido persiste em `QSettings`.

**Tech Stack:** Python 3.15.2 no `.venv`, PySide6 6.12.1, pytest-qt, PyInstaller, Inno Setup 7.

**Spec:** `docs/superpowers/specs/2026-12-08-maxsync-v2-design.md` (seção Fase 1). A Fase 2 terá plano próprio.

## Global Constraints

- Nenhuma cor, medida, duração ou fonte à mão: só `tema.esp()`, `tema.px()`, `LAYOUT`, paleta de `tema.atual()`. Valor novo entra nos tokens.
- Texto em português do Brasil, caixa de frase, sem "você".
- Rótulo/tooltip de todo botão da barra (acessibilidade): "Tema escuro" / "Tema claro", "Minimizar", "Maximizar", "Fechar".
- Python só no `.venv` do projeto. Commits terminam com `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Sem push.
- Aceite visual: painel e galeria em claro e escuro, maximizado e restaurado.

## Review Focus

- Trocar de tema com a janela maximizada: barra, botões e ícones repintam; nada fica com a cor do tema anterior.
- Abrir o painel pela tarefa de logon (sem `--abrir`) e pela bandeja: mesma janela, mesmo tema salvo.
- Tela com escala 125%/150%: botões da barra não se sobrepõem ao título; ícone nítido.
- Janela restaurada pequena (largura mínima): barra não corta o botão de fechar.
- `MEGUI_BARRA_NATIVA=1`: botão de tema continua acessível (vai para a barra mesmo com moldura nativa).

---

### Task 1: Diagnóstico na tela

**Files:**
- Create: `docs/entrega/defeitos-interface.md`

- [ ] **Step 1:** Abrir `python -m sincronizador.painel --abrir` e `python -m sincronizador.painel.megui.exemplo` (com `.venv`), capturar tela em claro e escuro, restaurado e maximizado, trocando todas as abas.
- [ ] **Step 2:** Para cada defeito relatado (janela não personalizada, sem ícone, margens, animações quebrando layout) registrar em `defeitos-interface.md`: onde aparece, captura, causa no código (arquivo:linha) e correção decidida. Defeito não reproduzido vira `Ruling:` no ledger com a pergunta ao usuário no fim.
- [ ] **Step 3:** Commit `docs: registro de defeitos da interface`.

### Task 2: Botão de tema na barra (kit)

**Files:**
- Modify: `sincronizador/painel/megui/janela.py` (`BotaoJanela`, `BarraTitulo`, `JanelaMegUI`)
- Modify: `sincronizador/painel/app.py`
- Test: `tests/painel/test_janela_megui.py` (criar se não existir)

**Interfaces:**
- Produces: `criar_janela_para_teste()` em `tests/painel/conftest.py` — monta a janela do painel como `app.py` monta (perfil de teste em `tmp_path`), usada pelas Tasks 3–6; `AreaConteudo.pagina_atual() -> QWidget` (criar se não existir).
- Produces: `BotaoJanela(tipo="tema", ...)` pinta lua (tema claro ativo) ou sol (escuro ativo); `JanelaMegUI.alternar_tema() -> None`; sinal `JanelaMegUI.tema_trocado = Signal(bool)` (True = escuro).

- [ ] **Step 1: Testes que falham**

```python
def test_botao_tema_vem_antes_do_minimizar(qtbot):
    j = JanelaMegUI('MaxSync', '0.1.0'); qtbot.addWidget(j)
    assert [b.tipo for b in j.barra.botoes] == ['tema', 'minimizar', 'maximizar', 'fechar']

def test_alternar_tema_troca_e_avisa(qtbot):
    j = JanelaMegUI('MaxSync', '0.1.0'); qtbot.addWidget(j)
    with qtbot.waitSignal(j.tema_trocado) as s:
        j.barra.botoes[0].click()
    assert s.args == [True] and tema.e_escuro()
    assert j.barra.botoes[0].toolTip() == 'Tema claro'

def test_botao_tema_existe_com_barra_nativa(qtbot, monkeypatch):
    monkeypatch.setenv('MEGUI_BARRA_NATIVA', '1')
    j = JanelaMegUI('MaxSync', '0.1.0'); qtbot.addWidget(j)
    assert [b.tipo for b in j.barra.botoes] == ['tema']
```

- [ ] **Step 2:** `.venv/Scripts/python -m pytest tests/painel/test_janela_megui.py -q` → FAIL.
- [ ] **Step 3:** Implementar. `BotaoJanela` guarda `self.tipo`; o desenho de sol/lua segue o traço dos outros botões (mesma caneta, mesmo meio-lado). `alternar_tema` chama `aplicar_tema(not tema.e_escuro())`, atualiza tooltip e emite `tema_trocado`.
- [ ] **Step 4:** Em `app.py`: ler `QSettings('MaxSync', 'painel').value('tema/escuro', False)` com `tema.como_bool`, passar a `tema.iniciar(app, escuro)` e `janela.aplicar_tema(escuro)`; gravar em `tema_trocado`. Teste `test_tema_salvo_volta_na_abertura` (QSettings apontado para `tmp_path` via `QSettings.setPath` + formato Ini).
- [ ] **Step 5:** Testes passam; commit `feat(megui): botão de tema na barra, salvo entre aberturas`.

### Task 3: Ícone do MaxSync

**Files:**
- Create: `ferramentas/gerar_icone.py`, `sincronizador/painel/recursos/maxsync.ico`, `sincronizador/painel/recursos/maxsync.png`
- Modify: `sincronizador/painel/app.py`, `sincronizador/painel/bandeja.py`, `ferramentas/MaxSync.spec`, `instalador/maxsync.iss`
- Test: `tests/test_icone.py`

**Interfaces:**
- Produces: `gerar_icone.gerar(destino: Path) -> list[int]` (lados gravados); `raiz.icone_app() -> Path` (no EXE congelado, ao lado do executável, como `pastas_presets`).

- [ ] **Step 1: Testes que falham**

```python
def test_icone_tem_todos_os_tamanhos(tmp_path):
    assert gerar_icone.gerar(tmp_path / 'm.ico') == [16, 24, 32, 48, 64, 128, 256]

def test_janela_e_bandeja_usam_o_icone(qtbot):
    j = criar_janela_para_teste(); qtbot.addWidget(j)   # mesma fábrica que app.py usa
    assert not j.windowIcon().isNull()
```

- [ ] **Step 2:** Rodar → FAIL.
- [ ] **Step 3:** Desenho: quadrado com raio de cartão, fundo `megui-accent`, monograma "M" na fonte Inter do kit em `ink` do tema escuro; cores e raio só dos tokens. `app.setWindowIcon`; bandeja compõe o selo de estado sobre esse ícone. Spec: `icon=` nos dois EXEs; `.iss`: `SetupIconFile` e `UninstallDisplayIcon`. Recursos entram em `datas` do spec.
- [ ] **Step 4:** Testes passam; commit `feat: ícone do MaxSync na janela, bandeja, EXEs e instalador`.

### Task 4: Janela personalizada

**Files:** conforme causa registrada na Task 1 (`megui/janela.py`, `app.py`, `login.py`).

- [ ] **Step 1: Teste que falha** reproduzindo a causa da Task 1. Mínimo:

```python
def test_janela_do_painel_sem_moldura_nativa(qtbot, monkeypatch):
    monkeypatch.delenv('MEGUI_BARRA_NATIVA', raising=False)
    j = criar_janela_para_teste(); qtbot.addWidget(j)
    assert j.windowFlags() & Qt.WindowType.FramelessWindowHint
    assert len(j.barra.botoes) == 4
```

  Se a causa for outra janela (login, diálogos) com moldura nativa, o teste cobre essa janela também.
- [ ] **Step 2:** FAIL → corrigir na causa → PASS. Redimensionar pelas bordas e arrastar pela barra continuam funcionando (conferir na tela). Commit `fix(megui): ...` com a causa no texto.

### Task 5: Margens

**Files:** conforme Task 1 (`painel/aba.py`, `aba_*.py`, `megui/janela.py`).

- [ ] **Step 1: Teste que falha** por defeito registrado, comparando com os tokens. Base:

```python
def test_margens_das_abas_seguem_os_tokens(qtbot):
    j = criar_janela_para_teste(); qtbot.addWidget(j); j.resize(1200, 800); j.show()
    for i in range(j.abas.count()):
        j.abas.setCurrentIndex(i)
        m = j.area.pagina_atual().layout().contentsMargins()
        assert (m.left(), m.right()) == (tema.esp(6), tema.esp(6))
```

  e, para a ação flutuante, que o último campo visível fica acima de `LAYOUT['acaoFlutuante']['reservaFim']`.
- [ ] **Step 2:** FAIL → corrigir → PASS → conferir em claro/escuro → commit `fix(painel): margens pelos tokens`.

### Task 6: Animações sem salto de layout

**Files:** conforme Task 1.

- [ ] **Step 1: Teste que falha**: trocar aba, abrir/fechar cartão e passar o mouse na ação primária não muda a geometria dos vizinhos.

```python
def test_trocar_aba_nao_mexe_na_area(qtbot):
    j = criar_janela_para_teste(); qtbot.addWidget(j); j.resize(1200, 800); j.show()
    antes = j.area.geometry()
    for i in [1, 0, 2, 0]:
        j.abas.setCurrentIndex(i); qtbot.wait(LAYOUT_MOVIMENTO_MAX_MS)
        assert j.area.geometry() == antes
```

  (`LAYOUT_MOVIMENTO_MAX_MS` = maior duração de movimento dos tokens.) Regra MegUI: movimento só confirma — efeito visual (sombra, brilho, subida) não pode alterar `sizeHint` nem posição de layout; use `QGraphicsEffect`/pintura, nunca margem animada.
- [ ] **Step 2:** FAIL → corrigir → PASS → commit `fix(megui): movimento sem mexer no layout`.

### Task 7: Fechamento

- [ ] **Step 1:** `.venv/Scripts/python -m pytest -q` (unidade) → tudo verde; integração do pacote: `pytest tests/test_empacotado.py -q`.
- [ ] **Step 2:** `python ferramentas/empacotar.py` → `dist/MaxSync-0.1.0-instalador.exe`; conferir ícone no EXE e no instalador.
- [ ] **Step 3:** Capturas finais (claro/escuro, restaurado/maximizado) anexadas a `defeitos-interface.md` com cada defeito marcado como resolvido; commit `docs: interface conferida`.
