import { DownloadCloud } from "lucide-react";

/** Estado vazio exibido antes do primeiro download da sessão. */
export function EmptyState() {
  return (
    <div className="flex flex-col items-center gap-3 rounded-xl border border-dashed border-border px-6 py-12 text-center">
      <div className="flex h-11 w-11 items-center justify-center rounded-full bg-accent-soft text-accent">
        <DownloadCloud className="h-5 w-5" aria-hidden="true" />
      </div>
      <p className="text-sm font-medium text-text">Nenhum download ainda</p>
      <p className="max-w-xs text-sm text-text-subtle">
        Cole a URL de um vídeo do YouTube acima para começar. Seus downloads desta sessão
        aparecerão aqui.
      </p>
    </div>
  );
}
