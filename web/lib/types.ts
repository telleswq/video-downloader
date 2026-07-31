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

/**
 * Códigos estáveis de etapa e erro. O backend os expõe justamente para
 * que a interface decida o que renderizar sem casar substring das
 * mensagens em português — renomear um texto não pode quebrar a UI.
 */
export type EtapaCodigo =
  | "na_fila"
  | "consultando"
  | "baixando_audio"
  | "baixando_video"
  | "unindo"
  | "convertendo"
  | "concluido"
  | "falhou";

export type ErroCodigo =
  | "ffmpeg_ausente"
  | "extracao_falhou"
  | "sem_stream"
  | "ffmpeg_falhou"
  | "timeout"
  | "inesperado";

export interface JobDetalhado {
  id: string;
  status: JobStatus;
  progresso: number;
  etapa: string;
  etapa_codigo: EtapaCodigo;
  titulo: string | null;
  autor: string | null;
  resolucao: string | null;
  duracao_segundos: number | null;
  thumbnail: string | null;
  arquivos: ArquivoJob[];
  erro: string | null;
  erro_codigo: ErroCodigo | null;
  /** Se insistir tem chance de mudar o resultado (bot detection, timeout). */
  pode_tentar_novamente: boolean;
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
