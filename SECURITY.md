# Security

Report vulnerabilities privately to library@csjmu.ac.in with "SOUL AI security" in the subject; please do
not open a public issue. You will receive an acknowledgement within 7 days.

Deployment notes: keep the service on the campus network or behind a reverse proxy; use a read-only SQL
login; set a long random `ADMIN_TOKEN` and a strong setup password; the self-signed certificate is for the
LAN — use a CA-issued certificate if you expose the portal beyond it.
