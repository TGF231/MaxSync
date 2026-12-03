# Sincronizador UpSystem — design

Data: 03/12/2026. Primeiro preset: **Autosys Autopeças** (cliente piloto: Mirante).

## 1. Intenção

O UpSystem está em teste de implantação em clientes que continuam trabalhando no sistema antigo (hoje o Autosys).
Enquanto os dois rodam em paralelo, o cadastro do UpSystem precisa acompanhar o do sistema antigo sem
migração refeita e sem SQL gerado à mão a cada exportação. O mesmo programa faz a migração inicial
(primeira sincronização num banco limpo) e as sincronizações seguintes.

Vai ser usado em outros clientes e outros sistemas de origem. O Autosys muda de estrutura conforme o ramo
(varejo, farmácia, posto, autopeças); cada combinação sistema + ramo é um **preset**.

## 2. Objetivos

- Ler o sistema de origem (DBFs do Autosys) e o banco do UpSystem (Firebird 5) escolhidos na tela.
- Sincronizar sob demanda (botão) e automaticamente a cada X minutos.
- Levar só cadastro: produtos (descrição, preços, tributação, códigos de barras/referências, localização,
  similares/suplentes, códigos por fornecedor), marcas, grupos, unidades, fornecedores e clientes.
- Processar cada cadastro em paralelo, ler só o que mudou desde a última sincronização daquele cadastro
  (pela data de alteração do registro) e gravar só quando algum campo mudou de fato.
- Correspondência de campos configurável na tela, campo a campo: o que sincroniza, com que conversão e
  com que regra de prevalência.
- Regras que não são campo a campo (suplentes, códigos de barras x código interno, pessoa cliente+fornecedor)
  como chaves de liga/desliga com parâmetros.
- Migração inicial pelo mesmo motor, com o mesmo resultado que o `migrador.py` do Mirante produz hoje
  (as conferências dele são o critério de aceitação).
- Simulação: mostrar o que mudaria sem gravar.
- Histórico do que foi alterado (registro, campo, antes, depois, quando).

## 3. Fora do escopo (não-objetivos)

- Estoque, movimentação, vendas, financeiro, fiscal emitido.
- Sentido UpSystem → origem. A origem nunca é escrita.
- Excluir registro no UpSystem. Registro que some da origem vai para o relatório; inativação vem do campo
  de status da origem, como qualquer outro campo.
- Rodar como serviço do Windows agora (o motor nasce separado da tela para permitir isso depois).

## 4. O que tornaria o resultado um fracasso mesmo funcionando

- Sobrescrever em silêncio um campo que, pela configuração, é do UpSystem.
- Ler e comparar todas as tabelas inteiras a cada ciclo.
- Gravar (e disparar auditoria/gatilhos do UpSystem) quando nada mudou.
- Travar ou corromper os DBFs em uso pelo Autosys.
- Duplicar cadastro (produto, pessoa) por não reconhecer o que já existe.

## 5. Restrições

- Windows. Python 3.15 em ambiente isolado (pyenv-win + venv do projeto), nunca no Python global.
- Interface em PySide6 com o design system **MegUI** (kit `pyside6/megui/` do artifact; nove leis; tokens;
  textos em português, sem "você", caixa de frase).
- Firebird 5 (porta configurável, padrão 3050), conexão WIN1252; DDL do UpSystem em
  `C:\Users\User\Desktop\04-UPSYSTEM\SQL\ddl-upsystem.sql` (487 tabelas).
- DBFs do Autosys estão em uso: leitura apenas, sem lock exclusivo; registro lido pela metade é relido no ciclo
  seguinte.
- Senha do banco nunca em texto puro no disco (proteção do Windows, DPAPI).
- Entrega: um .exe (PyInstaller) que fica na bandeja do Windows.

## 6. Caminhos considerados

