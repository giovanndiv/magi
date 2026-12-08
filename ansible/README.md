# ansible — MAGI system provisioning

Ansible playbook for bootstrapping a fresh Debian install into `nerv`,
the host running the MAGI stack.

## Structure

```
ansible/
├── site.yml                        # Main playbook
├── hosts.example                   # Inventory template
├── ansible.cfg                     # Ansible settings
├── group_vars/all/
│   ├── vars.yml                    # Non-secret variables
│   └── vault.yml.example           # Secret variables template (encrypt before use)
└── roles/
    ├── system/      # Timezone, apt upgrade, essential packages
    ├── users/       # Create shinji and gendo
    ├── tailscale/   # AT-Field install/auth, exit node "nerv" (sysctl + tailscale set)
    ├── firewall/    # UFW: SSH via AT-Field, exit-node route, DOCKER-USER ingress drop
    ├── ssh/         # Optional sshd hardening drop-in (off by default, see below)
    ├── docker/      # Docker Engine + Compose plugin, gendo in docker group, ip_nonlocal_bind
    ├── storage/     # mergerfs pool (pfrd), chattr +i mountpoints, docker after pool
    ├── samba/       # [geofront] share, Samba ports on tailscale0 only
    ├── security/    # unattended-upgrades, optional fail2ban
    └── host_services/ # gendo: claude-rc user unit + linger, crontab
```

## Prerequisites

On your control machine:

```bash
pip install ansible
ansible-galaxy collection install community.general ansible.posix
```

## First-time setup

**1. Create the inventory file:**

```bash
cp hosts.example hosts
# Edit hosts — set ansible_host to nerv's LAN IP for the initial run
```

**2. Create and encrypt the vault:**

```bash
cp group_vars/all/vault.yml.example group_vars/all/vault.yml
# Edit vault.yml and set real passwords for gendo, shinji, and become
ansible-vault encrypt group_vars/all/vault.yml
```

**3. Review storage variables:**

Open `group_vars/all/vars.yml` and check `data_disks`. Disks are referenced by
filesystem UUID in fstab; block device names (`sdX`) are not stable on nerv and
must never be used. Verify with:

```bash
# On the target host:
lsblk -o NAME,SIZE,MODEL,SERIAL,UUID
ls -l /dev/disk/by-id/ | grep -v part
```

disk2 is `enabled: false` while its warranty replacement is pending, so the
pool runs on disk1 only. When the new drive is in: SMART long test, format,
then set its `uuid` and `enabled: true` and re-run with `--tags storage`. The
pool line then becomes `/mnt/disk1:/mnt/disk2` with a
`x-systemd.requires-mounts-for` per branch. The playbook never deletes an
existing fstab line, so remove the old single-disk entry by hand if needed.

If the drives need to be formatted (fresh disks), set each disk's `by_id`
(`/dev/disk/by-id/...-part1`) and `format_drives: true`. **This is
destructive — it erases every enabled disk.** Reset it to `false`, record the
new UUIDs (`sudo blkid`) in `data_disks`, and re-run.

The storage role enforces the CLAUDE.md storage rules: `category.create` must
be `pfrd` or `mfs`, the mergerfs line uses
`x-systemd.wanted-by=local-fs.target` and never `nofail`, empty mountpoints are
`chattr +i`, the pool is started with `systemctl start mnt-data.mount` (never
`mount`), Docker is ordered after it by
`/etc/systemd/system/docker.service.d/10-wait-for-data.conf`, and the role
checks `findmnt --verify` plus the live create policy. It does not reboot.

**Set `traefik_nerv_ip`** in `host_vars/nerv.yml` (copy
`host_vars/nerv.yml.example`; gitignored, mode 600) to the value of
`TRAEFIK_NERV_IP` in `.env`. The firewall role needs it for the DOCKER-USER
rule; it is not in tracked vars because gitleaks rejects RFC1918 literals.
Do not put it inline on the `hosts` line: on nerv it resolved empty there
(observed with ansible-core 2.19.11, likely because the host and its group
are both named `nerv`) and the firewall assert failed.

**4. Run the playbook:**

```bash
ansible-playbook site.yml --ask-vault-pass
```

The playbook will pause at the Tailscale step if `tailscale_auth_key` is not
set. When prompted, SSH into nerv on a separate terminal and run:

```bash
sudo tailscale up
```

Follow the authentication URL, then return to the playbook and press Enter.

## Important: access changes after provisioning

The `firewall` role restricts SSH to the AT-Field (Tailscale) interface
(`tailscale0`). After the playbook completes:

