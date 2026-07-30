/** Utilitários puros de formatação e composição de classes. Sem efeitos colaterais. */

/** Combina classes condicionalmente, ignorando valores falsy. */
export function cn(...classes: Array<string | false | null | undefined>): string {
  return classes.filter(Boolean).join(" ");
}

/** Formata bytes em unidade legível (KB, MB, GB), com uma casa decimal. */
export function formatarTamanho(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "—";
  if (bytes === 0) return "0 B";

  const unidades = ["B", "KB", "MB", "GB", "TB"];
  const indice = Math.min(
    Math.floor(Math.log(bytes) / Math.log(1024)),
    unidades.length - 1,
  );
  const valor = bytes / 1024 ** indice;
  const casas = indice === 0 ? 0 : 1;

  return `${valor.toFixed(casas)} ${unidades[indice]}`;
}

/** Formata segundos em mm:ss ou h:mm:ss. */
export function formatarDuracao(segundosTotais: number): string {
  if (!Number.isFinite(segundosTotais) || segundosTotais < 0) return "—";

  const segundos = Math.floor(segundosTotais % 60);
  const minutosTotais = Math.floor(segundosTotais / 60);
  const minutos = minutosTotais % 60;
  const horas = Math.floor(minutosTotais / 60);

  const dois = (n: number) => n.toString().padStart(2, "0");

  if (horas > 0) {
    return `${horas}:${dois(minutos)}:${dois(segundos)}`;
  }
  return `${minutos}:${dois(segundos)}`;
}

/** Formata um ISO 8601 em data e hora local pt-BR, curta. */
export function formatarDataHora(iso: string): string {
  const data = new Date(iso);
  if (Number.isNaN(data.getTime())) return "—";
  return new Intl.DateTimeFormat("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(data);
}

/** Trunca uma URL/string longa para exibição, preservando início e fim. */
export function truncarMeio(texto: string, tamanhoMax = 56): string {
  if (texto.length <= tamanhoMax) return texto;
  const metade = Math.floor((tamanhoMax - 1) / 2);
  return `${texto.slice(0, metade)}…${texto.slice(texto.length - metade)}`;
}