| | Como | Troca | Escolha |
|---|---|---|---|
| A | Python + PySide6, motor sem Qt separado da tela, presets em pasta | reaproveita o migrador já conferido; serviço do Windows fica para depois | **escolhido** |
| B | Delphi, mesmo ecossistema do UpSystem/MultiMigrador | reescrever toda a lógica validada; DBF depende de componente de terceiros | descartado |
| C | Serviço do Windows + app de configuração desde já | instalação pesada para um UpSystem ainda em teste | adiado (A permite) |

## 7. Como funciona

### 7.1 Detecção de mudança (o que já se sabe do Autosys)

Todas as tabelas de cadastro do Autosys têm `DT_UPGRADE` (texto `AAAAMMDDhhmmss`, data/hora da última alteração
do registro): ESTOQUE 16.470/16.470 preenchidos, CLIENTES 1.382/1.382, FORNECED 393/405, PROD_XML 32.907/32.909,
FOR_PROD, MARCAS, GRUPOS, UNIDADES todos. ESTOQUE ainda tem `HASH_REG1`, que mudou em todos os 140 produtos com
preço alterado. `DT_UPGRADE` também muda com movimentação de estoque (3.460 registros mudaram em 3 dias).

Por cadastro, a cada ciclo:
1. **Portão do arquivo:** data e tamanho do DBF iguais aos do último ciclo → nada a fazer, nem abre.
2. **Marca d'água:** só entram registros com `DT_UPGRADE` ≥ última marca daquele cadastro (menos uma margem
   de segurança configurável) ou sem `DT_UPGRADE`.
3. **Impressão digital:** para cada candidato, hash dos campos mapeados e ligados. Igual ao último sincronizado →
   descarta (é o caso das 3.460 alterações só de estoque).
4. **Comparação com o UpSystem:** campo a campo, conforme a regra de prevalência; grava só o que difere.
5. Marca d'água e hashes só avançam depois do COMMIT daquele cadastro.

