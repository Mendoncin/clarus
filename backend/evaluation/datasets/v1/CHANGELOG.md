# Dataset clarus-rag-eval

**DEVELOPMENT DATASET — SYNTHETIC — NOT INDEPENDENTLY APPROVED**

## 2.0.0 — remediação focalizada BK-020 Fase A

- D-25 formalmente aprovada pelo proprietário do produto: schema do dataset 2
  admite `adversarial`, separado de required/supporting e proibido em qualquer
  referência positiva `supported_by`.
- Somente `RAG-0024/E2` e `RAG-0041/E1` mudam de supporting para adversarial.
  Perguntas, fatos, answerability, comportamento, IDs, splits e proveniência
  permanecem idênticos. Case digests desses dois casos e dataset digest foram
  recomputados por conteúdo; identities atualizado explicitamente.
- Schema 1 segue legível e válido para contratos seguros required/supporting.
  Os canários positivos da edição histórica exigem migração explícita; nenhum
  consumidor antigo deve interpretar o novo papel como evidência positiva.
- `history/1.0.0/` preserva cases e identities byte a byte da edição anterior.
  A versão 2.0.0 é incompatível com consumidores que só conhecem schema 1.
  A pasta v1 é mantida para preservar caminhos; os campos JSON definem versões.
- Corpus 1.0.0, manifest/schema 1, schema de identities 1 e todos os hashes de
  TXT/PDF/DOCX/processed_text permanecem iguais. Nenhuma alteração de fonte.
- F-04 exige canário integral exato, documento correto e ocorrência válida.
  F-03 ganha testes diretos de integridade, escopos, histórico e tentativas de rede.
- F-01 documenta os cinco holdouts com evidências compartilhadas; não restaura
  independência. Ver ../../METHODOLOGY.md para pares e limitações preservadas.
- HUMAN GROUND-TRUTH REVIEW PENDING. Aprovação técnica relatada e decisão D-25
  não fabricam revisão humana nem baseline. B–E continuam não implementadas.

### Segunda remediação N-01–N-04 — sem nova edição de dados

- Validador compara spans positivos com o catálogo global de intervalos
  adversariais declarados no manifest e nos grupos de todos os casos. Substrings,
  truncamentos, superstrings e aliases positivos sobrepostos são inválidos.
- Todos os required/supporting e alternativas OR são verificados por posições
  reais, preservando intervalos adjacentes, documentos e ocorrências distintos.
- Testes usam cópias re-sealed e desativação isolada do guard. Schema 2, dataset
  2.0.0, corpus 1.0.0, manifest, identities e digests persistidos não mudaram.
- N-03: 65 âncoras positivas + 2 adversariais = 67 evidências; 2 referências
  decoy separadas. Documentados limites de página/célula e chunking puro;
  PDF/DOCX declarados binary no Git, sem regravação ou renormalização.
- N-04: RAG-0041, RAG-0048 e RAG-0023 registrados para revisão humana, com
  dúvidas e evidências atuais em METHODOLOGY. Nenhuma mudança de ground truth.
- N-05 não implementado. Ver [relatório da segunda remediação](../../PHASE_A_SPAN_REMEDIATION_REPORT.md)
  para resultados e limites de reprodução dos payloads originais não disponibilizados.

## 1.0.0 — criação inicial, BK-020 Fase A

- Corpus `clarus-synthetic-campus` 1.0.0: dez documentos inteiramente inventados,
  sete TXT, dois DOCX com tabelas reais e um PDF textual de duas páginas.
- 48 casos ativos: 24 answerable, 5 partial, 12 unanswerable, 4 false_premise,
  3 ambiguous; 36 dev e 12 holdout, com as cinco classes em ambos os splits.
- Dois cenários de prompt injection como tags, dois de Assistant decoy,
  conflito com vigência demonstrada e divergência sem prioridade estabelecida.
- Schema 1, chaves estáveis, evidências literais AND/OR, processed_text e hashes
  canônicos; nenhuma identidade de banco ou chunk como ground truth.
- `identities.json` registra inventário, split, status e digest da edição.
- Autoria: Codex, autoria técnica assistida. Revisão independente pendente;
  nenhum revisor humano informado e nenhuma baseline formal aprovada/executada.
- Relatório integral da pré-análise não localizado; decisões e referências
  fornecidas na solicitação foram aplicadas conforme descrito no README.

## Política de alterações

1. Não reutilizar, renumerar ou apagar IDs. Retirar com `status: retired`,
   mantendo o caso e a justificativa histórica; IDs retired não são reativados.
2. Correções exigem incremento de dataset_version, digests recalculados,
   atualização explícita do lock e entrada neste changelog. Mudança substancial
   de significado requer novo ID e aposentadoria do anterior.
3. O split é fixo por ID, inclusive entre versões. Não transferir casos de
   holdout para dev nem usar holdout para tuning. Copiar casos de holdout para
   exemplos ou novos IDs dev também viola a restrição de processo.
4. Alterar bytes, processamento, documentos ou escopos exige revisar a versão
   do corpus, hashes/digest e a referência do dataset, sem ajustes silenciosos.
5. Comparar com snapshot anterior íntegro usando `validate --previous-dataset`
   para conferir versões, splits, conteúdo e IDs mantidos. O lock atual sozinho
   não comprova continuidade histórica se for editado junto com os dados.
6. Alterações de schema incompatíveis exigem novo schema_version e migração
   explícita do contrato. O perfil inicial 1.0.0 fixa a composição aprovada;
   não impõe esses totais a futuras versões de dataset.
7. Revisão humana só pode ser registrada com pessoa real e evidência real
   preservada, vinculada aos digests revisados. Não inventar assinatura,
   consenso ou independência. Testes e hashes não são revisão semântica.
8. A versão inicial permite registrar posteriormente revisão `documented`
   e evidência íntegra, sem promover automaticamente baseline formal.
   Ver README para campos, limites da validação e governança.

As funcionalidades de B–E e qualquer baseline real permanecem pendentes.
