# Dataset clarus-rag-eval

**DEVELOPMENT DATASET — SYNTHETIC — NOT INDEPENDENTLY APPROVED**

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
