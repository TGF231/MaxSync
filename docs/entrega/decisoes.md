# Sincronizador / MaxSync — decisões tomadas durante a execução

## Motor

Branch `motor`, 40c9a4f..60b214e. Cada linha: decisão — motivo — custo se estiver errada. As linhas "Note" são pontos para o usuário confirmar.

- Ruling: worked on branch motor in the fresh repo instead of a separate worktree — repo was just created with only docs — low cost if wrong
- Ruling: texto_dbf faz strip nas duas pontas como txt() do migrador (brief dizia só à direita) — migrador é a fonte validada — baixo
- Ruling: Task 2 sem evidência RED (testes escritos junto) — revisão confere que os testes afirmam comportamento real — baixo
- Ruling: T5 acrescentou Sessao.fechar() ao contrato — necessário para liberar o .FDB — motor (T6/T8) deve chamar fechar() ao fim de cada sessão — baixo
- Ruling: SessaoMemoria.ler(onde=...) NotImplementedError — motor não deve depender de 'onde' com SessaoMemoria nos testes — baixo
- Ruling: minor 7 de T5 (SessaoMemoria.inserir não detecta chave duplicada) entra no fix — testes do motor (T6+) dependem dela para pegar duplicação, anti-objetivo da spec §4 — baixo
- Ruling: T6 segue task-6-resolucoes.md (desejados_padrao, ID na última coluna de chave_destino, completa marca tudo como alterado, tabela_destino lista fica para T10) — brief deixava em aberto — retrabalho médio em T10 se errado
- Ruling: ratifico desvio da decisão 6 (ID gerado no próprio ciclo sem linha → insere) e da 7 (ctx.id não reusa ID ligado a outra identidade) — protegem contra perda/duplicação — baixo
- Ruling: entram no fix por serem estruturais: minor 1 (falha após commit: manter contadores e erro distinto "destino gravado, estado não atualizado"), minor 2 (reservar sugeridos livres antes de max+1 — T11 exige PRD_ID = código), minor 4 (testes constante em chave composta e ID gerado em desejados), minor 6 (filterwarnings do firebird-driver)
- Ruling: CLI (T14) deve recusar primeiro ciclo em banco com dados sem --adotar — evita duplicação em massa — anotar no dispatch de T13/T14
- Ruling: T7 segue task-7-resolucoes.md (dono = chave_destino[0], pai = depende_de[0], item igual ao desejado vira próprio) — brief deixava em aberto — médio
- Ruling: T7 concern 2 (item próprio apagado pelo usuário e não desejado sai dos próprios) — aceito, protege o item que o usuário recriar — baixo
- Ruling: T7 concern 1 (depois_das_listas não roda quando assinatura igual) — aceito; regra do banco inteiro roda em ciclo com mudança ou completa — T12 confere
- Note p/ revisão final: res.5 (item do usuário igual ao desejado vira próprio) vs restrição "listas só perdem itens que o sincronizador incluiu" — usuário deve confirmar
- Ruling: T8 segue task-8-resolucoes.md (executor de vida longa no Sincronizador, fechar sessão em finally, perfil em SINC_PERFIS ou ./perfis) — médio
- Ruling: T8 extras (raiz keyword-only, ao_terminar em ciclo()) aceitos — úteis à UI — baixo; integração real do agendador fica coberta em T9/T14
- Ruling: minor 2 de T8 (fechar() sem trava contra ciclo em curso) entra no fix — garantia de um ciclo por vez — baixo
- Ruling: erro de abrir_sessao como str(exc): mensagens do firebird-driver não ecoam senha (DSN não contém senha) — aceito; revisão final confere
- Ruling: T9 segue task-9-resolucoes.md; grupos por CODIGO (desvio da spec 7.3, que supunha casar sem estado) — adotar casa por descrição — médio
- Ruling: T9 grupos — GRUPOS.DBF tem CODIGO '001' 3x; migrador cria 3 (2 órfãos), motor cria 1 → IDs de grupo 2 abaixo do alvo. Mantenho identidade CODIGO (órfãos do migrador não servem a nenhum produto) — comparações de T11/T14 traduzem PRD_GRUPO por código/descrição, não por ID cru; T13 adotar deve casar '001' com o grupo que os produtos usam — médio
- Ruling: T9 CIAMEDE (marca criada pelo migrador ao carregar produto 5522) fica para T11 — baixo
- Ruling: T9 corrigiu corrida de carga do fbclient em destino/upsystem.py (código de T5) com teste — aceito, revisor confere
- Ruling: correção genérica no motor — Entidade.leitura_completa (lê a tabela toda quando a assinatura muda; para tabelas pequenas: unidades, marcas, grupos) + aviso para chave_origem repetida (fica o último na ordem do arquivo) — médio
- Ruling: minors 1 (SimpleNamespace(**globals())) e 2 (PMAR_DESCRICAO '' vs NULL inconsistente com migrador) entram no fix — baratos e evitam surpresa em T10–T12
- Ruling: unidades repetidas — motor fica com o último, migrador com o primeiro; descrição só na inclusão e as 4 já existem — aceito, baixo
- Ruling: T10 50 clientes unidos (não 49) — alvo e simulação de 03/12 dão 50; brief usava relatório de 30/11 — aceito
- Ruling: T10 extras do motor (Entidade.id_sugerido, ctx.ids_ligados, marcadores *_unidos, fornecedor não envia vazio sobre pessoa compartilhada) aceitos sob revisão; CLI_OBSERVACAO preenche_vazio — baixo
- Note p/ revisão final/usuário: pessoa cadastrada à mão casada por nome quando um dos lados não tem documento válido pode unir homônimos
- Ruling (3): por nome só quando a pessoa do UpSystem não tem documento válido e não é PES_ID 1; todo vínculo à mão gera aviso (documento ou nome, PES_ID); testes do caminho por nome e da guarda de documentos diferentes — usuário confirma na entrega se quer casar por nome
- Ruling: minor 1 de T10 (proteção depende de PES_CLIENTE do usuário) entra no fix — usar ids_ligados('clientes')
- Note p/ usuário: origem_prevalece com valor vazio no Autosys apaga o que o usuário digitou no UpSystem (registrado no histórico) — confirmar
- Ruling: T11 segue task-11-resolucoes.md (ctx.garantir para marca criada pelo produto, leitura em bloco > 500 identidades, PRD_DT_ULTIMO_LANCAMENTO so_inclusao) — médio
- Ruling: T11 ULT_MOVIM fora de campos_lidos (muda a cada venda; PRD_DT_ULTIMO_LANCAMENTO é so_inclusao) — aceito, coerente com a res. 6 — baixo
- Ruling: T11 concern 3 (suplente não atualiza quando quem o cita muda para outro produto sem mudança) — conferência completa diária corrige — parked p/ revisão final
- Ruling: produto do Autosys sempre fica com PRD_CODIGO = CODIGO (Autosys prevalece em códigos); suplente cujo código colide é recodificado para 'S<ID>' com aviso (motor inclui o suplente nos desejados); usuário confirma o formato na entrega — médio
- Ruling: entram no fix: minor 4 (aviso de suplente órfão), minor 1 (caso tabela única + id sugerido no teste de leitura em bloco), minor 5 (teste: só DT_UPGRADE/ESTOQUE/ULT_MOVIM mudou → 0 gravações)
- Note p/ usuário: produtos novos do Autosys terão PRD_ID ≠ código (IDs 16471–18234 ocupados por suplentes); busca pelo código continua funcionando
- Ruling: S<ID> é reservado ao produto de ID <ID>; quem detém 'S<ID>' sem ser esse produto é recodificado para S<seu ID> (determinístico, estável, IDs únicos); fix round 2 com guarda + teste — barato; se errado, só muda o código de suplentes raros
- Ruling: T11 round 2 — reserva de S<n> restrita a n = ID de suplente (só suplentes são recodificados para S<ID>; 'S9019'/'S8018' do DBF atual mantêm o próprio código e o ALVO segue 0 diferenças) — aceito — baixo
- Ruling: T11 round 2 — recalcular no mesmo ciclo produtos cujo código de barras mudou de dono (necessário p/ 2º ciclo 0 gravações) — aceito — baixo
- Ruling: T12 internos para listas/hook = PRD_CODIGO de todo o UpSystem (inclui manuais), não só espelho+suplentes — lista e hook aplicam a mesma regra; igual no banco limpo — baixo
- Note: T12 concerns 1 (código movido pelo hook p/ referência some no próximo recálculo de produtos) e 2 (alguns casos só na completa diária) vão ao revisor sem pré-julgamento
- Ruling: uma única função código→produto (empresa filtrada; PRD_CODIGO do destino ∪ espelho ∪ suplentes, Autosys vence) usada por _produtos (referência), codigos_barras e hook — substitui a ruling anterior de internos — baixo (igual no banco limpo)
- Ruling: PRD_REFERENCIA (origem_prevalece) preserva os componentes atuais que são código interno de OUTRO produto (o que o hook move); demais componentes digitados à mão seguem a regra origem_prevalece — atende "pode colocar na referência" sem perder o código — médio; usuário confirma na entrega
- Ruling: entram no fix: minor 1 (hook chama remover_proprio ao excluir item próprio), minor 3 (hook indexa por (empresa, PRD_ID)), minor 5 (imports/privados nos testes)
- Ruling: T12 casos que só assentam na completa diária (código deixa de ser interno; produto manual passa a colidir sem mudança no ESTOQUE) — aceito, a completa diária é a rede de segurança — baixo
- Ruling: T13 adotar(preset, origem, sessao, estado) — precisa da origem p/ casar grupos/marcas com GRUPOS/MARCAS.DBF (brief não previa) — baixo
- Ruling: T13 identificação: suplente pela marca SUP + 1º componente da referência (PRD_CODIGO pode ser S<ID>); produto do Autosys por PRD_CODIGO numérico existente no ESTOQUE; grupo '001' → PGRU_ID mais usado pelos produtos com GRUPO '001'; listas sem passo de adoção (regra res.5 da T7) — médio
- Ruling: T13 clientes_unidos também ligados na adoção (evita sobrescrever a pessoa do fornecedor) — aceito — baixo
- Ruling: T14 trava de 1º ciclo via hook do preset regras.banco_em_uso (produto na empresa ou PES_ID>1); --adotar = adotar + ciclo completa; senha só por getpass; códigos de saída 0/1/2/3/4 — baixo
- Ruling: T14 comparação banco-em-uso vs SQL: exclusões só PES_GUID, datas "hoje", IDs substitutos de linhas novas; qualquer outra diferença volta ao controlador — médio
- Ruling: T14 trava = produto na empresa ou pessoa cliente/fornecedor ≠ 1 (DADOS_LIMPO tem pessoas 3 e 4) — aceito — baixo
- Ruling: T14 saldo (PRDE_ESTOQUE/_NF) fora da comparação do teste 1, afirmado 0 — aceito (estoque fora do escopo) — baixo
- Ruling: T14 test 2 — o .sql é comparação de 3 vias (BASE/ALVO/ATUAL) e o motor aplica regras por campo sem a BASE; diferenças esperadas por desenho: (a) campo preenche_vazio com destino não vazio, (b) campo so_inclusao, (c) origem_prevalece sobrescrevendo edição do UpSystem, (d) item de lista do usuário mantido, (e) produto apagado no UpSystem recriado (adotar não distingue apagado de novo), (f) pessoa reaproveitada em vez de CNPJ duplicado. O teste classifica cada diferença pela regra do preset e falha em qualquer fora dessas classes; contagem por classe no relatório — médio; (c) e (e) vão ao usuário na entrega
- Ruling: T14 concern 4 é bug: PEND_PRINCIPAL='S' só quando o dono não tem endereço principal no destino; senão 'N' — fix round
- Ruling: T14 localização — principal do motor excluído no mesmo ciclo não conta — aceito — baixo
- Ruling: T14 classe (e) passa a ser "excluído no UpSystem depois da migração e ainda existente no Autosys → recriado" por identidade (produto, linha de tributo, códigos de barras do produto 2); nova classe (g) "código de barras que colide só com código interno que existe no ALVO e não neste banco" (18080 no produto 6966) — mesma causa: adotar não tem a BASE — baixo
- Note: os 5 casos do código de barras '1' ficam em (c) (referência derivada do Autosys); 7 dos 12 de (c) são edições reais do usuário
- Note: ⚠️ conferido: UpSystem.fechar faz rollback (upsystem.py:133); leitura do ALVO/cópia não grava
- Ruling: entram no fix: minor 1 ((e) por código existente no ALVO), minor 3 (historico com numero()), minor 5 (--simular --adotar não persiste o lote de adoção: identidades só em memória para o ciclo simulado)
- Ruling: C1 recuperação automática (marcador "gravando" por entidade + identificar em modo mescla) em vez de pedir --adotar — médio
- Ruling: I3 completa automática quando a última é mais antiga que conferencia_diaria — baixo
- Ruling: I4 trava de processo por arquivo (msvcrt) + lock_timeout 30 s — baixo
- Ruling: I5 marca d'água limitada à hora local do início da leitura + aviso de datas no futuro — baixo
- Ruling: I6 isolamento por identidade (erro de montagem → pula com aviso; erro de gravação → SAVEPOINT por identidade); NaN/Inf rejeitados; _inteiro arredonda — médio
- Ruling: I7 leitura completa remove do espelho o que sumiu da origem (não apaga cadastro; listas removem os próprios itens) — baixo
- Ruling: M5 raiz padrão dos perfis = <projeto>/perfis (não cwd), SINC_PERFIS sobrepõe — baixo
- Note p/ usuário: confirmar se o UpSystem numera PRD_ID/PES_ID por generator (o motor usa MAX+1, como o migrador)
- Note: usuário confirmou — UpSystem não usa generator para PRD_ID/PES_ID; MAX+1 está correto
- Ruling: sem segunda onda de correção (regra do processo); N1–N5 ficam abertos e vão ao usuário antes do merge, com recomendação de corrigir N1–N3 (pequenos e locais) — alto se o motor for posto em produção sem eles
- Ruling: N4 preset sem identificar mantém o marcador e falha a entidade; nova opção CLI --religar <entidade> limpa por decisão explícita — baixo
- Ruling: N5 conferência completa por entidade (último sucesso + última tentativa; tentativa no máximo a cada 1 h) — baixo
- Ruling: N6 passo de "sumiu da origem" pulado se a leitura foi curta ou se somem > 10% do espelho — baixo

