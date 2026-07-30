import { CheckCircle2, CircleDashed, Loader2, OctagonX, XCircle } from "lucide-react";
import { cn } from "@/lib/utils";
import type { JobStatus } from "@/lib/types";

const CONFIGURACAO: Record<
  JobStatus | "cancelado",
  { rotulo: string; classe: string; Icone: typeof CheckCircle2; girar?: boolean }
> = {
  pendente: {
    rotulo: "Na fila",
    classe: "bg-border text-text-muted",
    Icone: CircleDashed,
  },
  baixando: {
    rotulo: "Baixando",
    classe: "bg-accent-soft text-accent",
    Icone: Loader2,
    girar: true,
  },
  processando: {
    rotulo: "Processando",
    classe: "bg-accent-soft text-accent",
    Icone: Loader2,
    girar: true,
  },
  concluido: {
    rotulo: "Concluído",
    classe: "bg-success-soft text-success",
    Icone: CheckCircle2,
  },
  erro: {
    rotulo: "Erro",
    classe: "bg-danger-soft text-danger",
    Icone: XCircle,
  },
  cancelado: {
    rotulo: "Cancelado",
    classe: "bg-warning-soft text-warning",
    Icone: OctagonX,
  },
};

interface StatusBadgeProps {
  status: JobStatus | "cancelado";
}

export function StatusBadge({ status }: StatusBadgeProps) {
  const { rotulo, classe, Icone, girar } = CONFIGURACAO[status];

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium",
        classe,
      )}
    >
      <Icone className={cn("h-3.5 w-3.5", girar && "animate-spin")} aria-hidden="true" />
      {rotulo}
    </span>
  );
}
