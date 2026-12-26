import { copyFileSync, mkdirSync, readdirSync, rmSync } from "node:fs";

// Only these public files can be served. Never upload the repository root.
const out = "edge/public";
rmSync(out, { recursive: true, force: true });
mkdirSync(out + "/photos", { recursive: true });
for (const file of ["index.html", "client.js", "theme.css", "biryani.webp"]) {
  copyFileSync(file, out + "/" + file);
}
for (const file of readdirSync("photos").filter(f => /^\d+\.webp$/.test(f))) {
  copyFileSync("photos/" + file, out + "/photos/" + file);
}
copyFileSync("edge/_headers", out + "/_headers");
