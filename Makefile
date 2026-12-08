include .env

# VARIABLES
# =============================================================================

DJANGO_RUN = $(call DOCKER_COMPOSE_RUN, django)
TMDB_WORKER_RUN = $(call DOCKER_COMPOSE_RUN, prefect-worker-tmdb)
RECOMMENDATIONS_WORKER_RUN = $(call DOCKER_COMPOSE_RUN, prefect-worker-recommendations)
DOCKER_COMPOSE = docker compose
DOCKER_COMPOSE_EXEC = $(DOCKER_COMPOSE) exec $(1)
DOCKER_COMPOSE_RUN = $(DOCKER_COMPOSE) run --rm $(1)
POSTGRES_EXEC = $(call DOCKER_COMPOSE_EXEC, postgres)

# COMMANDS
# =============================================================================

# General ---------------------------------------------------------------------

.PHONY: env
env:
	cp .env.template .env

.PHONY: quick-install
quick-install: \
	env \
	install-backend

# Docker ----------------------------------------------------------------------

.PHONY: build
build:
	$(DOCKER_COMPOSE) build

.PHONY: up
up:
	$(DOCKER_COMPOSE) up

# Django ----------------------------------------------------------------------

.PHONY: collect-static
collect-static:
	$(DJANGO_RUN) collectstatic

.PHONY: create-sample-data
create-sample-data:
	$(DJANGO_RUN) createsampledata

.PHONY: create-super-user
create-super-user:
	$(DJANGO_RUN) createsuperuser

.PHONY: flush-and-create-sample-data
flush-and-create-sample-data:
	-sudo rm --force data/media/posters/*
	$(DJANGO_RUN) createsampledata --flush

.PHONY: install-backend
install-backend: \
	build \
	make-migrations \
	migrate \
	collect-static \
	create-sample-data \
	create-super-user

.PHONY: make-migrations
make-migrations:
	$(DJANGO_RUN) makemigrations

.PHONY: migrate
migrate:
	$(DJANGO_RUN) migrate

.PHONY: shell
shell:
	$(DJANGO_RUN) shell_plus

.PHONY: embed-films
embed-films:
	$(RECOMMENDATIONS_WORKER_RUN) embed_films $(args)

.PHONY: sync-tmdb
sync-tmdb:
	$(TMDB_WORKER_RUN) sync_with_tmdb $(args)

.PHONY: test
test:
	$(DJANGO_RUN) pytest $(f)

# Postgres --------------------------------------------------------------------

.PHONY: psql
psql:
	$(POSTGRES_EXEC) psql -U $(POSTGRES_USER) -d $(POSTGRES_DB)
