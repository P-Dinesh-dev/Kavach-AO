# Kavach on one Azure VM

Ubuntu 24.04, 2 vCPU, 8 GB RAM, South India. Stack: `docker-compose.cloud.yml`. Only Caddy is public (80, 443).

## Before the first deploy (main session)

1. Create the VM with `infra/cloud/cloud-init.yaml` as custom data. Docker, unattended upgrades, the 4 GB swap and `/opt/kavach` are set up on first boot.
2. Network security group: allow 80 and 443 from anywhere. Allow 22 only from your own IP. Nothing else.
3. Point the DNS A record for `KAVACH_DOMAIN` at the VM's public IP. Caddy cannot get a certificate until this resolves.
4. Copy the secrets file: `/opt/kavach/.env` = the normal `.env` plus the values from `.env.cloud.example`. Do not commit either.
5. Commit the new files (`docker-compose.cloud.yml`, `infra/cloud/`, `scripts/deploy-cloud.sh`). The deploy script packs `git archive HEAD`, so uncommitted files are not shipped.

## First deploy

```bash
scripts/deploy-cloud.sh azureuser@<VM_IP>
scripts/deploy-cloud.sh azureuser@<VM_IP> --sync-data   # once, to copy existing evidence and reports
```

Check `https://<KAVACH_DOMAIN>/api/health`. The script prints `docker compose ps` at the end. The API healthcheck can take about a minute to turn green.

## Update

Commit, then run `scripts/deploy-cloud.sh azureuser@<VM_IP>` again. Only changed images rebuild. The `kavach-data` volume is kept.

## Data sync

`--sync-data` extracts `data/evidence`, `data/reports` and `data/replays` into the `kavach_kavach-data` volume. It overwrites files with the same name and deletes nothing on the VM. Run it after the first `up`, so compose already owns the volume.

## Logs and status

```bash
ssh azureuser@<VM_IP>
cd /opt/kavach
docker compose -f docker-compose.cloud.yml ps
docker compose -f docker-compose.cloud.yml logs -f --tail=200 api
docker compose -f docker-compose.cloud.yml logs -f caddy
```

## Stop and start the VM

Stop the containers on the VM first if you want a clean state: `docker compose -f docker-compose.cloud.yml stop`.

From your PC (Azure CLI):

```bash
az vm deallocate -g <RESOURCE_GROUP> -n <VM_NAME>   # stops compute billing; the public IP may change unless it is static
az vm start -g <RESOURCE_GROUP> -n <VM_NAME>
```

Containers come back by themselves (`restart: unless-stopped`). Reserve a static public IP if the DNS record must survive a deallocate.

## Notes

- No lab service runs in the cloud. `ALLOW_LAB_TARGETS` stays `false`.
- Desktops and Redis publish no ports. Only Caddy is reachable from outside.
- noVNC is view-only. Its websocket is gated by `/api/auth/verify` through Caddy `forward_auth`.
