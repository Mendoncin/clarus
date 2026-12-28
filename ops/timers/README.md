# Rotinas operacionais

Instale as unidades e o preset `90-clarus-disabled.preset` com a
entrega operacional. A implantação das unidades não habilita os timers.
O backup é instalado no executor independente, em sua própria janela e
somente quando identidade, bucket e profile autorizados estiverem
disponíveis. Configure `CLARUS_BACKUP_PROFILE`, `CLARUS_ENV`,
`CLARUS_DOCUMENTS_BUCKET`, `CLARUS_RECOVERY_BUCKET` e região em
`/etc/clarus/document-backup.env`. Use a versão do SDK fixada no lock.

| Rotina | Cadência entregue | Execução |
|---|---|---|
| Cópia de documentos | Diária, 05h30 UTC | Executor autorizado com acesso separado |
| Reconciliação | A cada 30 s | Reconciliador C4 |
| Limpeza de objetos | A cada 300 s | Reconciliador C4, com reservas e quarentena do produto |
| Limpeza de Analytics | A cada dez minutos | `analytics_monthly --cleanup-only` |
| Preparo de retenção | Checagem diária às 02h UTC, com execução em D−10/D−5/D−2 | `prepare_thematic_retention --all-institutions --next-cohort` seguido de `--verify` |
| Limpeza de sessões | Diária, 03h10 UTC | `clearsessions` |

D-F3C-08 mantém Analytics, preparo de retenção e sessões desativados.
Qualquer ativação requer autorização específica de governança, conforme o
[runbook F07](../../docs/bk-019-f07-operations-runbook.md). O reconciliador
já hospeda seu próprio agendamento de limpeza. Os jobs de aplicação obtêm
a mesma trava do deploy. A unidade registra recusas por concorrência.
As execuções seguintes seguem o agendamento autorizado. Confira os
marcos de preparo após indisponibilidade prolongada.
