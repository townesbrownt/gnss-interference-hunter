// Runs inside MapLibre's workers. Without it MapLibre reads blob URLs on the page's main thread, which freezes phones.
self.addProtocol("cells", async ({ url }) => ({ data: await (await fetch(url.slice("cells://".length))).json() }));
