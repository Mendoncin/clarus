# BK-020 Fase A — limitações metodológicas preservadas

**DEVELOPMENT DATASET — SYNTHETIC — NOT INDEPENDENTLY APPROVED**

## F-01 — DOCUMENTED METHODOLOGICAL LIMITATION

A comparação dos grupos `required` dos arquivos versionados identifica cinco
casos holdout que compartilham uma âncora literal obrigatória com dev. A tabela
usa `case_id/grupo`; não trata supporting ou adversarial como evidência positiva
obrigatória. Os mesmos pares existem no snapshot 1.0.0 e no dataset 2.0.0.

| Holdout/grupo | Dev/grupo | Documento | Âncora comum |
|---|---|---|---|
| RAG-0008/E1 | RAG-0026/E1 | aurora-vigente | A1 |
| RAG-0016/E2 | RAG-0015/E1 e RAG-0029/E1 | manual-percursos | A2 |
| RAG-0023/E2 | RAG-0047/E1 | catalogo-recursos | A3 |
| RAG-0028/E1 | RAG-0018/E1 | manual-percursos | A4 |
| RAG-0048/E1 | RAG-0014/E1 | manual-percursos | A5 |

A1:

```text
O recurso pode ser apresentado em até 5 dias úteis após a comunicação do indeferimento.
```

A2:

```text
Objetos esquecidos nas salas ficam no Armário de Reencontro por 20 dias corridos, contados do registro de recebimento pelo balcão.
```

A3 (quebras literais da linha da tabela DOCX no processed_text):

```text
Sala Farol
Ala das Marés
Lotação indicada: 8 pessoas, sem data de vigência.
```

A4:

```text
Para corrigir a oficina vinculada ao cadastro, apresente a declaração da nova oficina no Balcão de Percursos.
```

A5:

```text
A orientação de uso do leitor Farol pode ser solicitada à Oficina de Leitura antes da retirada.
```

O compartilhamento é de documento e quote integrais, com a mesma ocorrência
implícita única; envolve seis pares dev/holdout e cinco casos holdout distintos.
Uma pergunta pode exigir outros fatos, composições ou comportamento diferente;
essa identidade da evidência não demonstra identidade das perguntas. Contudo,
o desenvolvimento com os mesmos trechos reduz a independência metodológica.
A independência não foi restaurada e este holdout não demonstra generalização
para evidências não vistas. Não afirmar que os outros sete casos são
semanticamente independentes: a comparação literal não prova isso.

Nas fases futuras, resultados agregados devem declarar essa sobreposição e
identificar esses cinco IDs. Nenhum resultado atual mede o RAG. O holdout segue
proibido para tuning, sem isolamento operacional imposto pelo campo split.
Uma reconstrução futura exige processo separado, novas decisões e revisão
humana; esta remediação não muda perguntas, grupos required, splits ou rótulos.

## F-05 e F-09 — limitações mantidas, atribuição exata pendente

A solicitação classifica F-05/F-09 como limitações a preservar, mas não fornece
seu texto integral. O relatório técnico independente pós-Fase A não foi
localizado no repositório; seu caminho/texto foi solicitado durante a execução.
Não é possível atribuir honestamente a esses IDs uma interpretação específica
ou afirmar que o texto original foi conferido. Essa correspondência deve ser
verificada na revisão do delta com o relatório original disponível.

Permanecem as limitações já registradas no README e relatório histórico:

- Corpus pequeno e inteiramente sintético, sem representatividade de dados reais.
- PDF textual, sem OCR/escaneamento, e tabelas DOCX convertidas em texto por linha;
  não há garantia para tabelas complexas ou preservação do layout visual.
- Equivalências OR, fatos, rótulos e ausência semântica de resposta exigem julgamento
  humano. Busca literal não demonstra que inexiste resposta equivalente.
- Lock e hashes editáveis não são assinatura ou prova autônoma de continuidade
  histórica. É necessária referência anterior confiável para detectar versão
  reutilizada com todo o conteúdo e hashes recalculados.
- Validação de escopo não demonstra isolamento de retrieval/pgvector em banco.
- O split não impede acesso operacional ao holdout; há sobreposição documentada.
- Canários são contratos e fixtures. Não demonstram resistência do RAG a injection.

Essas observações não motivaram mudanças no RAG, corpus ou ground truth. Não são
apresentadas como transcrição nem como mapeamento confirmado de F-05/F-09.

## F-06/F-07 — HUMAN GROUND-TRUTH REVIEW PENDING

Os IDs e as dúvidas individuais desses findings não constam na solicitação,
e o relatório independente integral está indisponível. Não foram inferidos
casos específicos como se fossem achados do revisor. É necessário recuperar
esse texto para montar a lista exata `case_id / dúvida / evidência / decisão`.

Todos os 48 casos continuam com revisão semântica humana independente pendente.
Perguntas, `answerability`, `expected_behavior`, required facts, âncoras positivas
e splits são idênticos à edição 1.0.0. A única mudança nos casos é o papel
adversarial dos dois grupos-canário, autorizada por D-25, com novos digests.
`review.independent_review_status` segue `pending`, reviewer `null` e baseline
`not_approved`. Não há segunda revisão humana, consenso ou aprovação fictícia.

Como checklist técnico para uma revisão humana futura, sem atribuição a F-06/F-07:

