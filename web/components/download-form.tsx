"use client";

import { AlertTriangle, Loader2 } from "lucide-react";
import { type FormEvent, useId, useState } from "react";
import type { Formato } from "@/lib/types";
import { cn } from "@/lib/utils";

interface DownloadFormProps {
  onSubmit: (url: string, formato: Formato) => void;
  enviando: boolean;
  erro: string | null;
}

const OPCOES_FORMATO: Array<{ valor: Formato; rotulo: string; descricao: string }> = [
  { valor: "mp4", rotulo: "MP4", descricao: "Somente vídeo" },
  { valor: "mp3", rotulo: "MP3", descricao: "Somente áudio" },
  { valor: "ambos", rotulo: "Ambos", descricao: "Vídeo e áudio" },
];

/** Formulário de submissão de um novo download. Não faz chamadas de API diretamente. */
export function DownloadForm({ onSubmit, enviando, erro }: DownloadFormProps) {
  const [url, setUrl] = useState("");
  const [formato, setFormato] = useState<Formato>("mp4");
  const [urlVazia, setUrlVazia] = useState(false);

  const inputId = useId();
  const erroId = useId();
  const legendaId = useId();

  const mensagemErro = urlVazia ? "Informe a URL de um vídeo do YouTube." : erro;

  function handleSubmit(evento: FormEvent<HTMLFormElement>) {
    evento.preventDefault();
    const valor = url.trim();
    if (!valor) {
      setUrlVazia(true);
      return;
    }
    setUrlVazia(false);
    onSubmit(valor, formato);
  }

  return (
    <form onSubmit={handleSubmit} noValidate className="flex flex-col gap-5">
      <div>
        <label htmlFor={inputId} className="mb-1.5 block text-sm font-medium text-text">
          URL do vídeo
        </label>
        <input
          id={inputId}
          name="url"
          type="url"
          inputMode="url"
          autoComplete="off"
          spellCheck={false}
          placeholder="https://www.youtube.com/watch?v=..."
          value={url}
          onChange={(evento) => {
            setUrl(evento.target.value);
            if (urlVazia) setUrlVazia(false);
          }}
          disabled={enviando}
          aria-invalid={Boolean(mensagemErro)}
          aria-describedby={mensagemErro ? erroId : undefined}
          className={cn(
            "w-full rounded-lg border bg-surface px-3.5 py-2.5 text-sm text-text placeholder:text-text-subtle transition-colors",
            "disabled:cursor-not-allowed disabled:opacity-60",
            mensagemErro ? "border-danger" : "border-border-strong focus:border-accent",
          )}
        />
      </div>

      <fieldset>
        <legend id={legendaId} className="mb-2 text-sm font-medium text-text">
          Formato
        </legend>
        <div role="radiogroup" aria-labelledby={legendaId} className="grid grid-cols-3 gap-2">
          {OPCOES_FORMATO.map((opcao) => {
            const selecionado = formato === opcao.valor;
            return (
              <label
                key={opcao.valor}
                className={cn(
                  "flex cursor-pointer flex-col items-center gap-0.5 rounded-lg border px-2 py-2.5 text-center transition-colors",
                  selecionado
                    ? "border-accent bg-accent-soft"
                    : "border-border-strong hover:bg-surface-raised",
                  enviando && "cursor-not-allowed opacity-60",
                )}
              >
                <input
                  type="radio"
                  name="formato"
                  value={opcao.valor}
                  checked={selecionado}
                  onChange={() => setFormato(opcao.valor)}
                  disabled={enviando}
                  className="sr-only"
                />
                <span className={cn("text-sm font-semibold", selecionado ? "text-accent" : "text-text")}>
                  {opcao.rotulo}
                </span>
                <span className="text-[11px] text-text-subtle">{opcao.descricao}</span>
              </label>
            );
          })}
        </div>
      </fieldset>

      {mensagemErro && (
        <p id={erroId} role="alert" className="flex items-start gap-2 rounded-lg bg-danger-soft px-3 py-2.5 text-sm text-danger">
          <AlertTriangle className="h-4 w-4 shrink-0 translate-y-0.5" aria-hidden="true" />
          <span>{mensagemErro}</span>
        </p>
      )}

      <button
        type="submit"
        disabled={enviando}
        className="inline-flex items-center justify-center gap-2 rounded-lg bg-accent px-4 py-2.5 text-sm font-semibold text-[var(--color-accent-contrast)] transition-colors hover:bg-accent-strong disabled:cursor-not-allowed disabled:opacity-70"
      >
        {enviando && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
        {enviando ? "Enviando…" : "Baixar"}
      </button>
    </form>
  );
}
