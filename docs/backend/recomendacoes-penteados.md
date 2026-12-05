
# Etapa 11.6 — Recomendações de penteados

## Objetivo

Disponibilizar recomendações de penteados relacionadas aos looks
gerados pelo Wardrobe AI, acompanhadas de tutoriais em vídeo.

## Arquitetura

### Model

O módulo possui três entidades:

- HairstyleTutorialCache
- HairstyleTutorialFeedback
- SavedHairstyleTutorial

O cache reduz chamadas repetidas à API externa.
O feedback é individual por perfil.
Os tutoriais salvos pertencem exclusivamente ao perfil autenticado.

### Schema

Define os contratos de entrada e saída:

- Recomendações de penteados.
- Níveis simples e elaborados.
- Metadados dos tutoriais.
- Filtros de pesquisa.
- Feedback.
- Links salvos.

### Repository

Responsável por:

- Consultar e atualizar o cache.
- Registrar feedback.
- Listar tutoriais salvos.
- Cadastrar e excluir links.
- Manter todas as consultas de dados salvos no escopo do perfil.

### Services

#### hairstyle_recommendation_service.py

- Carrega o look do perfil autenticado.
- Consulta as preferências capilares.
- Considera ocasião e formalidade.
- Gera uma recomendação simples.
- Gera uma recomendação elaborada.
- Pesquisa vídeos relacionados a cada sugestão.
- Integra links salvos e feedbacks.

#### hairstyle_tutorial_service.py

- Pesquisa vídeos pela YouTube Data API v3.
- Converte durações ISO 8601.
- Aplica filtros de idioma e duração.
- Inclui termos de dificuldade e passo a passo.
- Utiliza cache de 12 horas.
- Oferece pesquisa pública como fallback.

### API

Prefixo:

/api/v1/hairstyles

Todas as rotas exigem autenticação.

## Endpoints

### GET /api/v1/hairstyles/outfits/{outfit_id}/recommendations

Gera duas recomendações de penteados para um look.

Filtros:

- language: pt, en ou es.
- duration: any, short, medium ou long.
- difficulty: any, beginner, intermediate ou advanced.
- step_by_step: true ou false.

### GET /api/v1/hairstyles/tutorials/search

Pesquisa vídeos no YouTube.

Parâmetros:

- q: termo de pesquisa.
- language: idioma.
- duration: duração.
- difficulty: dificuldade.
- step_by_step: preferência por passo a passo.
- max_results: quantidade de resultados, de 1 a 10.

### POST /api/v1/hairstyles/tutorials/feedback

Registra um feedback:

- useful;
- unavailable;
- inappropriate.

### POST /api/v1/hairstyles/tutorials/saved

Salva um link público informado pela usuária.

Plataformas aceitas:

- YouTube;
- Instagram;
- TikTok.

### GET /api/v1/hairstyles/tutorials/saved

Lista os tutoriais salvos pelo perfil autenticado.

### DELETE /api/v1/hairstyles/tutorials/saved/{tutorial_id}

Remove um tutorial salvo pelo próprio perfil.

## Preferências capilares

As preferências são armazenadas em Profile.preferences:

{
  "hair_preferences": {
    "length": "medium",
    "texture": "wavy",
    "density": "medium",
    "preferred_styles": ["romântico"],
    "avoided_styles": [],
    "heat_preference": "avoid"
  }
}

Os campos são opcionais. A ausência de informações não impede
a geração de recomendações.

## Pesquisa de vídeos

### YouTube

Integração pela YouTube Data API v3.

A variável YOUTUBE_API_KEY é opcional e permanece no backend.

A aplicação utiliza:

- search.list para encontrar vídeos;
- videos.list para obter duração;
- cache de 12 horas para reduzir chamadas.

A API não baixa ou republica vídeos.

### Instagram e TikTok

Não existe pesquisa geral irrestrita implementada.

A aplicação aceita links públicos adicionados pela usuária.
Não utiliza scraping nem endpoints não oficiais.

## Filtros de duração

- short: até 4 minutos.
- medium: acima de 4 e até 20 minutos.
- long: acima de 20 minutos.

## Segurança

- Todas as rotas exigem autenticação.
- Looks são consultados pelo profile_id autenticado.
- Feedback é isolado por perfil.
- Links salvos são isolados por perfil.
- URLs precisam utilizar HTTPS e domínio permitido.
- A chave da API do YouTube nunca é enviada ao frontend.

## Decisões técnicas

- Recomendações baseadas em regras.
- Preferências capilares armazenadas no JSONB existente.
- Tabelas próprias para dados de penteados.
- Cache de 12 horas.
- Links externos não são baixados nem republicados.
