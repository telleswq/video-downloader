import type {
  ArquivoJob,
  CriarJobRequest,
  CriarJobResponse,
  ErroValidacaoDetalhe,
  JobDetalhado,
  SaudeResponse,
} from "./types";

/**
 * Camada de acesso à API do backend. Nenhum componente deve chamar `fetch`
 * diretamente — toda comunicação HTTP passa por aqui.
 */

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

/** Erro genérico de API, com o status HTTP quando disponível. */
export class ApiError extends Error {
  readonly status?: number;

  constructor(message: string, status?: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

/** HTTP 422 — falha de validação pydantic no payload enviado. */
export class ValidationError extends ApiError {
  readonly detalhes: ErroValidacaoDetalhe[];

  constructor(detalhes: ErroValidacaoDetalhe[]) {
    super(detalhes.map((d) => d.msg).filter(Boolean).join(" ") || "Dados inválidos.", 422);
    this.name = "ValidationError";
    this.detalhes = detalhes;
  }
}

/** HTTP 429 — fila de processamento cheia. */
export class QueueFullError extends ApiError {
  constructor(message: string) {
    super(message, 429);
    this.name = "QueueFullError";
  }
}

/** HTTP 404 — job inexistente ou já removido. */
export class NotFoundError extends ApiError {
  constructor(message: string) {
    super(message, 404);
    this.name = "NotFoundError";
  }
}

/** Falha de rede/conexão — backend inacessível. */
export class NetworkError extends ApiError {
  constructor() {
    super("Não foi possível conectar ao servidor.");
    this.name = "NetworkError";
  }
}

interface DetalheSimples {
  detail?: unknown;
}

async function lerCorpoComSeguranca(resposta: Response): Promise<unknown> {
  try {
    return await resposta.json();
  } catch {
    return null;
  }
}

async function tratarResposta<T>(resposta: Response): Promise<T> {
  if (resposta.ok) {
    if (resposta.status === 204) {
      return undefined as T;
    }
    return (await resposta.json()) as T;
  }

  const corpo = await lerCorpoComSeguranca(resposta);

  if (resposta.status === 422) {
    const detalhe = (corpo as { detail?: ErroValidacaoDetalhe[] } | null)?.detail;
    throw new ValidationError(Array.isArray(detalhe) ? detalhe : []);
  }

  if (resposta.status === 429) {
    const mensagem = (corpo as DetalheSimples | null)?.detail;
    throw new QueueFullError(
      typeof mensagem === "string" ? mensagem : "A fila de downloads está cheia.",
    );
  }

  if (resposta.status === 404) {
    const mensagem = (corpo as DetalheSimples | null)?.detail;
    throw new NotFoundError(
      typeof mensagem === "string" ? mensagem : "Recurso não encontrado.",
    );
  }

  const mensagemGenerica = (corpo as DetalheSimples | null)?.detail;
  throw new ApiError(
    typeof mensagemGenerica === "string"
      ? mensagemGenerica
      : `Erro inesperado (HTTP ${resposta.status}).`,
    resposta.status,
  );
}

async function requisitar<T>(caminho: string, init?: RequestInit): Promise<T> {
  let resposta: Response;
  try {
    resposta = await fetch(`${API_BASE_URL}${caminho}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...init?.headers,
      },
    });
  } catch (erro) {
    if (erro instanceof DOMException && erro.name === "AbortError") {
      throw erro;
    }
    throw new NetworkError();
  }
  return tratarResposta<T>(resposta);
}

/** Cria um novo job de download. Lança ValidationError, QueueFullError ou NetworkError. */
export function criarJob(request: CriarJobRequest): Promise<CriarJobResponse> {
  return requisitar<CriarJobResponse>("/api/jobs", {
    method: "POST",
    body: JSON.stringify(request),
  });
}

/**
 * Consulta o status atual de um job. `signal` permite abortar a requisição
 * (usado pelo hook de polling ao desmontar ou trocar de job).
 */
export function obterJob(id: string, signal?: AbortSignal): Promise<JobDetalhado> {
  return requisitar<JobDetalhado>(`/api/jobs/${encodeURIComponent(id)}`, {
    signal,
  });
}

/** Cancela/remove um job em andamento. */
export async function cancelarJob(id: string): Promise<void> {
  await requisitar<void>(`/api/jobs/${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
}

/** Consulta a saúde do backend (usado para diagnóstico e no rodapé). */
export function obterSaude(signal?: AbortSignal): Promise<SaudeResponse> {
  return requisitar<SaudeResponse>("/api/saude", { signal });
}

/** Monta a URL absoluta de download de um arquivo do job. */
export function urlArquivo(arquivo: ArquivoJob): string {
  return `${API_BASE_URL}${arquivo.url}`;
}
