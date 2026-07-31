"use client";

import { AlertTriangle, Ban, RotateCw, User, X } from "lucide-react";
import Image from "next/image";
import { FileList } from "@/components/file-list";
import { ProgressBar } from "@/components/progress-bar";
import { StatusBadge } from "@/components/status-badge";
import { useDownloadJob } from "@/hooks/use-download-job";
import type { Formato } from "@/lib/types";
import { formatarDataHora, formatarDuracao, truncarMeio } from "@/lib/utils";

interface JobCardProps {
  id: string;
  urlSolicitada: string;
  formatoSolicitado: Formato;
  criadoEm: string;
  onRemove: (id: string) => void;
  /** Recria o job com a mesma URL e formato. Ausente desabilita o botão. */
  onRetry?: (id: string) => void;
}

const ROTULO_FORMATO: Record<Formato, string> = {
  mp4: "MP4",
  mp3: "MP3",
  ambos: "MP4 + MP3",
};

/** Card de um job de download: acompanha seu próprio polling e ciclo de vida. */
export function JobCard({
  id,
  urlSolicitada,
  formatoSolicitado,
  criadoEm,
  onRemove,
  onRetry,
}: JobCardProps) {
  const { job, fase, erro, cancelando, cancelar } = useDownloadJob(id);

  const emAndamento = fase === "ativo" || fase === "carregando";
  const titulo = job?.titulo ?? truncarMeio(urlSolicitada);

  return (
    <article className="rounded-xl border border-border bg-surface p-4 shadow-[var(--shadow-card)] sm:p-5">
      <header className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-text" title={titulo}>
            {titulo}
          </p>
          <p className="mt-0.5 text-xs text-text-subtle">
            {ROTULO_FORMATO[formatoSolicitado]} · enviado em {formatarDataHora(criadoEm)}
          </p>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          <StatusBadge status={fase === "cancelado" ? "cancelado" : job?.status ?? "pendente"} />

          {emAndamento ? (
            <button
              type="button"
              onClick={cancelar}
              disabled={cancelando}
              className="inline-flex items-center gap-1 rounded-full border border-border px-2.5 py-1 text-xs font-medium text-text-muted transition-colors hover:border-danger hover:text-danger disabled:cursor-not-allowed disabled:opacity-60"
            >
              <Ban className="h-3.5 w-3.5" aria-hidden="true" />
              {cancelando ? "Cancelando…" : "Cancelar"}
            </button>
          ) : (
            <button
              type="button"
              onClick={() => onRemove(id)}
              aria-label="Remover da lista"
              className="inline-flex h-7 w-7 items-center justify-center rounded-full text-text-subtle transition-colors hover:bg-surface-raised hover:text-text"
            >
              <X className="h-4 w-4" aria-hidden="true" />
            </button>
          )}
        </div>
      </header>

      <div className="mt-4">
        {fase === "carregando" && (
          <div className="flex flex-col gap-2" aria-hidden="true">
            <div className="h-2 w-full animate-pulse rounded-full bg-border" />
            <div className="h-3 w-1/3 animate-pulse rounded bg-border" />
          </div>
        )}

        {fase === "ativo" && job && <ProgressBar progresso={job.progresso} etapa={job.etapa} />}

        {fase === "cancelado" && (
          <p className="flex items-center gap-2 rounded-lg bg-warning-soft px-3 py-2.5 text-sm text-warning">
            <Ban className="h-4 w-4 shrink-0" aria-hidden="true" />
            Download cancelado.
          </p>
        )}

        {fase === "erro" && (
          <div className="flex flex-col gap-2">
            <p role="alert" className="flex items-start gap-2 rounded-lg bg-danger-soft px-3 py-2.5 text-sm text-danger">
              <AlertTriangle className="h-4 w-4 shrink-0 translate-y-0.5" aria-hidden="true" />
              <span>{erro ?? "Ocorreu um erro ao processar este download."}</span>
            </p>

            {/*
              Só oferecemos nova tentativa quando o backend diz que ela
              tem chance: o YouTube aplica detecção de bot temporária e
              volta a responder minutos depois. Para ffmpeg ausente ou
              vídeo sem streams, o botão só geraria frustração.
            */}
            {job?.pode_tentar_novamente && onRetry && (
              <button
                type="button"
                onClick={() => onRetry(id)}
                className="inline-flex w-fit items-center gap-1.5 rounded-lg border border-border px-3 py-1.5 text-xs font-medium text-text-muted transition-colors hover:border-accent hover:text-accent"
              >
                <RotateCw className="h-3.5 w-3.5" aria-hidden="true" />
                Tentar novamente
              </button>
            )}
          </div>
        )}

        {fase === "concluido" && job && (
          <div className="flex flex-col gap-4 sm:flex-row">
            {job.thumbnail && (
              <div className="relative aspect-video w-full shrink-0 overflow-hidden rounded-lg bg-border sm:w-48">
                <Image
                  src={job.thumbnail}
                  alt={`Miniatura de ${job.titulo ?? "vídeo"}`}
                  fill
                  sizes="(max-width: 640px) 100vw, 192px"
                  className="object-cover"
                />
              </div>
            )}

            <div className="flex min-w-0 flex-1 flex-col gap-3">
              <dl className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-text-subtle">
                {job.autor && (
                  <div className="flex items-center gap-1">
                    <User className="h-3.5 w-3.5" aria-hidden="true" />
                    <dt className="sr-only">Autor</dt>
                    <dd>{job.autor}</dd>
                  </div>
                )}
                {job.resolucao && (
                  <div>
                    <dt className="sr-only">Resolução</dt>
                    <dd>{job.resolucao}</dd>
                  </div>
                )}
                {job.duracao_segundos !== null && (
                  <div>
                    <dt className="sr-only">Duração</dt>
                    <dd>{formatarDuracao(job.duracao_segundos)}</dd>
                  </div>
                )}
              </dl>

              <FileList arquivos={job.arquivos} />
            </div>
          </div>
        )}
      </div>
    </article>
  );
}
