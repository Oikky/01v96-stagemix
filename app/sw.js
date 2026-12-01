// Service worker mínimo: só existe pra o navegador oferecer "Instalar app".
// Não guarda nada em cache: a página sempre fala direto com a mesa.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", () => {});
