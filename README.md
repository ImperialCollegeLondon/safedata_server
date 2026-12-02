# safedata_server

The `safedata_server` web application provides a data discovery and reuse interface to
a collection of datasets validated and published on Zenodo using
[`safedata_validator`](https://github.com/ImperialCollegeLondon/safedata_validator)
program.

## 1. Overview

The broad `safedata` system is used to maintain and publish a collection of validated
and consistently formatted datasets with metadata requirements to aid data discovery and
reuse. It is designed around maintaining heterogeneous datasets collected within a
shared spatial and temporal context, such as a large scale field site.

Datasets within such a project are validated and published to Zenodo using the
`safedata_validator` program. Each published dataset generates a JSON file containing
both the validated dataset metadata and Zenodo publication metadata. This web
application then:

1. Serves core validation and dataset index resources:

   * A **gazetteer** — a spatial database of known sampling locations in GeoJSON format.
   * A table of **location aliases** in CSV format, used to resolve inconsistent
     location names from field data to canonical names in the gazetteer.
   * An **index** in JSON format of currently published datasets. This is used by
     downstream data clients as a reference to the dataset versions and files available
     on Zenodo.
   * A JSON file containing the MD5 hashes for the files above, which can be used by
     downstream software to check when resource files are outdated.
  
1. Provides an API that can be used to:
  
   * Upload validation resources and JSON metadata for published datasets -
     authentication is required to use these endpoints.
   * Search the dataset metadata for datasets of interest.
   * Download dataset metadata records.

> [!CAUTION]
> If you are developing `safedata_server` then you should be aware that the data
> handling in this application differs from many `django` applications.
>
> The `safedata_server` web application serves metadata validated using the
> `safedata_validator` application and then published and assigned a DOI along with
> its accompanying datasets. The web application stores this metadata in a database to
> power API requests but the application cannot cannot (and _should not_) be used to
> edit this published metadata. When new datasets or resource updates are ingested, both
> the database and resource files described above are updated, but there is no mechanism
> to update the resource files by editing the application database tables. This is
> intentional!

### Tech stack

* **Django** + **GeoDjango**, with **SpatiaLite** as the spatial database backend (no
  separate database server required)
* **Django REST Framework** for the API, with token authentication for upload endpoints
* **Leaflet** (via CDN) for the gazetteer map and taxon browsing pages
* **uv** for Python dependency and environment management
* **pytest** / **pytest-django** for testing

### App structure

```{text}
config/       Project settings, root URLs
gazetteer/    Gazetteer + alias models, ingestion, map web page
datasets/     Dataset metadata models, ingestion, browse/detail/taxa web pages
resources/    Media folder for serving core resource files
api/          Other JSON/REST endpoints: search, records, taxa, upload endpint and web page
```

The rule of thumb: **`gazetteer`/`datasets`** hold models, ingestion logic, and
human-facing HTML pages; **`resources`** serves key resource files and **`api`** powers
endpoints for interacting with the server database.

---

## 2. Developer guide

### Prerequisites

This project uses GeoDjango, which needs several native (non-Python)
libraries installed on your system before anything will run: **GDAL**,
**GEOS**, and **SpatiaLite** (the SQLite spatial extension).

#### macOS

```bash
brew install gdal geos spatialite-tools libspatialite sqlite
```

**Important — SQLite extension loading.** macOS's system Python/SQLite is
built *without* support for loading extensions (a deliberate Apple
security choice), which SpatiaLite requires. If you're using `pyenv`, you
need to rebuild your Python version with extension loading enabled,
linked against Homebrew's SQLite (not the system one):

```bash
pyenv uninstall 3.12.8   # or whichever version you're using
rm -rf ~/.pyenv/cache

PYTHON_CONFIGURE_OPTS="--enable-loadable-sqlite-extensions" \
LDFLAGS="-L$(brew --prefix sqlite)/lib" \
CPPFLAGS="-I$(brew --prefix sqlite)/include" \
PKG_CONFIG_PATH="$(brew --prefix sqlite)/lib/pkgconfig" \
pyenv install 3.12.8
```

Verify it worked before proceeding:

```bash
$(pyenv root)/versions/3.12.8/bin/python3 -c \
  "import sqlite3; print(sqlite3.connect(':memory:').enable_load_extension)"
```

This should print a bound method, not raise an `AttributeError`.

#### Linux (Debian/Ubuntu)

```bash
sudo apt install gdal-bin libgdal-dev libgeos-dev libsqlite3-mod-spatialite spatialite-bin
```

System Python on Linux typically already supports extension loading, so the rebuild step
above usually isn't necessary.

### Project setup

```bash
git clone <repo-url>
cd safedata_server

uv python pin 3.12.8   # or your rebuilt version
uv sync
```

### Environment variables

Copy the example file and fill in real values:

```bash
cp .env.example .env
```

| Variable | Required | Description |
| --- | --- | --- |
| `GAZETTEER_LOCAL_EPSG` | yes | EPSG code for the deployment's local projected CRS (e.g. `32650` for UTM Zone 50N), used for distance and buffer calculations. |
| `DJANGO_SECRET_KEY` | yes | Django's signing key. There is no default, so the app won't start without it. Generate one with `python -c "import secrets; print(secrets.token_urlsafe(50))"`. Never reuse a key from another environment, and never commit it. |
| `DJANGO_DEBUG` | no | Set to `1` for local development. Anything else (or unset) means off. Never enable this in production, because it shows stack traces to visitors. |
| `DJANGO_ALLOWED_HOSTS` | production | Comma-separated hostnames/IPs the site is served on. |
| `DJANGO_HTTPS` | no | Set to `1` only once the site is served over HTTPS. It turns on secure cookies and makes Django trust nginx's `X-Forwarded-Proto` header. |

For local development, a `.env` containing `GAZETTEER_LOCAL_EPSG`, a throwaway `DJANGO_SECRET_KEY` and `DJANGO_DEBUG=1` is enough. The test suite also needs `DJANGO_SECRET_KEY` to be set.

`GDAL_LIBRARY_PATH` / `GEOS_LIBRARY_PATH` are resolved automatically at
runtime on macOS via `brew --prefix`, so you shouldn't need to set these
by hand unless your setup is non-standard.

### Database setup

```bash
uv run python manage.py migrate
uv run python manage.py createsuperuser
```

The database is a single SpatiaLite file (`db.sqlite3`) — no separate
database server to run.

### Generate an API token

Upload endpoints require token authentication. Generate one for your
superuser (or a dedicated service account):

```bash
uv run python manage.py drf_create_token <username>
```

This prints a 40-character token. Use it in the `Authorization` header
on upload requests (see the Admin/User Guide below).

### Running the app

```bash
uv run python manage.py runserver
```

Visit `http://127.0.0.1:8000/`.

### Running tests

```bash
uv run pytest
```

Tests are organised per app, with shared fixtures (`sample_gazetteer`,
`api_client_with_token`, etc.) in the project-root `conftest.py`.

### Ingesting data in bulk

For ingesting many dataset JSON files at once (e.g. a batch migration),
use the management command rather than uploading one at a time:

```bash
uv run python manage.py ingest_datasets path/to/directory/
```

This ingests every `.json` file in the directory, printing a summary of
successes and failures. Individual dataset failures don't stop the batch.

---

## 3. Admin/user guide

There are two ways to get data into the system: the **web UI** (for a
person, in a browser, logged in) and the **API** (for scripts, tools, or
the `safedata` R package).

### Web UI

All upload pages require being logged in (`@login_required` — the same
account as the Django admin).

| Page | URL | Purpose |
| --- | --- | --- |
| Home | `/` | Landing page with links to everything below |
| Gazetteer map | `/gazetteer/map/` | Searchable map of all known sampling locations |
| Upload gazetteer | `/gazetteer/upload/` | Upload a gazetteer GeoJSON file and/or an aliases CSV |
| Datasets | `/datasets/` | Searchable list of published datasets |
| Dataset detail | `/datasets/<zenodo_record_id>/` | Full metadata for one dataset |
| Upload dataset | `/datasets/upload/` | Upload a `safedata_validator` JSON export |
| Browse taxa | `/datasets/taxa/` | Collapsible taxonomic tree across all datasets (GBIF / Sequence toggle) |
| Admin | `/admin/` | Django admin — inspect raw table contents |

To upload via the web UI: log in at `/admin/login/`, then visit the
relevant upload page, choose a file, and submit. Success or failure is
shown as a message banner after redirect.

**Note on transaction behaviour:** a dataset upload and a gazetteer
GeoJSON upload are both all-or-nothing — if any part of the file fails,
nothing from that file is saved. The same is true of the aliases CSV
upload. Fix the file and re-upload; there's no partial state to clean up.

**Load order.** Load the gazetteer first, then datasets, then aliases.
Dataset locations are matched against the gazetteer, and the aliases
file is rejected in full if any row references a dataset that isn't
loaded yet.

### API and Download URLs

The server provides download URLs for core resource files (`/resources/`) and API
endpoints (under `/api/`), with full reference documentation — authentication,
uploading, downloading, search, records, and taxon identity notes — available at
`/api/docs/` once the server is running.

## 4. Deployment

Deployment setup is detailed in `docs/deployment.md`.
