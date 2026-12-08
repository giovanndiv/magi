# Vaultwarden

[Vaultwarden](https://github.com/dani-garcia/vaultwarden/) is an unofficial Bitwarden compatible server written in Rust.

## Installation

Enable Vaultwarden by setting `COMPOSE_PROFILES=vaultwarden`. It will be accessible at `/vaultwarden`.

Copy the example environment file and edit as needed before running vaultwarden: `cp vaultwarden/env.example vaultwarden/.env`.

## Backup

Vaultwarden's database and media files can be backed up in the cloud storage product of your choice with [Rclone](https://rclone.org/).

Before a backup can be made, `rclone config` must be run to generate the configuration file:

```shell
docker compose run --rm -it vaultwarden-backup rclone config
```

It will generate a `rclone.conf` configuration file in ./vaultwarden/rclone/rclone.conf.

Copy the backup environment file to `backup.env` and fill it as needed:
`cp backup.env.exmple backup.env`

| Variable             | Description                                                         | Default                   |
| -------------------- | ------------------------------------------------------------------- | ------------------------- |
| `RCLONE_REMOTE_NAME` | Name of the remote you chose during rclone config                   |                           |
| `RCLONE_REMOTE_DIR`  | Name of the rclone remote dir, eg: S3 bucket name, folder name, etc |                           |
| `CRON`               | How often to run the backup                                         | `@daily` backup every day |
| `TIMEZONE`           | Timezone, used for cron times                                       | `America/New_York`        |
| `ZIP_PASSWORD`       | Password to protect the backup archive with (letters and digits only: the image passes it unquoted) | `123456` |
| `ZIP_TYPE`           | Archive format. nerv uses `7z` (AES-256, file names hidden); `zip` uses weak ZipCrypto | `zip` |
| `BACKUP_KEEP_DAYS`   | How long to keep the backup in the destination                      | `31` days                 |

You can test your backup manually with:

```shell
docker compose run --rm -it vaultwarden-backup backup
```

## Restoring from a backup archive

Since 2026-12-07 each archive is `backup.<date>.7z` (AES-256, file names hidden; password: `ZIP_PASSWORD`, kept off-server in the owner's password manager and on paper). Older `backup.<date>.zip` archives use the previous password, kept until they expire on 2027-01-07. Open a `.7z` with 7-Zip, or with the image's `7z` (`docker compose run --rm --no-deps --entrypoint bash vaultwarden-backup`); the host has no 7z. Each archive holds:

- `db.<date>.sqlite3`: a consistent SQLite `.backup` copy. **Restore the database from this file.**
- `vw-data.<date>.tar`: the whole data folder (`rsa_key.pem`, `config.json`, `attachments/`, `sends/`, icon cache). Its `db.sqlite3`, `-wal` and `-shm` are a live copy taken mid-write: do not restore them.

Restore: stop `vaultwarden`, extract the tar into `vaultwarden/vw-data/`, delete `db.sqlite3-wal` and `db.sqlite3-shm`, copy `db.<date>.sqlite3` over `db.sqlite3`, then start `vaultwarden`. Keeping `rsa_key.pem` means clients stay logged in.