- SSH from the LAN IP will be **refused**
- Update `hosts` to use the Tailscale IP (`tailscale ip -4` on nerv)
- All future connections must be through the AT-Field

## Re-running the playbook

The playbook is idempotent. Defaults mirror live nerv (last verified
2026-12-07), so a run against the current host should change little. Always
start with a dry run:

```bash
ansible-playbook site.yml --ask-vault-pass --check --diff
```

Known first-run differences against the existing host (cosmetic or one-off):

- ufw rules gain comments (live rules were added without them).
- gendo's four hand-added cron jobs gain `#Ansible: <name>` marker lines. The
  cron module adopts an untagged line when it is byte-identical to the
  rendered `<minute> <hour> * * * <job>`, so nothing is duplicated. If a live
  line differs from `gendo_cron_jobs`, `host_services` fails before touching
  the crontab instead of appending a second copy.
  Exception: the "restic local backup" job is wrapped with
  `alerting/hc-run.sh restic-local` (Healthchecks.io ping). Its old unwrapped
  live line does not contain the new job text, so the guard cannot catch it
  and the module would append the wrapped line next to it. Before the first
  run, replace the live line with the exact rendered line (see
  `alerting/README.md` step 5).
- `/etc/samba/smb.conf` and `/etc/apt/apt.conf.d/50unattended-upgrades` are
  rewritten with the same effective settings (comment-only diff); smbd is
  restarted once, which drops open SMB sessions. The old template's
  `Remove-Unused-Dependencies "true"` (and the other `Remove-*` lines) is gone
  on purpose: live nerv never set it, so it stays at unattended-upgrades'
  default (`false`).
- gendo's and shinji's GECOS comment become "Gendo Ikari" / "Shinji Ikari".

Things the playbook deliberately does not do on a running host: change an
existing user's password (`update_password: on_create`, and with no vault the
password is omitted), change shinji's supplementary groups, or dist-upgrade
(`system_dist_upgrade: false`; a docker-ce upgrade would restart every
container at once).

Running on nerv itself (no SSH, no vault needed), from the `ansible/`
directory, with the local inventory line from `hosts.example`:

```bash
sudo apt install ansible
# 1. Cron first: the diff must only ADD "#Ansible: <name>" lines above the
#    four existing jobs. Any added job line means a duplicate; stop there.
ansible-playbook site.yml --tags host_services --check --diff -K
# 2. Then the whole playbook.
ansible-playbook site.yml --check --diff -K
```

`-K` asks for gendo's sudo password; the narrow NOPASSWD sudoers drop-ins do
not cover Ansible's become.

To run only specific roles, use tags or `--start-at-task`.

To run a single role:

```bash
ansible-playbook site.yml --ask-vault-pass --tags docker
```

Each role name doubles as its tag.

## Unattended Tailscale auth

To skip the interactive pause, add a Tailscale auth key to the vault:

```yaml
# In group_vars/all/vault.yml
tailscale_auth_key: "tskey-auth-..."
```

Generate one at https://login.tailscale.com/admin/settings/keys.

## Exit node "nerv"

With `tailscale_advertise_exit_node: true` (live default) the playbook writes
`/etc/sysctl.d/99-tailscale.conf` (IPv4/IPv6 forwarding, `accept_ra = 2` on
`lan_interface`), adds `ufw route allow in on tailscale0 out on eno1` and runs
`tailscale set --advertise-exit-node --accept-dns=false --accept-routes=false`
only when `tailscale debug prefs` differs. Approving the exit node is manual:
admin console → Machines → nerv → Edit route settings → Use as exit node.
After changing host DNS (`tailscale_accept_dns`), restart containers so
Docker's embedded DNS picks up the new upstream.

## SSH hardening (key-only)

Live nerv has no sshd drop-in, so `ssh_hardening_enabled: false` and
`ssh_password_authentication: true` are the defaults and the `ssh` role
changes nothing. Port 22 is still only reachable on `tailscale0` (ufw).

To switch to key-only logins:

1. Put your public keys in `~/.ssh/authorized_keys` for every user in
   `ssh_allowed_users`, and test a key login over the AT-Field.
2. Set `ssh_hardening_enabled: true` and `ssh_password_authentication: false`
   (the role refuses if gendo has no `authorized_keys`).
3. Run `ansible-playbook site.yml --ask-vault-pass --tags ssh --check --diff`,
   then without `--check`, keeping your current session open until a new
   key login works.

The drop-in also sets `ListenAddress` to the AT-Field IPv4
(`ssh_listen_at_field_only`), `AllowUsers`, and disables X11, agent and TCP
forwarding. Disable TCP forwarding only if nothing relies on SSH tunnels.
