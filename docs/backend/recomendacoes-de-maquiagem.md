
# Etapa 11.6 — Recomendações de maquiagem

## Objetivo

Implementar recomendações de maquiagem vinculadas aos looks gerados
pelo Wardrobe AI, com duas opções de execução:

1. Faça você mesma — simples.
2. Versão elaborada — pode precisar de ajuda.

As recomendações consideram a ocasião, a formalidade, as preferências
de maquiagem e os produtos disponíveis no closet.

## Requisitos atendidos

- RF-30: maquiagem em dois níveis.
- RF-32: vídeos de referência.
- CA-17: cada recomendação apresenta opção simples e elaborada.
- CA-18: tutoriais apresentam plataforma e link de origem.

## Arquitetura

### Model

`MakeupTutorialCache`
- Guarda resultados temporários da pesquisa de vídeos.

`MakeupTutorialFeedback`
- Guarda a avaliação da usuária sobre cada tutorial.

`SavedMakeupTutorial`
- Guarda links públicos adicionados pela própria usuária.

### Schema

Define os contratos da API:
- produtos e alternativas;
- passos da maquiagem;
- níveis de dificuldade;
- metadados dos tutoriais;
- feedback;
- links salvos.

### Repository

Responsável por:
- ler e atualizar o cache;
- salvar feedback;
- listar links salvos;
- cadastrar e excluir links.

### Services

`makeup_recommendation_service.py`
- carrega o look do perfil autenticado;
- consulta os produtos de maquiagem disponíveis;
- considera ocasião, formalidade, cores e preferências;
- monta as opções simples e elaborada;
- incorpora tutoriais e links salvos.

`makeup_tutorial_service.py`
- pesquisa vídeos pela YouTube Data API v3;
- converte durações ISO 8601;
- aplica filtros de idioma, duração e termos de dificuldade;
- utiliza cache de 12 horas;
- oferece link de pesquisa pública como fallback.

### API

`/api/v1/makeup`

Todas as rotas exigem autenticação.

## Endpoints

### GET /api/v1/makeup/outfits/{outfit_id}/recommendations

Gera duas recomendações para um look.

Filtros:
- language: pt, en ou es.
- duration: any, short, medium ou long.
- difficulty: any, beginner, intermediate ou advanced.
- step_by_step: true ou false.

### GET /api/v1/makeup/tutorials/search

Pesquisa vídeos no YouTube.

Parâmetros:
- q: termo de pesquisa.
- language: idioma.
- duration: duração.
- difficulty: dificuldade desejada.
- step_by_step: preferência por passo a passo.
- max_results: quantidade de resultados, de 1 a 10.

### POST /api/v1/makeup/tutorials/feedback

Registra um feedback:
- useful;
- unavailable;
- inappropriate.

### POST /api/v1/makeup/tutorials/saved

Salva um link público informado pela usuária.

Plataformas aceitas:
- YouTube;
- Instagram;
- TikTok.

### GET /api/v1/makeup/tutorials/saved

Lista os links salvos pelo perfil autenticado.

### DELETE /api/v1/makeup/tutorials/saved/{tutorial_id}

Remove um link salvo pelo próprio perfil.

## Pesquisa de vídeos

### YouTube

Integração pela YouTube Data API v3.

A variável YOUTUBE_API_KEY é opcional e deve permanecer no ambiente
do backend.

A aplicação utiliza:
- search.list para encontrar vídeos;
- videos.list para obter duração;
- cache de 12 horas para reduzir chamadas.

A API não baixa ou republica vídeos.

### Instagram e TikTok

Não existe pesquisa geral irrestrita implementada nesta etapa.

A aplicação aceita links públicos adicionados pela usuária.
Não utiliza scraping nem endpoints não oficiais.

## Filtros e limitações

- A duração do YouTube vem dos metadados oficiais.
- A dificuldade é um filtro textual da pesquisa, não uma classificação
  verificada pelo YouTube.
- O passo a passo também é uma preferência de pesquisa textual.
- Links salvos sem duração não entram em filtros de duração específicos.
- A ausência da API Key não impede as recomendações; o sistema
  apresenta um link de pesquisa pública.

## Segurança e privacidade

- Todas as rotas exigem autenticação.
- O profile_id é obtido pelo token, nunca pelo cliente.
- Looks e links salvos são consultados dentro do perfil autenticado.
- Links são validados por HTTPS e domínio permitido.
- A API Key fica exclusivamente no backend.
- Não há scraping, download ou republicação de vídeos.
- O sistema não presume tipo de pele ou características pessoais
  não cadastradas.
- A usuária pode excluir os links que salvou.

## Decisões técnicas

- Motor de regras em vez de IA generativa obrigatória.
- Duas opções com dificuldade e duração definidas.
- Reaproveitamento do cadastro de maquiagem do closet.
- Reutilização da biblioteca HTTPX já instalada.
- Cache PostgreSQL para controlar consumo da API.
- Feedback por perfil e vídeo.
- Links curados como alternativa para plataformas sem pesquisa
  pública autorizada.

## Próximas evoluções

- Integrar dados de estilo mais detalhados, caso sejam cadastrados.
- Melhorar o ranking com feedback acumulado.
- Permitir curadoria administrativa de tutoriais.
- Avaliar integração autorizada com criadores do TikTok.
- Adicionar preferências mais detalhadas de acabamento e técnicas.
- Conectar recomendações de maquiagem e penteado ao mesmo look.
