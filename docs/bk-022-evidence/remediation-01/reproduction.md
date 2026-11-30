# Reprodução da retomada BK-022

A execução de referência usa a base `83da0fc` contendo `b913b03`, mais as alterações autorizadas, que não estavam commitadas quando as rodadas foram executadas e hoje estão nos commits locais `44c4f5b`, `dc72fb6`, `463636b` e `13816e8`. Para reproduzir a partir do estado commitado, usar clone LF descartável em `13816e8`; aplicar diff e copiar arquivos novos, como descrito abaixo, refere-se à execução original. Nenhum comando abaixo autoriza staging, commit, push, alteração de outra worktree ou uso de serviços institucionais.

## Ambiente

CPython 3.13.15, Django 6.1.2, Celery 5.6.3 e pins de requirements existentes. PostgreSQL 18/pgvector e Redis 7.4.11 descartáveis em loopback; SDK OpenAI sempre fake. O interpretador de teste é cópia privada dos mesmos pacotes; não houve instalação de dependências novas.

Usar clone/cópia descartável LF, com `core.autocrlf=false` **local à cópia**, da mesma base aprovada. Aplicar o diff sem `--index`, copiar explicitamente novos arquivos e normalizar apenas texto UTF-8 na cópia, preservando binários. Não converter o worktree original nem adicionar .gitattributes. A execução registra LF hashes e equivalência em lf-overlay.json; fontes são inventariadas antes/depois da global.

Configurar DJANGO_SETTINGS_MODULE=config.settings.test, DB_* de teste e URLs de Redis dedicadas. Não colocar senha em comandos versionados ou stdout. Definir CLARUS_BK022_EVIDENCE_DIR diferente em **cada execução**. Rodadas da retomada usam gate/, global/, regression-runtime/ e diretórios próprios posteriores.

## Comandos equivalentes

Na raiz da cópia LF, com glob expandido pelo shell:

```sh
python -m pytest -m '' backend/tests/test_observability*.py backend/tests/test_bk021_capture_contract.py backend/tests/test_bk022_capture_contract.py backend/tests/test_evaluation_phase_ef06_sut.py --reuse-db -q --tb=short -ra
python -m pytest --reuse-db --create-db -q --tb=short -ra --durations=20
python -m pytest -m integration --reuse-db -q --tb=short -ra
```

O perfil global padrão exclui integration. As três suites PostgreSQL especializadas exigem DB_NAME com prefixo clarus_eval_* e CLARUS_DISPOSABLE_PG_CLUSTER correspondente ao cluster próprio; não remover suas guardas. O perfil F07 usa clarus_f07_*.

```sh
python -m pytest backend/tests/test_evaluation_phase_c_postgres.py backend/tests/test_evaluation_phase_c_hardening_postgres.py backend/tests/test_evaluation_phase_c2_postgres.py --reuse-db --create-db -q -ra
node --test backend/tests/js/*.test.mjs
ruff check .
ruff format --check .
python backend/manage.py check
python backend/manage.py makemigrations --check --dry-run
PYTHONPATH=backend python -m tests.verify_bk022_sources
git diff --check
```

`test_C01_real_pg_dump_restore_keeps_authority_current` usa o nome fixo clarus-bk012-postgres. Ele falhou na baseline LF porque esse contêiner está parado; os serviços da retomada possuem outros nomes/IDs e não houve substituição silenciosa nem relaxamento do teste.

## Mutações e evidências

As sete originais e as sete sobreviventes do checkpoint são aplicadas uma por vez sobre a cópia LF equivalente. Uma baseline dos próprios testes deve passar antes. Exigir falha específica, recusar erro de fixture/collection como detecção e restaurar bytes/SHA-256 após cada caso. O limite de tentativa foi extraído para helper que consulta task/RETRY_POLICY: a mutação equivalente aumenta esse limite, em vez de procurar o literal 4 removido.

Capturas X-01 são linhas reais do formatter, não listas escritas após os fatos. O leitor recebe somente X-Request-ID. Histogramas/contadores são sobre eventos observados, sem afirmação de completude. Não executar OpenAI real, CI ou deploy para reproduzir essas provas locais.

A higiene final retém originais locais em `%TEMP%/clarus-bk022-evidence-originals`, registra hashes e produz cópias sem prefixos pessoais. Logs repetitivos selecionados são resumidos com método e hash explícitos. Não altera evidências BK-020/BK-021.
