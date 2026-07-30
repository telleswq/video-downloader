"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  NetworkError,
  QueueFullError,
  ValidationError,
  cancelarJob,
  criarJob,
  obterJob,
} from "@/lib/api";
import { ESTADOS_FINAIS_JOB } from "@/lib/types";
import type { Formato, JobDetalhado } from "@/lib/types";

const INTERVALO_POLLING_MS = 800;

/** Traduz os erros da camada de API em mensagens estáveis para exibição. */
function mensagemDeErro(erro: unknown): string {
  if (erro instanceof ValidationError) {
    return erro.message || "URL ou formato inválidos.";
  }
  if (erro instanceof QueueFullError) {
    return "A fila de downloads está cheia no momento. Tente novamente em instantes.";
  }
  if (erro instanceof NetworkError) {
    return "Não foi possível conectar ao servidor. Verifique se o backend está em execução.";
  }
  if (erro instanceof ApiError) {
    return erro.message || "Ocorreu um erro inesperado.";
  }
  return "Ocorreu um erro inesperado.";
}

interface UseCreateJobResult {
  /** Indica se uma requisição de criação está em andamento. */
  criando: boolean;
  /** Mensagem de erro legível da última tentativa, se houver. */
  erro: string | null;
  /** Cria o job; resolve com o id em caso de sucesso, ou null em caso de erro. */
  criar: (url: string, formato: Formato) => Promise<string | null>;
  /** Limpa o erro exibido, sem afetar o estado de criação. */
  limparErro: () => void;
}

/**
 * Encapsula a criação de um novo job de download (POST /api/jobs).
 * Usado pelo formulário de download — não gerencia polling.
 */
export function useCreateJob(): UseCreateJobResult {
  const [criando, setCriando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);

  const criar = useCallback(async (url: string, formato: Formato) => {
    setCriando(true);
    setErro(null);
    try {
      const resposta = await criarJob({ url, formato });
      return resposta.id;
    } catch (e) {
      setErro(mensagemDeErro(e));
      return null;
    } finally {
      setCriando(false);
    }
  }, []);

  const limparErro = useCallback(() => setErro(null), []);

  return { criando, erro, criar, limparErro };
}

export type FaseJob = "carregando" | "ativo" | "concluido" | "erro" | "cancelado";

interface UseDownloadJobResult {
  /** Último snapshot conhecido do job (null enquanto a primeira consulta não retorna). */
  job: JobDetalhado | null;
  /** Fase resumida do ciclo de vida, para renderização condicional simples. */
  fase: FaseJob;
  /** Mensagem de erro legível, quando `fase === "erro"`. */
  erro: string | null;
  /** Indica se uma requisição de cancelamento está em andamento. */
  cancelando: boolean;
  /** Cancela o job no backend e interrompe o polling. */
  cancelar: () => Promise<void>;
}

/**
 * Encapsula o polling (GET /api/jobs/{id}) e o cancelamento (DELETE) de um
 * job já existente. Faz polling a cada ~800ms até um estado final
 * ("concluido" ou "erro"), interrompendo o interval e abortando a
 * requisição em voo ao desmontar ou ao trocar de `jobId`.
 */
export function useDownloadJob(jobId: string): UseDownloadJobResult {
  const [job, setJob] = useState<JobDetalhado | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [cancelando, setCancelando] = useState(false);
  const [cancelado, setCancelado] = useState(false);
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    let ativo = true;

    function pararPolling() {
      if (intervalRef.current !== null) {
        clearInterval(intervalRef.current);
        intervalRef.current = null;
      }
    }

    async function consultar() {
      try {
        const dados = await obterJob(jobId, controller.signal);
        if (!ativo) return;
        setJob(dados);
        if (ESTADOS_FINAIS_JOB.has(dados.status)) {
          pararPolling();
        }
      } catch (e) {
        if (!ativo || controller.signal.aborted) return;
        setErro(mensagemDeErro(e));
        pararPolling();
      }
    }

    consultar();
    intervalRef.current = setInterval(consultar, INTERVALO_POLLING_MS);

    return () => {
      ativo = false;
      controller.abort();
      pararPolling();
    };
  }, [jobId]);

  const cancelar = useCallback(async () => {
    setCancelando(true);
    try {
      await cancelarJob(jobId);
      setCancelado(true);
      if (intervalRef.current !== null) {
        clearInterval(intervalRef.current);
        intervalRef.current = null;
      }
    } catch (e) {
      setErro(mensagemDeErro(e));
    } finally {
      setCancelando(false);
    }
  }, [jobId]);

  let fase: FaseJob;
  if (cancelado) {
    fase = "cancelado";
  } else if (erro) {
    fase = "erro";
  } else if (!job) {
    fase = "carregando";
  } else if (job.status === "concluido") {
    fase = "concluido";
  } else if (job.status === "erro") {
    fase = "erro";
  } else {
    fase = "ativo";
  }

  return { job, fase, erro: erro ?? job?.erro ?? null, cancelando, cancelar };
}
