"use client";

import { Moon, Sun } from "lucide-react";
import { useCallback, useSyncExternalStore } from "react";

const CHAVE_ARMAZENAMENTO = "tema";

/**
 * Assina mudanças na classe do <html> (ex.: alternada por este próprio
 * componente) para manter o estado de tema sincronizado sem duplicar o
 * dado em um useState — evita divergência de hidratação e chamadas de
 * setState dentro de efeitos.
 */
function inscrever(notificar: () => void) {
  const observer = new MutationObserver(notificar);
  observer.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ["class"],
  });
  return () => observer.disconnect();
}

function obterInstantaneo(): boolean {
  return document.documentElement.classList.contains("dark");
}

/** No servidor não há tema aplicado ainda; o script inline do layout decide antes da hidratação. */
function obterInstantaneoServidor(): boolean {
  return false;
}

/**
 * Alterna entre tema claro e escuro, persistindo a escolha em localStorage.
 * O estado é derivado diretamente da classe `.dark` em <html> via
 * useSyncExternalStore, que já é 100% seguro para hidratação com SSR.
 */
export function ThemeToggle() {
  const escuro = useSyncExternalStore(inscrever, obterInstantaneo, obterInstantaneoServidor);

  const alternar = useCallback(() => {
    const proximo = !document.documentElement.classList.contains("dark");
    document.documentElement.classList.toggle("dark", proximo);
    try {
      window.localStorage.setItem(CHAVE_ARMAZENAMENTO, proximo ? "escuro" : "claro");
    } catch {
      // Armazenamento indisponível (modo privado, etc.) — o toggle segue funcionando na sessão.
    }
  }, []);

  return (
    <button
      type="button"
      onClick={alternar}
      aria-label={escuro ? "Ativar tema claro" : "Ativar tema escuro"}
      aria-pressed={escuro}
      className="inline-flex h-9 w-9 items-center justify-center rounded-full border border-border text-text-muted transition-colors hover:bg-surface-raised hover:text-text"
    >
      {escuro ? (
        <Sun className="h-4 w-4" aria-hidden="true" />
      ) : (
        <Moon className="h-4 w-4" aria-hidden="true" />
      )}
    </button>
  );
}
