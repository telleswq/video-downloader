"use client";

import { useCallback, useState } from "react";
import { DownloadForm } from "@/components/download-form";
import { EmptyState } from "@/components/empty-state";
import { JobCard } from "@/components/job-card";
import { SiteHeader } from "@/components/site-header";
import { useCreateJob } from "@/hooks/use-download-job";
import type { Formato } from "@/lib/types";

interface SolicitacaoJob {
  id: string;
  url: string;
  formato: Formato;
  criadoEm: string;
}

export default function Home() {
  const [jobs, setJobs] = useState<SolicitacaoJob[]>([]);
  const { criando, erro, criar } = useCreateJob();

  const handleSubmit = useCallback(
    async (url: string, formato: Formato) => {
      const id = await criar(url, formato);
      if (id) {
        setJobs((atual) => [
          { id, url, formato, criadoEm: new Date().toISOString() },
          ...atual,
        ]);
      }
    },
    [criar],
  );

  const handleRemove = useCallback((id: string) => {
    setJobs((atual) => atual.filter((job) => job.id !== id));
  }, []);

  /**
   * Recria o job com a mesma URL e formato. O antigo sai da lista: manter
   * os dois lado a lado só confundiria, já que a falha anterior não diz
   * mais nada de útil depois da nova tentativa.
   */
  const handleRetry = useCallback(
    async (id: string) => {
      const anterior = jobs.find((job) => job.id === id);
      if (!anterior) return;

      const novoId = await criar(anterior.url, anterior.formato);
      if (!novoId) return;

      setJobs((atual) => [
        {
          id: novoId,
          url: anterior.url,
          formato: anterior.formato,
          criadoEm: new Date().toISOString(),
        },
        ...atual.filter((job) => job.id !== id),
      ]);
    },
    [criar, jobs],
  );

  return (
    <div className="flex min-h-full flex-1 flex-col bg-canvas">
      <SiteHeader />

      <main className="mx-auto flex w-full max-w-2xl flex-1 flex-col gap-8 px-4 py-8 sm:px-6 sm:py-12">
        <section aria-labelledby="titulo-novo-download" className="flex flex-col gap-4">
          <div>
            <h1 id="titulo-novo-download" className="text-lg font-semibold tracking-tight text-text">
              Baixar vídeo do YouTube
            </h1>
            <p className="mt-1 text-sm text-text-subtle">
              Cole a URL, escolha o formato e acompanhe o progresso em tempo real.
            </p>
          </div>
          <div className="rounded-xl border border-border bg-surface p-4 shadow-[var(--shadow-card)] sm:p-5">
            <DownloadForm onSubmit={handleSubmit} enviando={criando} erro={erro} />
          </div>
        </section>

        <section aria-labelledby="titulo-historico" className="flex flex-col gap-4">
          <h2 id="titulo-historico" className="text-sm font-semibold tracking-tight text-text">
            Downloads desta sessão
          </h2>

          {jobs.length === 0 ? (
            <EmptyState />
          ) : (
            <ul className="flex flex-col gap-3">
              {jobs.map((job) => (
                <li key={job.id}>
                  <JobCard
                    id={job.id}
                    urlSolicitada={job.url}
                    formatoSolicitado={job.formato}
                    criadoEm={job.criadoEm}
                    onRemove={handleRemove}
                    onRetry={handleRetry}
                  />
                </li>
              ))}
            </ul>
          )}
        </section>
      </main>

      <footer className="border-t border-border py-6">
        <p className="mx-auto w-full max-w-2xl px-4 text-center text-xs text-text-subtle sm:px-6">
          Os downloads são processados por um servidor local e ficam disponíveis apenas durante
          esta sessão.
        </p>
      </footer>
    </div>
  );
}
