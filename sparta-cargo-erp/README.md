# Sparta Cargo ERP

Local Odoo development environment for Sparta Cargo, managed with Docker Compose.
The repository currently provides the service configuration and directories for
custom addons, documentation, and mock integrations; those directories are empty.

## Requirements

- Docker Engine with Docker Compose v2, or Docker Desktop.
- Git.
- Available host ports `8069` (Odoo) and `5433` (PostgreSQL).

Run the commands below from the directory containing `compose.yaml`. Shell examples
use Bash, including Git Bash on Windows.

## Quick start

1. Create your local environment file **only if `.env` does not already exist**:

   ```bash
   cp .env.example .env
   ```

2. Edit `.env` and replace the placeholder passwords:
   - Keep `ODOO_HOST=postgres`, the Compose database service name.
   - Set `ODOO_USER` and `POSTGRES_USER` to the same value.
   - Set `ODOO_PASSWORD` and `POSTGRES_PASSWORD` to the same strong password.

   Do not commit `.env` or put real credentials in `.env.example`.

3. Start the services and inspect their status:

   ```bash
   docker compose up -d
   docker compose ps -a
   docker compose logs -f web
   ```

4. Open [http://localhost:8069](http://localhost:8069).

Press `Ctrl+C` to stop following logs; containers continue running in the background.

### First-time database setup

PostgreSQL creates the database named by `POSTGRES_DB` when its data volume is first
initialized. This does **not** initialize Odoo's schema.

Use Odoo's database manager at
[http://localhost:8069/web/database/manager](http://localhost:8069/web/database/manager)
to create a new Odoo database with a name that does not already exist. If you want
to use the pre-created `sparta_dev` database instead, it must first be initialized
with Odoo's database initialization tools.

The Odoo database-manager master password is separate from the PostgreSQL password.
This repository does not configure it; configure a secure master password before
exposing the application beyond local development.

## Services

- **`web`** uses `odoo:20.0` and serves Odoo at `http://localhost:8069`.
- **`postgres`** uses `postgres:alpine3.25` and is accessible from the host at
  `127.0.0.1:5433`. Containers connect to it using `postgres:5432`.

PostgreSQL has a health check. Odoo starts after PostgreSQL becomes healthy.
The `web` service currently has no health check: a running container does not
necessarily mean Odoo is ready. Check its logs and the web interface.

## Common commands

```bash
# List service names defined in the Compose configuration
docker compose config --services

# Show containers, including stopped ones
docker compose ps -a

# Follow all logs, or a specific service
docker compose logs -f
docker compose logs -f web
docker compose logs -f postgres

# Open a shell in a running container
docker compose exec web bash
docker compose exec postgres sh

# Restart Odoo after Python addon changes
docker compose restart web

# Stop containers without removing them
docker compose stop

# Remove containers and the Compose network, preserving named volumes
docker compose down
```

Use `exit` to leave a container shell without stopping the container.
Compose commands use service names such as `web` and `postgres`, not generated
container names.

The current configuration uses prebuilt images and has no `build:` section, so
`docker compose up -d --build` does not build a custom application image.

## Database access

With the example username and database:

```bash
docker compose exec postgres psql -U odoo -d sparta_dev -W
```

Enter the PostgreSQL password from your local `.env` when prompted. Substitute your
configured username and database if different. Use `\q` to leave `psql`.

For a database client running on your host, use:

- Host: `127.0.0.1`
- Port: `5433`
- User: the value of `POSTGRES_USER`
- Password: the value of `POSTGRES_PASSWORD`
- Database: the desired database, for example `sparta_dev`

## Project layout

- `compose.yaml` — Odoo and PostgreSQL service definitions.
- `.env.example` — versioned environment-variable template.
- `.env` — private local configuration.
- `addons/` — custom Odoo modules, mounted at `/mnt/extra-addons` in `web`.
- `docs/` — project documentation.
- `mock_services/` — reserved for mock integrations; no mock service is configured yet.

Empty directories are not preserved by Git and may be absent in a fresh clone.
Create them as needed.

## Custom addons

Place each custom module in its own directory under `addons/`, including its
`__manifest__.py` and Python package files. The bind mount makes these files
available inside the Odoo container without rebuilding an image.

After adding a module, enable developer mode in Odoo, update the Apps list, and
install the module. Restart `web` after Python changes. Changes to module data,
views, or manifests may also require upgrading the installed module.

There is currently no project-specific automated test or lint configuration.

## Persistent data

Compose manages two named volumes:

- `postgres_data` stores PostgreSQL databases.
- `odoo_data` stores Odoo's filestore and other application data.

The local `postgres_data/` directory is **not** mounted by the current Compose
configuration. Docker manages the named volumes separately.

`docker compose down` preserves these volumes. **Do not add `--volumes` or `-v`
unless you intend to delete the stored databases and Odoo files.** Back up both
the database and its associated filestore before destructive maintenance.

PostgreSQL initialization variables only take effect when the database volume is
empty. Changing `.env` does not change credentials in an existing database.

## Troubleshooting

- **Odoo is not reachable:** inspect `docker compose ps -a` and
  `docker compose logs --tail=100 web`. Confirm port `8069` is available.
- **Database authentication fails:** verify matching credentials in `.env`.
  Existing database credentials may differ if the volume was initialized earlier.
- **A database exists but Odoo reports missing tables:** it may have been created
  by PostgreSQL without initializing Odoo. See first-time database setup above.
- **`docker compose exec` fails:** provide both a service and a command, and ensure
  the service is running, for example `docker compose exec web bash`.
- **An image cannot be pulled:** verify that the exact image tags in `compose.yaml`
  are published and accessible. Use deliberately chosen compatible versions.
- **A shell command is not found inside a container:** container tools differ
  from host tools. Run Docker commands on the host, and use `sh` if `bash` is absent.

This configuration is intended for local development. Odoo's port is published
on all host interfaces; PostgreSQL's host port is restricted to loopback.
Review networking, secrets, backups, TLS, and Odoo configuration before deploying.