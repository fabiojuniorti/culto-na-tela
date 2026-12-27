// FUMS (Fair Use Management System) da API.Bible — exigido em apps web
// que exibem Escritura licenciada. O rastreador oficial é carregado de
// https://pkg.api.bible/fumsV3.min.js e cada resposta de conteúdo traz um
// meta.fumsToken que deve ser reportado com fums("trackView", token).
// Sem internet o token fica na fila e é reportado quando o rastreador
// carregar; a projeção nunca trava por causa do FUMS.

declare global {
  interface Window {
    fumsData?: unknown[];
    fums?: (...args: unknown[]) => void;
  }
}

let trackerRequested = false;
const pendingTokens: string[] = [];

function ensureTracker(): void {
  if (trackerRequested || typeof window === "undefined") return;
  trackerRequested = true;
  // Fila oficial: garante o reporte mesmo se o script ainda não carregou.
  window.fumsData = window.fumsData || [];
  window.fums = window.fums || ((...args: unknown[]) => {
    window.fumsData?.push(args);
  });
  const script = document.createElement("script");
  script.type = "text/javascript";
  script.src = "https://pkg.api.bible/fumsV3.min.js";
  script.async = true;
  script.onload = () => {
    if (pendingTokens.length && window.fums) {
      window.fums("trackView", [...pendingTokens]);
      pendingTokens.length = 0;
    }
  };
  script.onerror = () => {
    // Offline: tenta de novo na próxima exibição de versículo licenciado.
    trackerRequested = false;
  };
  document.head.appendChild(script);
}

export function reportFums(token: string | null | undefined): void {
  if (!token) return;
  ensureTracker();
  if (window.fums) {
    window.fums("trackView", token);
  } else {
    pendingTokens.push(token);
  }
}
