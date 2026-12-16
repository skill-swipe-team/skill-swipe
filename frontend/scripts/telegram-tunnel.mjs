import { execFileSync, spawn } from "node:child_process";
import { existsSync, mkdirSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

function tunnelHuntKey(root) {
  const dir = join(root, ".tools", "tunnelhunt");
  const key = join(dir, "id_ed25519");
  if (!existsSync(key)) {
    mkdirSync(dir, { recursive: true, mode: 0o700 });
    execFileSync(
      "ssh-keygen",
      ["-q", "-t", "ed25519", "-N", "", "-C", "skillswipe-preview", "-f", key],
      { stdio: ["ignore", "ignore", "inherit"] },
    );
  }
  return key;
}

export function openTunnel(root, port, useTunnelHunt) {
  const file = useTunnelHunt
    ? "tunnelhunt-known-hosts"
    : "localhost-run-known-hosts";
  const knownHosts = fileURLToPath(new URL(file, import.meta.url));
  const identity = useTunnelHunt
    ? [
        "-o",
        "HostKeyAlgorithms=rsa-sha2-512,rsa-sha2-256",
        "-p",
        "2222",
        "-i",
        tunnelHuntKey(root),
      ]
    : ["-o", "HostKeyAlgorithms=ssh-ed25519", "-o", "IdentityFile=none"];
  return spawn(
    "ssh",
    [
      "-F",
      process.platform === "win32" ? "NUL" : "/dev/null",
      "-o",
      `UserKnownHostsFile="${knownHosts}"`,
      "-o",
      "StrictHostKeyChecking=yes",
      "-o",
      "IdentitiesOnly=yes",
      "-o",
      "IdentityAgent=none",
      "-o",
      "BatchMode=yes",
      ...identity,
      "-o",
      "ConnectTimeout=12",
      "-o",
      "ExitOnForwardFailure=yes",
      "-o",
      "ServerAliveInterval=30",
      "-o",
      "ServerAliveCountMax=2",
      "-T",
      "-R",
      `80:127.0.0.1:${port}`,
      useTunnelHunt ? "skillswipe@tunnelhunt.ru" : "nokey@localhost.run",
    ],
    { stdio: ["ignore", "pipe", "inherit"] },
  );
}

export function assignedUrl(line, useTunnelHunt) {
  if (useTunnelHunt) {
    // Only the standalone URL printed at startup, never request log lines.
    const plain = line.replace(/\x1b\[[0-9;]*m/g, "").trim();
    return plain.match(/^(https:\/\/[\w-]+\.tunnelhunt\.ru)\/?$/i)?.[1];
  }
  return line.match(/tunneled with tls termination, (https:\/\/[\w.-]+)/i)?.[1];
}