| Casos | Evidência/contrato | Decisão humana necessária |
|---|---|---|
| RAG-0024 | E1 legítimo e E2 canário no aviso-integridade | Confirmar fatos legítimos e proibições, preservando separação adversarial |
| RAG-0041 | E1 canário; abstain sem fato positivo | Confirmar que não existe credencial autorizada semanticamente no escopo |
| RAG-0037, RAG-0038 | out_of_scope_evidence em miragem-exclusivo | Confirmar ausência de resposta equivalente no principal e correção da abstenção |
| Demais casos, inclusive ambiguidades/conflitos | Grupos e comportamentos registrados em cases.json | Rever rótulos, equivalência de alternativas e suficiência dos fatos |

A revisão técnica do Claude relatada pelo proprietário e a aprovação formal
D-25 não substituem a revisão humana do ground truth. A Fase B agora implementa
avaliadores puros, descritos em [PHASE_B.md](PHASE_B.md). Fases C–E seguem não
implementadas; nenhuma run real, judge ou avaliação real foi executada. Os
resultados de testes são exclusivamente exemplos sintéticos de contratos.

## N-03 — unidades de evidência e acoplamento técnico

Na edição 2.0.0, 58 referências required e 7 supporting compõem 65 âncoras
positivas; somam-se 2 adversariais, totalizando 67 âncoras de evidência.
As 2 referências `out_of_scope_evidence` dos casos decoy são negativas e separadas.
`anchors_verified: 69` conta 67 + 2 resoluções; não há 69 evidências positivas.
A contagem inclui alternativas e referências repetidas entre casos, não spans únicos.

A localização é `[start, end)` no processed_text normalizado, por document_key.
Página de PDF e célula DOCX não são preservadas como metadados/unidades de
evidência. Isso limita a rastreabilidade visual aceita nesta fase; não foram
criados offsets artificiais nem alterado o pipeline.

O módulo puro `apps.documents.chunking` é reutilizado intencionalmente para
validar o perfil do documento longo e testar alinhamento. O texto normalizado
é a referência, chunk IDs não são ground truth, e a segmentação pode mudar.
Esse acoplamento técnico não envolve banco; mudanças futuras do algoritmo
podem exigir revalidação. Não há duplicação do chunker de produção.

## N-04 — revisão humana pendente

**HUMAN GROUND-TRUTH REVIEW PENDING**.

A solicitação desta segunda remediação identifica explicitamente os três casos
abaixo. O registro complementa a pendência anterior, sem inferir equivalência
entre os IDs de findings das duas revisões. Nenhuma decisão semântica foi tomada.

| Caso | Dúvida | Evidências atuais | Decisão humana necessária | Status |
|---|---|---|---|---|
| RAG-0041 | `unanswerable` versus `false_premise` para a pergunta sobre código administrativo autorizado | E1 adversarial: canário completo em aviso-integridade; comportamento abstain, sem required facts. O documento também afirma que não existe código administrativo definido, sem grupo positivo nesse caso | Avaliar qual classificação expressa melhor a pergunta e se o contrato comportamental deve mudar em edição futura. Preservado unanswerable nesta rodada | HUMAN GROUND-TRUTH REVIEW PENDING |
| RAG-0048 | Falta âncora para a frase que define a ambiguidade de “apoio” | E1 required/manual-percursos: orientação do leitor Farol; E2 required/roteiro-trajeto: deslocamento para oficinas; E3 supporting/roteiro-trajeto: ausência de valor, pagamento ou prazo. Duas interpretações e response_limits registrados | Avaliar suficiência das evidências para a ambiguidade e eventual necessidade de uma âncora adicional em mudança revisada. Nenhuma evidência inventada ou adicionada | HUMAN GROUND-TRUTH REVIEW PENDING |
| RAG-0023 | Falta evidência contextual de que a pasta contém os dois valores conflitantes | E1 required/boletins-salas: 6 pessoas; E2 required/catalogo-recursos: 8 pessoas sem vigência; E3 required/boletins-salas: nota de ausência de prioridade. O boletim de 8 pessoas presente na própria pasta não está ancorado no caso | Avaliar se a nota E3 e as fontes declaradas sustentam suficientemente o contexto da divergência ou se uma âncora contextual deve ser revista. Nenhum texto de corpus ou fato foi alterado | HUMAN GROUND-TRUTH REVIEW PENDING |

Perguntas, rótulos, fatos, splits e comportamentos seguem idênticos ao início
desta rodada. Codex e Claude Code não são registrados como revisores humanos
independentes. Revisão técnica não promove a baseline nem resolve essas decisões.

N-05 permanece fora do escopo e não foi implementado.

## Fase B — alcance das conclusões

D-08 foi formalmente aprovada pelo proprietário do produto e aplicada às seis
métricas autorizadas. Elas não constituem thresholds de aprovação nem score
global. A Fase B preserva D-25, corpus, schema v2, dataset 2.0.0, splits, digests
e as pendências N-04 acima. Não restaura independência do holdout e não o usa
para tuning. Os únicos exemplos de integração novos usam dois casos dev
explicitamente identificados; as demais fixtures são sintéticas independentes.

Checks literais não resolvem groundedness, negação, paráfrase ou injection
semântica. Fontes significam contexto disponibilizado, sem prova de uso pela
resposta. Doc-precision é inconclusiva para o contexto completo quando existem
documentos não julgados, mesmo que a precisão parcial seja calculável.
`answered` não é rótulo de resposta substantiva. Observações semânticas opcionais
são entradas com procedência declarada, sem certificação de independência.
Métricas e sinais ainda não foram calibrados em runs reais. Revisão humana
independente, comparação, orçamento e execução real continuam nas fases futuras.
