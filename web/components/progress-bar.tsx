interface ProgressBarProps {
  /** Progresso de 0 a 100. */
  progresso: number;
  /** Texto legível da etapa atual (ex.: "Baixando vídeo 1080p"). */
  etapa: string;
}

/**
 * Barra de progresso acessível. O container com `aria-live` garante que
 * leitores de tela anunciem as atualizações de etapa/percentual sem que o
 * usuário precise navegar de volta até o elemento.
 */
export function ProgressBar({ progresso, etapa }: ProgressBarProps) {
  const percentual = Math.min(100, Math.max(0, Math.round(progresso)));

  return (
    <div aria-live="polite" aria-atomic="true">
      <div className="mb-1.5 flex items-center justify-between gap-3 text-sm">
        <span className="truncate text-text-muted">{etapa}</span>
        <span className="shrink-0 font-medium tabular-nums text-text">{percentual}%</span>
      </div>
      <div
        role="progressbar"
        aria-valuenow={percentual}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label="Progresso do download"
        className="h-2 w-full overflow-hidden rounded-full bg-border"
      >
        <div
          className="h-full rounded-full bg-accent transition-[width] duration-500 ease-out"
          style={{ width: `${percentual}%` }}
        />
      </div>
    </div>
  );
}
