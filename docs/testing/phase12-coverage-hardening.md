# Fase 12 — Hardening de cobertura e testes

**Backend:** Wardrobe AI  
**Branch:** `feature/backend-quality-hardening`  
**Metas desta etapa:** pelo menos 90% de linhas e 85% de branches, sem exclusões  
**Resultado final:** 333 testes aprovados, 95,64% de linhas e 87,30% de branches

Este relatório complementa a auditoria inicial em
[`docs/backend/testes-e-qualidade.md`](../backend/testes-e-qualidade.md) e
registra a etapa adicional focada nos módulos com menor cobertura.

## Escopo e mudanças

Os testes adicionados usam PostgreSQL de teste real para os repositórios e
fluxos de persistência. Chamadas ao provedor de tutoriais e ao serviço
meteorológico são substituídas por respostas controladas; o teste de
MediaPipe isola a inicialização do modelo local e exercita a conversão de
landmarks sem baixar ou depender de um modelo real.

| Arquivo de teste | Comportamentos exercitados |
|---|---|
| `backend/tests/test_hairstyle_recommendations.py` | Endpoint autenticado; preferências capilares; sugestões simples/elaboradas; filtros e feedback dos tutoriais salvos; ocultação por perfil; look inexistente e falha do provedor. |
| `backend/tests/test_tutorial_repositories.py` | Criação/atualização e expiração dos caches; upsert e isolamento por perfil de feedback; paginação, escopo, busca e remoção de tutoriais salvos, para penteado e maquiagem. |
| `backend/tests/test_weather_cache_repository.py` | Busca por coordenadas, upsert PostgreSQL em conflito e erro explícito quando a linha não pode ser recuperada após o upsert. |
| `backend/tests/test_color_analysis_repository.py` | Criação, ordenação, paginação, total, isolamento, busca e exclusão do histórico por perfil. |
| `backend/tests/test_recommendation_service.py` | Recomendação persistida com peças reais do banco de teste; clima isolado; preferência desativada, perfil inexistente e closet insuficiente. |
| `backend/tests/test_face_landmark_service.py` | Formato/dtype inválidos, modelo local ausente, ausência de rosto, conversão e reutilização do detector inicializado. |
| `backend/tests/test_database.py` | Fechamento da sessão do dependency `get_db` quando o consumidor encerra o generator, sem conectar ao banco da aplicação. |

O caso do cache meteorológico revelou que o `INSERT ... ON CONFLICT` atualizava
corretamente a linha no banco, mas a instância mantida no identity map do
SQLAlchemy permanecia com os valores antigos. O repositório agora atualiza essa
instância após persistir, e o teste de integração verifica o valor retornado.

Os usos de `HTTP_422_UNPROCESSABLE_ENTITY` foram substituídos pela constante
equivalente não depreciada `HTTP_422_UNPROCESSABLE_CONTENT`; ambas representam
HTTP 422. A suíte final confirmou a remoção dos três avisos Starlette.

## Cobertura e validações

Configuração existente preservada: cobertura de branches ativada,
`source = ["app"]`, limiar configurado `fail_under = 70`, relatórios de
terminal, XML e HTML. O limiar configurado não foi alterado; para esta etapa,
os critérios solicitados são 90% de linhas e 85% de branches. Nenhum módulo
de produção foi excluído. Os artefatos específicos da Fase 12 são
`.coverage-phase12`, `coverage-phase12.xml` e `htmlcov/`; ficam ignorados pelo
Git.

Execução completa em `backend/`:

```powershell
python -m pytest -q
```

Resultado anterior e final:

```text
Execução completa imediatamente anterior: 331 passed
Cobertura combinada anterior: 94.02%
XML anterior: 95.39% linhas, 87.15% branches

Execução completa final: 333 passed in 24.49s
TOTAL  3189 statements, 139 missed, 638 branches, 73 partial, 94.3%
Cobertura combinada final: 94.25%
XML final: 3050/3189 linhas (95.64%), 557/638 branches (87.30%)
Avisos de depreciação Starlette: 0
```

Os dois testes focados adicionais cobrem o encerramento do dependency de banco
sem abrir uma conexão com o banco da aplicação e o caminho de recuperação do
cache meteorológico quando o upsert não pode ser lido de volta. Ambos os
módulos passaram a 100% de linhas e branches. Todos os módulos abaixo de 85%
na tabela do pytest ficaram acima de 80%; nenhum módulo crítico permaneceu
abaixo de 80%.

Os principais módulos priorizados terminaram com cobertura de linhas acima
das metas: `makeup_recommendation_service.py` 94,0%;
`hairstyle_recommendation_service.py` 90,7%; `weather_service.py` 95,8%;
`color_analysis_service.py` 96,8%; `contextual_outfit_generator.py` 99,1%;
`garment_image_service.py` 86,7%; e os endpoints `makeup.py` e
`hairstyles.py` acima de 87%. O relatório XML confirma 95,64% de linhas e
87,30% de branches, sem exclusões.

Permanecem abaixo da meta de 90% de linhas, embora acima do mínimo de 80%:
`app/api/v1/auth.py` (85,9%), `app/api/v1/hairstyles.py` (87,2%),
`app/api/v1/makeup.py` (87,1%), `app/api/v1/profile.py` (83,3%),
`app/integrations/weather/met_no_client.py` (88,5%),
`app/repositories/outfit_repository.py` (83,1%),
`app/repositories/profile_repository.py` (81,2%),
`app/services/garment_image_service.py` (86,7%),
`app/services/outfit_generator.py` (83,8%),
`app/services/outfit_service.py` (81,5%) e
`app/services/recommendation_service.py` (88,9%). Não foi excluído código
para elevar os índices; esses caminhos seguem como lacunas explícitas. Quarenta
e três arquivos estão com cobertura completa.

O percentual global apresentado pelo pytest-cov combina cobertura de linhas
e branches; ambos os relatórios são mantidos e nenhum ramo é omitido.

Verificações adicionais:

| Validação | Resultado |
|---|---|
| `python -m ruff check .` | Aprovado |
| `python -m ruff format --check .` | Aprovado; 120 arquivos já formatados |
| `python -m alembic upgrade head` no banco de teste | Aprovado |
| `python -m alembic check` no banco de teste | Aprovado; nenhuma operação pendente |
| `git diff --check` | Aprovado |
| OpenAPI gerado em memória | 37 paths, título `Wardrobe AI`, versão `0.1.0` |

O CI seleciona explicitamente o banco de teste com `WARDROBE_DB_TARGET=test`
para os comandos Alembic. O banco principal não foi alvo destes comandos.
Nenhum commit ou PR foi criado.

## Reexecução segura

Execute a partir de `backend/`, com PostgreSQL local disponível e `POSTGRES_DB`
e `POSTGRES_TEST_DB` configurados para bancos distintos. `POSTGRES_TEST_DB`
deve ter marcador `test` no nome; não compartilhe credenciais no código ou na
documentação.

```powershell
python -m pip install -e ".[dev]"
$previousTarget = $env:WARDROBE_DB_TARGET
try {
    $env:WARDROBE_DB_TARGET = "test"
    python -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "alembic upgrade head falhou" }
    python -m alembic check
    if ($LASTEXITCODE -ne 0) { throw "alembic check falhou" }
}
finally {
    $env:WARDROBE_DB_TARGET = $previousTarget
}
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
```

Pytest aplica/verifica a cadeia Alembic no `TEST_DATABASE_URL` por meio da
fixture de sessão. O guard recusa a execução quando o banco de teste tem o
mesmo nome que o banco da aplicação ou não está identificado como banco de
teste.
