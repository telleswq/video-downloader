import { Download, FileAudio2, FileVideo2 } from "lucide-react";
import { urlArquivo } from "@/lib/api";
import type { ArquivoJob } from "@/lib/types";
import { formatarTamanho } from "@/lib/utils";

interface FileListProps {
  arquivos: ArquivoJob[];
}

/** Lista os arquivos prontos de um job concluído, cada um com seu link de download. */
export function FileList({ arquivos }: FileListProps) {
  if (arquivos.length === 0) return null;

  return (
    <ul className="flex flex-col gap-2">
      {arquivos.map((arquivo) => {
        const Icone = arquivo.formato === "mp3" ? FileAudio2 : FileVideo2;
        return (
          <li key={arquivo.nome}>
            <a
              href={urlArquivo(arquivo)}
              download={arquivo.nome}
              className="group flex items-center gap-3 rounded-lg border border-border bg-surface px-3 py-2.5 transition-colors hover:border-border-strong hover:bg-surface-raised"
            >
              <Icone
                className="h-5 w-5 shrink-0 text-text-subtle group-hover:text-accent"
                aria-hidden="true"
              />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium text-text">
                  {arquivo.nome}
                </span>
                <span className="block text-xs text-text-subtle">
                  {arquivo.formato.toUpperCase()} · {formatarTamanho(arquivo.tamanho_bytes)}
                </span>
              </span>
              <Download
                className="h-4 w-4 shrink-0 text-text-subtle group-hover:text-accent"
                aria-hidden="true"
              />
              <span className="sr-only">Baixar {arquivo.nome}</span>
            </a>
          </li>
        );
      })}
    </ul>
  );
}
