# Seccomp profile for the capture container (F09, DECISIONS C24)

`chromium.json` = Docker's default seccomp profile, unchanged, plus **two** rules at the end: `clone` and `unshare` may
create user, PID, network and mount namespaces (cgroup, UTS and IPC namespaces stay refused). Chromium's own sandbox
needs this; without it Chromium stops with "No usable sandbox!". And `chroot`, which the sandbox uses to lock each
page renderer into an empty folder; the kernel still requires CAP_SYS_CHROOT, which the container lacks and only the
sandbox's own user namespace has.

- Source: https://raw.githubusercontent.com/moby/profiles/main/seccomp/default.json (Apache-2.0), downloaded
  13 Dec 2026 with the owner's approval. SHA-256 of the downloaded file:
  `3320527d4568265ac97a077609b1bfd4cfd0d789eeb9239b7e094b1526675406` (18,182 bytes).
- Made by a 20-line script (each rule explains itself in its `comment` field). SHA-256 of `chromium.json`:
  `360320158fabd319e8bf2b1b3e8ce0efa69ae290d0487a3d3004ce7df0d52ec1`.
- Only the `capture` service uses it (`security_opt: seccomp=...` in docker-compose.yml). A test checks the hash.
