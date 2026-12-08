# Defeitos da interface (diagnóstico 2026-12-08)

Capturas feitas com o painel montado como o `app.py` monta (perfil de teste), 1200×760, claro e escuro, todas as abas.

| # | Defeito relatado | Onde aparece | Causa (código) | Correção decidida |
|---|---|---|---|---|
| 1 | Janela não personalizada | A primeira janela que o usuário vê, a de senha (`DialogoSenha`), e as caixas de confirmação/aviso (`QMessageBox` em `aba_conexao.py` e `aba_sincronizacao.py`) usam a moldura do Windows. A janela principal já é sem moldura. | `login.py:10` é `QDialog` comum; `QMessageBox` nativo | Kit ganha `DialogoMegUI` (sem moldura, barra própria só com fechar, arrastável) e `perguntar()`/`avisar()`; login e as caixas passam a usá-los |
| 2 | Sem ícone | Janela, barra de tarefas, EXEs e instalador | `windowIcon()` nulo; spec e `.iss` sem ícone | Task 3 do plano |
| 3 | Botão de tema | Não existe | — | Task 2 do plano |
| 4 | Margens | (a) conteúdo das abas começa em x=24 e as abas/título em x=16; (b) aba Conexão: o botão flutuante Salvar cobre Iniciar/Parar do serviço; (c) aba Regras: rótulo longo cortado em cima e embaixo ("Ignorar zeros à esquerda…") e coluna de rótulos estreita | (a) `aba.py:17` usa `esp(6)` e a faixa de abas `esp(4)`; (b) aba Conexão sem rolagem e sem `reservaFim`; (c) rótulo com quebra dentro de linha de altura fixa do formulário | (a) margem lateral única `esp(4)` em barra, abas e conteúdo; (b) Conexão dentro de rolagem com `reservaFim`; (c) rótulos sem altura fixa, alinhados ao topo do campo |
| 5 | Animações quebrando o layout | Trocar de aba desloca as abas vizinhas em 1px (a aba ativa fica 1px mais larga ao ganhar negrito) | `tema.py:263` muda o peso da fonte em `:selected` | Largura da aba calculada pelo texto em negrito para todas (o rótulo não muda a largura ao ser selecionado) |

Não há `QPropertyAnimation` no painel; o salto visto é o do item 5. Se o usuário vir outro movimento, registrar aqui.

## Situação após a fase 1 (branch `v2-interface`)

| # | Situação | Commit |
|---|---|---|
| 1 | Resolvido: `DialogoMegUI`, `perguntar()`, `avisar()` no kit; nenhum `QMessageBox` no painel | fix(megui): diálogos sem moldura nativa |
| 2 | Resolvido: marca desenhada pelos tokens (`painel/marca.py`), `.ico` gerado no build | feat: ícone do MaxSync |
| 3 | Resolvido: lua/sol antes do minimizar, tema salvo em QSettings | feat(megui): botão de tema |
| 4 | Resolvido: margem lateral `esp(4)`, Conexão com rolagem e botões do serviço junto do estado, rótulos das Regras inteiros | fix(painel): margens |
| 5 | Resolvido: `FaixaAbas` com largura fixa pelo negrito | fix(megui): aba selecionada |
