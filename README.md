# My Site

A Django REST API for a film review and recommendation site. Films, genres
and cast and crew are synced from [TMDB](https://www.themoviedb.org/). Users
review films, can import their [Letterboxd](https://letterboxd.com/) ratings,
and get personalised recommendations.

Once it's running locally, the site is at `http://localhost:8000`.

- [Overview](#overview)
  - [API](#api)
  - [Admin Site](#admin-site)
  - [Services](#services)
  - [Project Layout](#project-layout)
- [Development](#development)
  - [Dependencies](#dependencies)
  - [Installation](#installation)
  - [Creating Sample Data](#creating-sample-data)
  - [Starting the Site](#starting-the-site)
  - [Syncing Films from TMDB](#syncing-films-from-tmdb)
  - [Recommendations](#recommendations)
  - [Importing Letterboxd Ratings](#importing-letterboxd-ratings)
  - [Tests](#tests)
  - [Pre-commit Hooks](#pre-commit-hooks)
  - [Django Shell and psql](#django-shell-and-psql)


## Overview

### API

The browsable API is at `http://localhost:8000/api/`. Its endpoints are:

| Endpoint                     | Description                                                                 |
|------------------------------|-----------------------------------------------------------------------------|
| `/api/auth/`                 | Log in and out, get a token (`token/`), and check whether you're signed in. |
| `/api/config/`               | Public config, such as the Google OAuth client ID.                         |
| `/api/films/`                | Films. Filter with `?search=` (ranked full-text search) and `?ordering=`.  |
| `/api/people/`               | Cast and crew.                                                              |
| `/api/reviews/`              | Reviews and ratings.                                                        |
| `/api/users/`                | Users.                                                                      |
| `/api/recommendations/`      | The signed-in user's recommendations. POST to `refresh/` to regenerate them.|
| `/api/letterboxd/imports/`   | The signed-in user's Letterboxd imports.                                    |

Google sign-in goes through `/oauth/`.

### Admin Site

The admin site, for managing your data, is at `http://localhost:8000/admin/`.
Log in with your superuser credentials.

### Services

`make up` starts these containers with Docker Compose:

| Service                          | Purpose                                                             | URL                      |
|----------------------------------|---------------------------------------------------------------------|--------------------------|
| `postgres`                       | PostgreSQL with [pgvector](https://github.com/pgvector/pgvector) for film embeddings. |   |
| `run-migrations`                 | Applies migrations, then exits, before the others start.            |                          |
| `django`                         | The Django development server.                                      | `http://localhost:8000`  |
| `redis`                          | The Celery broker.                                                  |                          |
| `celery`                         | Celery worker, for small event-driven tasks.                        |                          |
| `prefect-server`                 | The [Prefect](https://docs.prefect.io/) server and UI.              | `http://localhost:4200`  |
| `deploy-flows`                   | Creates the work pools and registers the flow deployments, then exits. |                       |
| `prefect-worker-tmdb`            | Runs the TMDB sync flows from the `tmdb` work pool.                 |                          |
| `prefect-worker-recommendations` | Runs the film embedding flow from the `recommendations` work pool.  |                          |

Two more only run under a [Compose profile](https://docs.docker.com/compose/how-tos/profiles/):

- **`celery-flower`** (`flower` profile): the Celery monitoring UI at
  `http://localhost:5555`.
- **`nginx`** (`production` profile): serves static and media files.

`COMPOSE_PROFILES` in `.env` follows `DEPLOYMENT_ENVIRONMENT`, so production
starts nginx automatically.

### Project Layout

Django apps live in `src/`:

- `authentication`, `users`: accounts, login and tokens.
- `films`, `people`, `reviews`: the core models and their API. How film
  search and its indexes work is in [`src/films/README.md`](src/films/README.md).
- `recommendations`: the recommendation engine, recommenders and embeddings,
  explained in [`src/recommendations/README.md`](src/recommendations/README.md).
- `integrations/tmdb`: the TMDB API client and Prefect sync flows.
- `integrations/letterboxd`: Letterboxd ratings import.
- `demo`: sample data generation.
- `config`: settings, URLs, Celery config and shared permissions.
- `ext`: small extensions to Django, DRF and Celery.

[prefect-django](https://github.com/jledger91/prefect-django), a Prefect
plugin installed from its own repository, calls `django.setup()` whenever
Prefect is imported, so flows can use the ORM without boilerplate. It also
deploys the flows in each app's `flows.py`, named after the flow. Each app's
flows go to its work pool in `PREFECT_DJANGO["WORK_POOLS"]`, and a flow's
`deploy=` options (in `prefect_django.flow`) add any schedule or trigger.


## Development

### Dependencies

- Docker, with Docker Compose v2 (`docker compose`)
- Make

Python 3.13 and its packages are installed inside the Docker image with
[uv](https://docs.astral.sh/uv/). You only need uv on your own machine to
change dependencies (`uv add ...`) or run the pre-commit hooks.

### Installation

**For a quick install, run:**
```
make quick-install
```
This creates `.env`, builds the images, migrates the database, collects static
files, creates sample data and prompts you for a superuser. You can then skip
to [starting the site](#starting-the-site).

To do it step by step instead, first create the `.env` file:
```
make env
```

Then fill in your TMDB credentials (`TMDB_API_KEY` and
`TMDB_READ_ACCESS_TOKEN`, from your
[TMDB API settings](https://www.themoviedb.org/settings/api)) and, for Google
sign-in, `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.

Then build the images and set up the database:
```
make build
make migrate
make collect-static
```

`make install-backend` runs all of these, plus `make make-migrations` and the
two commands below.

### Creating Sample Data

To create an admin account, run:
```
make create-super-user
```

To add sample data to your database, run:
```
make create-sample-data
```

To create a fresh selection of sample data (wiping your existing data, except
any staff or superuser profiles), run:
```
make flush-and-create-sample-data
```

### Starting the Site

To start all the containers, run:
```
make up
```

Migrations are applied automatically on startup.

### Syncing Films from TMDB

Films are synced from TMDB by Prefect flows in
`src/integrations/tmdb/flows.py`. prefect-django registers a deployment for
each (the `deploy-flows` service runs `manage.py deploy_flows` on startup), and
`prefect-worker-tmdb` runs them from the `tmdb` work pool. There are three,
which you can run and monitor in the Prefect UI at `http://localhost:4200`:

- **`tmdb-discover-films/tmdb-discover-films`**: an on-demand backfill. Run it from the
  UI's *Run → Custom run* with any of `countries` (ISO alpha-2, e.g.
  `["GB", "FR"]`; empty means every country), `year_from`, `year_to`,
  `original_language` (ISO 639-1, e.g. `"ko"`) and `genres` (TMDB genre IDs,
  all must match).
- **`tmdb-sync-changes/tmdb-sync-changes`**: runs at 03:00 UTC every day. It
  upserts every film TMDB reports as changed since the last successful run.
- **`tmdb-backfill-details/tmdb-backfill-details`**: an on-demand backfill of
  details (runtime, genres, and cast and crew credits) for films that so far
  have only come from discover, most-voted first. Optional `min_votes` and `limit`; a
  re-run resumes where the last one stopped.

Each run's tasks, retries and logs are visible in the UI. Syncs are idempotent
upserts keyed on `tmdb_id`, so they can safely be re-run.

You can also run a sync from the command line. It is still reported to the
Prefect UI:
```
make sync-tmdb args="discover --country GB --year-from 2020 --year-to 2024"
make sync-tmdb args="discover --language ko --genre 27"
make sync-tmdb args="changes --start-date 2026-12-01"
make sync-tmdb args="details --min-votes 1000 --limit 500"
```

### Recommendations

Each user's recommendations blend several recommenders, in
`src/recommendations/recommenders/`, by reciprocal rank fusion, so films more
than one of them agrees on rise to the top:

- **Content**: films similar in meaning to those the user rated highly, using
  film embeddings.
- **People**: films with the cast and crew the user rates highly.
- **Genre**: well-rated films in the user's favourite genres, at half weight.
- **Popular**: well-rated, widely seen films, which only fill what's left of
  the list (e.g. for new users with no ratings).

Recommendations are generated on a user's first request, and refreshed on
Celery whenever they add, change or delete a review.

Film embeddings come from the
[`all-MiniLM-L6-v2`](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2)
sentence-transformers model, run locally on the CPU and stored with pgvector.
The model is downloaded on first use and cached in the `hf_cache` volume. The
`recommendations-embed-films/recommendations-embed-films` deployment, run by
`prefect-worker-recommendations` from the `recommendations` work pool, embeds
new or changed films after every TMDB sync and then refreshes everyone's
recommendations. To run it yourself:
```
make embed-films
make embed-films args="--no-refresh"
```

### Importing Letterboxd Ratings

Signed-in users can POST a Letterboxd export (the zip, or just its
`ratings.csv`) as `file` to `/api/letterboxd/imports/`. The import runs on
Celery: each rating is matched to a film and saved as a review without text.
Films the user has already reviewed are skipped, and the import's status,
counts and any unmatched films can be read back from the same endpoint.
Admins can also upload an export for any user from the admin site.

### Tests

To run the test suite with pytest and coverage, use:
```
make test
```

To pass arguments to pytest, use `f`, e.g. to run one app's tests:
```
make test f="recommendations"
```

flake8 runs in CI with the config in `src/.flake8`.

### Pre-commit Hooks

[black](https://black.readthedocs.io/) and
[isort](https://pycqa.github.io/isort/) run as pre-commit hooks through
[prek](https://github.com/j178/prek). To install them, run:
```
uv run prek install
```

### Django Shell and psql

To interact with your data via Django's shell (`shell_plus`), run:
```
make shell
```

To open a `psql` session on the database, while the site is up, run:
```
make psql
```
