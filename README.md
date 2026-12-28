# FitSaaS + Hermes

Aplicacao pessoal de monitoramento de treino, progresso e medidas.

## Arquitetura

```text
Usuario
  |
  v
React / Vite
  |
  v
FastAPI
  |
  +-- /api/analytics -> indicadores deterministicos em Python
  |
  +-- /api/agent ----> indicadores -> interpretacao por IA
```

O frontend nunca chama Hermes, Gemini, Claude ou OpenAI diretamente.
Chaves ficam apenas no backend.

## Acesso

O usuario pode criar uma conta pela tela inicial e registrar seus dados de treino.

## Frontend

No Windows, ou pelo terminal:

```bash
npm install
npm run dev
```

Abra:

```text
http://localhost:5173
```

## Backend

No Windows,ou manualmente:

```bash
cd backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
uvicorn main:app --reload --port 8000
```

Teste:

```text
http://localhost:8000
```

## Hermes

O Hermes deve expor o API Server compativel com OpenAI:

```text
POST http://127.0.0.1:8642/v1/chat/completions
```

Variaveis esperadas em `backend/.env`:

```env
HERMES_BASE_URL=http://127.0.0.1:8642
HERMES_API_KEY=troque-esta-chave
HERMES_MODEL=hermes-agent
HERMES_TIMEOUT_SECONDS=90
```

O frontend e `/api/analytics` funcionam sem Hermes.
Somente o chat de Insights IA depende do Hermes.

Para usar o Hermes em nuvem, configure `HERMES_BASE_URL` com a URL publica ou
privada do servidor onde o gateway estiver hospedado.

## Contas e seguranca

- Login em `/api/auth/register`, `/api/auth/login` e `/api/auth/logout`.
- Senhas guardadas apenas como hash scrypt com salt.
- Sessoes de 30 dias; o banco guarda so o hash do token.
- Todas as outras rotas `/api` exigem `Authorization: Bearer <token>`.
- Limites por instancia: 10 logins por email a cada 15 min, 30 cadastros por
  hora no total e 30 perguntas a IA por usuario por hora.

Ainda nao ha recuperacao nem troca de senha.

## Persistencia

Cada conta tem seu proprio registro. Com `DATABASE_URL` definida o backend usa
PostgreSQL; sem ela, SQLite em `backend/data/` (somente desenvolvimento). As
tabelas sao criadas ao iniciar.

No Render, **configure `DATABASE_URL`**: o disco do plano gratuito e
temporario e o SQLite e apagado a cada deploy ou reinicio.

Cada gravacao informa a revisao que o cliente conhece. Se outro dispositivo
gravou antes, a API responde 409 em vez de sobrescrever.

Arquivos de banco contem dados pessoais e nunca devem ir para o git.

## Testes

Dentro de `backend`:

```bash
python -m unittest discover -s tests
```

Para rodar tambem contra PostgreSQL, defina `TEST_DATABASE_URL` com um banco
descartavel (as contas dele sao apagadas).

Build do frontend:

```bash
npm run build
```

## Frequencia registrada

O indicador atual nao se chama aderencia formal.

Calculo atual:

```text
dias unicos registrados nos ultimos 28 dias / 4 = media semanal
media semanal / meta semanal = cobertura da meta
```

Para aderencia formal, uma evolucao futura deve adicionar sessoes planejadas
e sessoes concluidas.