Conferência completa (ignora portão e marca d'água) sob demanda e numa agenda própria (ex.: 1×/dia), para
pegar registro sem `DT_UPGRADE` e alteração feita no UpSystem.

### 7.2 Paralelismo

Cada cadastro é uma tarefa num pool de threads. Há dependência: unidades, marcas, grupos e endereços →
fornecedores → clientes (podem usar a pessoa do fornecedor) → produtos → listas do produto (tributação, códigos
de barras, localização, similares, códigos por fornecedor). O agendador roda em paralelo o que não depende entre
si e segura o resto. Cada tarefa usa sua própria conexão e sua própria transação; erro numa tarefa faz ROLLBACK
só dela, registra e não avança a marca d'água dela. Ciclo em andamento impede outro ciclo de começar.

### 7.3 Identidade

Registro da origem e do UpSystem são casados por identidade, nunca pela posição:
- produto do Autosys: código do produto; suplente: código do suplente; pessoa: código do Autosys
  (`PES_CODIGO_INTERNO` / marca "Código cliente Autosys" no cadastro do cliente); marca, grupo, endereço,
  unidade: descrição/sigla.
- O mapa identidade → ID do UpSystem fica no estado local do perfil. Na primeira vez num banco já migrado ele é
  montado a partir do próprio banco (mesma lógica de `gerar_atualizacao.py`).
- Produto novo: `PRD_ID` = código do Autosys se livre, senão o próximo livre; `PRD_CODIGO` = código do Autosys se
  não repetir outro código (regra do preset).
- Pessoa nova que já foi cadastrada à mão no UpSystem (mesmo CPF/CNPJ ou mesmo nome) não é duplicada.

### 7.4 Correspondência de campos (configurável)

Uma linha por campo: origem (tabela.campo ou expressão), destino (tabela.campo do UpSystem, escolhido a partir do
DDL), conversão, ligado/desligado e regra:
- **Origem prevalece** — grava sempre que muda na origem (padrão para preço, nome, códigos, documentos de pessoa).
- **Só preenche vazio** — grava se o campo está em branco no UpSystem.
- **Só na inclusão** — grava ao criar o registro e depois não mexe.

Conversões (lista fixa): texto, número, inteiro, código com zeros (n), só dígitos, data, data/hora, sim/não,
de-para (tabela editável), constante. Campo sem correspondência pode ir para a observação (regra do preset).

A tela mostra, para cada linha, exemplos reais lidos da origem e do UpSystem.

### 7.5 Regras do preset (não são campo a campo)

Ligar/desligar e parâmetros na tela; código no módulo do preset. Para Autosys Autopeças, as do migrador atual:
suplentes CONTROLE1..5 → cadastro próprio + similar em estrela; campos que viram códigos de barras e o principal;
código de barras igual ao código interno de outro produto vai para a referência (separador configurável);
códigos que não geram similar; cliente que é fornecedor usa a mesma pessoa; marca por produto definida à mão;
tributação padrão do UpSystem (CSOSN pelo CST, modalidades de BC, enquadramento de IPI); textos sem
correspondência vão para a observação.

### 7.6 Presets e perfis

- `presets/<sistema>_<ramo>/`: descrição da origem (tabelas, chave, campo de alteração), mapeamento padrão,
  de-paras e o módulo de regras. Um preset pode herdar de outro (`autosys_farmacia` herda de `autosys_base`).
- `perfis/<cliente>/`: caminho da origem, banco do UpSystem, credencial protegida, preset, ajustes feitos na tela
  sobre o preset, intervalo, e o estado (SQLite: marcas d'água, hashes, mapa de identidade, histórico).

### 7.7 Tela (MegUI)

Janela padrão MegUI (barra de título com nome do app e o perfil em uso → abas → conteúdo → rodapé) e ícone na
bandeja do Windows.

- **Sincronização:** um cartão por cadastro (última execução, registros lidos/alterados, erro); intervalo;
  interruptor de sincronização automática; **Sincronizar agora** como ação primária; botões de simular e de
  conferência completa.
- **Correspondência:** grade por cadastro, como em 7.4.
- **Regras:** chaves e parâmetros de 7.5.
- **Histórico:** tabela de alterações com busca (registro, campo, antes, depois, quando, ciclo).
- **Conexão:** perfil, preset, pasta da origem, banco do UpSystem, usuário e senha, testar conexão.
- Rodapé: estado (`Próxima sincronização às 14:30 · 3 cadastros alterados no último ciclo`), versão.

## 8. Critérios de aceitação

- Migração inicial num banco limpo pelo motor, com o preset Autosys Autopeças, passa nas conferências do
  `migrador.py` (contagens, somas, códigos, textos, campo a campo).
- Sobre o banco em uso do Mirante, o primeiro ciclo produz o mesmo efeito do `atualizacao_2026-12-03.sql`
  (exceto estoque) e o ciclo seguinte, sem mudança na origem, não grava nada.
- Alterar um preço no Autosys aparece no UpSystem no ciclo seguinte, só naquele produto e campo.
- Campo marcado como "só na inclusão" alterado no UpSystem não volta ao valor da origem.

## 9. Decisões tomadas sem consulta (conferir)

- Padrão das regras no preset Autosys Autopeças: **origem prevalece** em descrição, preços, códigos/referências,
  NCM/CEST, status, marca, grupo, unidade, fornecedor, nome e documentos de pessoa, endereço e contato;
  **só na inclusão** em tipo de produto e demais campos de tributação (o UpSystem ajusta durante os testes);
  **só preenche vazio** em observação e aplicação. Tudo editável na tela.
- Intervalo padrão de 5 minutos; conferência completa diária às 12:00 (horário configurável) e no botão.
- `FOR_PROD` (fornecedores por produto, 34 mil registros) não entra no mapeamento padrão da v1; fica disponível
  para ligar.
- Nome do aplicativo: **Sincronizador UpSystem**; projeto em `C:\Users\User\Documents\Github\SincronizadorUpSystem`.
- O app só sincroniza aberto (na bandeja), com alguém logado no Windows.

## 10. Fica para quem construir

Estrutura de pacotes, formato dos arquivos de preset, leitura rápida de DBF (só o campo de alteração antes do
registro inteiro), biblioteca de agendamento, layout fino das telas dentro do MegUI, testes.
