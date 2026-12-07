import fs from "node:fs";
import { execFileSync, spawnSync } from "node:child_process";
import { createHash } from "node:crypto";

const baseline = "beaac3f418975377219e5f5cf2e106ef1103b428";
const output = process.env.GITHUB_WORKSPACE + "/production-document-results";
fs.mkdirSync(output, { recursive: true });
const actual = execFileSync("git", ["rev-parse", "HEAD"], { encoding: "utf8" }).trim();
if (actual !== baseline) throw new Error("Document source snapshot changed");
const pkg = JSON.parse(fs.readFileSync("package.json", "utf8"));
pkg.dependencies["@aptos-labs/wallet-adapter-react"] = "10.0.0";
pkg.dependencies["@aptos-labs/ts-sdk"] = "7.5.0";
fs.writeFileSync("package.json", JSON.stringify(pkg, null, 2) + "\n");
const walletPath = "frontend/components/WalletSelector.tsx";
let walletSource = fs.readFileSync(walletPath, "utf8");
for (const [before, after] of [
  ["APTOS_CONNECT_ACCOUNT_URL", "PETRA_WEB_ACCOUNT_URL"],
  ["AboutAptosConnect", "AboutPetraWeb"],
  ["isAptosConnectWallet", "isPetraWebWallet"],
  ["hasAptosConnectWallets", "hasPetraWebWallets"],
  ["aptosConnectWallets", "petraWebWallets"],
  ["AptosConnectWalletRow", "PetraWebWalletRow"],
  ["Aptos Connect", "Petra Web"],
]) walletSource = walletSource.replaceAll(before, after);
fs.writeFileSync(walletPath, walletSource);

const checks = {};
function run(name, args, required = true) {
  const result = spawnSync("npm", args, { encoding: "utf8", timeout: 600000, maxBuffer: 16 * 1024 * 1024 });
  checks[name] = { returncode: result.status, signal: result.signal, args };
  fs.writeFileSync(output + "/" + name + ".log", (result.stdout || "") + (result.stderr || ""));
  console.log("DOCUMENT_CHECK", name, JSON.stringify(checks[name]));
  if (name === "dependency_tree") {
    try { const d = JSON.parse(result.stdout); console.log("DEPENDENCY_PROBLEMS", JSON.stringify(d.problems || [])); } catch {}
  }
  if (required && result.status !== 0) {
    console.log(((result.stdout || "") + (result.stderr || "")).slice(-24000));
    throw new Error("Document candidate failed " + name);
  }
  return result;
}
try {
  run("install", ["install", "--ignore-scripts"]);
  const installedLock = fs.readFileSync("package-lock.json");
  run("reproducible_install", ["ci", "--ignore-scripts"]);
  if (!fs.readFileSync("package-lock.json").equals(installedLock)) throw new Error("npm ci altered the proposed lockfile");
  run("dependency_tree", ["ls", "--all", "--json"]);
  run("build", ["run", "build"]);
  run("lint", ["run", "lint"], false);
  const audit = run("audit", ["audit", "--json"], false);
  const vulnerabilityCounts = JSON.parse(audit.stdout).metadata?.vulnerabilities;
  if (!vulnerabilityCounts) throw new Error("No valid audit result");
  const report = { baseline, checks, vulnerabilities: vulnerabilityCounts, production_ready: false,
    blockers: ["Wallet connect/disconnect, account/network-change and signing journeys have not executed", "Document publish/read/write authorization and deployed Move module identity have not been evidenced", "All reported dependency vulnerabilities require review before release"],
    scope: "Type-safe dependency compatibility, documented Aptos Connect to Petra Web API migration and reproducible frontend build; no deployment or wallet transaction" };
  fs.writeFileSync("reports-document-readiness.json", JSON.stringify(report, null, 2) + "\n");
  const paths = ["package.json", "package-lock.json", "frontend/components/WalletSelector.tsx", "reports-document-readiness.json"];
  const entries = paths.map(path => {
    const content = fs.readFileSync(path, "utf8");
    const sha = createHash("sha1").update("blob " + Buffer.byteLength(content) + "\0").update(content).digest("hex");
    console.log("QMOOSA_BLOB " + JSON.stringify({ sha, content }));
    return { path, mode: "100644", sha };
  });
  const result = { ...report, entries, status: "VALIDATED_BUILD_CANDIDATE" };
  fs.writeFileSync(output + "/result.json", JSON.stringify(result, null, 2) + "\n");
  console.log("QMOOSA_DOCUMENT_RESULT " + JSON.stringify(result));
} catch (error) {
  const result = { baseline, checks, status: "BLOCKED_CANDIDATE", error: String(error), production_ready: false };
  fs.writeFileSync(output + "/result.json", JSON.stringify(result, null, 2) + "\n");
  console.log("QMOOSA_DOCUMENT_RESULT " + JSON.stringify(result));
  process.exitCode = 1;
}
