# Deploy files of the hub service (SPEC 16.21)

Examples for the VM of `docs/runbook/launch-checklist.md`. Every name here (`hub.example.org`, `hub-web`, the tailnet address) is
a placeholder: copy the files, change the names, keep the shape. **No file here holds a secret**: secrets live in `/etc/hub/*.env`
files that are mode 0640 and owned by root and the service's group, and in the key files they point to. Nothing in this folder starts
by itself and nothing is public until the launch checklist is complete (plan rule 7).

| File | What it is for |
|---|---|
| `env.example` | every setting of the three processes and the admin program, with a placeholder value |
| `hub-appender.service`, `hub-web.service`, `hub-worker.service`, `hub-admin.service` | the four programs, each under its own user, start order appender, web and admin, worker last |
| `hub-backup.service` + `.timer` | the daily backup (`hub_service.ops backup`), encrypted by a public-key command, written to a target that only adds files |
| `hub-restore-check.service` + `.timer` | the monthly restore into a scratch folder and the row-count comparison |
| `hub-alerts.service` + `.timer` | every five minutes: free disk space and the uptime of `/api/health`, each with the owner's notify command |
| `nginx-hub.conf` | the reverse proxy: only 443 (through the Tunnel), HSTS, no access log, the client address from the Tunnel header only, the admin program only on the tailnet side |
| `sshd-hub.conf` | SSH on the tailnet address only, keys only |
| `nftables-vm.conf` | the VM's firewall: nothing in, out only to Cloudflare, GitHub and the record machine, every private range and the host blocked |
| `cloudflared.yml` | the Tunnel of this hub alone |
