# MaxSync — serviço do Windows e painel (design)

Data: 07/12/2026. Continua `2026-12-03-sincronizador-design.md` (motor pronto e mesclado no `main`).

## 1. Intenção

O motor sincroniza cadastros de um sistema de origem (hoje Autosys DBF) para um destino (hoje UpSystem/Firebird 5)
pela linha de comando. Falta o produto que o técnico instala no cliente e esquece: um **serviço do Windows** que
sincroniza sozinho, mesmo sem ninguém logado (clientes com Windows Server), e um **painel** para configurar,
acompanhar e ajustar a correspondência — o nome do produto é **MaxSync**.

## 2. Objetivos

- Serviço do Windows que roda os ciclos no intervalo do perfil e a conferência diária, para cada perfil ativo.
- Painel PySide6 com MegUI e ícone na bandeja: as cinco abas da seção 6, escopo completo desde a primeira entrega
  (inclui Correspondência e Regras).
- Instalador que coloca tudo em `C:\MaxSync\` e registra o serviço.
- Destino não é obrigatoriamente o UpSystem: a tela e os textos falam de "destino"; o tipo vem do preset.

## 3. Não objetivos

- Novos tipos de origem ou destino (o desenho os acomoda; não entram agora).
- Estoque (continua fora, como no motor).
- Atualização automática do MaxSync.

## 4. Anti-objetivos

- Senha do banco legível no disco.
- Serviço e painel gravando ao mesmo tempo no mesmo destino (a trava por perfil do motor continua valendo).
- Ação sensível (conexão, senha, preset, correspondência, regras) sem a senha do dia.

## 5. Restrições e decisões do usuário

- Nome **MaxSync**; instalação e perfis em `C:\MaxSync\` (`perfis\<cliente>\`).
- Serviço roda com a conta de administrador: o usuário admin num PC comum, `Administrator` num Windows Server.
- Origem DBF: o MaxSync roda sempre na máquina dos DBFs (pasta local). Origem em servidor de banco (Firebird,
  SQL Server, MySQL...) pode estar em outra máquina; a tela avisa que não é recomendado.
- **Senha de acesso do painel = senha do dia**, pela fórmula `(30676 × mês × dia) + ano` (data local; 07/12/2026 →
  2578810). Aceita também a de ontem e a de amanhã (virada de dia/fuso). A fórmula fica no código como foi dada.
- Senha do banco cifrada com uma chave gerada na geração do instalador (pedido do usuário).
- Escopo B (tudo de uma vez); caminho 3 (serviço + painel), por haver clientes com Windows Server.
- Uso: não passar de 45% do limite semanal durante a execução do plano.

## 6. Caminhos considerados

| | Como | Troca | Escolha |
|---|---|---|---|
| 1 | Motor dentro do painel, sem serviço | simples; só sincroniza com alguém logado | descartado: Windows Server |
| 2 | Painel chamando a linha de comando | isola falhas; duplica caminhos para a correspondência | descartado |
| 3 | Serviço do Windows + painel de configuração | instalação com serviço; sincroniza sem login | **escolhido** |

## 7. Desenho

### 7.1 Peças

```
C:\MaxSync\
  MaxSync.exe          painel (bandeja), PySide6 + MegUI
  MaxSyncServico.exe   serviço do Windows (pywin32), um processo, um ciclo por perfil ativo
  presets\             <origem>__<destino>; o nome antigo (autosys_autopecas) continua aceito
  perfis\<cliente>\    perfil.json, estado.sqlite, ciclo.lock
