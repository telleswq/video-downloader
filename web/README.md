# Wise Downloader — Frontend

Frontend em Next.js 16 (App Router) para o downloader de vídeos do YouTube. Consome a API
FastAPI do backend (pasta `../app`) para criar jobs de download, acompanhar o progresso via
polling e disponibilizar os arquivos gerados (MP4/MP3).

## Como rodar

```bash
npm install
cp .env.local.example .env.local   # ajuste a URL da API se necessário
npm run dev
```

Acesse [http://localhost:3000](http://localhost:3000). O backend FastAPI deve estar em execução
(por padrão em `http://127.0.0.1:8000`) para que os downloads funcionem.

## Variáveis de ambiente

| Variável | Padrão | Descrição |
| --- | --- | --- |
| `NEXT_PUBLIC_API_URL` | `http://127.0.0.1:8000` | URL base da API do backend. Sem barra final. |
| `NEXT_PUBLIC_SITE_URL` | `http://localhost:3000` | URL pública do próprio frontend, usada apenas em metadata (Open Graph). |

## Scripts

```bash
npm run dev     # servidor de desenvolvimento
npm run build   # build de produção
npm run start   # serve o build de produção
npm run lint    # ESLint (deve passar sem erros/warnings)
```

## Arquitetura

- `lib/types.ts` — tipos TypeScript do contrato da API (requests, responses, erros).
- `lib/api.ts` — única camada que chama `fetch`; expõe `criarJob`, `obterJob`, `cancelarJob`,
  `obterSaude` e `urlArquivo`, além de classes de erro tipadas (`ValidationError`,
  `QueueFullError`, `NotFoundError`, `NetworkError`).
- `lib/utils.ts` — formatação (bytes, duração, data) e helper `cn` de classes.
- `hooks/use-download-job.ts` — dois hooks:
  - `useCreateJob()`: cria um job (POST) e expõe estado de carregamento/erro.
  - `useDownloadJob(jobId)`: faz polling (GET a cada ~800ms) até um estado final
    (`concluido`/`erro`), com `AbortController` + `clearInterval` corretamente limpos no
    unmount ou troca de `jobId`; expõe `cancelar()` (DELETE).
- `components/` — `download-form`, `job-card`, `progress-bar`, `file-list`, `status-badge`,
  `theme-toggle`, `empty-state`, `site-header`. Nenhum componente chama `fetch` diretamente.
- `app/page.tsx` — mantém a lista de jobs da sessão (histórico); cada `JobCard` tem seu próprio
  hook de polling independente, permitindo múltiplos downloads simultâneos.

## Decisões de design

- **Dark mode por classe** (`.dark` em `<html>`), com toggle persistido em `localStorage` e um
  script inline em `app/layout.tsx` que aplica o tema antes da primeira pintura (evita flash).
  Tailwind v4 configurado com `@custom-variant dark` em `app/globals.css`.
- **Paleta**: neutros quentes (zinc/stone) com acento verde-petróleo (`--color-accent`), evitando
  o visual "roxo genérico" de templates padrão.
- **Imagens**: thumbnails do YouTube servidas via `next/image`, com `remotePatterns` configurado
  em `next.config.ts` para os hosts conhecidos (`i.ytimg.com`, `img.youtube.com`, etc.).
- **Acessibilidade**: labels associados a inputs, `role="progressbar"` com atributos `aria-*`,
  região com `aria-live="polite"` para atualizações de progresso, `focus-visible` consistente e
  `prefers-reduced-motion` respeitado.
