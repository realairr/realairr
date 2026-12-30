// Serwer HTTP w Node opakowujacy handler z src/index.js (ten sam kod co dla
// Cloudflare Workers). Na oraclearm stoi za Caddy: stats.realairr.cc/discord
import http from "node:http";
import worker from "./src/index.js";

const PORT = Number(process.env.PORT || 8790);

// Karta jest dla wszystkich taka sama, a jej zlozenie to do 4 zapytan na
// zewnatrz: bez tego kazde wejscie obcego robiloby je od nowa.
const FRESH_MS = 5000;
let card, madeAt = 0;

async function makeCard() {
  const r = await worker.fetch(new Request("http://localhost/"));
  return { status: r.status, headers: Object.fromEntries(r.headers), body: await r.text() };
}

http
  .createServer(async (req, res) => {
    try {
      if (!card || Date.now() - madeAt > FRESH_MS) {
        madeAt = Date.now();
        card = makeCard();
        card.catch(() => (card = null));
      }
      const { status, headers, body } = await card;
      res.writeHead(status, headers);
      res.end(body);
    } catch (e) {
      res.writeHead(500, { "content-type": "text/plain" });
      res.end("error");
      console.error(e);
    }
  })
  .listen(PORT, () => console.log(`discord-presence on :${PORT}`));
