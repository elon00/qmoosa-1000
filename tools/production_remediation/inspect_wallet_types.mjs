import fs from "node:fs";
import path from "node:path";
import { spawnSync } from "node:child_process";

const root = process.cwd();
for (const filename of ["tsconfig.json", "tsconfig.node.json"]) {
  if (fs.existsSync(filename)) console.log("PROJECT_CONFIG", filename, fs.readFileSync(filename, "utf8"));
}
const packages = [
  "@aptos-labs/wallet-adapter-react",
  "@aptos-labs/wallet-adapter-core",
  "@aptos-labs/wallet-standard",
  "@wallet-standard/base",
  "@wallet-standard/core",
  "@wallet-standard/features",
];
for (const pkg of packages) {
  const directory = path.join(root, "node_modules", pkg);
  const manifest = path.join(directory, "package.json");
  if (!fs.existsSync(manifest)) {
    console.log("PACKAGE_MISSING", pkg);
    continue;
  }
  const data = JSON.parse(fs.readFileSync(manifest, "utf8"));
  console.log("PACKAGE", JSON.stringify({ name: pkg, version: data.version, types: data.types, exports: data.exports, dependencies: data.dependencies, peerDependencies: data.peerDependencies }));
  let visited = 0;
  const walk = (folder) => {
    for (const file of fs.readdirSync(folder, { withFileTypes: true })) {
      if (++visited > 1500) throw new Error("Declaration traversal exceeded the bound");
      const full = path.join(folder, file.name);
      if (file.isDirectory() && file.name !== "node_modules") walk(full);
      else if (file.isFile() && file.name.endsWith(".d.ts")) {
        const lines = fs.readFileSync(full, "utf8").split("\n");
        const spans = [];
        for (let i = 0; i < lines.length; i++) {
          if (/^(export )?(declare )?(interface AptosWallet|interface Wallet\b|type WalletWithRequiredFeatures|type AdapterWallet|type AdapterNotDetectedWallet|class AptosWallet)|WalletWithRequiredFeatures|readonly name:|readonly icon:/.test(lines[i].trim())) {
            spans.push(lines.slice(Math.max(0, i-2), Math.min(lines.length, i+24)).join("\n"));
          }
        }
        if (spans.length) console.log("DECLARATION", pkg, path.relative(directory, full), spans.join("\n").slice(0,18000));
      }
    }
  };
  walk(directory);
}
const result = spawnSync("npm", ["ls", "@wallet-standard/base", "@wallet-standard/core", "@aptos-labs/wallet-standard", "@aptos-labs/wallet-adapter-core", "--json"], { encoding: "utf8" });
console.log("DEPENDENCY_DIAGNOSTIC_EXIT", result.status);
console.log(result.stdout);