## Serviço e painel (MaxSync)

Branch `maxsync`, a partir de 432e8ec. Mesmo formato.

- Task 1: Ruling: pytest -p no:faulthandler — o faulthandler imprime como fatal a exceção COM 0x8001010d tratada pelo Qt — se mascarar uma queda real, o teste ainda falha pelo código de saída
- Task 2: Ruling: removido test_raiz_padrao_dos_perfis_e_a_do_projeto (agendador) — o spec move a raiz padrão para C:\MaxSync\perfis; coberto por test_raiz_padrao_e_variavel — nenhum
- Task 3: Ruling: DPAPI de máquina por ctypes (módulo credencial já existente), não win32crypt — mesma API, sem dependência nova no motor — nenhum
- Task 4: Ruling: historico mantém limite=500 por padrão (plano dizia 200) — chamadores existentes; o painel passa a página explícita — nenhum
- Task 4: Ruling: acrescentados devolver_pedido e reabrir_pedidos — o pedido que encontra ciclo em andamento volta à fila (Review Focus 1) e o iniciado por um serviço que caiu não fica aberto para sempre — nenhum
- Task 5: Ruling: Nucleo.passo(esperar=False) e uma thread por perfil — um ciclo longo de um perfil não atrasa os outros nem os pedidos; testes usam esperar=True — nenhum
- Task 5: Ruling: Perfil.ativo=False desliga só o ciclo agendado; pedidos do painel rodam — 'Sincronizar agora' com automático desligado deve funcionar — nenhum
- Task 6: Ruling: verificação manual install/start adiada para a Task 13 (instalador) — registrar serviço exige elevação e mexe no sistema fora do repositório; o exe congelado é o que vai para o cliente — se o invólucro falhar só aparece na Task 13
- Task 7: Ruling: numero()/qtd movidos para sincronizador/formato.py já na Task 7 (plano: Task 10) — o rodapé precisa — nenhum
- Task 7: Ruling: abas por registro (painel/abas.py FABRICAS) com base Aba(carregar/atualizar/acao/executar_acao); ação primária muda com a aba — uma só ação de acento por tela (lei MegUI) — nenhum
- Task 8: Ruling: sem aviso 'fora do servidor' — o único tipo de origem é DBF, que sempre roda no servidor (decisão do usuário); entra quando houver origem em servidor de banco — nenhum hoje
- Task 8: Ruling: campos de TipoDestino gravam nos atributos de conexão do Perfil (servidor, porta, banco, usuario) — destino novo com outros campos exigirá estender o Perfil — retrabalho pequeno
- Task 9: Ruling: rodar_ciclo_no_painel(perfil, raiz, fabrica, **opcoes) em vez de (sinc, **opcoes) — o painel cria e fecha o Sincronizador na thread do ciclo; testável com fábrica falsa — nenhum
- Task 11: Ruling: exemplos() escrito antes do teste (TDD invertido nesse passo) — cobertura veio logo depois em test_exemplos — custo: teste pode estar moldado ao código
- Task 11: Ruling: ajustes_de omitido; edições gravam perfil.ajustes direto — YAGNI — custo: refatorar se outra aba precisar
- Task 11: Ruling: parâmetros de conversão não editáveis na grade (só tooltip) — escopo — custo: editar no preset
- Task 11: Ruling: sem exemplos para cadastros-lista; linha de destino achada pela última coluna da chave = id — simplificação — custo: exemplo vazio em chaves exóticas
- Task 11: Ruling: senha do dia exigida ao abrir o painel, não a cada edição — spec fala de acesso ao painel — custo: edição sem nova senha
- Task 11: Ruling: exemplos só carregam com a aba à vista (Aba.mostrar) — evita conexão a cada troca de perfil — custo: nenhum
- Task 12: Ruling: Preset ganhou parametros_tela (herdado do pai) em vez de a aba ler preset.json — herança de preset já é do carregador — custo: nenhum
- Task 12: Ruling: notas "casar pessoa pelo nome", "Autosys vazio apaga o destino" e "formato do código do suplente" não são parâmetros do preset hoje; ficaram fora do formulário (o vazio que apaga já se ajusta pela regra do campo na aba Correspondência) — brief manda não mudar o motor — custo: usuário não liga/desliga essas três pela tela
- Task 12: Ruling: expostos separador_referencia, barras_ignorar_zeros, barras_nao_igual_codigo_interno, codigos_nao_similar, campos_codigo_barras; lista = um item por linha; valor igual ao preset sai dos ajustes — custo: nenhum
- Task 13: Ruling: um só MaxSync.spec com os dois executáveis num COLLECT (dist/MaxSync) em vez de dois .spec — evita duplicar Python/bibliotecas na pasta instalada — custo: nenhum
- Task 13: Ruling: congelado, os presets que vêm com o programa ficam ao lado do executável (raiz.pastas_presets usa sys.executable) — achado pelo teste do exe congelado com MAXSYNC_RAIZ fora de C:\MaxSync — custo: nenhum
- Task 13: Ruling: verificação automática no lugar da manual: test_empacotado roda o MaxSyncServico.exe congelado num ciclo real numa cópia SINC_TESTE_ e procura a senha em texto na raiz (nada); MaxSync.exe abre sem cair. Instalar de verdade (C:\MaxSync, serviço com a conta e senha do administrador, icacls, desinstalar) fica para o usuário: exige digitar senha de conta do Windows e mexe no sistema — custo: instalador real não exercitado por mim
- Task 13: Ruling: fbclient.dll continua lido de C:\Program Files\Firebird\Firebird_5_0 (não vai no instalador) — servidor do cliente já tem o Firebird 5 — custo: máquina sem Firebird 5 no caminho padrão não conecta
- Task 13: Ruling (pedido do usuário, substitui as duas sobre a conta do serviço): serviço instalado como LocalSystem, sem página de conta/senha no instalador; a aba Conexão recusa pasta de origem na rede (UNC ou unidade mapeada), que o SYSTEM não enxerga — o usuário achou ruim pedir admin e senha; perfis já davam acesso ao SYSTEM e a DPAPI é de máquina — custo: Autosys em outra máquina exige instalar o MaxSync lá (ou trocar a conta do serviço à mão no services.msc)
- Final: Ruling: painel pede elevação (requireAdministrator) e abre no logon por tarefa agendada com privilégio mais alto, no lugar do atalho em Inicializar — perfis só abrem para Administradores/SYSTEM e o painel sem elevação não os leria — custo: UAC pergunta ao abrir o painel pelo menu
- Final: fixed perfil quebrado logava o mesmo erro a cada 5 s — test_perfil_quebrado_loga_o_erro_uma_vez RED→GREEN

