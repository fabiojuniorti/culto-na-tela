// Os fundos estáticos (.webp) ficam no GitHub em base64 (.webp.b64),
// porque o envio de arquivos binários nem sempre está disponível.
// Este script materializa os .webp antes do build/dev.
import { readdirSync, readFileSync, writeFileSync, existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const assets = join(dirname(fileURLToPath(import.meta.url)), "..", "src", "assets");
for (const name of readdirSync(assets)) {
  if (!name.endsWith(".webp.b64")) continue;
  const target = join(assets, name.replace(/\.b64$/, ""));
  if (!existsSync(target)) {
    writeFileSync(target, Buffer.from(readFileSync(join(assets, name), "utf8"), "base64"));
    console.log(`asset decodificado: ${name}`);
  }
}
