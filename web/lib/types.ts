/**
 * Contrato de dados da API do backend (FastAPI).
 * Mantido em sincronia manual com a documentação da API — ver README.md.
 */

export type Formato = "mp4" | "mp3" | "ambos";

export type JobStatus =
  | "pendente"
  | "baixando"
  | "processando"
  | "concluido"
  | "erro";

export interface CriarJobRequest {
  url: string;
  formato: Formato;
}

export interface CriarJobResponse {
  id: string;
  status: string;
  criado_em: string;
}

export interface ArquivoJob {
  nome: string;
  formato: "mp4" | "mp3";
  tamanho_bytes: number;
  url: string;
}

export interface JobDetalhado {
  id: string;
  status: JobStatus;
  progresso: number;
  etapa: string;
  titulo: string | null;
  autor: string | null;
  resolucao: string | null;
  duracao_segundos: number | null;
  thumbnail: string | null;
  arquivos: ArquivoJob[];
  erro: string | null;
  criado_em: string;
}

export interface ErroValidacaoDetalhe {
  loc: Array<string | number>;
  msg: string;
  type: string;
}

export interface ErroValidacaoResponse {
  detail: ErroValidacaoDetalhe[];
}

export interface ErroSimplesResponse {
  detail: string;
}

export interface SaudeResponse {
  status: string;
  versao: string;
  ffmpeg: boolean;
  jobs_ativos: number;
}

/** Estados do job que representam o fim do ciclo de vida (o polling deve parar). */
export const ESTADOS_FINAIS_JOB: ReadonlySet<JobStatus> = new Set([
  "concluido",
  "erro",
]);
