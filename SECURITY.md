# Security

Hako is a single-user app that runs on your own computer. The design assumptions:

- The server binds to `127.0.0.1` only, and rejects requests whose `Host` or `Origin` header is not
  local. This stops other websites (DNS rebinding, cross-site requests) from driving it.
- There is no login. Anyone who can use your computer's account can open your library.
- Photos and metadata are never sent anywhere. The only network requests are listed in the README
  under "Privacy and network use".

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's
[private vulnerability reporting](https://github.com/Jason-chen-taiwan/hako/security/advisories/new)
instead. Include the steps to reproduce it and what an attacker gains.