```

- O serviço usa o `Sincronizador` do motor (o mesmo da linha de comando), um por perfil ativo, com temporizador
  pelo `intervalo_min` e a conferência diária já existente.
- **Pedidos do painel ao serviço**: tabela `pedido` no `estado.sqlite` do perfil (`sincronizar`, `simular`,
  `completa`, `recarregar_perfil`), lida pelo serviço a cada 5 s; o resultado volta para o estado. O painel lê
  estado, resultados e histórico direto do SQLite (WAL). Serviço parado: o painel diz isso e oferece rodar o
  ciclo nele mesmo (a trava por perfil impede ciclo duplo).
- Pacote Python continua `sincronizador` (decisão minha: evita renomear o motor testado); executáveis, serviço,
  janela e instalador se chamam MaxSync.

### 7.2 Senha do banco

Cifrada com a chave do instalador e, por cima, com a proteção do Windows vinculada à máquina (DPAPI escopo de
máquina), para o serviço (outra conta/sessão) conseguir ler e o perfil copiado para outra máquina não abrir.
Pasta `C:\MaxSync\perfis` com acesso só de Administradores e SYSTEM. Perfis já criados pela linha de comando
(DPAPI do usuário) são convertidos ao abrir no painel, com a senha do dia. *(A chave do instalador sozinha seria
extraível do executável; a camada da máquina é decisão minha — conferir.)*

### 7.3 Painel (MegUI)

Esqueleto MegUI: barra de título `MaxSync · <perfil>` → abas → conteúdo com a ação primária flutuante → rodapé.
Ao abrir pede a senha do dia; o ícone da bandeja mostra o estado (verde ok, âmbar aviso, vermelho erro, cinza
serviço parado) e o menu "Abrir painel", "Sincronizar agora", "Sair" sem senha (operação não sensível).
Seletor de perfil na barra; "Novo perfil".

- **Sincronização**: estado do serviço; intervalo; chave de sincronização automática; um cartão por cadastro
  (última execução, lidos, alterados, incluídos/atualizados/excluídos, avisos, erro). Ação primária
  **Sincronizar agora**; ao lado **Simular** e **Conferência completa**. Ciclo interrompido aparece no cartão
  com o botão do `--religar` (pede confirmação).
- **Correspondência**: seletor de cadastro → grade (origem, destino, conversão e parâmetros, regra, ligado).
  Cada linha mostra 3 exemplos reais: valor na origem, valor convertido, valor atual no destino (lidos sob
  demanda, só leitura). Editar grava em `perfil.ajustes`; "Restaurar padrão do preset" por linha e por cadastro.
  Campos novos só com destino escolhido da lista de colunas da tabela de destino (`sessao.colunas`).
- **Regras**: as regras do preset com chave e parâmetros (de `preset.json`), em linguagem simples; os pontos
  "Note" de `docs/entrega/decisoes-motor.md` viram opções aqui quando o preset os expõe.
- **Histórico**: tabela com busca (registro, campo, antes, depois, quando, ciclo, cadastro), paginada no SQL.
- **Conexão**: preset (define origem e destino), pasta ou servidor da origem, campos de conexão do destino
  conforme o tipo, usuário e senha, **Testar conexão**, adotar banco em uso (o `--adotar`), estado do serviço
  (instalado, rodando, conta) e iniciar/parar.
- Rodapé: `Próxima sincronização às 14:30 · 3 cadastros alterados no último ciclo` e a versão.

### 7.4 Instalador

Inno Setup: copia para `C:\MaxSync\`, aplica as permissões da pasta `perfis`, pede a conta do serviço (padrão:
o administrador atual) e registra/inicia o serviço; atalho do painel na inicialização do Windows. A chave de
cifra é gerada a cada build do instalador e embutida nos executáveis (perfis entre instalações de builds
diferentes: reconversão com a senha do dia).

## 8. Critérios de aceitação

- Instalado numa máquina limpa, o serviço sincroniza o perfil do Mirante sem ninguém logado, no intervalo.
- O painel não abre sem a senha do dia; aceita a de ontem/amanhã; recusa as demais.
- "Sincronizar agora" no painel roda o ciclo no serviço e o cartão mostra o resultado em até 10 s após o fim.
- Mudar uma regra na Correspondência muda o próximo ciclo só naquele campo (teste com preço).
- A senha do banco não aparece em texto em nenhum arquivo de `C:\MaxSync\`.
- Serviço parado: o painel avisa e consegue rodar o ciclo ele mesmo.

## 9. Fica para quem construir

Layout fino dentro do MegUI (ler o README do artifact), forma do temporizador do serviço, formato dos pedidos,
paginação do histórico, testes da tela (pytest-qt), script do PyInstaller.
