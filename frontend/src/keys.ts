import { useEffect, useRef } from "react";

/** Atalhos da tela. Não valem enquanto você digita; devolva true quando usar a tecla. */
export function useKeys(handle: (key: string, repeat: boolean) => boolean) {
  const latest = useRef(handle);
  useEffect(() => {
    latest.current = handle;
  });
  useEffect(() => {
    const listen = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const el = e.target as HTMLElement;
      if (el.closest?.("input, textarea, select")) {
        if (e.key === "Escape") el.blur();
        return;
      }
      if (latest.current(e.key.toLowerCase(), e.repeat)) e.preventDefault();
    };
    window.addEventListener("keydown", listen);
    return () => window.removeEventListener("keydown", listen);
  }, []);
}