### Aceitação do MaxSync (spec §8)

| Critério | Evidência |
|---|---|
| Serviço sincroniza sem ninguém logado, no intervalo | `test_servico_nucleo::test_roda_no_intervalo`; `test_empacotado::test_servico_empacotado_sincroniza_copia` (MaxSyncServico.exe congelado, ciclo real numa cópia `SINC_TESTE_`). Instalação real numa máquina limpa: **pendente, feita pelo usuário** |
| Painel só abre com a senha do dia (aceita ontem/amanhã) | `test_acesso` (3 testes), `test_base::test_senha_errada_nao_abre`, `test_senha_do_dia_abre` |
| "Sincronizar agora" roda no serviço e o cartão mostra em até 10 s | `test_sincronizacao::test_sincronizar_agora_grava_pedido` + `test_servico_nucleo::test_atende_pedido_sincronizar`; serviço gira a cada 5 s e o painel relê a cada 2 s |
| Regra mudada na Correspondência muda só aquele campo no próximo ciclo | `test_correspondencia::test_ajuste_muda_o_proximo_ciclo`; aceitação do motor (preço, `so_inclusao`) |
| Senha do banco não aparece em texto em `C:\MaxSync` | `test_conexao::test_novo_perfil_salva_sem_senha_em_texto`; `test_empacotado` procura a senha em todos os arquivos da raiz depois do ciclo do serviço congelado |
| Serviço parado: painel avisa e roda o ciclo | `test_sincronizacao::test_servico_parado_roda_no_painel` |
